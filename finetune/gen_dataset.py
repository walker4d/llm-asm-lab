#!/usr/bin/env python3
"""Synthetic dataset generator: request -> filter JSON {parish, status, date_from, date_to}.

SYNTHETIC ONLY. Every request is invented from templates; there is no real government,
citizen or application data anywhere in this file or its output.

The prompt text is the llm.asm GB-22 test prompt (scripts/test_json.py INSTR) with only the
"Today is YYYY-MM-DD" date swapped, so the bare-metal engine can be compared like for like.
The conversation is a single user turn (the engine sends no system message), rendered in
the Qwen3 chat format with thinking off: the assistant turn starts with an empty think block.

Date conventions (the labels are exact, deterministic functions of the reference date):
  today / yesterday ................ that day, that day
  this|last week ................... Monday..Sunday of that week
  this|last month|quarter|year ..... first..last day of that calendar period (not "to date")
  last|past N days ................. ref-N .. ref
  last|past N months ............... ref-N months (day clamped) .. ref
  since|from|starting X ............ date_from = X, date_to = null
  after X .......................... date_from = X+1 day, date_to = null
  until|through|up to X ............ date_from = null, date_to = X
  before X ......................... date_from = null, date_to = X-1 day
  on X ............................. X .. X
  between X and Y / X to Y ......... X .. Y
  in <Month> [year], Q1-Q4 [year] .. the whole month / quarter
  in <year> ........................ Jan 1 .. Dec 31
  no date given / "any date" ....... null, null
  A year written without being given is the most recent one that does not start after the
  reference date ("Q3" asked in Feb 2026 means Q3 2025). Status with no mention means "any".
Usage: python3 gen_dataset.py --out data [--seed 20261207]
"""
import argparse, calendar, hashlib, json, random
from datetime import date, timedelta

INSTR = ("Today is {ref}. Convert the request into a JSON search filter with keys parish, "
         "status (pending, approved, rejected or any), date_from and date_to (YYYY-MM-DD or null). "
         "Reply with JSON only. Request: ")
PARISHES = ["Kingston", "St. Andrew", "St. Thomas", "Portland", "St. Mary", "St. Ann", "Trelawny",
            "St. James", "Hanover", "Westmoreland", "St. Elizabeth", "Manchester", "Clarendon",
            "St. Catherine"]
STATUSES = ["pending", "approved", "rejected", "any"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]
NOUNS = ["applications", "requests", "files", "cases", "submissions", "claims", "permits", "records"]
HELD_OUT_NOUNS = ["dossiers", "entries"]

# status phrases: (position, text). position adj = before the noun, post = after the whole clause
STATUS_FORMS = {
    "pending": [("adj", "pending"), ("adj", "pending"), ("post", "still pending"), ("post", "awaiting decision"),
                ("post", "not yet decided"), ("post", "that are pending")],
    "approved": [("adj", "approved"), ("adj", "approved"), ("adj", "granted"), ("post", "that were approved"),
                 ("post", "which got approved"), ("post", "already approved")],
    "rejected": [("adj", "rejected"), ("adj", "rejected"), ("adj", "denied"), ("adj", "declined"),
                 ("post", "that were rejected"), ("post", "turned down")],
}
HELD_OUT_STATUS_FORMS = {
    "pending": [("post", "awaiting review"), ("adj", "unresolved")],
    "approved": [("post", "that got the green light"), ("adj", "cleared")],
    "rejected": [("post", "that were refused"), ("adj", "refused")],
}
ANY_TAILS = ["any status", "regardless of status", "all statuses", "whatever the status"]

FRAMES = [
    "{A}{N} from {P} {D}{Z}", "{P} {A}{N} {D}{Z}", "show me {A}{N} in {P} {D}{Z}",
    "all {A}{N} in {P}, {D}{Z}", "find {A}{N} for {P} {D}{Z}", "{D}: {A}{N} from {P}{Z}",
    "list {A}{N} from {P} {D}{Z}", "{A}{N} in {P} {D}{Z}", "any {A}{N} from {P} {D}{Z}",
    "{A}{N} submitted in {P} {D}{Z}", "{A}{N} received from {P} {D}{Z}",
]
HELD_OUT_FRAMES = [
    "can you pull up {A}{N} out of {P} {D}{Z}?", "I need {P}'s {A}{N} {D}{Z}",
    "{P} parish - {A}{N}, {D}{Z}", "give me every {A}{N} filed in {P} {D}{Z}",
    "search: {A}{N}, {P}, {D}{Z}", "please get {A}{N} belonging to {P} {D}{Z}",
]


