#!/usr/bin/env python3
"""Split quality_PILOT.jsonl into held-out dev/test halves (deterministic).

Does not modify quality_PILOT.jsonl or anything under out/. Safe to re-run;
overwrites only sets/heldout_dev.jsonl, sets/heldout_test.jsonl, and
sets/heldout_SPLIT.md.
"""
import json, os, random

HERE = os.path.dirname(os.path.abspath(__file__))
SETS = os.path.join(HERE, "sets")
SEED = 20261201
# Post-hoc 'jpy' alias was added after seeing the model's "JPY" output.
# That item was tuned on, so it must sit in the dev half.
JPY_ID = "a23"

def load_pilot():
    path = os.path.join(SETS, "quality_PILOT.jsonl")
    rows = [json.loads(l) for l in open(path) if l.strip()]
    if len(rows) != 40:
        raise SystemExit(f"expected 40 pilot questions, got {len(rows)}")
    if any("category" in r for r in rows):
        raise SystemExit("category field appeared; update this script to stratify on it")
    return rows

def split_rows(rows):
    answerable = [q for q in rows if q["answerable"]]
    traps = [q for q in rows if not q["answerable"]]
    if len(answerable) != 30 or len(traps) != 10:
        raise SystemExit(f"expected 30+10, got {len(answerable)}+{len(traps)}")
    forced = [q for q in answerable if q["id"] == JPY_ID]
    rest = [q for q in answerable if q["id"] != JPY_ID]
    if len(forced) != 1:
        raise SystemExit(f"expected exactly one {JPY_ID} in answerable")
    rng = random.Random(SEED)
    rng.shuffle(rest)            # 29 remaining answerable
    dev_a, test_a = forced + rest[:14], rest[14:]  # 15 / 15
    traps_shuffled = traps[:]
    rng.shuffle(traps_shuffled)  # same rng, after the answerable shuffle
    dev_t, test_t = traps_shuffled[:5], traps_shuffled[5:]
    order = [q["id"] for q in rows]

    def ordered(part):
        return sorted(part, key=lambda q: order.index(q["id"]))

    return ordered(dev_a + dev_t), ordered(test_a + test_t)

def emit(row, split):
    """Preserve original fields; add original_id; set split to dev/test."""
    rec = {
        "id": row["id"],
        "original_id": row["id"],
        "split": split,
        "question": row["question"],
        "answers": row["answers"],
        "answerable": row["answerable"],
    }
    # Keep any unexpected extra fields from the source, except the old split value.
    for k, v in row.items():
        if k not in rec and k != "split":
            rec[k] = v
    return rec

def write_jsonl(path, rows):
    with open(path, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=True) + "\n")

def write_md(dev, test):
    def ids(rows, answerable):
        return [q["id"] for q in rows if q["answerable"] is answerable]

    dev_a, dev_t = ids(dev, True), ids(dev, False)
    test_a, test_t = ids(test, True), ids(test, False)
    text = f"""# Held-out split of the 40-question quality pilot

Source: `sets/quality_PILOT.jsonl` (30 answerable + 10 traps).
Outputs: `sets/heldout_dev.jsonl`, `sets/heldout_test.jsonl`.
Generator: `bench/make_heldout_split.py` (safe to re-run; does not touch the pilot file, `out/`, or `results.csv`).

## Seed and procedure

- Random seed: **{SEED}** (`random.Random({SEED})`).
- There is **no `category` field** on the pilot questions, so the only stratification is answerable vs trap (15 + 5 in each half).
- Question `{JPY_ID}` ("What is the currency of Japan?"), whose `jpy` alias was added after seeing the model's output, is **forced into the dev half** before shuffling.
- Remaining 29 answerable items are shuffled and split 14 dev / 15 test.
- All 10 traps are then shuffled with the same RNG (continuing from the answerable shuffle) and split 5 / 5.
- Each file is written in original pilot order.

## Counts

| half | file | answerable | traps | total | notes |
|---|---|---|---|---|---|
| dev | `heldout_dev.jsonl` | 15 | 5 | 20 | includes `{JPY_ID}` (tuned-on alias) |
| test | `heldout_test.jsonl` | 15 | 5 | 20 | held out from future tuning |

## IDs

- **dev answerable (15):** {', '.join(dev_a)}
- **dev traps (5):** {', '.join(dev_t)}
- **test answerable (15):** {', '.join(test_a)}
- **test traps (5):** {', '.join(test_t)}

Each record keeps the original `id`, `question`, `answers`, and `answerable` fields, adds `original_id` (same as `id`), and sets `split` to `"dev"` or `"test"` (the source value was `"PILOT"`).

## Caveat

All 40 questions were already run through Qwen3-0.6B in the pilot, so the test half is **held out from future tuning, not truly unseen by the model**. A genuinely unseen set needs new questions. The planned 250-question eval should be that set. Do not tune aliases, prompts, or mechanisms against `heldout_test`.

The stored pilot scores in `out/baseline-1G/quality_per_question.json` already include the post-hoc `jpy` alias on `{JPY_ID}` (scored `correct`). Re-scoring those existing outputs with this split will therefore match the logged pilot totals of **23/30 correct, 3 wrong, 4 abstained-on-answerable, 10/10 traps abstained** (accuracy 0.7667, hallucination 0.075, over-abstain 0.1333). Figures of 22/30 correct and 4 wrong / 10% hallucination are the pre-alias counts and should not be used as the sum check against this file.
"""
    with open(os.path.join(SETS, "heldout_SPLIT.md"), "w") as f:
        f.write(text)

def main():
    rows = load_pilot()
    dev, test = split_rows(rows)
    assert len(dev) == 20 and len(test) == 20
    assert {q["id"] for q in dev} & {q["id"] for q in test} == set()
    assert {q["id"] for q in dev} | {q["id"] for q in test} == {q["id"] for q in rows}
    assert any(q["id"] == JPY_ID for q in dev) and all(q["id"] != JPY_ID for q in test)
    write_jsonl(os.path.join(SETS, "heldout_dev.jsonl"), [emit(q, "dev") for q in dev])
    write_jsonl(os.path.join(SETS, "heldout_test.jsonl"), [emit(q, "test") for q in test])
    write_md(dev, test)
    print("wrote", os.path.join(SETS, "heldout_dev.jsonl"), "and", os.path.join(SETS, "heldout_test.jsonl"))
    print("dev ids:", [q["id"] for q in dev])
    print("test ids:", [q["id"] for q in test])

if __name__ == "__main__":
    main()
