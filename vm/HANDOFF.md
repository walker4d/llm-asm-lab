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
