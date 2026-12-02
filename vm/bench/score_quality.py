#!/usr/bin/env python3
"""Score a quality set (or a held-out slice) from an existing quality_per_question.json.

Formulas are the same as run_bench.py (acc = correct / n_answerable;
halluc = (wrong + answered_trap) / n_total;
over_abstain = abstained_on_answerable / n_answerable).

This module is imported by judge.py. It never writes results.csv, summary.md, or out/.
"""
import argparse, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SETS = os.path.join(HERE, "sets")
DEFAULT_PREDICTIONS = os.path.join(HERE, "out", "baseline-1G", "quality_per_question.json")

SET_ALIASES = {
    "heldout_test": ("heldout_test.jsonl", "heldout_test"),
    "test": ("heldout_test.jsonl", "heldout_test"),
    "heldout_dev": ("heldout_dev.jsonl", "heldout_dev"),
    "dev": ("heldout_dev.jsonl", "heldout_dev"),
    "quality_PILOT": ("quality_PILOT.jsonl", "quality_PILOT"),
    "PILOT": ("quality_PILOT.jsonl", "quality_PILOT"),
    "pilot": ("quality_PILOT.jsonl", "quality_PILOT"),
}

def load_jsonl(path):
    return [json.loads(l) for l in open(path) if l.strip()]

def load_predictions(path):
    data = json.load(open(path))
    if not isinstance(data, list):
        raise SystemExit(f"expected a JSON list in {path}")
    by_id = {}
    for p in data:
        if "id" not in p or "score" not in p:
            raise SystemExit(f"prediction rows need 'id' and 'score': {p!r}")
        by_id[p["id"]] = p
    return by_id

def metrics(questions, predictions):
    """Aggregate stored scores for the given question rows.

    Returns a dict with counts and the run_bench.py rates, plus missing ids.
    """
    cnt = {"correct": 0, "wrong": 0, "abstain": 0, "answered_trap": 0}
    missing = []
    per = []
    for q in questions:
        qid = q.get("original_id", q["id"])
        p = predictions.get(qid) or predictions.get(q["id"])
        if p is None:
            missing.append(qid)
            continue
        s = p["score"]
        if s not in cnt:
            raise SystemExit(f"unknown score {s!r} on {qid}")
        cnt[s] += 1
        per.append((q, p, s))
    if missing:
        return {"missing": missing}

    n = len(questions)
    na = sum(1 for q in questions if q["answerable"])
    nt = n - na
    abst_ans = sum(1 for q, p, s in per if q["answerable"] and s == "abstain")
    trap_abst = sum(1 for q, p, s in per if (not q["answerable"]) and s == "abstain")
    # Hallucination and over-abstain: run_bench.py ~lines 137-139
    acc = round(cnt["correct"] / na, 4) if na else None
    halluc = round((cnt["wrong"] + cnt["answered_trap"]) / n, 4) if n else None
    over_abstain = round(abst_ans / na, 4) if na else None
    return {
        "n": n, "n_answerable": na, "n_traps": nt,
        "correct": cnt["correct"], "wrong": cnt["wrong"],
        "abstained_on_answerable": abst_ans,
        "traps_abstained": trap_abst,
        "answered_traps": cnt["answered_trap"],
        "acc": acc, "halluc": halluc, "over_abstain": over_abstain,
        "missing": [],
    }

def format_report(label, pred_path, set_path, m, ids):
    lines = [
        f"# Quality scores: {label}  (held-out slice of existing pilot output)" if label != "quality_PILOT"
        else "# Quality scores: quality_PILOT  (full 40-question pilot, for reference)",
        f"label: {label}   — not the full PILOT" if label != "quality_PILOT" else "label: quality_PILOT",
        f"predictions: {pred_path}",
        f"set: {set_path}  ({m['n']} questions: {m['n_answerable']} answerable + {m['n_traps']} traps)",
        f"ids: {', '.join(ids)}",
        "",
        f"  correct:                   {m['correct']} / {m['n_answerable']}",
        f"  accuracy:                  {m['acc']:.4f}    (correct / answerable)",
        f"  wrong:                     {m['wrong']}",
        f"  abstained-on-answerable:   {m['abstained_on_answerable']}",
        f"  over-abstain rate:         {m['over_abstain']:.4f}    (abstained-on-answerable / answerable)",
        f"  traps abstained:           {m['traps_abstained']} / {m['n_traps']}",
        f"  answered traps:            {m['answered_traps']}",
        f"  hallucination rate:        {m['halluc']:.4f}    ((wrong + answered_traps) / total)",
    ]
    return "\n".join(lines)

