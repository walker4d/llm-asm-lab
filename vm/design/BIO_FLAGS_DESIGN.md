# Biological mechanism flags: design (not coded)

Written Dec 2, 2026. This is a design only. None of the five mechanisms is implemented yet. The benchmark harness already has configs for some of them (`vm/bench/TRICKS.sh`: `--sparsity 0.25`, `--reflex 2.5`, `--draft lookup`), and every one currently reports "NOT RUNNABLE YET" because the runner has no such flags.

Upstream code referenced here is the unmodified alesha-pro/llm.asm at commit 31ec3af, in `upstream/`.

## Ground rules for all five flags

1. **Off by default.** With no flag, the output must be byte-for-byte identical to today's build. That is the first test for every flag.
2. **SSE2 path first.** The SSE2 (no-AVX) mini OS is the target for the 1 GiB work. Each flag is added to the SSE2 build, then to the AVX2 build only if it is cheap to keep both in step.
3. **One at a time.** Each mechanism is coded, tested and measured on its own before any two are combined, following the control matrix in the handoff bundle (A = FP32, all off; C = FP32 + sparse firing; and so on).
4. **Measured, not assumed.** Each flag reports its own counters (how often it fired, how much it skipped) so a result can be explained.
5. **New files where possible.** Keep the changes to `upstream/shared/transformer.asm` to a few clearly marked hook points, so the upstream code stays easy to compare with the original.

## Where the flags are read

There are two runners, and a flag needs to reach both, or the one being tested:

| Runner | Where options are parsed | Existing options |
|---|---|---|
| Native Linux runner `asm-llm` | `upstream/01-qwen3-inference/main.asm`, flag strings at lines 993-1008 | `-m -p -n -t -c --think --raw --tokens --temp --topp --seed --dump-logits --print-tokens --chat` |
| SSE2 mini OS (QEMU/KVM) | `upstream/02-baremetal-os/kernel.asm`, `parse_cmdline` at line 1256, key strings at lines 1579-1590 | `prompt max_tokens ctx threads think raw shutdown print_tokens temp topp seed single_turn` |

The mini OS receives its options through the QEMU `-append` string, built in `vm/run_vm.sh` (line 15): `prompt="..." max_tokens=N ctx=N think=0 shutdown=1`. New keys are added there the same way, for example `sparse=0.25`.

Proposed option names (the harness already uses the first two spellings on the native side):

| Mechanism | Native runner flag | Mini OS cmdline key | Default |
|---|---|---|---|
| Sparse firing | `--sparsity <fraction>` | `sparse=<fraction>` | 0 (off) |
| Sleep-style consolidation | `--sleep` | `sleep=1` | off |
| Pain-style reflex | `--reflex <ratio>` | `reflex=<ratio>` | 0 (off) |
| Immune sentinels | `--sentinel` | `sentinel=1` | off |
| Cell signalling | `--signal` | `signal=1` | off |

## Shared state: one small block of flags

Add one small data block, `bio_state`, holding the parsed settings and counters:

- settings: `bio_sparse` (float, 0..1), `bio_sleep`, `bio_reflex` (float), `bio_sentinel`, `bio_signal` (0 or 1)
- counters: per-mechanism counts, printed once at the end of a run on the serial log line that already reports prefill and decode tok/s

It costs a few dozen bytes, so it does not matter for the 1 GiB limit.

## The forward pass, and where each hook goes

`transformer_forward` in `upstream/shared/transformer.asm` (starts at line 622) runs, for one token:

1. Embedding lookup (line 667)
2. RoPE cos/sin tables for this position (line 679)
3. Layer loop, `l = 0 .. n_layers - 1` (line 691), and inside each layer:
   - 3a input RMSNorm (line 761)
   - 3b fused Q, K, V projection (line 769)
   - 3c QK-norm (line 779)
   - 3d RoPE on Q and K (line 808)
   - 3e store K, V into the KV cache (line 823)
   - 3f GQA attention (line 879)
   - 3g output projection and residual (line 1036)
   - 3h post-attention RMSNorm, SwiGLU MLP (gate, up, `silu_mul`, down) and residual (line 1049)
4. Final RMSNorm and tied LM-head projection into `buf_logits` (line 1092), only when `compute_logits` is set

After the forward pass, both runners pick the next token in `pick_next_token` (`kernel.asm` line 871, `main.asm` line 936): greedy argmax when temperature is 0, otherwise temperature plus top-p sampling.

## 1. Sparse firing (`--sparsity`)

**Idea.** Skip some computation when it contributes little, like neurons that stay quiet.

**Hook.** Step 3h, the MLP. After `silu_mul_avx2` (line 1070), the hidden vector in `buf_gate` goes into `down_proj` (line 1078). Sparse firing zeroes the hidden units whose absolute value is below a threshold chosen so that roughly the requested fraction is dropped. The `down_proj` matmul then skips those columns.

