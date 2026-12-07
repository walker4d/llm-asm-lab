# llm.asm project handoff (Dec 1, 2026, 6:55 PM Jamaica time)

Upstream: alesha-pro/llm.asm @ 31ec3af (MIT). All work lives on the task runner's machine under /workspace (llm-asm-review, llm-asm-vm, llm-asm-docker).

## 1. STATUS
- **No-AVX SSE2 mini OS:** builds (`make BUILD=build-sse2 SSE2=1 os`) and boots in QEMU with AVX hidden (Nehalem CPU model); Qwen3-0.6B Q8_0 answers correctly.
- **KVM:** ~46-47 tok/s decode (~44 prefill), 4 cores, vs ~1.6 tok/s emulated: about 30x faster. AVX2 kernel on host CPU: ~62 tok/s.
- **1 GiB cap:** passed. Native runner under a 1G cgroup peaked at 645 MiB (pilot smoke) and 668 MiB (512-token speed run), no OOM.
- **Pilot quality:** 73.33% (22/30 answerable) on the 40-question pilot set (30 answerable + 10 traps); hallucination 10% (4/40); over-abstain 13.3%; traps declined 10/10. Caveat: "jpy" alias added after seeing outputs.
- **Context under 1 GiB (SSE2 mini OS VM):** only 512 tokens fits. 2048 needs ~1.25 GB (passed at 1,280 MiB); 4096 needs ~1.5 GB (passed at 1,536 MiB).
- **Docker:** Dockerfile (asm + rust targets), docker-compose, KVM add-on and README written; not built or tested (Docker isn't installed on the runner).
- **8-bit KV cache:** standard opt-in across vLLM, TensorRT-LLM, llama.cpp, Ollama, SGLang (framework docs); KIVI (Liu et al., ICML 2024) is the reference paper for 2-4 bit KV. llm.asm cache is FP32 today (224 KiB/token); INT8 is estimated to fit 2048 (~731 MiB) and 4096 (~847 MiB) under 1 GiB. `--kv8` is a harness stub only.
- **Biological mechanisms:** designed, not coded.

## 2. PHASES
1. **Baseline benchmarks** - running (1G speed + quality, then 2G all sets; results in bench/results.csv).
2. **8-bit KV cache** - quantize K/V on write, fused dequant in attention, SSE2 + AVX paths.
3. **Biological mechanisms** per the four-phase biology plan, each a toggle flag: sparse firing, sleep-style consolidation, pain-style reflex, immune sentinels, cell signalling.
4. **Rust path** - loader, allocators, runner (scaffold exists in llm-asm-docker/rust).
5. **Full 250-question eval and external comparison.**

## 3. PENDING
- Mechanism coding deferred for now.
- Project repo: this repository (model weights via download script; never push to alesha-pro upstream).
- Test-build the Docker images.
- Virtualization/architecture diagram (with the 1 GiB cap marked).

## 5. SCALING AND HALLUCINATION FINDINGS (added Dec 1, 2026, 7:16 PM Jamaica time)

- **Hallucination vs model size.** Our Qwen3-0.6B pilot rate is 10% (4 wrong out of 40, with all 10 trap questions refused). Bigger models would likely bring that down to about 1–5%, but not to zero. Estimates: Qwen3-8B about 4–7%, Qwen3-32B and the 72B class (Qwen2.5-72B, since Qwen3 has no 72B) about 2–4%, and GPT-5 or Claude Opus class about 1–3%. Published benchmarks aren't monotonic. On Vectara, Qwen3-8B (4.8%) beats 32B (5.9%), 235B-A22B (9.3%), GPT-4o (9.6%) and Opus 5.5 (9.9%). Models that rarely abstain could also answer our trap questions, which would push the rate up. These are estimates from a 40-question pilot; the 250-question eval is needed to tighten them.
- **Memory ceiling.** Nothing larger than Qwen3-1.7B fits in 1–2 GiB. At Q4, 1.7B is about 1.03 GiB, so it fits only under a 2 GiB cap with a short context. Qwen3-4B at Q4 is already 2.33 GiB and 8B is 4.7 GiB. Beyond 1.7B means API access: GPT-5 at $1.25/$10 per million tokens (in/out), Opus 5.5 at $4/$20, GPT-4o at $2.50/$10.
- **8-bit KV cache (Phase 2).** INT8 should allow a context of about 4,000 tokens for the 0.6B model, well under 2 GiB. The estimate is about 847 MiB total at a 4096-token context, so it should even fit in 1 GiB. Today's FP32 cache tops out at 512 tokens in a 1 GiB guest. This is an estimate until Phase 2 is coded.
- **Docker test-build (Dec 1, 7:08 PM).** Both images built: `llm-asm:asm` at 187 MB and `llm-asm:rust` at 3.16 GB. `docker compose up` boots the VM and answers correctly ("Kingston"). With KVM it ran at about 27 tok/s prefill and 22 tok/s decode, 2 cores, 1 GiB guest, 512-token context. The VM harness measured about 46 tok/s, but the Docker run decoded only 7 tokens, so that number is mostly start-up overhead and not a like-for-like comparison. Without KVM it ran at about 1.25 / 0.84 tok/s. The Rust crates don't compile yet because the image has no C compiler (`linker 'cc' not found`); adding gcc to the Dockerfile is the next step. Two target-config typos were fixed. Logs are in `/workspace/llm-asm-docker/build-logs/`, and nothing was pushed.

## 6. CHATGPT MEMORY-EFFICIENCY WRITE-UP AND NUMBER CHECK (added Dec 2, 2026, 7:05 AM Jamaica time)

**What ChatGPT proposed.** Make memory efficiency a primary goal of llm.asm, alongside inference speed and answer quality. It suggested a "Memory Efficiency Optimization" objective that measures peak RAM, memory per token, maximum context, tokens per second, time to first token, answer accuracy and quantization overhead. The comparison would be FP32 against an INT8 KV cache, lower-bit weights, sparse computation and combinations of these. It listed five ways to cut RAM use: KV cache quantization, sparse computation, smarter allocation (buffer reuse, fewer copies), lower-bit weights, and paging or offloading to storage. It also framed three research questions: faster inference on constrained hardware, much less RAM for inference, and whether biologically inspired mechanisms improve efficiency without hurting reliability. Its key distinction: the project can't add physical RAM to a computer, but it can make an AI workload need less RAM. It is an inference runtime, not a general OS RAM optimizer.

**Number check against our measurements.**

| ChatGPT figure | What it actually is | Our measured result |
|---|---|---|
| FP32 KV cache ~224 KiB/token | Matches. The guest arena (KV + scratch) is 113 MiB at ctx 512, 449 MiB at ctx 2048 and 898 MiB at ctx 4096, which is about 224–226 KiB/token. | Confirmed from `logs/mem_sweep.txt` and the bundle's memory table. |
| INT8 ~56 KiB/token | 224 / 4 = 56. Arithmetic only, before scale metadata. | Not measured. `--kv8` is still a stub. |
| "FP32 at 2,048 tokens ~1.25 GiB" | This is the whole guest RAM, not the KV cache alone. The KV arena at 2048 is ~449 MiB. | VM guest: ctx 2048 fails at 1 GiB and passes at 1,280 MiB. Native runner under a 1 GiB cgroup: ctx 2048 peaked at 870.5 MiB and passed. |
| "INT8 at 2,048 tokens ~731 MiB" | Estimate: 614 MiB model + ~112 MiB INT8 arena ≈ 726 MiB, plus a little overhead. | Not measured. |
| "INT8 at 4,096 tokens ~847 MiB" | Estimate: 614 MiB model + ~224 MiB INT8 arena ≈ 838 MiB, plus a little overhead. | Not measured. VM guest today (FP32): ctx 4096 fails at 1,504 MiB and passes at 1,520 MiB. Native 2 GiB cgroup: ctx 4096 peaked at 1,458 MiB. |

**Takeaways.**
- ChatGPT's heading "KV cache memory requirements" is misleading for the 1.25 GiB figure. That number is the guest RAM needed for the whole VM at ctx 2048, and the KV cache itself is about 449 MiB of it.
- The native runner and the VM differ. Natively, ctx 2048 already fits under 1 GiB (870.5 MiB peak). In the VM it doesn't, because the guest also carries firmware, page tables and the kernel.
- The INT8 totals of ~731 MiB and ~847 MiB are estimates built from the 614 MiB model plus a quarter of the FP32 arena. They stay unvalidated until Phase 2 is coded and run.
- If the estimates hold, INT8 would let the VM run ctx 2048 and probably ctx 4096 inside a 1 GiB guest. Today the VM needs 1,280 MiB for 2048 and about 1,520 MiB for 4096.

## 7. CHATGPT PROJECT-PURPOSE WRITE-UP (added Dec 2, 2026, 7:08 AM Jamaica time)

This is the second half of ChatGPT's write-up, summarized. Nothing above was changed.

**What llm.asm is.** A low-level language-model runtime in x86-64 NASM assembly. It sits closer to the hardware than frameworks like Ollama, llama.cpp, vLLM and TensorRT-LLM. It works with SSE2 and AVX2 instructions, memory allocation, tensor and attention math, KV cache management, and QEMU/KVM. The goal is not to train a bigger model but to improve how an existing one runs.

**Five layers.**
1. Language model: Qwen3-0.6B Q8_0.
2. Inference engine: NASM with SSE2/AVX2.
3. Memory management: weights, activations, KV cache, allocators.
4. Execution environment: QEMU/KVM under a constrained 1 GiB.
5. Output: generated text and measured performance.
The biological mechanisms are a proposed extra layer and are not implemented yet.

**Biological mechanisms (proposed).** Sparse firing (neurons that activate selectively), sleep-style consolidation, immune sentinels (anomaly detection), cell signalling, and a pain-style reflex for fast responses to harmful conditions. The aim is to test whether these ideas have engineering value, not to recreate a brain.

**Status of ChatGPT's capability table, filled in from our records.**

| Capability | Status |
|---|---|
| Qwen3-0.6B inference | Done. Answers correctly. |
| SSE2/no-AVX execution | Done. Builds and boots in QEMU with AVX hidden. |
| KVM acceleration | Done. About 46–47 tok/s decode vs about 1.6 tok/s emulated. |
| 1 GiB memory constraint | Done for ctx 512. In the VM, ctx 2048 needs 1,280 MiB and ctx 4096 about 1,520 MiB. Natively, ctx 2048 fits under 1 GiB (870.5 MiB peak). |
| Preliminary quality evaluation | Done. 40-question pilot: 76.67% accuracy (23/30), 7.5% hallucination (3/40), traps 10/10. |
| Reproducible dev/test split | Done. Held-out dev/test split created; the model has seen all 40 questions, so it is held out from tuning only. |
| INT8 KV cache | Not done. `--kv8` is a harness stub; estimates only. |
| Biological mechanisms | Not done. Designed, not coded. |
| Rust implementation | Scaffold only. Doesn't compile yet (no C compiler in the Docker image). |
| Full 250-question evaluation | Not done. |

**Possible directions ChatGPT named.** A lightweight edge AI runtime, an independent AI execution environment, a biologically inspired inference architecture, and a systems research project with reproducible benchmarks.

**ChatGPT's recommendation.** Don't measure success only by tokens per second. The real achievement would be a useful combination of speed, low memory use, reliable answers and reproducible execution on constrained hardware.

## 8. CHATGPT REVIEW OF THE UPDATED HANDOFF (added Dec 2, 2026, 7:20 AM Jamaica time)

Summarized from ChatGPT's reply to sections 6 and 7. Nothing above was changed.

**Revised description.** ChatGPT now calls llm.asm "a low-level, memory-efficient AI inference runtime with an experimental biologically inspired optimization layer." It says the project is further along than it first understood, mainly because of the Docker testing and the native memory measurements.

**Memory: native vs VM (measured).**

| Context | Native runner | QEMU/KVM guest |
|---|---|---|
| 512 tokens | Fits under 1 GiB (668 MiB peak) | Fits under 1 GiB (passes at 768M) |
| 2,048 tokens | 870.5 MiB peak, fits under 1 GiB | Requires 1,280 MiB |
| 4,096 tokens | 1,458 MiB peak under a 2 GiB cap; under 1 GiB it thrashed until the timeout | Requires about 1,520 MiB (fails at 1,504 MiB) |

The extra VM memory comes from the guest kernel, firmware and page tables, not from the inference engine itself. ChatGPT says this distinction should be central to the research.

**Docker (measured).** The assembly image (187 MB) and the Rust-target image (3.16 GB) both built. Docker Compose booted the VM and gave a correct answer, and both KVM and non-KVM runs were tested. The Rust crates still need a C compiler in the image. The Docker speed figure isn't comparable with the VM benchmark because the Docker run generated only seven tokens.

**Four proposed research objectives.**
1. Computational efficiency: speed through low-level CPU execution and instruction-set optimization.
2. Memory efficiency: less RAM through KV cache quantization, better allocation and possibly lower-bit weights.
3. Computational resilience: biological mechanisms such as immune sentinels, reflexes and selective computation.
4. Portability and reproducibility: validate across virtualization, Docker and eventually other hardware architectures.

**Proposed priority order.**
1. Finish the baseline benchmark records.
2. Implement the actual INT8 KV cache.
3. Validate 2K and 4K contexts under 1 GiB.
4. Fix the Docker Rust build.
5. Implement the biological mechanisms one at a time.
6. Run the fresh 250-question evaluation.
7. Explore ARM support using the Raspberry Pi.

Keep three benchmark environments separate and never combine their memory measurements: the native Linux runner, the QEMU/KVM mini OS, and the Docker deployment.

**Future possibility, not current capability: ARM.** The code is x86-64 NASM, and a Raspberry Pi uses ARM. A future shared inference core could sit above an x86-64 backend (NASM, SSE2, AVX2) and an ARM backend (AArch64, NEON), with comparable benchmarks. Nothing in the current implementation supports ARM.

**Scientific integrity.** Keep measured results, estimates, hypotheses and future possibilities clearly separated. The strongest result would be demonstrated improvements backed by reproducible evidence, not more mechanisms.

**Our notes on this review.**
- ChatGPT's table marks 4,096 tokens as "Tested under 2 GiB" for the native runner. That is accurate: it completed with a 1,458 MiB peak. Under the 1 GiB cap the same run thrashed until the timeout, so 4,096 tokens does not fit natively under 1 GiB today.
- The Raspberry Pi and ARM are new to this handoff. No Pi work has been done.

## 9. BIOLOGICAL FLAGS: CODED AND BENCHMARKED (added Dec 2, 2026, 9:25 AM Jamaica time)

Update to the earlier statements above that the biological mechanisms are "designed, not coded". Those statements were accurate when written on Dec 1 and the morning of Dec 2. Nothing above was changed.

- **Coded.** The five flags (sparse firing, sleep-style consolidation, pain-style reflex, immune sentinels, cell signalling) are implemented in `vm/design/bio_flags.patch`, including the Makefile dependency fix that prevents stale object files. The patch is stored as a file and is not applied to `upstream/`. The design is in `vm/design/BIO_FLAGS_DESIGN.md`.
- **Benchmarked.** Results are in `vm/bench/bio_results.csv`, produced by `vm/bench/bio_bench.py` on the SSE2 mini OS under QEMU/KVM. Six rows are marked `INVALID: stale build` and are kept for the record only.
- **Findings (latest valid runs).** Flags off matches upstream quality (dev 73.3%, test 80%). Sparse firing at 25% skipped 25% of MLP groups but was slower (43.11 vs 46.07 tok/s decode) and less accurate (test 73.3%). The reflex saved tokens but test accuracy fell from 80% to 73.3%. Sentinels warned on 2 of 3 planted repetition prompts, and signalling stopped generation twice on those prompts. Sleep recorded zero passes, so it was inactive.
- **Conclusion so far:** no evidence yet that the biological mechanisms improve overall speed, answer quality or hallucination rate.
- **Experiments paused** for validation. Still open: flags-off token-for-token equivalence with upstream, sentinels plus signalling on the test half, why sleep recorded zero passes, and why the reflex lowered test accuracy.

## 10. FRESH-BUILD, ALL-FIVE-FLAGS-ON ACCURACY RUN (added Dec 4, 2026, ~4:55 PM Jamaica time; local copy, not pushed)

Request: Brian, via live call. Nothing above was changed.

- **Build.** Fresh `git clone` of `/workspace/llm-asm-review` (upstream alesha-pro/llm.asm @ 31ec3af, clean tree) into `/workspace/llm-asm-biofull/`. `git apply --check` then `git apply` of `llm-asm-vm/design/bio_flags.patch` (sha256 6a591c5c...6b4fc) succeeded; the only changes are the patch's 5 files (new `bio_os.inc`, `bio.inc`; edits to `kernel.asm`, `matmul_sse2.asm`, `transformer.asm`). Built with `make BUILD=build-sse2 SSE2=1 os`. The kernel sha256 is 9de1ca8c...b590, identical to the earlier `build-bio` kernel.
- **Harness.** Same `bio_bench.py` / `run_bench.py` scorer and `sets/heldout_dev|test.jsonl` (20 q each; 15 answerable + 5 traps), 1 boot per question, max_tokens=16, raw=1, QEMU/KVM Nehalem 1G. Only changes: `-smp 2` (was 4) and the process pinned with `taskset -c 0,1`, because the box is shared. The harness copy and raw output are in `/workspace/llm-asm-biofull-bench/` (`run.sh`, `run.log`, `bio/runs_*.jsonl`).
- **Flag values for "all ON"** (same as the earlier all_on_v3 run): `sparse=0.25 sentinel=1 reflex=0.35 signal=1 sleep=1`.

| Config | Split | Accuracy (of 15 answerable) | Hallucination (of 20) | Traps declined | False refusals (of 15) | Status |
|---|---|---|---|---|---|---|
| patched, flags OFF (control) | dev | 73.3% (11/15) | 5% (1) | 5/5 | 3 (20%) | VALID, matches 73.3 |
| patched, flags OFF (control) | test | 80.0% (12/15) | 10% (2) | 5/5 | 1 (6.7%) | VALID, matches 80 |
| all five ON | dev | 66.7% (10/15) | 5% (1; trap t4 answered) | 4/5 | 5 (33.3%) | VALID |
| all five ON | test | 73.3% (11/15) | 0% (0) | 5/5 | 4 (26.7%) | VALID |

Combined over both halves: accuracy 76.7% -> 70.0% (23/30 -> 21/30), hallucination 7.5% -> 2.5% (3/40 -> 1/40), false refusals 4 -> 9 of 30.

- **Counters, all five on.** dev: sparse skipped 732,480 of 2,929,920 groups (25.0%), reflex fired 2, tokens saved 32, sentinel warnings 0, signal stops 0. test: sparse skipped 717,024 of 2,868,096 (25.0%), reflex fired 4, tokens saved 64, warnings 0, signal stops 0. Stress set (3 prompts, bio_stress): warn_rep 2/3, signal stops 2, tokens saved 185, reflex 0.
- **Sleep.** The kernel does run the sleep pass on every request. A check boot printed `[bio] sleep pass: reset bytes=640512`, and 40/40 runs printed the line. The summary line `sleep_passes=0 sleep_bytes=0` is printed BEFORE the pass runs, so the counter always reads 0. This explains the earlier "sleep inactive" finding: it is a reporting-order quirk in the patch, not a dead flag. The patch was not modified for this.
- **What moved.** Reflex fired 6 times: it turned 2 wrong answers into "I don't know" (a21, a24), cost 1 correct answer (a6), and fired on 3 traps that were already declined (t1, t8, t9). Sparse 25% changed the generated tokens on 26 of 40 prompts versus flags-off (mostly in the text after the answer). Its visible effects: a8 correct -> abstain, t4 trap abstain -> answered, a29 wrong -> abstain. Net: fewer wrong answers, more over-abstaining, slightly lower accuracy. n is tiny (15 answerable per half; one question = 6.7 points), so the differences are suggestive, not significant.
- **Crashes:** none (0/83 boots flagged not-ok; no NaN logits, no timeouts).
- **Speed numbers (decode ~21-24 tok/s, avg 21.5 vs 24.0 off) are INVALID.** 2 cores, plus another job running on the box. Do not compare to the 46 tok/s figures above.
- **Not done:** no push to GitHub, no change to `llm-asm-review`, no change to `alesha-pro/llm.asm`, no 250-question eval. Stress counters are a 3-prompt set and are labeled exploratory.

## Update: Dec 4, 2026, Jamaica time - Qwen4-35B-A3B reference baseline and grader (box only, not pushed)

Work folder on the box: `/workspace/llm-asm-qwen4/` (see its README). Model files are outside the repo in `/workspace/qwen4-models/`.
Labels: **VALID** = measured and checked; **INVALID** = kept, do not use; **PENDING** = measured but too small or unfinished; **SIMULATED/ESTIMATE** = model, not a run.

### Qwen4 setup
- Model: Qwen4-35B-A3B (Apache 2.0), Unsloth Dynamic GGUF **UD-IQ2_M** (15.09 GB core + 11.52 GB IQ4_NL engram read lazily from SSD), llama.cpp master 8b8de44 CPU, `-t 6`, reasoning off, greedy.
- Host: 8 vCPU Xeon (AVX2/AVX-512F/VNNI), 15 GiB RAM, no swap. **Different hardware and a different model: a reference only, not speed-comparable to the 1 GiB SSE2 VM.**

### Qwen4 results
| item | value | label |
|---|---|---|
| load time (mmap, cold cache) | 14.4 s | VALID |
| decode tok/s, p128 / p1k (median of 3) | 9.86 / 9.76 (range 7.1-11.1) | VALID |
| prefill tok/s, p128 / p1k | 42.95 / 37.75 | VALID |
| TTFT, p128 / p1k | 2.28 s / 23.3 s | VALID |
| total latency, p128 / p1k (256 gen tokens) | 29.9 s / 49.4 s | VALID |
| peak RSS (VmHWM, mostly file-backed mmap) / anon | 12.2 GiB / 3.4 GiB (ctx 4096) | VALID |
| pilot 40 accuracy (30 answerable) | 30/30 = 100% | VALID, but the pilot is too easy to separate strong models |
| traps declined / false refusals / hallucination | 10/10 / 0/30 / 0% | VALID |
| refusal precision / recall | 1.0 / 1.0 | VALID |
| frozen qtypes (new 30, 18 gradeable) | 18/18 | VALID (small) |
| 30 frozen prompts, uncapped, streamed | 10.1 tok/s, p50 95.7 ms, p95 121.6 ms per token, TTFT 1.43 s, cgroup peak 12.4 GiB | VALID |
| Qwen4 under 4G / 2G / 1G cgroup, attempt 1 | requests hit a leftover uncapped server | INVALID (kept as `results/cgroup_runs_INVALID_attempt1.json`) |
| Qwen4 under 4G / 2G / 1G cgroup, attempt 2 | queued | PENDING |

### Qwen4 as grader of saved Qwen3-0.6B answers
- 115 unique saved answers (all dev/test runs in `vm/bench/out` and `vm/bench/bio/runs_*.jsonl`).
- Agreement with the rule scorer on correct / incorrect / abstained: **100%** with references shown, **100%** with no references. Exact 4-way agreement is 96.5% and 93.0%; the only differences are degenerate `!!!!` outputs on traps called "wrong" instead of "hallucinated". Label: VALID.
- Hand spot-check of all 55 non-degenerate answers: no label I disagree with. There are no separate human labels apart from the `jpy` alias.
- Dataset: `results/sentinel_probe_labels.jsonl/.csv`. 60 of the 115 are degenerate (`!!!!`, `[sentinel] warn` lines from invalid builds), which leaves 55 usable rows: 24 correct, 19 abstained, 12 wrong or hallucinated.
- Quick probe, leave-one-question-out (PENDING, n=55):
  - Qwen3-0.6B layer 14: catches 10/12 bad answers with 2/43 false alarms.
  - Qwen4 layer 20: catches 8/12 with 2/43 false alarms.
  - Majority baseline: 78%.

### Review points adopted
1. **Frozen unseen eval set.** The `jpy` alias was added after we saw outputs, so the 73-77% pilot is a pilot with a post-test adjustment. New `qtypes_frozen_test.jsonl` (30 questions, no overlap with the pilot) is frozen and never tuned on. The real eval should be a new, larger frozen set.
2. **Refusal precision as well as trap declines.** False-refusal rate and refusal precision are now reported (e.g. 0.6B VM: traps 16/16 declined but 9/42 false refusals, precision 0.64).
3. **Report perf metrics separately.** Prefill, decode, TTFT, total latency, peak memory, CPU and flags, quant, ctx and output length go in their own columns, and never a single "speed" number.
4. **INT8 KV cache next.** Add it as an off-by-default flag after validation, and check faithfulness against FP32 (token agreement and answers).

### Qwen4 small-RAM "brain regions" (step d)
- Resident core at 2-bit (no routed experts, no engram): **2.02 GiB**. Breakdown: attention/linear-attention 1.04, output head 0.33, token embd 0.27, other 0.19, shared expert 0.08, router 0.08. VALID (from GGUF).
- Routed experts: 12.03 GiB in total, about 1.17 MiB per expert per layer. All-miss reads come to about 385 MiB per token. VALID.
- **1 GiB is not reachable**: the non-expert core alone is 2 GiB. A 1-2 GiB budget means streaming the core and the experts at about 1 tok/s. ESTIMATE.
- Expert skew (profile traces): the top 32 of 256 experts per layer cover 61% of activations overall and 60-73% by type. Explanations are the least skewed. SIMULATED from measured traces.
- Bio flags in the simulator, 4 GiB total (1.38 GiB expert cache), against 6.42 tok/s with all flags off (SIMULATED):
  - Helps: sleep 6.83, sparse 6.76.
  - About neutral: sentinel 6.42.
  - Hurts: signal 5.92 (next-layer recall only 36% at top-12), router 5.95, reflex 4.90. LFU pinning hurts, even though consecutive-token reuse is 46%.
  - REAP-50 usage proxy plus all flags except reflex: 7.46 tok/s.
  - Measured uncapped: 10.1 tok/s.
- Within-expert sparsity: 34% of neurons carry 5% or less of the L1 mass. Only down-proj bytes can be skipped, which saves about 13% of expert bytes. VALID measurement; the speedup is SIMULATED.
- REAP quality is not simulated. External reference: REAP reports about 95.9% of baseline for 50% pruning on Qwen3-30B-A3B. That is not our measurement.

### Qwen3-0.6B, signal only, at 1 GiB, MEASURED
- Config: `signal=1 sentinel=1`, with sparse, reflex and sleep off. Signal is only wiring and needs the sentinel.
- Questions: 70 in total, the pilot 40 plus the frozen qtypes 30, with 58 gradeable. 3 repeats, greedy.
- VM: llm.asm SSE2 mini OS, `build-bio` kernel, QEMU/KVM `-cpu Nehalem -smp 4 -m 1G`.
- llama.cpp: stock llama-server, Qwen3-0.6B Q8_0, `-t 4`, 1 GiB cgroup. There, signal is a harness-level stop on the same repetition rule. It is not expert prefetch, because the model is dense.

| | VM off | VM signal | llama.cpp 1G off | llama.cpp 1G signal | label |
|---|---|---|---|---|---|
| decode tok/s, median of each of 3 runs | 40.2 / 41.6 / 39.5 | 39.6 / 41.9 / 39.5 | 73.9 / 76.3 / 74.3 | 76.0 / 73.7 / 76.3 | VALID |
| prefill tok/s, median | 58.1 | 59.0 | 564 | 566 | VALID |
| per-token latency p50 / p95 | 24.9 / 28.1 ms (across prompts) | 25.3 / 28.1 ms (across prompts) | 12.9 / 16.0 ms (per token) | 12.9 / 16.0 ms | VALID |
| TTFT, median | n/a (boot per prompt; about 1.7 s prefill) | n/a | 0.164 s | 0.162 s | VALID |
| peak memory | 2031 MiB host QEMU process (1 GiB guest) | 2031 MiB | 1024 MiB = cgroup cap (page cache), no OOM | 1024 MiB, no OOM | VALID |
| answerable accuracy (42) | 69.0% | 69.0% | 73.8% | 73.8% | VALID |
| pilot 40 / frozen qtypes accuracy | 76.7% / 50.0% | 76.7% / 50.0% | 83.3% / 50.0% | 83.3% / 50.0% | VALID |
| hallucination rate | 6.9% | 6.9% | 6.9% | 6.9% | VALID |
| traps declined / false refusals | 16/16 / 9 of 42 | 16/16 / 9 of 42 | 15/16 / 8 of 42 | 15/16 / 8 of 42 | VALID |
| same answer in all 3 runs | 70/70 | 70/70 | 70/70 | 70/70 | VALID |
| decode tok/s CV per question, median / p95 | 3.7% / 10.2% | 3.6% / 10.9% | 4.4% / 9.7% | 3.9% / 9.5% | VALID |
| signal stops | 0 | 1 (ma10, after the correct answer) | 0 | 1 (ma10, after the correct answer) | VALID |
| repetition sentinel catch / false alarm | 0/4 / 0/54 | 0/4 / 1/54 | 0/4 / 0/54 | 0/4 / 1/54 | VALID |

- **Signal has no effect on accuracy, speed or consistency on these questions.** Its one stop trimmed a runaway "Q:/Answer:" continuation after a correct answer. The 4 bad answers are short wrong facts, which a repetition sentinel cannot catch.
- **The mid-layer probe is the useful sentinel.** It catches 10 of 12 bad answers with 2 of 43 false alarms. It was trained on llama.cpp's Qwen3-0.6B layer-14 hidden state over the 55 graded saved answers, with leave-one-question-out cross-validation. It runs after the answer and is not in the VM. Label: PENDING (n=55).
- Note: llama.cpp accuracy differs slightly from the VM (pilot 83% vs 77%). These are different kernels and numerics on the same Q8_0 weights, and greedy decoding can diverge between them.

### Router flag (`router=1`, OFF by default)
- Patch: `/workspace/llm-asm-qwen4/router/router_flag.patch`, on top of the bio_flags tree. Fresh tree: `/workspace/llm-asm-router`. Build: `make BUILD=build-router SSE2=1 os`. Enable with the `router=1` kernel cmdline key.
- What it does:
  - Classifies the question before tokenization, using keywords on the text after the last `Q: `. Types: factual, math, yesno, open, chitchat, code.
  - Forces think=0 for factual, yesno and chitchat.
  - Sets max_tokens to min(max_tokens, budget). Budgets: factual 8, math 12, yesno 4, open 96, chitchat 32, code 128.
  - Routing to relevant parts is a **no-op on the dense 0.6B**.
- Benchmark (control / router / router plus all flags, 2 vCPU, 1 GiB, 3 repeats) and the misclassification pass: PENDING, running.

### Qwen4 reasoning modes on the pilot 40 (same weights: off / low / high)
- PENDING, queued after the router bench. Results go to `results/qwen4_pilot40_reasoning_{off,low,high}.json`.

## 11. ROUTER LOCKED IN AS DEFAULT; TCG PILOTS AND LOOP RESULTS (added Dec 5, 2026, 12:40 PM Jamaica time)

Nothing above was changed. The Dec 4 sections immediately above were written on the box and had not been pushed; they are included here so this file stays a complete, append-only record.

- **Router is now on by default.** The implementation is `vm/design/router_flag.patch`. It is stored as a file and is not applied to `upstream/`. Apply it after `vm/design/bio_flags.patch` to a copy of `upstream/`. `router=0` still disables it. The five biological flags (`sparse`, `sentinel`, `reflex`, `signal`, `sleep`) stay off by default. Naive layer looping is not in this patch and stays off.
- **Why the router was locked in.** VALID TCG pilot of 40 questions (quality and wall time). Guest: SSE2 kernel, `-cpu Nehalem -m 1G -smp 2`, one repeat. Decode/prefill tok/s are TCG and are **not comparable** to earlier KVM numbers. Results: `vm/results/2026-12-05/router/`.

| Setup | Correct (of 30 answerable) | Hallucination | False refusals | Traps declined | Avg tokens | Median wall time |
|---|---|---|---|---|---|---|
| Control (no router) | 23/30 | 7.5% | 4/30 | 10/10 | 16 | 87.4 s |
| Router | 23/30 | 7.5% | 4/30 | 10/10 | 8.7 | 76.9 s |
| Router plus all bio flags | 21/30 | 2.5% | 9/30 | 9/10 | 7.5 | 80.1 s |

The router kept the same accuracy, with answers about half as long and a slightly quicker median wall time (76.9 s vs 87.4 s, about 12%). Adding the bio flags cut hallucinations mainly by refusing more real questions (4/30 to 9/30), so those flags stay off.

- **Naive looping (no trained adapter).** VALID TCG pilot of 20 questions (quality, wall time, and guest arena) on the `llm-asm-loop` kernel, middle layers 9–18. Results: `vm/results/2026-12-05/looped/part_b/`.

| Setup | Correct (of 15) | Hallucination | Median wall time | Guest arena |
|---|---|---|---|---|
| No loop | 11/15 | 5% | 82.1 s | 113 MiB |
| T=2 | 12/15 | 20% | 109.3 s | 149 MiB |
| T=3 | 8/15 | 50% | 150.0 s | 185 MiB |

Two passes is roughly a wash on accuracy but makes things up four times as often. Three passes clearly breaks the model and uses 185 MiB. Loop stays off. A trained adapter would be needed for quality gains; none was started.

- **Qwen4-35B-A3B reasoning pilot** (same UD-IQ2_M weights, llama.cpp CPU; `reasoning_effort` is a mode, not a separate checkpoint). Official rule-scorer rows: thinking off 27/30, low 29/30, high 29/30. Content-adjusted (four scorer misses that were factually right: a5, a7, a26 in off, and a5 in low/high) all three modes are 30/30. Traps were declined 10/10 in every mode, with 0 false refusals. Thinking off is best (fastest, same content). The pilot is too easy to separate the modes. VALID. Summary: `vm/results/2026-12-05/qwen4/qwen4_pilot40_reasoning_summary.json`.

- **KVM** has been broken since the box was replaced (about 6:54 PM Jamaica time on Dec 4, 2026; `/dev/kvm` is owned `root:pulse-access`). All Dec 5 VM numbers above are TCG.

- **Jason Titus's Looped-Qwen4-35B-A3B adapter** cannot run on this box. It needs sushi/MLX on Apple Silicon or vLLM on a large NVIDIA GPU, plus non-GGUF base weights. There is no GGUF or CPU llama.cpp path. Author-reported scores were not re-run and stay unverified here. Details: `vm/results/2026-12-05/looped/part_a/SOURCE.md`.

- **Default-on smoke test (TCG, one question).** A fresh copy of `upstream/` had `bio_flags.patch` then `router_flag.patch` applied and was built with `make BUILD=... SSE2=1 os`. One France-capital question was run under TCG with no `router=` key on the command line. The serial log printed `[bio] router type=factual budget=8 think=0 route=noop-dense`, generated 8 tokens starting with "Paris", and the guest arena stayed 113 MiB (loop not present). Wall time was about 81 s. The `router=0` disable path was not re-smoked; it is the same command-line parse as the earlier opt-in build.

- **Next options:** fix KVM so speed numbers are comparable again; Phase 2 INT8 KV cache; train a tiny 0.6B loop adapter if wanted (not started; needs a public SFT set; rough estimate 5–15 hours on this CPU).

## 2026-12-07 — JSON-constrained decoding, prompt-lookup speculative decoding, OpenAI-compatible API

- `vm/design/gb22_json_spec_api.patch` (apply to the 3ab04bd / d411490 router-default tree) adds:
  - `json=1`: schema-masked decoding (flat objects, up to 8 fields, fixed key order). Also available on the native CLI via `--json` / `--schema`.
  - `spec=1`: prompt-lookup speculative decoding (greedy only; output identical to greedy).
  - `--chatml` on the native CLI so full chat history can be passed.
  - `json=1` and `spec=1` can't be combined yet.
- `api/`: stdlib OpenAI-compatible server (`/health`, `/v1/models`, `/v1/chat/completions`, `/v1/completions`). Native backend by default; QEMU tcg/whpx/kvm selectable.
- Results (labels as recorded):
  - VALID, JSON filter test, 10 requests, TCG (`vm/results/2026-12-05/gb22/`): `json=1` strict-valid 10/10 vs 0/10 with `json=0` (markdown fences); fields 33/40 vs 34/40; about 9 fewer tokens per reply, same speed.
  - VALID, spec under TCG: output identical to greedy on all prompts but slower (0.65–1.03 vs ~1.01 tok/s).
  - VALID, spec on native AVX2: 1.18–1.94× on copy-heavy prompts (median 1.51×), roughly break-even on free-form.
  - VALID, API native client suite (`vm/results/2026-12-07/api/`): 12/12. QEMU TCG subset: 5 valid, 7 pending. WHPX and KVM pending.
- KVM on the box is still unusable (Firecracker snapshot restore loses VMX state), so VM numbers are TCG.
- Next: switch the default model to Qwen3-1.7B (in progress) and LoRA fine-tune it for filter JSON.

## 2026-12-07 — Qwen3-1.7B support and filter-JSON fine-tune kit

- `vm/design/qwen3_1p7b.patch` is incremental over `vm/design/gb22_json_spec_api.patch` applied to the 3ab04bd / d411490 router-default tree. Apply in that order (`git apply` each file; no path strip). It does not change the engine to load 1.7B (dims were already generic). It:
  - shares JSON-constrained decoding between the kernel and the Linux CLI via `shared/gb22_json.inc` (this replaces `shared/gb22_json_cli.inc`)
  - updates the CLI banner to "Qwen3 0.6B/1.7B" and the kernel OOM line to "use -m 1G for 0.6B, -m 2G for 1.7B"
  - adds 1.7B helper scripts (`scripts/bench_ab.py`, `scripts/mem_probe.sh`, `scripts/test_1p7b_native.py`, `scripts/spec_1p7b_native.py`) and MODEL/MEM knobs on `scripts/gb22_vm.py`
  - keeps `--chatml` from the GB-22 API patch
- The working copy's original `1p7b.patch` was cut against a local GB-22 tree that did not yet have the CLI `--json` / `--chatml` work in the pushed GB-22 patch, so that file does not apply on top of `gb22_json_spec_api.patch`. The bundled patch is the same 1.7B work rebased onto 3ab04bd + the repo GB-22 patch; `git apply --check` and `git apply` succeeded on a clean 3ab04bd checkout after that patch.
- How to get the 1.7B weights: `bash scripts/ci_fetch_model.sh 1.7b` (official safetensors → `.asmbin`; not GGUF). Guest RAM: `-m 2G` minimum at ctx=1024, `-m 2304M` at ctx=2048; recommend `-m 2560M`.
- Results (`vm/results/2026-12-07/1p7b/`, labels as recorded):
  - VALID, native AVX2 A/B speed (`bench_ab.jsonl`): 1.7B is 2.4–2.7× slower than 0.6B (19.3 vs 51.8 tok/s on 4 threads). An earlier contended run is kept as INVALID in `bench_ab_contended.jsonl`.
  - VALID, JSON filter test, 10 made-up requests, native: 1.7B fields 36/40 with `--json` and 37/40 without; 10/10 strict JSON either way. 0.6B was 34/40 with `--json` and 0/10 strict without.
  - VALID, TCG smoke (one prompt, `-m 2G`): token IDs identical to native; decode 0.28 tok/s. JSON on 1.7B under the TCG kernel: PENDING.
  - VALID, spec on 1.7B native (1 rep): output identical to greedy; c1 1.75×.
- `finetune/`: synthetic 1,500 / 200 / 200 filter-JSON LoRA kit (public/synthetic data only; the 10 GB-22 cases are eval-only) and a Colab notebook. CPU pilot on Qwen3-0.6B (VALID, a pipeline proof, not the 1.7B result): field accuracy 53.1% → 78.1% on 32 test rows; GB-22 cases 33/40 → 40/40. On the native engine with json=1, the converted pilot scored 40/40 and 77.3%. Full 1.7B T4 training: PENDING (run on Colab; upload this repo's `upstream/scripts/export_weights.py`).
- KVM on the box is still unusable; `-accel kvm` was not used. The 250-question eval was not run.
