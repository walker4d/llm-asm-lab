# LLM-ASM-LAB: Reproducible Benchmark Protocol

Project: llm-asm-lab
Upstream: alesha-pro/llm.asm
Model: Qwen3-0.6B Q8_0
Primary environment: SSE2 mini OS under QEMU/KVM
Memory target: 1 GiB
Protocol version: 1.0

The goal is to make sure every experiment uses the same conditions, records enough information to reproduce the result, and can be compared fairly against upstream. It covers five things: baseline performance, exact token equivalence, memory consumption, answer quality, and biological mechanism effectiveness.

---

## 1. Benchmark objectives

Every experiment must answer at least one of these questions:

1. Does the modification improve inference speed?
2. Does it reduce memory consumption?
3. Does it preserve answer quality?
4. Does it preserve correct refusal behaviour?
5. Does it reduce unnecessary computation?
6. Does it introduce additional runtime overhead?

No modification should be considered an improvement based on a single metric.

## 2. Fixed experimental environment

Record these values before each benchmark.

| Parameter | Recorded value |
|---|---|
| CPU architecture | x86-64 |
| Instruction set | SSE2 |
| VM hypervisor | QEMU/KVM |
| VM CPU cores | 4 |
| VM memory | 1 GiB |
| Model | Qwen3-0.6B Q8_0 |
| Model checksum | |
| Context length | |
| Generation limit | |
| Temperature | |
| Random seed | |
| Compiler/toolchain | |
| Source commit | |
| Build configuration | |
| Build clean | Yes/No |
| Benchmark date | |
| Run number | |

All comparison runs must use identical hardware allocation, model weights, prompts, generation settings and evaluation data.

## 3. Baseline comparison

Maintain three reference configurations.

| Configuration | Purpose |
|---|---|
| Original upstream | Known-good control |
| Modified build, all flags off | Compatibility control |
| Modified build, experimental flags on | Experimental configuration |

The flags-off build must pass token equivalence before experimental performance improvements are claimed.

### Token equivalence test

For every test prompt:

- Use identical tokenized input.
- Use identical model weights.
- Use identical sampling parameters and seed.
- Compare generated token IDs.
- Compare token sequences, not just rendered text.
- Record the first differing token position.
- Record whether generation ended at the same point.

Acceptance criteria: 100% identical token IDs across the defined deterministic test set.

| Test | Upstream | Modified | Result |
|---|---|---|---|
| Prompt 01 | | | |
| Prompt 02 | | | |
| Prompt 03 | | | |
| Prompt 04 | | | |
| Prompt 05 | | | |

## 4. Performance benchmarks

Measure each configuration independently.

### Required metrics

| Metric | Unit |
|---|---|
| Prefill throughput | tokens/second |
| Decode throughput | tokens/second |
| Total execution time | seconds |
| Peak resident memory | MiB |
| Average memory | MiB |
| Generated tokens | tokens |
| CPU utilization | % |
| OOM events | count |

### Execution protocol

1. Perform a clean build.
2. Verify the intended source revision.
3. Start the VM with fixed CPU and memory settings.
4. Allow one warm-up run.
5. Execute the same benchmark workload.
6. Repeat at least five times.
7. Record individual measurements.
8. Calculate median and range.
9. Compare against the flags-off baseline.

Do not use a single run to establish a performance improvement.

## 5. Answer quality evaluation

Use the same frozen evaluation dataset for every configuration.

Record:

- Answerable questions.
- Trap questions.
- Correct answers.
- Incorrect answers.
- Correct refusals.
- Incorrect refusals.
- Hallucinations.
- Unnecessary abstentions.

### Required calculations

**Answer accuracy**

Correct answers / Answerable questions × 100

**Trap refusal rate**

Correctly refused traps / Total traps × 100

**Hallucination rate**

Hallucinated responses / Total evaluation questions × 100

**Over-abstention rate**

