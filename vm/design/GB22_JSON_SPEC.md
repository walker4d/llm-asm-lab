# GB-22: constrained JSON output and prompt-lookup speculative decoding

Working copy: `/workspace/llm-asm-gb22` (from `/workspace/llm-asm-router`, router default-on as in walker4d/llm-asm-lab d411490).
Model (read-only): `/workspace/llm-asm-review/models/qwen3-0.6b-q8_0.asmbin`. That tree was not edited.
Patch: `/workspace/llm-asm-gb22/results/gb22.patch` (also `/workspace/llm-asm-gb22/gb22.patch`), against commit `3ab04bd` (router default-on). Nothing was pushed.
Kernel: `make BUILD=build-gb22 SSE2=1 os` → `/workspace/llm-asm-gb22/build-gb22/asm-llm-os.elf` (45,580 bytes, 0 instructions beyond SSE2).
All QEMU runs used `-accel tcg,thread=multi -cpu Nehalem -m 1G -smp 2`. KVM was not used (it oopses on `KVM_CREATE_VCPU` on this box).
Results live in `/workspace/llm-asm-gb22/results/`. Every row is labelled valid, invalid, pending, or simulated. Invalid rows are kept; none were deleted. No 250-question eval was run. `benchmark.sh` was not added to any repo.
Times below are America/Jamaica (UTC-5), 5 Dec 2026, roughly 8:20 PM–9:20 PM.

## What was built

### 1. Constrained JSON (`json=1`)

Kernel cmdline: `json=1` and optional `schema=filter` (default) or `schema=ticket`, or a custom `schema=name:type[?][:opt|opt],...`.

Types: `s` string (1–48 bytes, no quote/backslash/control), `d` date `YYYY-MM-DD`, `e` enum, `n` unsigned integer, `?` allows `null`. Enums may use `_` for a space on the cmdline.

Default **filter** schema (fixed key order):

```
{"parish": <Jamaica parish or "any">, "status": pending|approved|rejected|any, "date_from": YYYY-MM-DD|null, "date_to": YYYY-MM-DD|null}
```

Default **ticket** schema: `category` (billing|technical|account|complaint|other), `priority` (low|medium|high), `summary` (string).

At each decode step `pick_next_token` calls `gb_json_mask`, which walks the vocabulary, feeds each token's UTF-8 bytes through a small byte-level JSON/schema state machine, and writes `-inf` into logits that would not be a valid prefix. Greedy (or sampled) pick then runs on the masked logits, and `gb_json_advance` updates the state. After `}`, only EOS is allowed. One optional space is allowed after `:` and `,`. Special tokens below 151643 are treated as normal vocab; Qwen3 specials are accepted only as EOS once the object is closed.

`router=1` does not shrink `max_tokens` when `json=1`, so a mid-object cut cannot be forced by the factual budget.

This is grammar-constrained decoding, not a trained parser. It guarantees a well-formed object of the schema; it does not make the 0.6B model invent better dates.

### 2. Prompt-lookup speculative decoding (`spec=1`)

Kernel cmdline: `spec=1`, optional `spec_k=1..7` (default 4), `spec_n=1..3` (default 2).

Greedy only (`temp=0`). Disabled automatically if `json=1` or any bio flag is on, or if the batch arena cannot be allocated.

Algorithm:

1. After prefill, the history is this turn's prompt tokens, then each emitted token.
2. For n = 3 down to `spec_n`, find the latest earlier occurrence of the last n tokens. The tokens that followed that match, up to `spec_k`, are the draft.
3. The current token plus the draft are verified in one `transformer_forward_batch` call: each weight matmul is a single `tp_matmul_q8_0_batch` (weights walked in 16-row chunks; inside a chunk every token runs the **unchanged** single-token Q8 kernel, so logits are bit-identical to a sequential forward). Attention is still causal and per-token.
4. Accept the longest prefix that matches greedy argmax at each position; the first mismatch (or the token after a full accept) becomes the next current token.

The Linux CLI (`make BUILD=build-native inference`, `--spec --spec-k 4`) uses the same helpers, so the algorithm can be timed on a real AVX2 CPU without QEMU TCG.

## Files changed

