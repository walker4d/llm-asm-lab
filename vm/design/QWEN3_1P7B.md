# Qwen3-1.7B in llm.asm (switch from Qwen3-0.6B)

Requested 7 Dec 2026: Brian wants Qwen3-1.7B as the model from now on. All times are America/Jamaica (UTC-5), 7 Dec 2026, about 10:53 AM to 11:45 AM.
Working copy: `/workspace/llm-asm-1p7b`. It was copied from `/workspace/llm-asm-gb22`, which is commit `3ab04bd` plus the GB-22 json/spec patch. `llm-asm-gb22` and `llm-asm-review` were not edited. Nothing was pushed, the 250-question eval was not run, and `-accel kvm` was never used. All test data is made up. Design and results in this repo: `vm/design/QWEN3_1P7B.md`, `vm/design/qwen3_1p7b.patch`, and `vm/results/2026-12-07/1p7b/`.
Every result row has a label: valid, invalid, pending, or simulated. Invalid rows are kept.

## Bottom line

* **It loads.** Qwen3-1.7B Q8_0 runs in both the native AVX2 Linux CLI and the bare-metal SSE2 kernel. The kernel run was a TCG boot that answered "The capital of France is Paris.", and its token IDs were identical to the native run. **No engine change was needed to load it.** The exporter, `model_check`, header-driven dims, tied embeddings, KV and arena sizing were already generic for Qwen3 0.6B, 1.7B and 4B. The model is chosen by the file passed to `-m` / `-initrd`, with no rebuild. The same binaries still run 0.6B.
* **Speed (native, valid):** 1.7B decodes about **2.4–2.7× slower** than 0.6B: 19.3 vs 51.8 tok/s on 4 threads. That matches the file-size ratio (1753 vs 614 MiB), as you'd expect for memory-bound Q8 decode.
* **JSON filter test (native, valid):** fields correct went from **34/40 to 36/40** with `--json`, and from **33/40 to 37/40** without it. Plain 1.7B output is already strict JSON 10/10, with no markdown fence. 0.6B plain output was 0/10.
* **RAM:** the guest needs **`-m 2G` at ctx=1024**; 1920M fails. At ctx=2048 it needs **`-m 2304M`**; 2G fails. Recommend **`-m 2560M`** for headroom. 0.6B still boots at `-m 1G`.

## How the 1.7B file was made (valid)

The repo's converter is `scripts/export_weights.py`. It takes **safetensors, not GGUF**, so no GGUF was downloaded. That matches how the 0.6B file was made (README: `export_weights.py --model-dir models/qwen3-0.6b-bf16 --out models/qwen3-0.6b-q8_0.asmbin --scale-dtype fp16`). The repo already had `scripts/ci_fetch_model.sh 1.7b`. It downloads the official `Qwen/Qwen3-1.7B` at pinned revision `70d244cc86ccca08cf5af4e1e306ecf908b1ad5e`, checks every SHA-256 (config, tokenizer, 2 shards; all OK), merges the shards, exports Q8_0 v2 (fp16 scales), and deletes the BF16 files.

```
bash scripts/ci_fetch_model.sh 1.7b      # log: vm/results/2026-12-07/1p7b/fetch_1p7b.log
```

The exporter reported: dim=2048, hidden=6144, 28 layers, 16/8 heads, head_dim 128, vocab 151936, `embed_tokens == lm_head exact` (tied), flags 0x7, layer stride 53,494,784 B. Export took 21.7 s.
Output: `models/qwen3-1.7b-q8_0.asmbin`, 1,838,448,832 B (1753.28 MiB), sha256 `91efa3f29bc5131512a9b3da9b324913e2c9b0abb62f4d472772207829055348`.
`models/qwen3-0.6b-q8_0.asmbin` is a symlink to the existing 0.6B file in `/workspace/llm-asm-bio/models` and is used read-only.

## Code changes (patches below)

