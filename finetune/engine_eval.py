#!/usr/bin/env python3
"""Run the filter-JSON test on the llm.asm engine and score it the same way the notebook does.

Two ways to run the engine (both need the GB-22 build that has the json=1 mode, i.e. the walker4d/llm-asm-lab tree):
  --native BIN   Linux CLI  : BIN -m MODEL -p PROMPT -n 80 -t T [--json]          (fast, real CPU, AVX2)
  --kernel ELF   QEMU + the bare-metal kernel, json=1 on the kernel command line  (the real OS; TCG is slow on a PC without KVM)
Examples:
  python3 engine_eval.py --model models/qwen3-1.7b-filterjson-q8_0.asmbin --native build-native/asm-llm --split gb22 --json 1
  python3 engine_eval.py --model M.asmbin --kernel build/asm-llm-os.elf --mem 3G --split test --limit 20 --json 1
Never uses -accel kvm unless you pass --accel kvm yourself (do not on the Grok Bot box: it oopses the kernel).
"""
import argparse, json, os, re, subprocess, sys, time

KEYS = ["parish", "status", "date_from", "date_to"]
GEN = re.compile(r"PROMPT_TOKENS:[\d,]*\n(.*?)\nGEN_TOKENS:([\d,]*)", re.S)
DC = re.compile(r"decode : (\d+) tok in ([\d.]+) ms \(([\d.]+) tok/s")

def parse_json(text):
    t = text.split("\n[cut at max_tokens")[0].strip()
    strict = lenient = None
    try:
        o = json.loads(t)
        if isinstance(o, dict): strict = lenient = o
    except Exception:
        m = re.search(r"\{.*?\}", t, re.S)
        if m:
            try:
                o = json.loads(m.group(0))
                if isinstance(o, dict): lenient = o
            except Exception: pass
    return t, strict, lenient

def run_native(args, prompt):
    cmd = [args.native, "-m", args.model, "-p", prompt, "-n", str(args.max_tokens), "-t", str(args.threads)]
    if args.json: cmd.append("--json")
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=args.timeout)
    m = DC.search(p.stderr)
    return p.stdout.strip(), (float(m[3]) if m else None), p.returncode == 0

def run_qemu(args, prompt):
    log = "/tmp/engine_eval_%d.log" % os.getpid()
    if os.path.exists(log): os.remove(log)
    app = 'prompt="%s" max_tokens=%d ctx=1024 think=0 shutdown=1 print_tokens=1 raw=0 router=0 json=%d' % (prompt, args.max_tokens, args.json)
    cmd = ["qemu-system-x86_64", "-accel", args.accel, "-cpu", "Nehalem", "-m", args.mem, "-smp", str(args.smp),
           "-kernel", args.kernel, "-initrd", args.model, "-append", app, "-display", "none", "-no-reboot",
           "-serial", "file:" + log, "-monitor", "none", "-device", "isa-debug-exit,iobase=0x501,iosize=0x02"]
    subprocess.run(["timeout", str(args.timeout)] + cmd, capture_output=True)
    s = open(log, errors="replace").read().replace("\r", "") if os.path.exists(log) else ""
    m = GEN.search(s); d = DC.search(s)
    return (m[1] if m else ""), (float(d[3]) if d else None), bool(m)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True, help=".asmbin to test")
    ap.add_argument("--native"); ap.add_argument("--kernel")
    ap.add_argument("--data", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
    ap.add_argument("--split", default="gb22", choices=["gb22", "test", "val"], help="gb22 = the 10 GB-22 cases (tolerant); test = held-out split")
    ap.add_argument("--limit", type=int, default=0); ap.add_argument("--json", type=int, default=1, choices=[0, 1])
    ap.add_argument("--max-tokens", type=int, default=80); ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--mem", default="3G"); ap.add_argument("--smp", type=int, default=2); ap.add_argument("--accel", default="tcg,thread=multi")
    ap.add_argument("--timeout", type=int, default=1800); ap.add_argument("--out", default="")
    args = ap.parse_args()
    assert bool(args.native) != bool(args.kernel), "give exactly one of --native / --kernel"
    rows = [json.loads(l) for l in open(os.path.join(args.data, ("gb22_compat" if args.split == "gb22" else args.split) + ".jsonl"))]
    if args.limit: rows = rows[:args.limit]
    run = run_native if args.native else run_qemu
    tot = ok_f = strict_n = all4 = 0
    outf = open(args.out, "a") if args.out else None
    for r in rows:
        prompt = r["messages"][0]["content"]; meta = r["meta"]
        t0 = time.time(); text, tps, ok = run(args, prompt)
        t, strict, lenient = parse_json(text)
        fields = {}
        for k in KEYS:
            got = lenient.get(k, "MISSING") if lenient is not None else "MISSING"
            fields[k] = (got in meta["accepted"][k]) if "accepted" in meta else (got == meta["label"][k])
        n = sum(fields.values()); tot += 4; ok_f += n; strict_n += strict is not None; all4 += n == 4
        row = {"id": r["id"], "request": meta["request"], "json": args.json, "text": t, "strict_valid_json": strict is not None,
               "n_fields_correct": n, "fields": fields, "decode_tps": tps, "wall_s": round(time.time() - t0, 1),
               "label": "valid" if ok else "invalid"}
        if outf: outf.write(json.dumps(row) + "\n"); outf.flush()
        print("%s %d/4 strict=%s tps=%s  %s" % (r["id"], n, strict is not None, tps, t[:110].replace("\n", " ")), flush=True)
    print("\nSUMMARY model=%s json=%d split=%s n=%d: fields %d/%d (%.1f%%), all-4 %d/%d, strict JSON %d/%d" % (
        os.path.basename(args.model), args.json, args.split, len(rows), ok_f, tot, 100 * ok_f / max(tot, 1), all4, len(rows), strict_n, len(rows)))

if __name__ == "__main__":
    main()
