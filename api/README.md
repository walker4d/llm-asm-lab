# llm-asm-api: OpenAI-compatible HTTP API for llm.asm

A single-file, stdlib-only Python server (`api/server.py`, Python 3.8+) that puts the
OpenAI Chat Completions / Completions wire format in front of the llm.asm engine, so any
OpenAI client (`openai` Python/JS SDK, LangChain, curl, ...) can call it.

| Endpoint | Notes |
|---|---|
| `GET /health` | status, backend, model, busy/queued counters (no auth) |
| `GET /v1/models`, `GET /v1/models/{id}` | one model: the file stem of `--model` (or `--model-name`) |
| `POST /v1/chat/completions` | `messages` (system/user/assistant text), `max_tokens`, `temperature`, `top_p`, `seed`, `stop`, `stream`, `stream_options.include_usage`, `response_format`, plus `spec` |
| `POST /v1/completions` | plain text prompt (no chat template), same sampling/stream/stop options |

Every non-streaming reply carries standard `usage` plus a non-standard `timings` object
(`queue_ms`, `ttft_ms`, `prefill_ms`, `decode_ms`, `decode_tok_s`, `wall_ms`, engine lines).
Streaming sends standard SSE `chat.completion.chunk` events and `data: [DONE]`.

## Engine features

| Request | Engine flag | Notes |
|---|---|---|
| `"response_format": {"type": "json_object"}` | `json=1` / `--json` | Grammar-constrained: the reply is always one closed JSON object. Default schema is the built-in `filter` (`parish, status, date_from, date_to`). |
| `"response_format": {"type": "json_object", "schema": "ticket"}` or header `X-LLM-ASM-Schema: ticket` | `schema=ticket` | Built-in presets: `filter`, `ticket`. A raw engine spec such as `name:s,kind:e:a\|b,due:d?` also works. |
| `"response_format": {"type": "json_schema", "json_schema": {"name": "x", "schema": {...}}}` | `schema=<converted>` | Flat objects only, 1-8 properties: `string`, `string`+`format: date`, `integer` (unsigned), `enum` of strings (no `\| , : _ " \\`), nullable via `["string","null"]` or `anyOf`. Key order = property order. No arrays, nesting, floats, booleans. |
| `"spec": true` or header `X-LLM-ASM-Spec: 1` | `spec=1` / `--spec` | Prompt-lookup speculative decoding, greedy only. Output is identical to normal greedy decoding; only speed changes (helps on prompts that copy input text). |
| json + spec together | - | **HTTP 400** (`code: json_spec_unsupported`): the engine cannot combine them yet. `spec` with `temperature > 0` is also a 400. |

Constrained JSON fixes the *shape*, not the facts: the 0.6B model still gets dates wrong
sometimes (see the repo NOTES). Put today's date and the allowed values in the system prompt.

## Backends (`--accel`)

| `--accel` | What runs | Needs | Speed (0.6B, this box) |
|---|---|---|---|
| `native` (default) | Linux x86-64 AVX2 CLI `build-api-native/asm-llm`, one process per request | Linux or WSL2, AVX2 CPU | ~35-55 tok/s on a quiet 8-core box |
| `tcg` | QEMU software emulation + bare-metal SSE2 kernel `build-api-os/asm-llm-os.elf` | QEMU | ~1 tok/s plus ~50 s boot per request |
| `whpx` | same kernel, Windows Hypervisor Platform (`-accel whpx,kernel-irqchip=off`, `-smp 1` default) | Windows 10/11 + QEMU + "Windows Hypervisor Platform" feature | Brian's laptop: unverified; boot 136 s, 0.24 tok/s with `-smp 2` |
| `kvm` | same kernel, Linux KVM | `/dev/kvm` | ~46 tok/s when KVM works |

`--accel kvm` is **refused** if `~/.llm-asm-no-kvm` exists or `LLM_ASM_NO_KVM=1` (the llm.asm dev box
oopses its kernel on `KVM_CREATE_VCPU`; the guard file is created there). On a healthy host just don't create it.

**Warm process:** not available. The native CLI's `--chat` mode is line-based, wraps only a single user turn
in the template, and fixes sampling flags per process; the QEMU kernel boots once per prompt
(`shutdown=1`). So each request spawns the engine (native: model is mmapped, spawn+load is about 0.3 s
when the file is in page cache) and requests are **queued FIFO, one at a time** (`--max-queue`, default 16, then HTTP 503).
Concurrency is therefore 1; extra clients wait (`queue_ms` in `timings`).

QEMU backend limits: the prompt travels on the kernel command line, so messages are flattened to a
single line (newlines become spaces, `"` becomes `'`) and wrapped as one user turn; `ctx` is capped at
1024; system/assistant roles are folded into the text. The native backend sends the full ChatML
(system, history, newlines) and supports `ctx` up to `-c`. Guest RAM is sized from the model file
(`--qemu-mem`, e.g. `3G` for a 1.7B model).

## Run on Linux / WSL2

```bash
sudo apt install nasm binutils make python3        # WSL2: Ubuntu 22.04+
make BUILD=build-api-native inference              # -> build-api-native/asm-llm
python3 api/server.py --port 8080 --threads 4      # native backend, model models/qwen3-0.6b-q8_0.asmbin
# other model: python3 api/server.py --model /path/to/qwen3-1.7b-q8_0.asmbin --model-name qwen3-1.7b
# or: LLM_ASM_MODEL=/path/to/model.asmbin python3 api/server.py
```

