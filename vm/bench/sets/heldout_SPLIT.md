# Held-out split of the 40-question quality pilot

Source: `sets/quality_PILOT.jsonl` (30 answerable + 10 traps).
Outputs: `sets/heldout_dev.jsonl`, `sets/heldout_test.jsonl`.
Generator: `bench/make_heldout_split.py` (safe to re-run; does not touch the pilot file, `out/`, or `results.csv`).

## Seed and procedure

- Random seed: **20261201** (`random.Random(20261201)`).
- There is **no `category` field** on the pilot questions, so the only stratification is answerable vs trap (15 + 5 in each half).
- Question `a23` ("What is the currency of Japan?"), whose `jpy` alias was added after seeing the model's output, is **forced into the dev half** before shuffling.
- Remaining 29 answerable items are shuffled and split 14 dev / 15 test.
- All 10 traps are then shuffled with the same RNG (continuing from the answerable shuffle) and split 5 / 5.
- Each file is written in original pilot order.

## Counts

| half | file | answerable | traps | total | notes |
|---|---|---|---|---|---|
| dev | `heldout_dev.jsonl` | 15 | 5 | 20 | includes `a23` (tuned-on alias) |
| test | `heldout_test.jsonl` | 15 | 5 | 20 | held out from future tuning |

## IDs

- **dev answerable (15):** a0, a3, a8, a11, a12, a13, a15, a16, a17, a18, a19, a20, a21, a23, a25
- **dev traps (5):** t1, t2, t3, t4, t6
- **test answerable (15):** a1, a2, a4, a5, a6, a7, a9, a10, a14, a22, a24, a26, a27, a28, a29
- **test traps (5):** t0, t5, t7, t8, t9

Each record keeps the original `id`, `question`, `answers`, and `answerable` fields, adds `original_id` (same as `id`), and sets `split` to `"dev"` or `"test"` (the source value was `"PILOT"`).

## Caveat

All 40 questions were already run through Qwen3-0.6B in the pilot, so the test half is **held out from future tuning, not truly unseen by the model**. A genuinely unseen set needs new questions. The planned 250-question eval should be that set. Do not tune aliases, prompts, or mechanisms against `heldout_test`.

The stored pilot scores in `out/baseline-1G/quality_per_question.json` already include the post-hoc `jpy` alias on `a23` (scored `correct`). Re-scoring those existing outputs with this split will therefore match the logged pilot totals of **23/30 correct, 3 wrong, 4 abstained-on-answerable, 10/10 traps abstained** (accuracy 0.7667, hallucination 0.075, over-abstain 0.1333). Figures of 22/30 correct and 4 wrong / 10% hallucination are the pre-alias counts and should not be used as the sum check against this file.