**Why the MLP and not attention.** The MLP (gate, up, down) is the largest share of the weights per layer, and SwiGLU outputs are often near zero, so it is the natural place to skip work. Attention sparsity (skipping old KV positions) changes the KV cache and overlaps with the INT8 KV work, so it is left for later.

**What it saves.** Compute time, if `down_proj` is changed to skip zero columns. It does **not** save RAM: the weights and buffers stay allocated. Any memory claim for this flag should be treated as unproven.

**Counters.** Hidden units evaluated, hidden units skipped.

**Hypothesis to test.** At `--sparsity 0.25`, decode tok/s improves, and accuracy on the dev half of the pilot drops by no more than 2 percentage points.

## 2. Sleep-style consolidation (`--sleep`)

**Idea.** An offline pass between requests that tidies state, like memory consolidation during sleep.

**Hook.** Outside the forward pass, between requests: in the mini OS REPL loop (`kernel.asm`, around the interactive prompt at line 235) and between benchmark prompts. It does not run during token generation.

**What it can do in this runtime.** The model weights are fixed, so this flag does not retrain anything. A realistic first version is limited to housekeeping: resetting or compacting scratch buffers and clearing stale per-request state, so the next request starts from a clean, predictable state. Anything that changes the KV cache contents between turns would change answers and needs its own test.

**Risk.** Easy to overclaim. If the first version only resets buffers, the result to report is "no change in speed or quality", which is still a valid finding.

**Counters.** Number of consolidation passes, bytes reset.

## 3. Pain-style reflex (`--reflex`)

**Idea.** A fast response to a bad condition, like pulling a hand back from something hot, before spending more effort.

**Hook.** After the final LM-head projection (line 1092) and before `pick_next_token`. Look at the top logits. If the model is not confident (for example the gap between the top two logits is small relative to the spread), the reflex acts.

**Possible actions, cheapest first.**
1. Stop early and end the answer.
2. Switch to greedy decoding for the rest of the answer.

The harness value `--reflex 2.5` is a threshold; its exact meaning has to be fixed when coding, and written down next to the results.

**Counters.** Times the reflex fired, tokens saved by early stopping.

**Test set.** The trap questions in the pilot, which the model should refuse, plus `sets/repeat.jsonl` and `sets/nonrepeat.jsonl` for repetition behaviour.

## 4. Immune sentinels (`--sentinel`)

**Idea.** Detect abnormal inputs, outputs or execution conditions, like immune cells spotting something foreign.

**Hook.** Two places:
- Input: before prefill, on the tokenized prompt (very long prompts, empty prompts, unusual token runs).
- Output: after each generated token, watching for runaway repetition or non-finite values (NaN or infinity) in the logits.

**Action.** Log a warning line to the serial output and set a bit in `bio_state`. On its own, the sentinel does not change the answer. Changing the answer is the reflex's job, so the two can be measured separately.

**Counters.** Warnings by type, false alarms checked by hand on the pilot set.

**Test.** Does it catch the known bad cases (traps, repetition) without flagging normal answers?

## 5. Cell signalling (`--signal`)

**Idea.** Let components pass simple messages to each other.

**Hook.** This is the wiring, not a new computation. It connects the sentinel's warning bits to the reflex, so a sentinel warning can trigger the reflex action. The shared `bio_state` block is the message channel.

**Dependency.** Only meaningful once the sentinel and the reflex both exist. Code it last.

**Test.** Compare sentinel + reflex with signalling on against the same pair with signalling off.

## Suggested coding order

1. Sparse firing (clearest speed hypothesis, one hook in the MLP)
2. Immune sentinels (log-only, low risk)
3. Pain-style reflex
4. Cell signalling (needs 2 and 3)
5. Sleep-style consolidation (least clear benefit; define what it does before coding)

This is the order inside Phase 3. The overall priority list in the handoff still puts the INT8 KV cache (Phase 2) ahead of the biological mechanisms.

## Test plan for each flag

1. **Same-output check.** Build with the flag compiled in but switched off. Run the 3 speed prompts (`sets/speed.jsonl`) and compare the generated tokens with the current build. They must match exactly.
2. **Tune on dev.** Choose thresholds on `sets/heldout_dev.jsonl` only (20 questions: 15 answerable, 5 traps).
3. **Report on test.** Report the final numbers on `sets/heldout_test.jsonl` (20 questions), which was held out from tuning.
4. **Speed.** Prefill and decode tok/s from the runner's own timing line, same context and memory limit as the baseline.
5. **Memory.** Peak memory from the same method as the baseline (`bench/results.csv`), keeping the native runner, the QEMU/KVM mini OS and Docker separate.
6. **Counters.** Include each flag's own counters in the result row.

Do not run the full 250-question evaluation as part of this; it is Phase 5.

## Delivery

Each flag goes into `walker4d/llm-asm-lab` as its own pull request, so it can be reviewed before merging. Nothing is pushed to the alesha-pro upstream.
