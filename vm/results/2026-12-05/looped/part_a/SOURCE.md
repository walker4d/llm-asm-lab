# Part A — Jason Titus "Looped Qwen4" source and feasibility

**Verdict: we cannot run his official adapter on this box.** The 22.8 MB weights are real, MIT-licensed, and downloadable, but every supported runtime needs Apple Silicon or a large NVIDIA GPU, plus non-GGUF base weights. Our CPU `llama.cpp` + UD-IQ2_M GGUF path has no hook for this adapter. Nothing over 25 GB was downloaded. This part is **not a model-quality result**; the claim itself is **unverified here** (author-reported only).

## The post

- Author post: https://x.com/jasontitus/status/2129020596189274305
- Time: 2026-12-05 01:10:40 UTC (2026-12-04 8:10 PM America/Jamaica)
- The `https://t.co/r14XAmIZRD` link on the post is **the attached scorecard photo**, not the blog. It expands to `https://x.com/jasontitus/status/2129020596189274305/photo/1`.
- Working links are in his follow-up https://x.com/jasontitus/status/2129032039169167775 (8:56 PM America/Jamaica):
  - Blog: https://blog.tiltastech.com/projects/looped-qwen4-35b-recurrent-depth/
  - Weights: https://huggingface.co/sliderforthewin/Looped-Qwen4-35B-A3B (MIT)
  - Code: https://github.com/jasontitus/loopedqwen
  - Sushi export / v4 spec: https://github.com/jasontitus/loopedqwen-next (docs/SUSHI_QWEN4_35B.md)
  - Scorecard: https://github.com/jasontitus/loopedqwen/blob/main/docs/SCORECARD_QWEN4_35B.md

There is no separate paper. The write-up is the blog plus the HF model card and those repos.

## What the adapter actually is

It does **not** add LoRA to the frozen Qwen4-35B-A3B layers. The winning checkpoint is Open-Channel Phase A step 40, with every layer LoRA B matrix left at 0. The 22.8 MB (~11.4M BF16 params, about 0.03% of 35B) is five between-pass bridges:

- The middle 16 layers **L12..27** (4 hybrid blocks of 3 Gated DeltaNet + 1 Qwen Sparse Attention) are re-run for T=2 or T=3 passes per token.
- Prelude L0..11 (including the L2 10.2B 3-gram PLE) and coda L28..39 run once.
- Active pieces: one 4-stream `HCWorkspaceEntry` blender (L27 → L12, rank 128, `s_hat_mode=rms_match`) and four QSA-boundary `HCCrossPassMixers` at L15, L19, L23, L27 (rank 128, `mixer_source=core_exit`).
- Base weights stay untouched. This depends on Qwen4's 4-stream HyperConnection residual highway (S = 4 × 2048). It is not a generic "run the middle layers again" switch.

Author-reported numbers (his eval, not ours), all on `Qwen/Qwen4-35B-A3B-FP8` via vLLM 0.19.1rc1, 681 problems:

| Suite | Stock T=1 | Looped T=3 | Delta |
|---|---|---|---|
| LiveCodeBench v6 (60) | 48.33% | 66.67% | +18.33 pp |
| AIME 2024 (30) | 86.67% | 93.33% | +6.67 pp |
| AIME 2025 (30) | 86.67% | 90.00% (−13.9% tokens) | +3.33 pp |
| 8-suite macro | 75.37% | 81.08% | +5.71 pp, 7 wins / 1 tie / 0 regressions |

A `d=1` control (same checkpoint with the loop off) is claimed to be bitwise-identical to stock on temp=0 BFCL, and to match the 561/681 micro total, though LCB v6 and AIME 2025 scores are not identical in the table (a thread reply by @0xE2E already flagged that). We did not re-run any of this.

## Downloadable files (HF, MIT)

Repo total is small (hundreds of MB, not tens of GB). Bundles:

| Path | Size | Runtime |
|---|---|---|
| `loop/` and `sushi/default_t3/` | 22.8 MB | `beamivalice/sushi` v1.9.1 / HEAD, Apple Silicon Cooler packs (STQ or BF16 only) |
| `sushi/default_t2/` | 22.5 MB | same, T=2 |
| `mlx/default_t3/` and `mlx/default_t2/` | 23.4 / 22.8 MB | Hibana v4 and sushi `delta_rms_match` |
| `ckpt_best_alesha_v3.safetensors` | 104.6 MB | vLLM plugin / Strata |
| `ckpt_best.safetensors` | 104.6 MB | loopedqwen-next PyTorch trainer |

## Why it will not run here

Supported official runtimes, from the blog and model card:

1. **sushi** on Apple Silicon, with a Qwen4-35B-A3B **STQ or BF16 Cooler pack**. Linux CPU is not a target. GGUF is not accepted (`qwen4_cooler.zig` rejects legacy packs).
2. **vLLM** on **1× 80 GB H100**, serving `Qwen/Qwen4-35B-A3B-FP8` plus their plugin (`LoopedQwen4MoeForCausalLM`). They quote 1,120–1,360 tok/s at T=3 after PLE CPU offload (~20.5 GB of the L2 table).
3. **Hibana v4** on an **NVIDIA DGX Spark** (GB10, aarch64, ~128 GB unified memory, CUDA 13). Not a generic Linux CPU engine.

Our box, measured 2026-12-04 ~11:03 PM America/Jamaica:

- 8 CPU cores, **no GPU**
- 15 GiB RAM, about 6.3 GiB available while the router TCG guest was already using ~1.4 GiB RSS
- `/workspace` 90 GiB free; root 122 GiB free
- Existing base: `Qwen4-35B-A3B-UD-IQ2_M` GGUF, 25 GiB, under `/workspace/qwen4-models/unsloth/UD-IQ2_M/`
- `llama.cpp` at `/workspace/qwen4-models/llama.cpp` (CPU build with `llama-cli` / `llama-server`). A search of that tree found **no** `HCWorkspaceEntry`, `HCCrossPassMixer`, or loop-depth path in `qwen4exp.cpp`.

A separate unofficial `llama.cpp` patch (Hugging Face `Shokou1/looped-qwen4-35b`) only repeats layers 20–23 (zero-based) with **no** Titus mixer, and the published smoke test used CUDA and a 33.5 GiB Q4_K_M GGUF. That is a different experiment and would not test his claim.

To actually run his checkpoint we would need, at minimum:

- An 80 GB-class NVIDIA GPU (or a Mac with sushi + a Cooler pack, or a DGX Spark), and
- The FP8 (or BF16 Cooler / STQ) base, not our 25 GiB IQ2_M GGUF.

BF16 HF weights for a 35B model are on the order of **70 GB**, plus the 10.2B PLE table. That is over the 25 GB download stop line, and 15 GiB of RAM cannot hold it anyway. FP8 is still tens of GB and still wants a big GPU. **Stopped there. No large download.**

Even if we could load it, our existing **pilot40** harness is the wrong test for his headline numbers. The Qwen4 thinking-off/low/high pilot already sat at a content-adjusted 30/30 on that easy factual/trap set, so it cannot show LiveCodeBench-sized gains. There is no LiveCodeBench or AIME set on this box. The harder files we do have (`sets/trace_*.jsonl`, `sets/qtypes_*.jsonl`, `results/sentinel_probe_labels.jsonl`) are still short factual/math/probe items, not competitive coding.

## Bottom line

The adapter is a real, small, MIT-licensed sidecar for a trained recurrent-depth loop over L12–27. It is not something we can bolt onto our GGUF + llama.cpp CPU stack. Testing the published +18.3 pp coding claim needs a supported GPU or Apple runtime and a hard eval, not pilot40.
