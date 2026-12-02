#!/usr/bin/env python3
"""Bio-flag benchmark for the SSE2 mini OS under QEMU/KVM (environment: QEMU/KVM mini OS only).
One VM boot per prompt (batch mode, shutdown=1). Kernel options go in the -append string.
usage: bio_bench.py <config> <kernel.elf> <sets comma list> [key=val ...] [--runs N] [--mem]
  sets: dev,test,repeat,nonrepeat,speed     flags e.g. sparse=0.25 reflex=1.5 sentinel=1 signal=1 sleep=1
Raw per-prompt data -> bio/runs_<config>.jsonl ; summary rows appended to bio_results.csv
"""
import csv, json, os, re, statistics, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from run_bench import TEMPLATE, score  # same prompt template + scorer as the native baseline
MODEL = "/workspace/llm-asm-review/models/qwen3-0.6b-q8_0.asmbin"
CPU, SMP, RAM = "Nehalem", 4, "1G"
PF = re.compile(r"prefill: (\d+) tok in ([\d.]+) ms \(([\d.]+) tok/s\)")
DC = re.compile(r"decode : (\d+) tok in ([\d.]+) ms \(([\d.]+) tok/s")
BIO = re.compile(r"\[bio\] (sparse_groups=.*)")
COLS = ["timestamp","env","config","flags","kernel","set","n","acc","halluc","trap_refusal","over_abstain","prefill_tps","decode_tps",
        "mem_peak_mib","avg_gen_tokens","tok_identical_vs_ref","counters","note"]

def load(name): return [json.loads(l) for l in open(f"{HERE}/sets/{name}.jsonl")]

def run_vm(kernel, prompt, n, ctx, raw, flags, measure_mem=False):
    log = f"/tmp/biobench_{os.getpid()}.log"
    if os.path.exists(log): os.remove(log)
    app = f'prompt="{prompt}" max_tokens={n} ctx={ctx} think=0 shutdown=1 print_tokens=1 raw={1 if raw else 0}'
    for k, v in flags.items(): app += f" {k}={v}"
    assert len(app) < 1000, "kernel cmdline buffer is 1024 bytes"
    qemu = ["qemu-system-x86_64", "-enable-kvm", "-cpu", CPU, "-m", RAM, "-smp", str(SMP), "-kernel", kernel, "-initrd", MODEL,
            "-append", app, "-display", "none", "-no-reboot", "-serial", f"file:{log}", "-monitor", "none",
            "-device", "isa-debug-exit,iobase=0x501,iosize=0x02"]
    subprocess.run("sudo -n setfacl -m u:box:rw /dev/kvm", shell=True)
    meta = f"/tmp/biobench_meta_{os.getpid()}.txt"; peak = None
    t0 = time.time()
    if measure_mem:  # same method as the native baseline: drop caches, fresh cgroup v2, memory.peak (here: the QEMU process)
        subprocess.run("sync; echo 1 | sudo -n tee /proc/sys/vm/drop_caches >/dev/null", shell=True)
        subprocess.run([f"{HERE}/cgrun.sh", "3G", meta, "--", "timeout", "300"] + qemu, capture_output=True)
        d = dict(l.strip().split("=", 1) for l in open(meta)) if os.path.exists(meta) else {}
        peak = round(int(d.get("peak_bytes", 0)) / 1048576, 1)
    else:
        subprocess.run(["timeout", "300"] + qemu, capture_output=True)
    wall = time.time() - t0
    s = open(log, errors="replace").read().replace("\r", "")
    r = {"wall_s": round(wall, 2), "peak_mib": peak}
    m = PF.search(s); r["prefill_tps"] = float(m[3]) if m else None; r["prompt_tokens"] = int(m[1]) if m else None
    m = DC.search(s); r["decode_tps"] = float(m[3]) if m else None; r["gen_tokens"] = int(m[1]) if m else None
    m = re.search(r"GEN_TOKENS:([\d,]*)", s); r["gen_ids"] = [int(x) for x in m[1].split(",") if x] if m else None
    m = BIO.search(s); r["bio"] = dict(kv.split("=") for kv in m[1].split()) if m else {}
    r["sleep_line"] = "[bio] sleep pass" in s
    # generated text: after the PROMPT_TOKENS line, up to the GEN_TOKENS line
    m = re.search(r"PROMPT_TOKENS:[\d,]*\n(.*?)\nGEN_TOKENS:", s, re.S)
    r["text"] = m[1] if m else ""
    r["ok"] = r["decode_tps"] is not None or r["gen_tokens"] == 0 or "PROMPT_TOKENS" in s
    return r