| Path | Role |
|---|---|
| `02-baremetal-os/gb22.inc` | cmdline keys, schema compiler, JSON state machine, mask/advance |
| `shared/gb22_spec.inc` | n-gram draft, history, `[spec]` stats (kernel + Linux CLI) |
| `shared/gb22_batch.inc` | `transformer_forward_batch` / `gb_batch_ensure` |
| `shared/gb22_mmbatch.inc` | `quantize` + `matmul_q8_0_range_batch` (SSE2 and AVX2) |
| `shared/matmul_sse2.asm`, `shared/matmul.asm` | `_to` / `_xp` entry points so the batch path can pick activation buffers without changing the row kernel |
| `02-baremetal-os/smp.asm`, `shared/threads.asm` | `tp_matmul_q8_0_batch` and worker `tp_batch` flag |
| `shared/transformer.asm` | includes the batch forward when `FAST_Q8=1` |
| `02-baremetal-os/kernel.asm` | hooks in parse, decode, `pick_next_token`, stats |
| `02-baremetal-os/bio_router.inc` | skip the answer-budget clamp when `json=1` |
| `01-qwen3-inference/main.asm` | `--spec` / `--spec-k` / `--spec-n` on the Linux CLI |
| `Makefile` | include deps |
| `scripts/gb22_vm.py`, `scripts/test_json.py`, `scripts/test_spec.py`, `scripts/spec_prompts.py` | TCG launcher and tests |

## How to enable

QEMU TCG (never `-accel kvm` on this box):

```
prompt="..." max_tokens=80 ctx=1024 think=0 shutdown=1 print_tokens=1 raw=0 json=1
prompt="..." max_tokens=48 ctx=1024 think=0 shutdown=1 print_tokens=1 raw=0 spec=1
# optional: schema=ticket  spec_k=4  spec_n=2  router=0
```

Launcher: `python3 /workspace/llm-asm-gb22/scripts/gb22_vm.py`.

Linux CLI (same model, AVX2, no QEMU):

```
/workspace/llm-asm-gb22/build-native/asm-llm -m /workspace/llm-asm-review/models/qwen3-0.6b-q8_0.asmbin \
  -p "..." -n 128 -t 4 --print-tokens --spec --spec-k 4
```

## Results

### Router default-on smoke — VALID

Few-shot template, `What is the capital of France?`, no `router=` key (default on), `max_tokens=16`, QEMU TCG. Serial: `[bio] router type=factual budget=8 think=0 route=noop-dense`. Generated 8 tokens starting with “Paris” (then the model continued the few-shot pattern with `Q:`). Decode 1.01 tok/s, wall 74.65 s. Raw: `results/smoke_default_on_template.json`.

A short prompt without the few-shot wrapper (`Q: What is the capital of France?\nA:`) also booted (VALID run, `results/smoke_base_default_on.json`) but answered “France is a country located in Europe.” That is a bad prompt, not a router regression.

### (a) Constrained JSON, 10 made-up filter prompts — all VALID

Paired `json=0` vs `json=1`, `router=0`, `raw=0`, `max_tokens=80`, QEMU TCG, one pair at a time. Made-up Jamaica-style requests only. Raw rows: `results/json_test.jsonl`. Log: `results/json_test.log`.