None were needed to load 1.7B. The changes below add JSON testing on real hardware and make the error message clearer.

1. **Shared JSON code for the Linux CLI and the kernel.** In the original 1.7B working copy, JSON-constrained decoding lived only in the bare-metal kernel, so the JSON code was moved **unchanged** from `02-baremetal-os/gb22.inc` into **`shared/gb22_json.inc`** for the native CLI test. The already-pushed `gb22_json_spec_api.patch` later added the same CLI flags via `shared/gb22_json_cli.inc` plus `--chatml`. The bundled patch rebases that refactor onto the repo patch: it replaces `gb22_json_cli.inc` with `gb22_json.inc` (now `%include`d by both the kernel and `01-qwen3-inference/main.asm`) and keeps `--chatml`. The shared file holds the schema compiler, byte state machine, `gb_json_mask` and `gb_json_advance`, plus `gb_print_json(fd)` and a `gb_log_fd` byte. CLI hooks stay the same: compile the schema once after args, reset the state before the first sample, mask and advance in `pick_next_token`, and print `[json] final_phase=… bad_tokens=…` on stderr. `--spec` turns itself off when `--json` is on. Cross-check (from the 1.7B work): the CLI's 0.6B j01 `--json` reply is byte-identical to the GB-22 TCG kernel reply.
2. **Kernel OOM message** now reads `use -m 1G for 0.6B, -m 2G for 1.7B` instead of `use -m 2G`.
3. CLI usage banner says `Qwen3 0.6B/1.7B` and lists `--spec` / `--json`. Makefile deps now include `gb22_json.inc`.
4. Scripts: `scripts/gb22_vm.py` takes `MODEL` / `MEM` env vars or `model=` / `mem=` args and defaults to this copy's kernel. `scripts/test_json.py` paths now point at this copy. New scripts: `scripts/test_1p7b_native.py` (smoke + JSON, 3 reps), `scripts/bench_ab.py` (interleaved A/B speed), `scripts/spec_1p7b_native.py`, and `scripts/mem_probe.sh` (init-only RAM probe).

The kernel stays SSE2-clean (`check_isa --profile sse2`: 7752 instructions, 0 beyond SSE2). The kernel ELF is 45,580 B.

Patches and how to apply:

The file in this repo, `vm/design/qwen3_1p7b.patch`, is incremental over the already-pushed `vm/design/gb22_json_spec_api.patch`. Apply both, in this order, on a copy of the 3ab04bd / d411490 router-default tree (the same base as the GB-22 patch; do not apply them to bare `upstream/`, which still needs `bio_flags.patch` then `router_flag.patch` first):

```
git apply vm/design/gb22_json_spec_api.patch
git apply vm/design/qwen3_1p7b.patch
```

Both are git-style patches (`git apply`, no `-p` strip). The 1.7B patch also keeps `--chatml` from the GB-22 API work.

Note on provenance: the working copy's original `1p7b.patch` was a `diff -ruN` against `/workspace/llm-asm-gb22`, a GB-22 tree that did **not** yet have the Linux CLI `--json` / `--chatml` changes that landed in the pushed `gb22_json_spec_api.patch`. That original file does not apply on top of the repo patch (`main.asm` and `Makefile` hunks fail). The bundled `qwen3_1p7b.patch` is the same 1.7B work rebased onto 3ab04bd + the repo's `gb22_json_spec_api.patch`. It was checked with `git apply --check` and `git apply` on a clean 3ab04bd checkout after that GB-22 patch; it applies cleanly and leaves `--chatml` in place. It unifies JSON-constrained decoding into `shared/gb22_json.inc` (shared by the kernel and the CLI) and removes the CLI-only `shared/gb22_json_cli.inc`.

Build:
```
make BUILD=build-native inference          # Linux CLI (AVX2)
make BUILD=build-1p7b SSE2=1 os             # bare-metal kernel -> build-1p7b/asm-llm-os.elf
```

