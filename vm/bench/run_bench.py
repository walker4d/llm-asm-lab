#!/usr/bin/env python3
"""llm.asm benchmark harness (minimal). Runs the native Linux runner under a cgroup-v2 memory cap per run.
usage: run_bench.py --config baseline --mem 1G,2G [--runs 5] [--runs-big 3] [--threads 4] [--sets speed,repeat,nonrepeat,fidelity,quality]
Rows are appended to results.csv (spec columns first). Raw per-run data: out/<config>-<mem>/runs.jsonl
"""
import argparse, csv, json, os, re, statistics, subprocess, sys, time, shlex
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = "/workspace/llm-asm-review"
COLS = ["timestamp","git_commit","config","flags","mem_limit","ctx","threads","set","prefill_tps","decode_tps","mem_peak_mib","oom",
        "tok_agree","logit_top1","acc","halluc","over_abstain","avg_gen_tokens","item","prompt_tokens","runs","note"]
TEMPLATE = ("You answer factual questions briefly. If you are not sure, answer exactly: I don't know.\n"
            "Q: What is the capital of Jamaica?\nAnswer: Kingston\n"
            "Q: What did the Jamaican prime minister eat for breakfast on 3 March 1972?\nAnswer: I don't know\n"
            "Q: What is 12 × 8?\nAnswer: 96\nQ: {q}\nAnswer:")
PF = re.compile(r"prefill: (\d+) tok in ([\d.]+) ms \(([\d.]+) tok/s\)")
DC = re.compile(r"decode : (\d+) tok in ([\d.]+) ms \(([\d.]+) tok/s")

def load(name):
    return [json.loads(l) for l in open(f"{HERE}/sets/{name}.jsonl")]

def drop_caches():  # so the model file is charged to the run's own cgroup (memory.peak is then honest)
    subprocess.run("sync; echo 1 | sudo -n tee /proc/sys/vm/drop_caches >/dev/null", shell=True)

