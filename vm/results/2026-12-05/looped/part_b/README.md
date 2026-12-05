# Part B — Naive layer looping in llm.asm (Qwen3-0.6B)

## What was built

A **new copy** of the router tree lives at `/workspace/llm-asm-loop`. `/workspace/llm-asm-router` was not edited, and its running TCG pilot was left alone.

Build (same SSE2 line, new `BUILD` dir):

```
cd /workspace/llm-asm-loop
make BUILD=build-loop SSE2=1 os
```

`scripts/check_isa.py --profile sse2` reported **0 instructions beyond SSE2**. Kernel: `/workspace/llm-asm-loop/build-loop/asm-llm-os.elf` (41,500 bytes).

### Cmdline flags (all off by default)

- `loop=T` — if T>=2, re-run a middle block T times per token. `loop=0` or unset is the stock single pass. `loop=1` is also a single pass.
- `loop_start=N`, `loop_end=N` — inclusive start, exclusive end. If omitted (or end<=start), the window is the middle third of `n_layers`. On Qwen3-0.6B (28 layers) that is **start=9, end=18** (layers 9..17).

The default build path is unchanged: with no `loop=` flag the kernel prints `[loop] T=0 (off)` and uses the original layer order and a KV cache sized to 28 layers.

### How KV is kept correct

Extra passes cannot share the stock per-layer KV: later passes see a different hidden state, so their K/V at each position must be stored separately. Implementation:

- Pass 0 writes the original slot for layer `l`.
- Pass p>0 writes slot `n_layers + (p-1)*width + (l - loop_start)`.
- For T=2, middle third: `kv_layers = 28+9 = 37`. For T=3: `28+18 = 46`.

Guest arena (from the boot banner, ctx=512, 1 GiB guest):

- control: **113 MiB**
- T=2: **149 MiB** (exactly +36 MiB, which is 9 extra layers × 512 × 1024 × 4 bytes × 2 for K and V)

### Code touched (in the copy only)

- `shared/bio.inc` — `loop_t`, `loop_start`, `loop_end`, `loop_kv_layers` (defaults 0; does not set `bio_any`)
- `shared/transformer.asm` — size the KV cache from `loop_kv_layers`; re-run `[start,end)` T times; index KV by slot
- `02-baremetal-os/bio_os.inc` — parse the three keys
- `02-baremetal-os/kernel.asm` — always print a `[loop] ...` banner line

## Smoke test (TCG, 1 question, while the router pilot was also using 2 cores)

KVM is broken on this box, so both runs used `-accel tcg,thread=multi -cpu Nehalem -m 1G -smp 2`. Logs: `smoke_control.log`, `smoke_loop2.log`.

| | Control (loop off) | loop=2 (9..18) |
|---|---|---|
| Banner | `[loop] T=0 (off)` | `[loop] T=2 start=9 end=18 kv_layers=37` |
| Arena | 113 MiB | 149 MiB |
| Prefill | 90 tok, 1.42 tok/s TCG | 90 tok, 1.08 tok/s TCG |
| Decode | 16 tok, 1.05 tok/s TCG | 16 tok, 0.85 tok/s TCG |
| Wall | 80.5 s | 103.3 s |
| First answer | "Paris" (correct) then rambling continuation | "Paris" then "Answer: I don't know" twice |

Naive looping already looks a bit less well-behaved on the continuation, which is what we expected without a trained mixer. Quality on the 20-question set is in `pilot20_tcg.jsonl` / `pilot20_tcg_summary.json` (VALID for quality, wall time, and guest arena; tok/s are TCG and contend with the router run).

The harness is `/workspace/llm-asm-qwen4/scripts/loop_pilot_tcg.py`. It uses the same TEMPLATE/scorer and `heldout_dev` (20 items: 15 answerable, 5 traps), 1 repeat, max_tokens=16, configs `control` / `loop_t2` / `loop_t3`. Pass `--full` for all 40; that was not started because TCG is ~1–2 minutes per question here.

## Training a tiny loop adapter for 0.6B — feasibility only (not started)

Titus's published recipe (`scripts/train_fp8_sft.py` in `jasontitus/loopedqwen-next`, Open-Channel v4) is **not drop-in** for Qwen3-0.6B:

- It is built around Qwen4 / Qwen3.8-Flash-Next **HyperConnections**, FP8 backbones, and mixer classes (`HCWorkspaceEntry`, `HCCrossPassMixer`) that this dense 0.6B model does not have.
- The published 35B / 180B runs are described as fitting a **141 GB H200** (or similar), not a 15 GiB CPU box.
- A clean v4 run is quoted at ~350 steps / ~5.5 hours **on that GPU**, or ~140 steps if warm-starting a v3 adapter.

What we *could* try later, if Brian wants it, is a much smaller cousin: freeze the 0.6B, keep the same L9..17 window, and train a tiny residual mixer / gate between passes (rank ~128 over hidden 1024 is only a few MB, not 22.8 MB of 4-stream bridges).

Rough CPU-box estimate, **not measured**:

- Memory: BF16 0.6B weights ~1.2 GiB, plus activations for seq 512–2048 (on the order of 1–3 GiB) and a tiny AdamW state. That can fit in 15 GiB **if** the router (or another) 1 GiB TCG guest is not also resident. Tight, but not impossible.
- Data: we do not have his coding/math SFT + anchor store on disk. We would need to pick a small public SFT set. The on-box pilot/trace files are too easy and too small to train on.
- Time: a native PyTorch 0.6B forward+backward on 6 CPU cores might land somewhere around 5–15 tokens/s. 350 steps × 512 tokens × batch 1 is then several hours (very roughly 5–15 hours), longer with 2k context. That is not a "clearly small" run to sneak in beside the router TCG job, so **no training was started**.

Even with a trained mixer, do not expect LiveCodeBench-sized jumps from this 0.6B on pilot questions. His gains showed up on hard coding and contest math, and even then only with the learned bridges, not with naive repeats.
