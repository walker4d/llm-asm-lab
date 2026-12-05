# llm.asm phase tracker (Dec 1, 2026, 6:57 PM Jamaica time)

**Current position:** Phase 1 complete (final baseline rows still landing), Phase 2 next.

| Phase | Name | Status |
|---|---|---|
| 1 | Baseline benchmarks | Largely complete. Pilot results in: 73.33% accuracy (22 of 30 answerable) on the 40-question set, 10% hallucination, 10/10 traps declined. KVM ~46 tok/s; 1 GiB cap passed (645-668 MiB peak). Full 250-question eval still pending. |
| 2 | 8-bit KV cache | Not started. Industry-standard opt-in (vLLM, TensorRT-LLM, llama.cpp, Ollama, SGLang); KIVI (Liu et al., ICML 2024) is the reference paper. Estimated to fit 2048 (~731 MiB) and 4096 (~847 MiB) token contexts under 1 GiB. |
| 3 | Biological mechanisms | Designed, not coded. Sparse firing, sleep-style consolidation, pain reflex, immune sentinels, cell signalling, per the four-phase plan. 10 of 14 mechanisms validated; 4 backfire if pushed. Coding deferred for now. |
| 4 | Rust path | Scaffold documented in the Docker files (rust target, crates for kernel, loader, alloc, runner); not implemented or compiled. |
| 5 | Full eval and deploy | Not started; depends on phases 2-4. |

## Sources and references

**Project and model**
1. Fateev, A. (alesha-pro). *llm.asm: pure NASM x86-64 LLM runner, trainer and bare-metal OS* (MIT). GitHub, 2026. https://github.com/alesha-pro/llm.asm (reviewed at commit 31ec3af)
2. Qwen Team, Alibaba. *Qwen3-0.6B* (model card). Hugging Face, 2025. https://huggingface.co/Qwen/Qwen3-0.6B
3. Qwen Team. *Qwen3 Technical Report*. arXiv:2505.09388, 2025. https://arxiv.org/abs/2505.09388

**KV cache quantization papers**
4. Liu, Z., Yuan, J., Jin, H., Zhong, S., Xu, Z., Braverman, V., Chen, B., Hu, X. *KIVI: A Tuning-Free Asymmetric 2bit Quantization for KV Cache*. ICML 2024. arXiv:2402.02750. https://arxiv.org/abs/2402.02750
5. Hooper, C., et al. *KVQuant: Towards 10 Million Context Length LLM Inference with KV Cache Quantization*. NeurIPS 2024. arXiv:2401.18079. https://arxiv.org/abs/2401.18079

**Toolchain and virtualization**
6. The NASM Development Team. *NASM: The Netwide Assembler*. https://www.nasm.us/
7. Bellard, F. *QEMU, a Fast and Portable Dynamic Translator*. USENIX Annual Technical Conference, 2005. https://www.qemu.org/
8. Kivity, A., Kamay, Y., Laor, D., Lublin, U., Liguori, A. *kvm: the Linux Virtual Machine Monitor*. Ottawa Linux Symposium, 2007. https://linux-kvm.org/

**Inference frameworks compared**
9. Kwon, W., et al. *Efficient Memory Management for Large Language Model Serving with PagedAttention* (vLLM). SOSP 2023. Quantized KV cache docs: https://docs.vllm.ai/en/stable/features/quantization/quantized_kvcache/ ; FP8 KV blog, Apr 22, 2026: https://vllm.ai/blog/2026-04-22-fp8-kvcache
10. NVIDIA. *TensorRT-LLM: Quantization (FP8 / NVFP4 KV cache)*. https://nvidia.github.io/TensorRT-LLM/latest/features/quantization.html
11. Gerganov, G., and ggml-org contributors. *llama.cpp*. GitHub, 2023-. https://github.com/ggml-org/llama.cpp
12. Ollama. *FAQ: KV cache quantization (OLLAMA_KV_CACHE_TYPE)*. https://docs.ollama.com/faq
13. Zheng, L., et al. *SGLang: Efficient Execution of Structured Language Model Programs*. NeurIPS 2024. Quantized KV cache docs: https://docs.sglang.io/docs/advanced_features/quantized_kv_cache
14. Hugging Face. *Text Generation Inference (maintenance mode since Dec 11, 2025)*. https://huggingface.co/docs/inference-endpoints/engines/tgi

