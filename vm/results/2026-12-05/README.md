# Results, 5 December 2026 (America/Jamaica)

All rows below are labelled **VALID** for the quantities named. VM wall times and tok/s were measured under QEMU TCG after KVM broke on the lab box. TCG speeds are **not comparable** to earlier KVM numbers.

| Path | What | Label |
|---|---|---|
| `router/pilot40_tcg_summary.json` and `pilot40_tcg.jsonl` | Qwen3-0.6B SSE2 mini OS, control / router / router+all bio flags, 40 questions, 1 repeat | VALID for quality and wall time; tok/s are TCG |
| `looped/part_b/pilot20_tcg_summary.json` and `pilot20_tcg.jsonl` | Naive middle-layer looping (no trained adapter), control / T=2 / T=3, 20 questions | VALID for quality, wall time, and guest arena; tok/s are TCG |
| `looped/part_b/README.md` | How the loop kernel was built and the training-feasibility note | documentation |
| `looped/part_a/SOURCE.md` | Jason Titus Looped-Qwen4 adapter: what it is, and why it cannot run on this box | feasibility; author-reported scores unverified here |
| `qwen4/qwen4_pilot40_reasoning_summary.json` | Qwen4-35B-A3B UD-IQ2_M, reasoning off / low / high on the same 40 questions | VALID (llama.cpp CPU; different hardware and model than the 0.6B VM) |