Strict valid JSON = `json.loads` of the whole reply. Schema exact = those keys in order: parish, status, date_from, date_to. Field correctness is against a small set of acceptable values (parish and status must match; dates may be null where the request was open-ended). `json=0` always wrapped the object in a markdown ` ```json ` fence, so strict parse was 0/10 even though the inner object was fine.

| id | json=0 strict / schema / fields | json=1 strict / schema / fields | json=0 tps, toks | json=1 tps, toks | json=1 output (abbrev.) | label |
|---|---|---|---|---|---|---|
| j01 St. Catherine pending last month | no / no / 2/4 | yes / yes / 2/4 | 1.00, 47 | 0.98, 37 | parish and status right; date_from 2026-12-04 (should be Nov) | valid |
| j02 Kingston approved since 1 Oct | no / no / 4/4 | yes / yes / 4/4 | 1.03, 46 | 1.01, 36 | Kingston, approved, 2026-10-01, null | valid |
| j03 Manchester rejected Sep 2026 | no / no / 4/4 | yes / yes / 4/4 | 0.98, 55 | 0.98, 45 | exact dates | valid |
| j04 St. James pending, no dates | no / no / 4/4 | yes / yes / 4/4 | 0.98, 37 | 0.99, 27 | both dates null | valid |
| j05 Portland approved this year | no / no / 3/4 | yes / yes / 3/4 | 0.99, 45 | 0.98, 35 | date_from wrongly today (2026-12-05) | valid |
| j06 Westmoreland any, Aug 2026 | no / no / 3/4 | yes / yes / 3/4 | 0.99, 47 | 0.98, 47 | date_to 2026-08-05 (not 31); json=0 left it null | valid |
| j07 St. Ann pending after 15 Nov | no / no / 4/4 | yes / yes / 4/4 | 0.96, 47 | 0.94, 37 | date_from 2026-11-15, date_to null | valid |
| j08 Clarendon rejected Jan–Mar | no / no / 3/4 | yes / yes / 3/4 | 0.98, 57 | 0.97, 47 | date_to 2026-03-03 (not 31) | valid |
| j09 St. Elizabeth approved 2 Dec | no / no / 2/4 | yes / yes / 2/4 | 0.99, 47 | 0.98, 37 | both dates came out 2026-12-05 / null | valid |
| j10 Hanover, any, any date | no / no / 4/4 | yes / yes / 4/4 | 1.00, 36 | 0.98, 26 | both dates null | valid |

Summary (VALID):

| | json=0 | json=1 |
|---|---|---|
| Strict valid JSON | 0/10 (all fenced) | **10/10** |
| Exact schema keys | 0/10 strict (10/10 if the fence is stripped) | **10/10** |
| Fields correct | 33/40 (5/10 all four right) | **33/40** (5/10 all four right) |
| Per field (parish, status, date_from, date_to) | 10, 10, 7, 6 | 10, 10, 7, 6 |
| Mean decode tok/s | 0.99 | 0.979 |
| Mean gen tokens | 46.4 | 37.4 |
| Total decode time | 459.0 s | 372.3 s |
| Final JSON phase / bad tokens | n/a | phase=7 (object closed), bad_tokens=0, every row |

Parish and status were always right. Date mistakes are the 0.6B model, not the mask. `json=1` does not change that, but it always emits a closed, parseable object and saves ~9 tokens (no markdown fence, no pretty-print newlines). Masking the vocab each step cost about 2% tok/s under TCG. Ticket-schema prompts were written (`scripts/test_json_ticket.py`) but not run (pending).

### (b) Prompt-lookup speculative decoding — TCG, all VALID so far

Paired `spec=0` vs `spec=1`, `router=0`, `raw=0`, `max_tokens=48`, QEMU TCG. Output token IDs were identical to greedy on every finished prompt. Raw rows: `results/spec_tcg.jsonl`.

Tokens/forward-pass = emitted / passes. Acceptance = accepted / drafted. Speedup = base decode_ms / spec decode_ms (greater than 1 is faster). `spec_k=4`.

| id | kind | identical? | base tok/s | spec tok/s | speedup | passes | drafted | accepted | acc % | tok/pass | verify_passes | label |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| c1 clinic hours (copy) | copy | yes | 1.01 | 1.03 | 1.02× | 11 | 36 | 36 | 100% | 4.36 | 9 | valid |
| c2 filing notice (copy) | copy | yes | 1.01 | 0.79 | 0.78× | 23 | 38 | 25 | 66% | 2.09 | 10 | valid |
| c3 letter extraction (copy) | copy | yes | 1.01 | 0.65 | 0.65× | 28 | 45 | 19 | 42% | 1.71 | 12 | valid |
| c4 rewrite Monday→Tuesday (copy) | copy | yes | 1.03 | 0.84 | 0.82× | 15 | 43 | 33 | 77% | 3.20 | 11 | valid |
| c5 vacation policy (copy) | copy | yes | 0.99 | 0.78 | 0.79× | 32 | 29 | 16 | 55% | 1.50 | 8 | valid |
| f1 poem about the sea | free | yes | 1.05 | 0.89 | 0.85× | 47 | 8 | 0 | 0% | 1.02 | 2 | valid |
| f2 why the sky is blue | free | yes | 1.03 | 0.90 | 0.87× | 47 | 7 | 0 | 0% | 1.02 | 2 | valid |
| f3 grocery-saving tips | free | yes | 1.00 | 0.88 | 0.87× | 45 | 10 | 2 | 20% | 1.07 | 3 | valid |

The wrap-up asked for at most two more free-form prompts; f1 was already starting, and f2 and f3 finished before the TCG script could be stopped. All three are kept (VALID, identical to greedy). No TCG rows were redone.

Even the perfect-accept copy prompt (c1, 4.36 tokens per pass) was only 2% faster under TCG. Lower acceptance made spec slower, down to 0.65× on c3. Free-form drafts almost never matched, so spec paid verify overhead for ~1.0 token per pass and ran at 0.85–0.87×.

### Why spec does not help under TCG

The draft is cheap (an n-gram scan). The verify is not. `transformer_forward_batch` still does a full causal attention pass per drafted token, and the “batched” matmul still runs the single-token kernel once per token. The only intended win is that a 16-row chunk of weights stays hot in L1/L2 while every token in the batch uses it.

Under QEMU TCG every guest instruction is interpreted. That matmul is compute-bound in the emulator, not DRAM-bound in the guest, so reusing weights barely reduces wall time. Verifying K drafted tokens therefore costs about K single forwards, plus packing and per-token attention. If every draft is accepted, work is roughly the same as greedy (c1 ≈ break-even). If some drafts are rejected, the rejected suffix is wasted work (c3: 45 drafted, 19 accepted → 0.65×).

### What would make spec help

1. **Native / bare metal / KVM**, where the matmul is actually memory-bandwidth bound. Already measured on this box's AVX2 Linux CLI (same algorithm, same model, not simulated). Formal 3-rep medians are in the native table below: copy-heavy prompts **1.18–1.94×** (c1 1.94×, median 1.51×), free-form roughly break-even. KVM is still broken on this box (`KVM_CREATE_VCPU` kernel oops), so the SSE2 kernel was not timed in fast VM mode.

2. A **true multi-token verify kernel** (shared QKV, attention over the draft tree or a packed batch) would cut verify cost below “K sequential forwards” even under TCG, and would stack with (1) on real hardware.

3. Higher draft acceptance (better n-gram, or a tiny draft model) reduces wasted verifies. It does not fix TCG by itself, as c1 shows.

### Linux CLI native numbers — all VALID (not a substitute for the TCG table)

Same 8 prompts, same algorithm, AVX2 Linux CLI on this box (`build-native/asm-llm`, `-n 128 -t 4`, 3 reps, median decode times). Every prompt’s GEN_TOKENS matched greedy in every rep. Raw: `results/spec_native.jsonl`.

| id | kind | identical? | base tok/s | spec tok/s | speedup | drafted | accepted | emitted | verify_passes | label |
|---|---|---|---|---|---|---|---|---|---|---|
| c1 | copy | yes | 52.24 | 101.53 | 1.94× | 40 | 38 | 50 | 10 | valid |
| c2 | copy | yes | 54.04 | 81.61 | 1.51× | 44 | 30 | 54 | 11 | valid |
| c3 | copy | yes | 52.98 | 62.46 | 1.18× | 64 | 27 | 61 | 16 | valid |
| c4 | copy | yes | 54.93 | 96.93 | 1.76× | 52 | 40 | 55 | 13 | valid |
| c5 | copy | yes | 52.72 | 63.61 | 1.21× | 32 | 16 | 53 | 8 | valid |
| f1 | free | yes | 57.55 | 53.33 | 0.93× | 28 | 3 | 88 | 7 | valid |
| f2 | free | yes | 35.57 | 41.25 | 1.16× | 16 | 1 | 74 | 4 | valid |
| f3 | free | yes | 42.57 | 42.35 | 0.99× | 52 | 5 | 115 | 13 | valid |

Copy-heavy prompts: 1.18–1.94× (median 1.51×). Free-form is roughly break-even (0.93–1.16×), as almost no drafts are accepted. This is the cache-reuse win TCG cannot show.

## Limitations

- `json=1` and `spec=1` cannot be combined yet (spec turns itself off when JSON is on).
- JSON mask is a full vocab scan per token (fine under TCG next to a 1 tok/s forward; would want a precomputed-allowed-token cache at higher speed).
- Schema is flat objects with fixed key order only. No arrays, nested objects, or free key order.
- Date/enum correctness is only as good as Qwen3-0.6B. The mask will not invent “last month = November”.
- Batch verify is not a fused kernel; attention is sequential; rejected drafts cost full forwards.
- TCG decode stays ~1 tok/s. Do not treat TCG tok/s as a hardware prediction.
- Default-on router still caps non-JSON factual answers at 8 tokens.
- Ticket schema prompts were written (`scripts/test_json_ticket.py`) but not run (pending).
- The Linux CLI has `--spec` but not `--json` (JSON lives in the bare-metal kernel).

## Recommended next step

Ship `json=1` as the useful engine feature for org auto-fill / filter-lookup: 10/10 valid objects, almost no speed cost, and it is what makes a 0.6B model safe to parse. Keep `spec=1` in the tree, but time it on real hardware (native CLI is enough; or KVM once this box can boot a guest without oopsing). If a later change adds a fused batch verify, re-run the same 5 copy prompts under TCG and native and require GEN_TOKENS identity against greedy.

Optional follow-ups, in order: JSON + spec together (mask the bonus token too); `--json` on the Linux CLI for faster schema tests; a short allowed-token cache; ticket-schema test; AVX2 int8 / Q4 (separate from this work).