Unnecessarily refused answerable questions / Answerable questions × 100

Never change the evaluation questions or scoring criteria between comparison runs.

## 6. Biological mechanism evaluation

Each mechanism must be tested independently before combination.

| Mechanism | Activation evidence | Effectiveness measurement |
|---|---|---|
| Sparse firing | MLP groups skipped | Runtime saved versus selection overhead |
| Reflex | Trigger count | Correct interventions and unnecessary interruptions |
| Sentinels | Detection count | Detection precision, recall and false positives |
| Signalling | Signal count | Correct intervention rate |
| Sleep | Sleep-pass count | Demonstrable memory or computation benefit |

### Additional requirements

**Sparse firing**

- Record percentage of MLP groups skipped.
- Measure selection time separately.
- Measure MLP execution time separately.
- Compare total decode throughput.
- Compare answer quality.

**Reflex**

- Record trigger threshold.
- Record trigger count.
- Record tokens saved.
- Record correct and incorrect interventions.
- Measure test accuracy.

**Sentinels**

- Record detected anomalies.
- Record missed anomalies.
- Record false positives.
- Test legitimate repetition, code, lists and natural language.

**Signalling**

- Record which component initiated the signal.
- Record which component received it.
- Record whether generation was stopped.
- Distinguish prevented tokens from generated-but-discarded tokens.

**Sleep**

- Record why each pass was triggered.
- Record buffers or state modified.
- Record actual memory or computational benefit.
- A zero activation counter must be reported as inactive.

## 7. Result validity

Every result must have one of these statuses:

| Status | Meaning |
|---|---|
| VALID | Correct build and completed benchmark |
| INVALID | Stale build, incorrect configuration or corrupted output |
| PENDING | Benchmark still running |
| FAILED | Runtime failure or crash |
| INCOMPLETE | Partial benchmark without final evaluation |

Invalid results must remain in the historical CSV but must never be included in performance conclusions.

## 8. Master results CSV

Recommended columns:

```
run_id,date,commit,build_id,configuration,flags,clean_build,model_checksum,dataset_checksum,vm_cores,vm_memory_mib,context_length,run_number,prefill_tps,decode_tps,execution_seconds,peak_memory_mib,dev_accuracy,test_accuracy,trap_refusal_rate,hallucination_rate,over_abstention_rate,tokens_generated,tokens_saved,mechanism_activations,mechanism_false_positives,tok_identical_vs_ref,status,notes
```

Record one row per run, not one row per configuration.

## 9. Experiment acceptance criteria

A mechanism cannot be declared successful simply because its activation counter increases.

A proposed performance optimization must demonstrate:

- Measurable improvement against the flags-off baseline.
- Repeatable results.
- No unacceptable answer-quality regression.
- No unacceptable refusal regression.
- Correct activation and execution.
- Reproducible build and benchmark records.

A mechanism that improves resilience but reduces throughput should be reported as a resilience improvement with a computational cost, not a speed optimization.

## 10. Final experiment report

Every completed experiment should produce:

1. Hypothesis.
2. Implementation description.
3. Build revision.
4. Experimental configuration.
5. Raw benchmark results.
6. Median performance comparison.
7. Memory comparison.
8. Dev and test accuracy.
9. Failure analysis.
10. Conclusion.
11. Reproduction instructions.

### Final conclusion classification

Choose one:

- **SUCCESS:** Demonstrated improvement against the control.
- **PARTIAL SUCCESS:** Improves one objective but introduces measurable trade-offs.
- **NO IMPROVEMENT:** Mechanism works but provides no measurable benefit.
- **REGRESSION:** Performance or quality deteriorates.
- **NOT VALIDATED:** Insufficient evidence or mechanism did not activate.

---

**Core research principle:**

Every optimization must prove that it saves more resources than it consumes, while preserving the correctness and reliability of inference.

Negative results are valid research findings. Never discard them simply because an experiment failed.