WSL2 needs AVX2 passed through (true on any CPU from ~2014). For the QEMU backends under WSL2:
`make BUILD=build-api-os SSE2=1 os`, `sudo apt install qemu-system-x86`, then `--accel tcg`; for KVM add
`nestedVirtualization=true` under `[wsl2]` in `%UserProfile%\.wslconfig`, `wsl --shutdown`, check `ls /dev/kvm`, then `--accel kvm`.

## Run on Windows with QEMU + WHPX

1. Windows features: turn on **Windows Hypervisor Platform** (and Virtual Machine Platform), reboot. Work laptops may block this by policy.
2. Install QEMU for Windows (https://www.qemu.org/download/#windows) and Python 3.
3. Copy two files from a Linux build: `build-api-os/asm-llm-os.elf` (45 KB) and the `.asmbin` model.
4. Close Chrome/Teams/Docker Desktop first (a 0.6B model needs about 1.2 GB free RAM; 1.7B about 3 GB).

```powershell
python api\server.py --accel whpx --port 8080 `
  --qemu "C:\Program Files\qemu\qemu-system-x86_64.exe" `
  --kernel C:\llm\asm-llm-os.elf --model C:\llm\qwen3-0.6b-q8_0.asmbin
```

`--accel whpx` runs `-accel whpx,kernel-irqchip=off -cpu Nehalem -smp 1`; try `--smp 2` only after
`1` works. If WHPX is unavailable QEMU errors out (check the server's first request); `--accel tcg` is the
always-works fallback (slow). The `native` backend does not run on Windows; use WSL2 for it.

## Examples

```bash
curl -s localhost:8080/v1/chat/completions -H 'Content-Type: application/json' -d '{
  "model": "qwen3-0.6b-q8_0",
  "messages": [{"role": "system", "content": "You are concise."},
               {"role": "user", "content": "What is the capital of France?"}],
  "max_tokens": 48}'

# constrained JSON
curl -s localhost:8080/v1/chat/completions -H 'Content-Type: application/json' -d '{
  "messages": [{"role": "system", "content": "Today is 2026-12-07. Reply with a JSON search filter."},
               {"role": "user", "content": "rejected applications in Manchester since 1 October 2026"}],
  "response_format": {"type": "json_object"}, "max_tokens": 100}'

# streaming + speculative decoding
curl -sN localhost:8080/v1/chat/completions -H 'Content-Type: application/json' -H 'X-LLM-ASM-Spec: 1' -d '{
  "messages": [{"role": "user", "content": "Repeat exactly twice: The clinic opens at 9 AM on Monday."}],
  "stream": true, "max_tokens": 48}'
```

```python
from openai import OpenAI
c = OpenAI(base_url="http://127.0.0.1:8080/v1", api_key="anything")
r = c.chat.completions.create(model="qwen3-0.6b-q8_0", messages=[{"role": "user", "content": "hi"}],
                              extra_body={"spec": True})
print(r.choices[0].message.content, r.usage)
```

Options: `--host` (default 127.0.0.1; set `0.0.0.0` only on a trusted network), `--api-key KEY` /
`LLM_ASM_API_KEY` (require `Authorization: Bearer KEY`), `--ctx`, `--default-max-tokens` (256),
`--max-tokens-cap` (1024), `--timeout`, `--max-queue`, `--threads`, `--verbose`.

## Tests and benchmarks

```bash
python3 -m venv venv-test && venv-test/bin/pip install openai
python3 api/server.py --port 8099 &
venv-test/bin/python api/test_openai_client.py --base-url http://127.0.0.1:8099/v1 --out api/results/native.jsonl
python3 api/bench_latency.py --base-url http://127.0.0.1:8099 --reps 5 --out api/results/native_latency.json
```

The official `openai` client covers: models, plain chat, `max_tokens` -> `finish_reason=length`, `stop`,
`/v1/completions`, JSON mode (strict `json.loads` + exact keys), `json_schema`, streaming (and equality with the
non-streamed greedy reply), spec output identical to non-spec, json+spec -> 400, seeded sampling and a
3-client queue. Each result row is labelled valid / invalid / pending / simulated; see `api/results/` and `api/RESULTS.md`.

## Known limits

- One request at a time (queue), no warm process, spawn per request.
- No tool calls, vision, logprobs, `n > 1`, penalties (ignored), embeddings.
- Thinking mode is off (Qwen3 empty think block). `stop` is applied server-side; on a stop hit the engine process is killed, so `completion_tokens` is then a lower bound / estimate (`timings.completion_tokens_exact=false`).
- Constrained JSON: flat objects only, fixed key order, 8 fields max, strings 1-48 chars, native and QEMU. It guarantees syntax, not correct values.
- Native JSON mode is a port of the kernel's masker into the Linux CLI (`--json`, `--schema`); the vocabulary scan per token costs some speed.
- QEMU backends: single-line prompt, ctx 1024, minute-scale latency under TCG.
- `/v1/models` lists the one loaded model; the `model` field in requests is echoed, not used for routing.
- The engine's BPE has no pre-tokenizer; tokenization can differ slightly from HF Qwen3 (same as the rest of llm.asm).