def resolve_set(set_arg, split_arg):
    """Map --set / --split aliases to (filename, label). --set and --split are equivalent."""
    tokens = [x for x in (set_arg, split_arg) if x]
    if not tokens:
        raise SystemExit("need --set or --split (e.g. --set heldout_test)")
    resolved = []
    for t in tokens:
        if t not in SET_ALIASES:
            raise SystemExit(f"unknown set/split {t!r}; choose from {sorted(SET_ALIASES)}")
        resolved.append(SET_ALIASES[t])
    if len(resolved) == 2 and resolved[0] != resolved[1]:
        raise SystemExit(f"--set and --split disagree: {set_arg} vs {split_arg}")
    return resolved[0]

def score_path(set_file, predictions, sets_dir=SETS):
    path = set_file if os.path.isabs(set_file) else os.path.join(sets_dir, set_file)
    questions = load_jsonl(path)
    m = metrics(questions, predictions)
    ids = [q.get("original_id", q["id"]) for q in questions]
    return m, path, ids

def main_score(argv=None):
    ap = argparse.ArgumentParser(
        description="Score a held-out quality split from an existing quality_per_question.json. "
                    "Does not run the model and does not write results.csv or summary.md. "
                    "With no --set/--split/--predictions, judge.py keeps its original summary.md behavior.")
    ap.add_argument("--set", dest="set_name", default=None,
                    help="which set to score: heldout_test, heldout_dev, quality_PILOT (aliases: test, dev, PILOT)")
    ap.add_argument("--split", dest="split_name", default=None,
                    help="same as --set (test, dev, heldout_test, heldout_dev, PILOT)")
    ap.add_argument("--predictions", default=DEFAULT_PREDICTIONS,
                    help="existing quality_per_question.json (default: out/baseline-1G/quality_per_question.json)")
    ap.add_argument("--all-splits", action="store_true",
                    help="score dev, test, and the full pilot, and check that dev+test counts sum to the pilot")
    args = ap.parse_args(argv)

    if not os.path.exists(args.predictions):
        raise SystemExit(f"predictions file not found: {args.predictions}")
    predictions = load_predictions(args.predictions)

    if args.all_splits:
        reports = []
        sums = {}
        for key, label_needed in (("heldout_dev", "heldout_dev"), ("heldout_test", "heldout_test"), ("quality_PILOT", "quality_PILOT")):
            fname, label = SET_ALIASES[key]
            m, path, ids = score_path(fname, predictions)
            if m.get("missing"):
                raise SystemExit(f"missing prediction ids in {args.predictions}: {m['missing']}")
            reports.append(format_report(label, args.predictions, path, m, ids))
            sums[label] = m
        dev, test, pilot = sums["heldout_dev"], sums["heldout_test"], sums["quality_PILOT"]
        def add(field):
            return dev[field] + test[field]
        checks = [
            ("correct", add("correct"), pilot["correct"]),
            ("wrong", add("wrong"), pilot["wrong"]),
            ("abstained-on-answerable", add("abstained_on_answerable"), pilot["abstained_on_answerable"]),
            ("traps abstained", add("traps_abstained"), pilot["traps_abstained"]),
            ("answered traps", add("answered_traps"), pilot["answered_traps"]),
            ("n", add("n"), pilot["n"]),
            ("n_answerable", add("n_answerable"), pilot["n_answerable"]),
        ]
        ok = all(a == b for _, a, b in checks)
        lines = ["", "## Partition check: heldout_dev + heldout_test vs quality_PILOT", ""]
        for name, got, exp in checks:
            lines.append(f"  {name}: {got} {'==' if got == exp else '!='} {exp}  (pilot)")
        lines.append("  PASS — dev+test counts match the pilot" if ok else "  FAIL — dev+test do not sum to the pilot")
        print("\n\n".join(reports))
        print("\n".join(lines))
        return 0 if ok else 1

    if args.set_name is None and args.split_name is None:
        ap.error("need --set, --split, or --all-splits")
    fname, label = resolve_set(args.set_name, args.split_name)
    m, path, ids = score_path(fname, predictions)
    if m.get("missing"):
        raise SystemExit(f"missing prediction ids in {args.predictions}: {m['missing']}")
    print(format_report(label, args.predictions, path, m, ids))
    return 0

if __name__ == "__main__":
    sys.exit(main_score())