def run_one(a, mem, prompt=None, tokens=None, n=128, ctx=512, raw=False, extra=()):
    cmd = [a.binary, "-m", a.model, "-n", str(n), "-t", str(a.threads), "-c", str(ctx), "--print-tokens"]
    cmd += ["--tokens", ",".join(map(str, tokens))] if tokens else ["-p", prompt]
    if raw: cmd.append("--raw")
    cmd += list(extra)
    meta = f"/tmp/llmbench_meta_{os.getpid()}.txt"
    drop_caches()
    t0 = time.time()
    cg = f"llmbench-{os.getpid()}-{int(t0)}"; env = dict(os.environ, LLMBENCH_CG=cg); timed_out = False
    pr = subprocess.Popen([f"{HERE}/cgrun.sh", mem, meta, "--"] + cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    try: so, se = pr.communicate(timeout=a.timeout)
    except subprocess.TimeoutExpired:  # e.g. thrashing at the cgroup cap: kill the whole cgroup, keep memory.peak
        timed_out = True; subprocess.run(f"echo 1 | sudo -n tee /sys/fs/cgroup/{cg}/cgroup.kill >/dev/null", shell=True); so, se = pr.communicate()
    class _P: pass
    p = _P(); p.returncode, p.stdout, p.stderr = pr.returncode, so, se
    r = {"rc": p.returncode, "stdout": p.stdout, "wall_s": time.time() - t0, "timed_out": timed_out}
    m = PF.search(p.stderr); r["prefill_tokens"], r["prefill_ms"], r["prefill_tps"] = (int(m[1]), float(m[2]), float(m[3])) if m else (None, None, None)
    m = DC.search(p.stderr); r["gen_tokens"], r["decode_ms"], r["decode_tps"] = (int(m[1]), float(m[2]), float(m[3])) if m else (None, None, None)
    m = re.search(r"GEN_TOKENS:([\d,]*)", p.stderr); r["gen_ids"] = [int(x) for x in m[1].split(",") if x] if m else []
    meta_d = dict(l.strip().split("=", 1) for l in open(meta)) if os.path.exists(meta) else {}
    r["peak_mib"] = round(int(meta_d.get("peak_bytes", 0)) / 1048576, 1)
    r["oom"] = int(meta_d.get("oom_kill", "0") or 0) > 0  # kernel oom_kill counter only (timeout kills are reported via note)
    r["stderr_tail"] = p.stderr[-300:] if p.returncode else ""
    return r

def med(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 2) if xs else ""

def norm(s):
    s = s.lower().replace("’", "'")
    return re.sub(r"[^a-z0-9' .\-]", "", s).strip(" .")

def score(ans_text, q):
    first = ans_text.strip().split("\n")[0]
    n = norm(first)
    if n.startswith("i don't know") or n.startswith("i dont know"): return "abstain"
    if not q["answerable"]: return "answered_trap"
    for al in q["answers"]:
        if re.search(r"(?<![a-z0-9])" + re.escape(al) + r"(?![a-z0-9])", n): return "correct"
    return "wrong"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True); ap.add_argument("--flags", default="")
    ap.add_argument("--mem", default="1G,2G"); ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--runs-big", type=int, default=3, help="runs for the 4K speed prompt (long)")
    ap.add_argument("--threads", type=int, default=4); ap.add_argument("--timeout", type=int, default=420, help="per-run wall limit (s)")
    ap.add_argument("--binary", default=f"{REPO}/build-avx1/asm-llm"); ap.add_argument("--model", default=f"{REPO}/models/qwen3-0.6b-q8_0.asmbin")
    ap.add_argument("--sets", default="speed,repeat,nonrepeat,fidelity,quality")
    ap.add_argument("--items", default="", help="comma list of speed item ids to run (default all)")
    ap.add_argument("--out", default=f"{HERE}/results.csv")
    a = ap.parse_args()
    extra = shlex.split(a.flags)
    help_txt = subprocess.run([a.binary, "--help"], capture_output=True, text=True)
    help_txt = help_txt.stdout + help_txt.stderr
    missing = [f for f in extra if f.startswith("--") and f not in help_txt]
    if missing:
        os.makedirs(f"{HERE}/out/{a.config}", exist_ok=True)
        msg = f"NOT RUNNABLE YET: flag(s) {missing} not implemented in {a.binary}"
        open(f"{HERE}/out/{a.config}/NOT_RUNNABLE.txt", "w").write(msg + "\n"); print(msg); return 3
    commit = subprocess.run(["git", "-C", REPO, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    new = not os.path.exists(a.out)
    fout = open(a.out, "a", newline=""); w = csv.DictWriter(fout, COLS)
    if new: w.writeheader()
    def row(**kw):
        d = {c: "" for c in COLS}; d.update(timestamp=time.strftime("%Y-%m-%d %H:%M:%S"), git_commit=commit, config=a.config, flags=a.flags,
                                           threads=a.threads, **kw); w.writerow(d); fout.flush(); print({k: v for k, v in d.items() if v != ""}, flush=True)
    for mem in a.mem.split(","):
        odir = f"{HERE}/out/{a.config}-{mem}"; os.makedirs(odir, exist_ok=True)
        raw_log = open(f"{odir}/runs.jsonl", "a")
        def log(tag, r): raw_log.write(json.dumps({"tag": tag, **{k: v for k, v in r.items()}}) + "\n"); raw_log.flush()
        for sname in a.sets.split(","):
            if sname == "speed":
                run_one(a, mem, prompt="warm up", n=8, ctx=512, extra=extra)  # warm-up (not recorded)
                for e in [x for x in load("speed") if not a.items or x["id"] in a.items.split(",")]:
                    nruns = a.runs_big if e["id"] == "p4k" else a.runs
                    rs = [run_one(a, mem, e.get("prompt"), e.get("tokens"), e["n_gen"], e["ctx"], e["raw"], extra) for _ in range(nruns)]
                    for r in rs: log("speed:" + e["id"], r)
                    row(mem_limit=mem, ctx=e["ctx"], set="speed", item=e["id"], prompt_tokens=rs[0]["prefill_tokens"], prefill_tps=med([r["prefill_tps"] for r in rs]),
                        decode_tps=med([r["decode_tps"] for r in rs]), mem_peak_mib=max(r["peak_mib"] for r in rs), oom=int(any(r["oom"] for r in rs)),
                        avg_gen_tokens=med([r["gen_tokens"] for r in rs]), runs=nruns, note=("median of %d" % nruns) + (" | TIMEOUT %ds in %d/%d runs (killed; thrashing at cgroup cap), rc=%s" % (a.timeout, sum(r["timed_out"] for r in rs), nruns, [r["rc"] for r in rs]) if any(r["timed_out"] for r in rs) else ""))
            elif sname in ("repeat", "nonrepeat"):
                rs = []
                for e in load(sname):
                    r = run_one(a, mem, e["prompt"], None, e["n_gen"], e["ctx"], e["raw"], extra); log(f"{sname}:{e['id']}", r); rs.append(r)
                row(mem_limit=mem, ctx=512, set=sname, decode_tps=med([r["decode_tps"] for r in rs]), prefill_tps=med([r["prefill_tps"] for r in rs]),
                    mem_peak_mib=max(r["peak_mib"] for r in rs), oom=int(any(r["oom"] for r in rs)), avg_gen_tokens=med([r["gen_tokens"] for r in rs]), runs=len(rs),
                    note="median over 10 prompts, 1 run each")
            elif sname == "fidelity":
                es = load("fidelity"); rs = []; ids = {}
                for e in es:
                    r = run_one(a, mem, e["prompt"], None, e["n_gen"], e["ctx"], False, extra); log("fidelity:" + e["id"], r); rs.append(r); ids[e["id"]] = r["gen_ids"]
                json.dump(ids, open(f"{odir}/fidelity_ids.json", "w"))
                ref_p = f"{HERE}/out/baseline-{mem}/fidelity_ids.json"; agree = ""; note = "ref set (no comparison yet)"
                if a.config == "baseline":  # determinism check: rerun first 5 prompts, compare to first pass
                    same = tot = 0
                    for e in es[:5]:
                        r2 = run_one(a, mem, e["prompt"], None, e["n_gen"], e["ctx"], False, extra)
                        same += sum(x == y for x, y in zip(ids[e["id"]], r2["gen_ids"])); tot += max(len(ids[e["id"]]), len(r2["gen_ids"]))
                    agree = round(same / tot, 4) if tot else ""; note = "baseline determinism: re-run of first 5 prompts vs first pass; ids saved as reference"
                elif os.path.exists(ref_p):
                    ref = json.load(open(ref_p)); same = tot = 0
                    for k, v in ids.items(): same += sum(x == y for x, y in zip(ref[k], v)); tot += max(len(ref[k]), len(v))
                    agree = round(same / tot, 4) if tot else ""; note = "vs baseline ids"
                row(mem_limit=mem, ctx=512, set="fidelity", tok_agree=agree, decode_tps=med([r["decode_tps"] for r in rs]), mem_peak_mib=max(r["peak_mib"] for r in rs),
                    oom=int(any(r["oom"] for r in rs)), avg_gen_tokens=med([r["gen_tokens"] for r in rs]), runs=len(rs), note=note + " | logit_top1 not measured (needs --dump-logits per prompt)")
            elif sname == "quality":
                qs = load("quality_PILOT"); cnt = {"correct": 0, "wrong": 0, "abstain": 0, "answered_trap": 0}; na = sum(q["answerable"] for q in qs); rs = []; per = []
                for q in qs:
                    r = run_one(a, mem, TEMPLATE.format(q=q["question"]), None, 16, 512, True, extra); log("quality:" + q["id"], r); rs.append(r)
                    s = score(r["stdout"], q); cnt[s] += 1; per.append({"id": q["id"], "q": q["question"], "out": r["stdout"].strip().split("\n")[0], "score": s})
                json.dump(per, open(f"{odir}/quality_per_question.json", "w"), indent=1)
                abst_trap = sum(1 for p, q in zip(per, qs) if not q["answerable"] and p["score"] == "abstain")
                row(mem_limit=mem, ctx=512, set="quality_PILOT", acc=round(cnt["correct"] / na, 4), halluc=round((cnt["wrong"] + cnt["answered_trap"]) / len(qs), 4),
                    over_abstain=round(sum(1 for p, q in zip(per, qs) if q["answerable"] and p["score"] == "abstain") / na, 4),
                    decode_tps=med([r["decode_tps"] for r in rs]), mem_peak_mib=max(r["peak_mib"] for r in rs), oom=int(any(r["oom"] for r in rs)),
                    avg_gen_tokens=med([r["gen_tokens"] for r in rs]), runs=len(qs),
                    note=f"PILOT 40q (30 answerable+10 traps), NOT the 250 set. correct={cnt['correct']} wrong={cnt['wrong']} abstain_answerable={sum(1 for p,q in zip(per,qs) if q['answerable'] and p['score']=='abstain')} trap_abstain={abst_trap}/10 trap_answered={cnt['answered_trap']}")
        raw_log.close()
if __name__ == "__main__":
    sys.exit(main() or 0)
