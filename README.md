# llm-asm-lab

Brian Walker's experiment built on top of [alesha-pro/llm.asm](https://github.com/alesha-pro/llm.asm) (MIT, commit 31ec3af). This is a separate repository; nothing here is pushed to the upstream project. The upstream MIT license and attribution are kept in `upstream/LICENSE`.

## What this project set out to do

llm.asm is a low-level language-model runtime written in x86-64 NASM assembly. It runs Qwen3-0.6B (Q8_0) close to the hardware, without the usual framework layers. The aim is not to train a bigger model. It is to improve how an existing small model runs on constrained hardware: faster, using less memory, giving reliable answers, and with results that can be reproduced.

The project has four research objectives:

1. **Computational efficiency.** Speed through low-level CPU execution and instruction-set work, including a no-AVX SSE2 build.
2. **Memory efficiency.** Run inference under a 1 GiB memory cap, and reach longer contexts (2,048 and 4,096 tokens) inside that cap, for example through an 8-bit KV cache.
3. **Computational resilience.** Test whether five biologically inspired mechanisms, each behind its own on/off flag, improve efficiency or reliability: sparse firing, sleep-style consolidation, a pain-style reflex, immune sentinels and cell signalling. The aim is to test whether these ideas have engineering value, not to recreate a brain.
4. **Portability and reproducibility.** Validate across the native Linux runner, the QEMU/KVM mini OS and Docker.

Success is judged by measured evidence: speed, memory, answer quality and reproducibility together, not tokens per second alone.

## Layout

| Folder | Contents |
|---|---|
| `upstream/` | Unmodified upstream llm.asm source at commit 31ec3af (license, build system, scripts). |
| `build-sse2/` | Built SSE2 (no-AVX) mini OS kernel, `asm-llm-os.elf`. |
| `vm/` | QEMU/KVM harness (`run_vm.sh`, `vm.conf`, memory sweeps), benchmark harness and results (`bench/`), logs, and the project handoff and phase tracker (`HANDOFF.md`, `PHASE_TRACKER.md`). |
| `vm/design/` | `BIO_FLAGS_DESIGN.md` (design of the five biological flags) and `bio_flags.patch` (the code that implements them). |
| `docker/` | Dockerfile (assembly and Rust targets), docker-compose files, entrypoint, Rust scaffold and build logs. |
| `models/` | Empty. The 614 MB model file is not stored in git (GitHub's limit is 100 MB per file). |

## Getting the model

From `upstream/`, run:

```
scripts/ci_fetch_model.sh 0.6b
```

It downloads the official Qwen3-0.6B checkpoint from Hugging Face at a pinned revision, checks its SHA-256, and converts it to `models/qwen3-0.6b-q8_0.asmbin` with the repo's own exporter. Optionally set `HF_TOKEN` to avoid anonymous rate limits.

## Building the SSE2 mini OS

```
cd upstream
make BUILD=build-sse2 SSE2=1 os
```

## Biological flags

The five flags are implemented in `vm/design/bio_flags.patch`. The patch is stored as a file and is **not applied** to `upstream/`. It was made against a local snapshot of upstream 31ec3af and changes these files:

- `02-baremetal-os/bio_os.inc` and `shared/bio.inc` (new): the flags, their state and their counters.
- `02-baremetal-os/kernel.asm`: reads the new mini OS command-line keys `sparse`, `reflex`, `sentinel`, `signal` and `sleep`.
- `shared/transformer.asm` and `shared/matmul_sse2.asm`: hook points for sparse firing and the other mechanisms.
- `Makefile`: object files now depend on `bio.inc` and `bio_os.inc`, so a change to those files rebuilds them.

All flags are off by default.

To review the changes as code, apply the patch to a copy of `upstream/`:

```
cd upstream
git apply --stat ../vm/design/bio_flags.patch
git apply ../vm/design/bio_flags.patch
```

## Benchmark results for the biological flags

Results are in `vm/bench/bio_results.csv`. The benchmark script is `vm/bench/bio_bench.py`, and the planted repetition prompts are in `vm/bench/sets/bio_stress.jsonl`. All rows are from the SSE2 mini OS in QEMU/KVM (`-cpu Nehalem -smp 4 -m 1G`).

How to read the file:

- Accuracy is on 15 answerable questions in each held-out half (dev and test), plus 5 trap questions.
- Six rows are marked `INVALID: stale build` in the `note` column (`sparse25_v2`, `sparse50_v2` and `all_on`). A stale object file made those runs wrong. They are kept for the record and should not be used. The rebuilt runs are the `_v3` rows.
- The `mem_peak_mib` column (about 2,023 MiB) is the host-side memory peak of the QEMU process, not the guest's RAM. It is not comparable with earlier 1 GiB guest figures.
- The `tok_identical_vs_ref` column is empty. Whether the flags-off build produces exactly the same tokens as upstream has not been recorded yet.

Latest valid results (rebuilt `_v3` build, and the earlier single-flag runs):

| Configuration | Decode tok/s (speed run) | Dev accuracy | Test accuracy | Notes |
|---|---|---|---|---|
| Upstream reference (`ref_upstream`) | 44.91 | 73.3% (11/15) | 80% (12/15) | Baseline |
| Flags off, rebuilt (`off_v3`) | 46.07 | 73.3% (11/15) | 80% (12/15) | Same quality as upstream |
| Sparse firing 25% (`sparse25_v3`) | 43.11 | 66.7% (10/15) | 73.3% (11/15) | Skipped 25% of MLP groups, but slower and less accurate |
| Sparse firing 50% (`sparse50_v3`) | 43.19 | 60% (9/15) | not run | Accuracy falls further |
| Reflex 0.35 (`reflex035`) | not run | 73.3% (11/15) | 73.3% (11/15) | Fired twice, saved 32 tokens; test accuracy down from 80% |
| Sentinels (`sentinel_v2`) | not run | 73.3% (11/15) | 80% (12/15) | Warned on 2 of 3 planted repetition prompts in `bio_stress` |
| Sentinels + signalling (`signal_v2`) | not run | not run | not run | On `bio_stress`: 2 stops, 181 tokens saved, 2 of 3 repetition prompts warned |
| Sleep (`sleep`) | 41.27 | 73.3% (11/15) | not run | `sleep_passes=0`: never activated |
| All five on (`all_on_v3`) | 41.55 | not run | 73.3% (11/15) | 0 wrong answers but 9 abstentions; reflex fired 4 times, 64 tokens saved |

**Conclusion so far.** There is no evidence yet that the biological mechanisms improve overall speed, answer quality or hallucination rate compared with upstream. Sparse firing skips work but runs slower and answers worse. The reflex and signalling save generated tokens in some cases. Sleep did not activate.

## Status in brief

- SSE2 no-AVX mini OS builds and boots in QEMU; KVM gives about 46 tok/s decode.
- Native runner: 512 and 2,048-token contexts fit under a 1 GiB cap (2,048 peaks at 870.5 MiB); 4,096 does not.
- VM guest: only 512 tokens fits in 1 GiB; 2,048 needs 1,280 MiB and 4,096 about 1,520 MiB.
- 40-question pilot: 76.67% accuracy, 7.5% hallucination.
- Biological mechanisms: coded in `vm/design/bio_flags.patch` and benchmarked (see above). Experiments are paused for validation.
- Still open: the flags-off token-for-token equivalence check, a sentinels-plus-signalling run on the test half, why sleep recorded zero passes, and why the reflex lowered test accuracy.
- Not done yet: INT8 KV cache (stub only), Rust build (needs a C compiler in the image), full 250-question evaluation.

See `vm/HANDOFF.md` for details.
