# llm-asm-api results (Dec 7 2026, America/Jamaica, UTC-5)

Model: Qwen3-0.6B Q8_0 (`qwen3-0.6b-q8_0.asmbin`). Prompts are made up or public. Nothing was pushed.
**The box was heavily loaded by other jobs (1-min load average 11-13 on 8 cores) during every run**, so
latencies are pessimistic; the same native binary measured ~35 tok/s decode / ~50 tok/s prefill with the box quiet.

## Test suite (`api/test_openai_client.py`, official `openai` 3.65.0 client)

Native backend, `api/results/native_openai_client.jsonl` / `.log`: **12 valid, 0 invalid, 0 pending**
(label = valid: real run, all assertions held).

| test | label | what it checks |
|---|---|---|
| models | valid | list + retrieve |
| plain_chat | valid | system+user, answer contains "Paris", usage adds up |
| max_tokens_length | valid | `finish_reason=length`, `completion_tokens==5` |
| stop_sequence | valid | `stop=["Paris"]` cuts the text, finish `stop` |
| completions | valid | `/v1/completions` |
| json_mode | valid | 4 filter prompts, `json.loads` of the whole reply, exact keys parish/status/date_from/date_to |
| json_schema | valid | flat JSON Schema (enum + string) -> engine spec, ticket JSON |
| streaming | valid | role chunk, 13 content chunks, finish reason, usage chunk, text == non-streamed greedy reply |
| spec_identical | valid | `spec:true` output identical to non-spec; engine reported `[spec] passes=8 drafted=16 accepted=13 emitted=21` |
| json_plus_spec_rejected | valid | HTTP 400 "cannot be combined yet" |
| seed_sampling | valid | temperature 0.8 + seed 7 repeatable |
| queue_three_clients | valid | 3 concurrent clients served FIFO (queue_ms 0 / ~1.5k / ~3.4k) |

QEMU TCG backend (`api/results/qemu_tcg.jsonl`), subset: models, plain_chat, json_mode (1 prompt), streaming,
json_plus_spec_rejected = **5 valid**; the other 7 rows are **pending** (not run: TCG takes minutes per request).
plain_chat via QEMU: wall 48 s (boot+prefill 31 s, 0.52 tok/s decode), JSON mode valid under TCG (186 s for one 100-token request).
KVM was never run (refused by the guard). WHPX: **pending** (needs Windows). 1.7B: loaded read-only from
`/workspace/llm-asm-1p7b/models/qwen3-1.7b-q8_0.asmbin` with just `--model`; plain chat and JSON mode answered
(spot check, not part of the suite; ~5-6 tok/s decode under load).

## Latency (native, 5 reps, median [min-max]; `api/results/native_latency.json`)

| case | wall ms | prefill ms | decode tok/s | tokens |
|---|---|---|---|---|
| chat, 48 max | 1006 [870-1085] | 685 | 22.4 [19-37] | 7 |
| JSON filter (json_object) | 4165 [2708-7118] | 2281 | 22.4 [12-33] | 47 |
| copy prompt, spec on | 2850 [2158-4722] | 1827 | 20.0 [9-27] | 21 |
| copy prompt, spec off | 3430 [2991-4656] | 1549 | 12.4 [10-15] | 21 |
| streaming, first content chunk | 1410 [1229-1695] (wall 2157) | | | 7 |

Spawn+model-load overhead measured at about 0.3 s (page-cached 643 MB model, mmap). Queue wait adds the full duration of every request ahead.
Spec was faster (20 vs 12 tok/s) on a copy-heavy prompt even under load, matching NOTES.md native results (1.2-1.9x) and slower/neutral on free text.

## Engine changes needed (patch `api/engine_changes.patch`, against /workspace/llm-asm-gb22)
1. `--chatml` flag + `tok_encode_chatml` (shared/tokenizer.asm): the markers `<|im_start|> <|im_end|> <think> </think>` in a raw prompt become single special tokens, so the server can send multi-turn system/user/assistant ChatML. Previously `--raw` tokenized them as plain text.
2. `--json` / `--schema <spec>` for the Linux CLI (shared/gb22_json_cli.inc, extracted from the kernel's gb22.inc masker, banner/stats on stderr). Constrained JSON now runs natively; before it existed only in the QEMU kernel. json disables spec in the CLI too.
The QEMU kernel source is unchanged (rebuilt into `build-api-os/` from the same sources).