## Results

### Speed, native AVX2 CLI. Source: `vm/results/2026-12-07/1p7b/bench_ab.jsonl`

Interleaved A/B: models alternate each round so both see the same background load. Prompt: "Write a short paragraph about why regular exercise is good for your health.", `-n 64`, greedy, 3 rounds, median decode tok/s. Box loadavg was 1.6–2.5 (valid). An earlier 5-round run happened while another agent's fine-tune job held about 6 of the 8 cores (loadavg 8–11). It is kept in `vm/results/2026-12-07/1p7b/bench_ab_contended.jsonl` and labelled **invalid** as a speed measurement.

| threads | 0.6B tok/s | 1.7B tok/s | 0.6B / 1.7B | label | contended 0.6B | contended 1.7B | label |
|---|---|---|---|---|---|---|---|
| 1 | 13.72 | 5.15 | 2.66× | valid | 12.87 | 4.87 | invalid (box contended, kept) |
| 2 | 24.49 | 10.15 | 2.41× | valid | 12.86 | 4.43 | invalid (box contended, kept) |
| 4 | 51.82 | 19.34 | 2.68× | valid | 11.67 | 4.69 | invalid (box contended, kept) |

The 0.6B 4-thread figure (51.8) matches GB-22's native base (52–55). On a laptop, decode scales with memory bandwidth more than core count, so expect 1.7B at about 35–40% of the 0.6B speed on the same machine.

### Speed, QEMU TCG (one check only). Source: `vm/results/2026-12-07/1p7b/tcg_1p7b.json`. VALID

`-accel tcg,thread=multi -cpu Nehalem -m 2G -smp 2`, prompt "What is the capital of France? Answer in one sentence.", `max_tokens=16 router=0 raw=0 ctx=1024`.
Banner: `RAM 2047 MiB | Arena 225 MiB`, `Model: Qwen3-1.7B Q8_0 (1753 MiB @ 0x00385000, 28L, ctx=1024)`.
Reply: "The capital of France is Paris." (7 tokens). GEN_TOKENS `785,6722,315,9625,374,12095,13` are **identical** to the native CLI.
Prefill was 24 tokens at 0.37 tok/s, decode 0.28 tok/s, wall time 95 s. GB-22's 0.6B TCG runs were about 1.0 tok/s decode and 1.37 prefill, so 1.7B is about 3.6× slower here. TCG is not a hardware prediction. The SSE2 kernel JSON mode was not re-run on 1.7B under TCG (**pending**). The same code is exercised natively.

### Guest RAM (`vm/results/2026-12-07/1p7b/mem_probe.log`). Valid init-only probes

These boots stopped at the banner or FATAL line, with no generation.

| model | ctx | -m | result |
|---|---|---|---|
| 1.7B | 1024 | 1G | FATAL not enough RAM |
| 1.7B | 1024 | 1920M | FATAL model_init (arena OOM) |
| 1.7B | 1024 | 2G | OK, arena 225 MiB |
| 1.7B | 1024 | 2304M / 2560M / 3G | OK |
| 1.7B | 2048 | 2G | FATAL model_init (arena OOM) |
| 1.7B | 2048 | 2304M | OK, arena 449 MiB |
| 0.6B | 1024 | 1G | OK, arena 225 MiB (regression check) |

**For Brian's Windows laptop:** use `-m 2560M` (2.5 GB guest; 2G is the bare minimum at ctx=1024). The host must have about 3 GB really free on top of Windows. At the 97% memory use he showed, he has to close Chrome, Teams and Docker Desktop first, or it will swap and crawl. Any Docker or compose file that hardcodes `-m 1G` must be changed. The command is otherwise unchanged, just `-initrd models/qwen3-1.7b-q8_0.asmbin`. The file is 1.84 GB to copy over.

### Smoke prompts, native (`vm/results/2026-12-07/1p7b/native_1p7b.jsonl`, test=smoke). All VALID