# ---------------------------------------------------------------- date helpers
def month_end(y, m): return date(y, m, calendar.monthrange(y, m)[1])
def add_months(d, n):
    t = d.year * 12 + d.month - 1 + n
    y, m = divmod(t, 12)
    return date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))
def week_start(d): return d - timedelta(days=d.weekday())
def quarter_bounds(y, q): return date(y, 3 * q - 2, 1), month_end(y, 3 * q)
def iso(d): return d.isoformat() if d else None

def recent_year(month, day, ref):
    """Most recent year for which month/day is not after ref."""
    y = ref.year
    try:
        if date(y, month, day) > ref: y -= 1
    except ValueError:
        y -= 1
    return y

def ordinal(n):
    return "%d%s" % (n, "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))

def render_date(d, ref, rng, force_year=None):
    """Render date d as text. Year omitted only when the 'most recent year' rule recovers it."""
    can_omit = recent_year(d.month, d.day, ref) == d.year
    with_year = (not can_omit) or (force_year if force_year is not None else rng.random() < 0.5)
    style = rng.choice(["iso", "dmy_long", "mdy_long", "dmy_short", "mdy_short", "ordinal_dm", "ordinal_md"])
    if style == "iso":
        return d.isoformat()
    mon = MONTHS[d.month - 1]
    mon3 = mon[:3] if rng.random() < 0.8 else (mon[:4] if mon == "September" else mon[:3])
    y = (" %d" % d.year) if with_year else ""
    if style == "dmy_long": return "%d %s%s" % (d.day, mon, y)
    if style == "mdy_long": return "%s %d%s" % (mon, d.day, ("," + y) if with_year else "")
    if style == "dmy_short": return "%d %s%s" % (d.day, mon3, y)
    if style == "mdy_short": return "%s %d%s" % (mon3, d.day, ("," + y) if with_year else "")
    if style == "ordinal_dm": return "%s of %s%s" % (ordinal(d.day), mon, y)
    return "%s %s%s" % (mon, ordinal(d.day), ("," + y) if with_year else "")

def rand_past_date(ref, rng, max_back=420, max_fwd=0):
    return ref + timedelta(days=rng.randint(-max_back, max_fwd))

def month_phrase(y, m, ref, rng):
    can_omit = recent_year(m, 1, ref) == y
    if can_omit and rng.random() < 0.5:
        return rng.choice(["in %s", "during %s", "%s"]) % MONTHS[m - 1]
    return rng.choice(["in %s %d", "during %s %d", "%s %d", "submitted in %s %d"]) % (MONTHS[m - 1], y)


# ---------------------------------------------------------------- date kinds
# each returns (phrase, date_from, date_to). `ood` selects held-out phrasings (test split only).
def k_none(ref, rng, ood):
    return rng.choice(["", "", "", "any date", "all time", "regardless of date", "at any time"]), None, None
def k_today(ref, rng, ood):
    return rng.choice(["today", "submitted today", "from today"]), ref, ref
def k_yesterday(ref, rng, ood):
    d = ref - timedelta(days=1)
    return rng.choice(["yesterday", "from yesterday"]), d, d
def k_this_week(ref, rng, ood):
    s = week_start(ref); return rng.choice(["this week", "from this week", "received this week"]), s, s + timedelta(days=6)
def k_last_week(ref, rng, ood):
    s = week_start(ref) - timedelta(days=7); return rng.choice(["last week", "from last week", "received last week"]), s, s + timedelta(days=6)
def k_this_month(ref, rng, ood):
    return rng.choice(["this month", "from this month", "in the current month"]), ref.replace(day=1), month_end(ref.year, ref.month)
def k_last_month(ref, rng, ood):
    s = add_months(ref.replace(day=1), -1)
    return rng.choice(["last month", "from last month", "submitted last month", "during last month"]), s, month_end(s.year, s.month)
def k_this_year(ref, rng, ood):
    return rng.choice(["this year", "from this year", "so far this year"]), date(ref.year, 1, 1), date(ref.year, 12, 31)
def k_last_year(ref, rng, ood):
    return rng.choice(["last year", "from last year"]), date(ref.year - 1, 1, 1), date(ref.year - 1, 12, 31)
def k_this_quarter(ref, rng, ood):
    q = (ref.month - 1) // 3 + 1; a, b = quarter_bounds(ref.year, q)
    return rng.choice(["this quarter", "in the current quarter"]), a, b
def k_last_quarter(ref, rng, ood):
    q = (ref.month - 1) // 3 + 1; y = ref.year
    q -= 1
    if q == 0: q, y = 4, y - 1
    a, b = quarter_bounds(y, q)
    return rng.choice(["last quarter", "in the previous quarter"]), a, b
def k_last_n_days(ref, rng, ood):
    n = rng.choice([10, 21, 45] if ood else [7, 14, 30, 60, 90])
    return rng.choice(["in the last %d days", "over the past %d days", "within the last %d days"]) % n, ref - timedelta(days=n), ref
def k_last_n_months(ref, rng, ood):
    n = rng.choice([4, 5] if ood else [2, 3, 6])
    return rng.choice(["in the last %d months", "over the past %d months"]) % n, add_months(ref, -n), ref
def k_since(ref, rng, ood):
    d = rand_past_date(ref, rng)
    w = rng.choice(["since", "from", "starting", "since", "from"]); txt = render_date(d, ref, rng)
    if w == "starting": return "starting %s" % txt, d, None
    if rng.random() < 0.2: return "%s %s onwards" % ("from", txt), d, None
    return "%s %s" % (w, txt), d, None
def k_after(ref, rng, ood):
    d = rand_past_date(ref, rng, 300)
    return rng.choice(["after %s", "received after %s", "later than %s"]) % render_date(d, ref, rng), d + timedelta(days=1), None
def k_until(ref, rng, ood):
    d = rand_past_date(ref, rng, 300)
    return rng.choice(["until %s", "up to %s", "through %s", "up until %s"]) % render_date(d, ref, rng), None, d
def k_before(ref, rng, ood):
    d = rand_past_date(ref, rng, 300)
    return rng.choice(["before %s", "earlier than %s", "prior to %s"]) % render_date(d, ref, rng), None, d - timedelta(days=1)
def k_on(ref, rng, ood):
    d = rand_past_date(ref, rng, 300)
    return rng.choice(["on %s", "dated %s", "received on %s", "submitted on %s"]) % render_date(d, ref, rng), d, d
def k_between(ref, rng, ood):
    a = rand_past_date(ref, rng, 420); b = a + timedelta(days=rng.randint(3, 120))
    if b > ref + timedelta(days=30): b = ref
    if b <= a: b = a + timedelta(days=5)
    ta, tb = render_date(a, ref, rng), render_date(b, ref, rng)
    if rng.random() < 0.15: ta = tb = None
    if ta is None:
        ta, tb = a.isoformat(), b.isoformat()
    f = rng.choice(["between %s and %s", "from %s to %s", "%s to %s", "from %s through %s", "between %s and %s"])
    return f % (ta, tb), a, b
def k_month(ref, rng, ood):
    a = add_months(ref.replace(day=1), -rng.randint(0, 17))
    return month_phrase(a.year, a.month, ref, rng), a, month_end(a.year, a.month)
def k_month_range(ref, rng, ood):
    a = add_months(ref.replace(day=1), -rng.randint(2, 15)); b = add_months(a, rng.randint(1, 3))
    if b > ref.replace(day=1): b = ref.replace(day=1)
    if b <= a: b = add_months(a, 1)
    if a.year == b.year and recent_year(a.month, 1, ref) == a.year and recent_year(b.month, 1, ref) == b.year and rng.random() < 0.5:
        t = "from %s to %s" % (MONTHS[a.month - 1], MONTHS[b.month - 1])
    elif a.year == b.year:
        t = "from %s to %s %d" % (MONTHS[a.month - 1], MONTHS[b.month - 1], a.year)
    else:
        t = "from %s %d to %s %d" % (MONTHS[a.month - 1], a.year, MONTHS[b.month - 1], b.year)
    return t, a, month_end(b.year, b.month)
def k_quarter(ref, rng, ood):
    q = rng.randint(1, 4); y = ref.year
    while quarter_bounds(y, q)[0] > ref: y -= 1
    if rng.random() < 0.3: y -= 1
    a, b = quarter_bounds(y, q)
    recov = quarter_bounds(ref.year if quarter_bounds(ref.year, q)[0] <= ref else ref.year - 1, q)[0].year == y
    if ood:
        name = ["first", "second", "third", "fourth"][q - 1] + " quarter of %d" % y
        return rng.choice(["in the %s", "during the %s"]) % name, a, b
    if recov and rng.random() < 0.5:
        return rng.choice(["Q%d", "in Q%d", "during Q%d"]) % q, a, b
    return rng.choice(["Q%d %d", "in Q%d %d", "during Q%d of %d"]) % (q, y), a, b
def k_year(ref, rng, ood):
    y = ref.year - rng.randint(0, 2)
    return rng.choice(["in %d", "during %d", "from %d"]) % y, date(y, 1, 1), date(y, 12, 31)

KINDS = [  # (name, fn, weight)
    ("none", k_none, 9), ("today", k_today, 2), ("yesterday", k_yesterday, 2), ("this_week", k_this_week, 5),
    ("last_week", k_last_week, 4), ("this_month", k_this_month, 5), ("last_month", k_last_month, 7),
    ("this_year", k_this_year, 4), ("last_year", k_last_year, 3), ("this_quarter", k_this_quarter, 3),
    ("last_quarter", k_last_quarter, 3), ("last_n_days", k_last_n_days, 5), ("last_n_months", k_last_n_months, 3),
    ("since", k_since, 9), ("after", k_after, 3), ("until", k_until, 3), ("before", k_before, 3),
    ("on", k_on, 4), ("between", k_between, 8), ("month", k_month, 6), ("month_range", k_month_range, 3),
    ("quarter", k_quarter, 6), ("year", k_year, 3),
]
OOD_KINDS = {"last_n_days", "last_n_months", "quarter"}  # have a held-out phrasing


def parish_text(p, rng):
    if p.startswith("St. "):
        n = p[4:]
        f = rng.choice(["St. %s", "St. %s", "St %s", "Saint %s", "st. %s", "st %s", "ST. %s"])
        r = f % (n.lower() if f.startswith(("st", "ST")) and rng.random() < 0.3 else n)
        if f.startswith("ST."): r = "ST. " + n.upper()
    else:
        r = rng.choice([p, p, p, p.lower(), p.upper()]) if rng.random() < 0.9 else p
    if rng.random() < 0.08: r += " parish"
    return r

def make_ref(rng):
    if rng.random() < 0.25: return date(2026, 12, 5)
    return date(2025, 6, 1) + timedelta(days=rng.randint(0, 760))

def build_example(rng, ood):
    ref = make_ref(rng)
    parish = rng.choice(PARISHES); status = rng.choice(STATUSES)
    names, fns, ws = zip(*KINDS)
    kind_i = rng.choices(range(len(KINDS)), weights=ws)[0]
    if ood and rng.random() < 0.3:
        kind_i = names.index(rng.choice(sorted(OOD_KINDS)))
    kind, fn = names[kind_i], fns[kind_i]
    use_ood_phrase = ood and kind in OOD_KINDS
    dphrase, dfrom, dto = fn(ref, rng, use_ood_phrase)
    use_ood_frame = ood and (rng.random() < 0.6 or not use_ood_phrase and rng.random() < 0.5)
    if use_ood_frame or (ood and use_ood_phrase):
        use_ood_frame = use_ood_frame or rng.random() < 0.3
    frame = rng.choice(HELD_OUT_FRAMES if use_ood_frame else FRAMES)
    noun = rng.choice(NOUNS + (HELD_OUT_NOUNS if use_ood_frame else []))
    ood_status = use_ood_frame and status != "any" and rng.random() < 0.4
    A = Z = ""
    if status == "any":
        if rng.random() < 0.5: Z = ", " + rng.choice(ANY_TAILS)
    else:
        pos, txt = rng.choice((HELD_OUT_STATUS_FORMS if ood_status else STATUS_FORMS)[status])
        if pos == "adj": A = txt + " "
        else: Z = " " + txt
    req = frame.format(A=A, N=noun, P=parish_text(parish, rng), D=dphrase, Z=Z)
    req = " ".join(req.split()).replace(" ,", ",").replace(": ,", ":").replace(", ,", ",").replace(" ?", "?").replace(",?", "?").replace(",,", ",")
    req = req.strip(" ,")
    if req.startswith(":"): req = req[1:].strip()
    if not use_ood_frame and rng.random() < 0.12: req = req[0].upper() + req[1:]
    is_ood = bool(use_ood_frame or use_ood_phrase or ood_status)
    return ref, req, {"parish": parish, "status": status, "date_from": iso(dfrom), "date_to": iso(dto)}, kind, is_ood


def render(ref, req, label):
    prompt = INSTR.format(ref=ref.isoformat()) + req
    completion = json.dumps(label)  # default separators, same key order the engine's json=1 mode emits
    prefix = "<|im_start|>user\n%s<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n" % prompt
    return {"messages": [{"role": "user", "content": prompt}, {"role": "assistant", "content": completion}],
            "prompt_text": prefix, "completion_text": completion + "<|im_end|>", "text": prefix + completion + "<|im_end|>"}

def gen_split(rng, n, ood_frac, seen, bad_requests=None):
    rows = []
    tries = 0
    while len(rows) < n:
        tries += 1
        assert tries < n * 200, "could not generate enough unique examples"
        ref, req, label, kind, is_ood = build_example(rng, ood=(rng.random() < ood_frac))
        key = (ref.isoformat(), req)
        if key in seen: continue
        if ood_frac == 0 and is_ood: continue
        seen.add(key)
        r = render(ref, req, label)
        r["meta"] = {"ref_date": ref.isoformat(), "request": req, "label": label, "date_kind": kind, "heldout_style": is_ood}
        rows.append(r)
    return rows

def write(path, rows, split):
    with open(path, "w") as f:
        for i, r in enumerate(rows):
            r = {"id": "%s%04d" % (split[:2], i), "split": split, **r}
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

def gb22_compat():
    """The 10 hand-written GB-22 cases (scripts/test_json.py), with its tolerant accepted-value sets.
    Evaluated separately; reference date is the GB-22 fixed 2026-12-05."""
    N = None
    C = [
     ("j01", "applications from St. Catherine last month still pending", {"parish": ["St. Catherine"], "status": ["pending"], "date_from": ["2026-11-01"], "date_to": ["2026-11-30"]}),
     ("j02", "approved applications in Kingston since 1 October 2026", {"parish": ["Kingston"], "status": ["approved"], "date_from": ["2026-10-01"], "date_to": [N, "2026-12-05"]}),
     ("j03", "rejected requests from Manchester between 2026-09-01 and 2026-09-30", {"parish": ["Manchester"], "status": ["rejected"], "date_from": ["2026-09-01"], "date_to": ["2026-09-30"]}),
     ("j04", "all pending files in St. James", {"parish": ["St. James"], "status": ["pending"], "date_from": [N], "date_to": [N]}),
     ("j05", "approved applications from Portland this year", {"parish": ["Portland"], "status": ["approved"], "date_from": ["2026-01-01"], "date_to": [N, "2026-12-05", "2026-12-31"]}),
     ("j06", "anything from Westmoreland submitted in August 2026, any status", {"parish": ["Westmoreland"], "status": ["any"], "date_from": ["2026-08-01"], "date_to": ["2026-08-31"]}),
     ("j07", "pending applications from St. Ann received after 15 November 2026", {"parish": ["St. Ann"], "status": ["pending"], "date_from": ["2026-11-15", "2026-11-16"], "date_to": [N, "2026-12-05"]}),
     ("j08", "rejected applications in Clarendon from January to March 2026", {"parish": ["Clarendon"], "status": ["rejected"], "date_from": ["2026-01-01"], "date_to": ["2026-03-31"]}),
     ("j09", "approved ones for St. Elizabeth on 2 December 2026", {"parish": ["St. Elizabeth"], "status": ["approved"], "date_from": ["2026-12-02"], "date_to": ["2026-12-02"]}),
     ("j10", "all applications in Hanover, any status, any date", {"parish": ["Hanover"], "status": ["any"], "date_from": [N], "date_to": [N]}),
    ]
    rows = []
    for cid, req, acc in C:
        prompt = INSTR.format(ref="2026-12-05") + req
        prefix = "<|im_start|>user\n%s<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n" % prompt
        rows.append({"id": cid, "split": "gb22", "messages": [{"role": "user", "content": prompt}], "prompt_text": prefix,
                     "meta": {"ref_date": "2026-12-05", "request": req, "accepted": acc, "date_kind": "gb22", "heldout_style": False}})
    return rows

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data"); ap.add_argument("--seed", type=int, default=20261207)
    ap.add_argument("--n-train", type=int, default=1500); ap.add_argument("--n-val", type=int, default=200)
    ap.add_argument("--n-test", type=int, default=200)
    a = ap.parse_args()
    import os; os.makedirs(a.out, exist_ok=True)
    rng = random.Random(a.seed)
    seen = set()
    test = gen_split(rng, a.n_test, 0.45, seen)            # includes held-out frames / phrasings
    test_reqs = {(r["meta"]["ref_date"], r["meta"]["request"]) for r in test}
    train = gen_split(rng, a.n_train, 0.0, seen)           # never uses held-out styles
    val = gen_split(rng, a.n_val, 0.0, seen)
    write(os.path.join(a.out, "train.jsonl"), train, "train")
    write(os.path.join(a.out, "val.jsonl"), val, "val")
    write(os.path.join(a.out, "test.jsonl"), test, "test")
    comp = gb22_compat()
    with open(os.path.join(a.out, "gb22_compat.jsonl"), "w") as f:
        for r in comp: f.write(json.dumps(r, ensure_ascii=False) + "\n")
    # stats
    from collections import Counter
    stats = {"seed": a.seed, "splits": {}}
    for name, rows in (("train", train), ("val", val), ("test", test)):
        m = [r["meta"] for r in rows]
        stats["splits"][name] = {
            "n": len(rows),
            "parish": dict(Counter(x["label"]["parish"] for x in m)),
            "status": dict(Counter(x["label"]["status"] for x in m)),
            "date_kind": dict(sorted(Counter(x["date_kind"] for x in m).items())),
            "null_date_from": sum(x["label"]["date_from"] is None for x in m),
            "null_date_to": sum(x["label"]["date_to"] is None for x in m),
            "heldout_style": sum(x["heldout_style"] for x in m),
            "ref_dates_distinct": len({x["ref_date"] for x in m}),
            "ref_2026-12-05": sum(x["ref_date"] == "2026-12-05" for x in m),
        }
    keys = lambda rows: {(r["meta"]["ref_date"], r["meta"]["request"]) for r in rows}
    stats["overlap_train_test"] = len(keys(train) & keys(test)); stats["overlap_train_val"] = len(keys(train) & keys(val))
    stats["overlap_val_test"] = len(keys(val) & keys(test))
    stats["request_text_overlap_train_test"] = len({r["meta"]["request"] for r in train} & {r["meta"]["request"] for r in test})
    stats["sha256"] = {n: hashlib.sha256(open(os.path.join(a.out, n + ".jsonl"), "rb").read()).hexdigest()[:16] for n in ("train", "val", "test", "gb22_compat")}
    json.dump(stats, open(os.path.join(a.out, "stats.json"), "w"), indent=1)
    print(json.dumps(stats, indent=1))

if __name__ == "__main__":
    main()