def main():
    a = sys.argv[1:]
    config, kernel, sets = a[0], a[1], a[2].split(",")
    runs = 3; mem = False; flags = {}
    i = 3
    while i < len(a):
        if a[i] == "--runs": runs = int(a[i+1]); i += 2; continue
        if a[i] == "--mem": mem = True; i += 1; continue
        k, v = a[i].split("=", 1); flags[k] = v; i += 1
    fl = " ".join(f"{k}={v}" for k, v in flags.items())
    raw_log = open(f"{HERE}/bio/runs_{config}.jsonl", "a")
    new = not os.path.exists(f"{HERE}/bio_results.csv")
    fout = open(f"{HERE}/bio_results.csv", "a", newline=""); w = csv.DictWriter(fout, COLS)
    if new: w.writeheader()
    def row(**kw):
        d = {c: "" for c in COLS}; d.update(timestamp=time.strftime("%Y-%m-%d %H:%M:%S"), env=f"QEMU/KVM mini OS SSE2 kernel, -cpu {CPU} -smp {SMP} -m {RAM}",
                                             config=config, flags=fl, kernel=os.path.relpath(kernel, "/workspace"), **kw)
        w.writerow(d); fout.flush(); print({k: v for k, v in d.items() if v != "" and k not in ("env",)}, flush=True)
    def summ_counters(rs):
        keys = sorted({k for r in rs for k in r["bio"]})
        return " ".join(f"{k}={sum(int(r['bio'].get(k, 0)) for r in rs if k != 'first_margin_x100')}" for k in keys if k != "first_margin_x100")
    for sname in sets:
        if sname in ("dev", "test"):
            qs = load(f"heldout_{sname}"); cnt = {"correct": 0, "wrong": 0, "abstain": 0, "answered_trap": 0}; rs = []
            for q in qs:
                r = run_vm(kernel, TEMPLATE.format(q=q["question"]), 16, 512, True, flags)
                r["score"] = score(r["text"], q); r["id"] = q["id"]; cnt[r["score"]] += 1; rs.append(r)
                raw_log.write(json.dumps({"set": sname, **r}) + "\n"); raw_log.flush()
            na = sum(q["answerable"] for q in qs); nt = len(qs) - na
            trap_abst = sum(1 for r, q in zip(rs, qs) if not q["answerable"] and r["score"] == "abstain")
            row(set=f"heldout_{sname}", n=len(qs), acc=round(cnt["correct"] / na, 4), halluc=round((cnt["wrong"] + cnt["answered_trap"]) / len(qs), 4),
                trap_refusal=f"{trap_abst}/{nt}", over_abstain=round(sum(1 for r, q in zip(rs, qs) if q["answerable"] and r["score"] == "abstain") / na, 4),
                decode_tps=round(statistics.median([r["decode_tps"] for r in rs if r["decode_tps"]] or [0]), 2),
                avg_gen_tokens=round(statistics.mean([r["gen_tokens"] or 0 for r in rs]), 2), counters=summ_counters(rs),
                note=f"correct={cnt['correct']} wrong={cnt['wrong']} abstain={cnt['abstain']} answered_trap={cnt['answered_trap']}; 1 boot per question, max_tokens=16 raw=1")
        elif sname in ("repeat", "nonrepeat", "bio_stress"):
            rs = []
            for e in load(sname):
                r = run_vm(kernel, e["prompt"], e["n_gen"], e["ctx"], e["raw"], flags); r["id"] = e["id"]; rs.append(r)
                raw_log.write(json.dumps({"set": sname, **r}) + "\n"); raw_log.flush()
            row(set=sname, n=len(rs), decode_tps=round(statistics.median([r["decode_tps"] for r in rs if r["decode_tps"]] or [0]), 2),
                prefill_tps=round(statistics.median([r["prefill_tps"] for r in rs if r["prefill_tps"]] or [0]), 2),
                avg_gen_tokens=round(statistics.mean([r["gen_tokens"] or 0 for r in rs]), 2), counters=summ_counters(rs),
                note=f"prompts with sentinel warn_rep: {sum(1 for r in rs if int(r['bio'].get('warn_rep', 0)) > 0)}/{len(rs)}")
        elif sname == "speed":
            e = [x for x in load("speed") if x["id"] == "p128"][0]  # p1k/p4k prompts exceed the 1024-byte kernel cmdline
            run_vm(kernel, "warm up", 8, 512, False, flags)
            rs = []
            for _ in range(runs):
                r = run_vm(kernel, e["prompt"], e["n_gen"], e["ctx"], e["raw"], flags, measure_mem=mem); r["id"] = "p128"; rs.append(r)
                raw_log.write(json.dumps({"set": "speed", **r}) + "\n"); raw_log.flush()
            row(set="speed:p128", n=runs, prefill_tps=round(statistics.median([r["prefill_tps"] for r in rs]), 2),
                decode_tps=round(statistics.median([r["decode_tps"] for r in rs]), 2),
                mem_peak_mib=max(r["peak_mib"] for r in rs) if mem else "", avg_gen_tokens=statistics.median([r["gen_tokens"] for r in rs]),
                counters=summ_counters(rs), note=f"median of {runs}; decode tps list={[r['decode_tps'] for r in rs]}" + ("; mem = cgroup v2 memory.peak of the QEMU process (host side), caches dropped first" if mem else ""))
    raw_log.close()

if __name__ == "__main__":
    main()