All were deterministic across 3 reps. Speeds in these rows were taken while the box was partly contended, so use the A/B table for speed.

| id | 0.6B | 1.7B |
|---|---|---|
| s1 capital of France | The capital of France is Paris. | The capital of France is Paris. |
| s2 one-sentence clinic summary | correct, copies wording | correct, tighter |
| s3 ticket classify "charged twice" | **Other** (wrong) | **Billing** (right) |

### JSON filter test, 10 made-up requests, native. Source: `vm/results/2026-12-07/1p7b/native_1p7b.jsonl` (test=json), summary in `vm/results/2026-12-07/1p7b/json_native_summary.json`. All 40 rows VALID

The prompts, instruction and grading are the same as GB-22's `scripts/test_json.py`. Each row ran 3 reps; the output was identical in all reps. Speed columns in these rows are contended (see above) and are not used.

| | 0.6B json=0 | 0.6B json=1 | 1.7B json=0 | 1.7B json=1 |
|---|---|---|---|---|
| strict valid JSON | 0/10 (fenced) | 10/10 | **10/10** | 10/10 |
| exact schema keys | 0/10 | 10/10 | 10/10 | 10/10 |
| fields correct | 33/40 | 34/40 | **37/40** | **36/40** |
| all 4 right | 5/10 | 6/10 | 8/10 | 7/10 |
| per field (parish, status, from, to) | 10,10,7,6 | 10,10,7,7 | 10,10,8,9 | 10,10,7,9 |
| mean gen tokens | 47.4 | 37.4 | 47.4 | 43.4 |
| `[json]` final phase / bad tokens | n/a | 7 / 0 every row | n/a | 7 / 0 every row |

GB-22's TCG reference for 0.6B (SSE2 kernel) was 33/40 for both json=0 and json=1. Native AVX2 0.6B json=1 scored 34/40 because j06 came out `date_to 2026-08-31` here versus `08-05` under TCG. That is a float-order difference between the AVX2 and SSE2 kernels, and it changes one greedy path.

1.7B misses:
* j01 "last month" (both modes): date_from 2025-12-01 (read as "last 12 months"); date_to 2026-11-30 was right.
* j09 "on 2 December" (both modes): 2026-12-01 to 2026-12-05.
* j04 json=1 only: date_from set to today. Plain mode got null.

The mask forces a compact one-line form, so greedy takes a different path from the pretty-printed plain reply. That costs 1 field here.

Takeaway: 1.7B fixes most of 0.6B's date mistakes ("this year", "Aug 31", "Mar 31"). It also emits clean JSON without the mask. Keep `json=1` on anyway for the guarantee: 10/10 closed objects, and it can't drift on long or odd inputs.

### Bonus: spec decoding on 1.7B, native (`vm/results/2026-12-07/1p7b/spec_1p7b_native.jsonl`). VALID, 1 rep each

Same 8 GB-22 prompts, `-n 128 -t 4 --spec --spec-k 4`. Output tokens were **identical to greedy in all 8**. Speedups: copy-style prompts c1 1.75×, c2 1.41×, c3 1.21×, c4 1.53×, c5 1.12×; free-form f1 0.92×, f2 1.13×, f3 0.99×. Best case was 20.5 → 35.9 tok/s on c1. This was a light single-rep check (loadavg 2.5–5.9), not the GB-22 3-rep table.

## Limitations / pending

* JSON on 1.7B under the TCG kernel: pending. It's the same code, already run natively.
* `--json` and `--spec` still can't be combined.
* The ticket-schema test is still pending, as in GB-22.
* The 4-thread native numbers are from this box's AVX2 CPU. Brian's laptop will differ, and under WHPX/TCG it will be far lower (see the GB-22 notes on acceleration).
* README/banners elsewhere still say "Qwen3-0.6B". Only the CLI usage line and the OOM message were updated.