**Benchmark comparisons cited**
15. llm.asm community benchmark reports: issues #29, #38, #62, #66, #76. https://github.com/alesha-pro/llm.asm/issues
16. Kumar, P. *llama.cpp CPU benchmarks, Qwen3-0.6B* (blog), Sep 2026. https://inboxpraveen.github.io/blogs/blog-1.html
17. NightRun. *UEFI bare-metal LLM*. https://nightrun.io/
18. Vectara. *Hallucination Leaderboard (HHEM 2.3, archived dataset)*. https://github.com/vectara/hallucination-leaderboard/tree/hhem-2.3-old-dataset
19. tiny corp. *tinygrad* (checked; no published Qwen3-0.6B CPU figures found). https://github.com/tinygrad/tinygrad

Note: LiteLLM was not referenced during this project, so it is not listed.

## Update: Dec 2, 2026, 9:25 AM Jamaica time

Phase 3 (biological mechanisms) has moved on since the table above was written. The table is unchanged.

- **Phase 3: coded and benchmarked.** The five flags are implemented in `vm/design/bio_flags.patch` (stored, not applied to `upstream/`). Benchmark results are in `vm/bench/bio_results.csv`.
- **Result so far:** no evidence yet that the mechanisms improve overall speed, answer quality or hallucination rate compared with upstream. Sleep never activated (`sleep_passes=0`).
- **Status:** experiments paused for validation. The flags-off token equivalence check with upstream is still open.

## Update: Dec 4, 2026, Jamaica time (append-only; box only, not pushed)

| item | status | label |
|---|---|---|
| Qwen4-35B-A3B UD-IQ2_M reference baseline: pilot 40 at 100%, about 10 tok/s decode, 12.2 GiB RSS | done | VALID (reference only; different hardware and model) |
| Qwen4 grader of the saved 0.6B answers: 100% 3-class agreement, 115 answers | done | VALID |
| Labelled probe dataset (`results/sentinel_probe_labels.*`) | done | VALID |
| Quick probes: 0.6B layer 14 catches 10/12 with 2/43 false alarms; Qwen4 layer 20 catches 8/12 with 2/43 | done | PENDING (n=55) |
| Frozen unseen qtypes set (30) plus profile set (30) | created | VALID |
| Qwen4 expert profiling, core size, hot-expert cache simulator with the six flags and REAP-50 | done | SIMULATED / ESTIMATE |
| Qwen4 under 4G/2G/1G cgroup | attempt 1 invalid; rerun not done (scope frozen) | INVALID / PENDING |
| Qwen3-0.6B signal-only at 1 GiB, VM and llama.cpp, 3 repeats | done | VALID |
| Router flag (`router=1`) patch and build | done | VALID (builds, prints type) |
| Router benchmark and misclassification | running | PENDING |
| Qwen4 pilot 40 with reasoning off / low / high | queued | PENDING |
| INT8 KV cache flag | after validation | PENDING |
| Validation milestone: rebuilt sparse eval, flags-off token equivalence, reflex drop, sleep zero passes | not started | PENDING |

## Update: Dec 5, 2026, 12:40 PM Jamaica time

- **Router locked in as default** (`vm/design/router_flag.patch`, applied after `bio_flags.patch` to a copy of `upstream/`; `router=0` still disables it). TCG pilot40, VALID for quality and wall time (TCG speeds not comparable to earlier KVM numbers): control 23/30, 7.5% hallucination, 16 tokens, median 87.4 s; router 23/30, 7.5%, 8.7 tokens, median 76.9 s; router plus all bio flags 21/30, 2.5% hallucination but 9/30 false refusals, so the flags stay off.
- **Naive looping stays off.** TCG pilot20: no loop 11/15, 5% hallucination, 113 MiB; T=2 12/15, 20% hallucination, 149 MiB; T=3 8/15, 50% hallucination, 185 MiB. A trained adapter would be needed for quality gains.
- **Qwen4-35B-A3B reasoning pilot** (same UD-IQ2_M weights): official scores off 27/30, low/high 29/30; content-adjusted 30/30 in all modes; thinking off is best. Traps 10/10, 0 false refusals in every mode. VALID.
- **KVM** has been broken since the box replacement; the Dec 5 VM runs used TCG.
- **Titus Looped-Qwen4 adapter** cannot run on this box (needs MLX/sushi or vLLM on GPU).
- **Next:** fix KVM, Phase 2 INT8 KV, optional loop-adapter training.
