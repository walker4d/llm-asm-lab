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
