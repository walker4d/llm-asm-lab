#!/usr/bin/env python3
"""Small latency probe for llm-asm-api (stdlib only). Prints and writes JSON.
    python3 api/bench_latency.py --base-url http://127.0.0.1:8099 --reps 5 --out api/results/native_latency.json
Made-up prompts only. Numbers depend heavily on host load (this records the 1-minute load average)."""
import argparse, json, os, statistics, time, urllib.request

def post(base, body, stream=False):
    req = urllib.request.Request(base + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    t0 = time.time()
    r = urllib.request.urlopen(req, timeout=3600)
    if not stream:
        d = json.load(r)
        return d, (time.time() - t0) * 1000, None
    first = None
    usage = None
    for line in r:
        if line.startswith(b"data: {"):
            ev = json.loads(line[6:])
            ch = ev.get("choices") or []
            if ch and ch[0]["delta"].get("content") and first is None:
                first = (time.time() - t0) * 1000
            if ev.get("usage"): usage = ev["usage"]
    return {"usage": usage}, (time.time() - t0) * 1000, first

def stats(xs):
    xs = [x for x in xs if x is not None]
    return {"n": len(xs), "median": round(statistics.median(xs), 1), "min": round(min(xs), 1), "max": round(max(xs), 1)} if xs else None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8080")
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--out")
    a = ap.parse_args()
    B = a.base_url
    health = json.load(urllib.request.urlopen(B + "/health"))
    sysm = "Today is 2026-12-07. Convert the request into a JSON search filter. Reply with JSON only."
    cases = {
        "chat_short (max_tokens 48)": dict(messages=[{"role": "user", "content": "What is the capital of Jamaica?"}], max_tokens=48),
        "json_filter (json_object)": dict(messages=[{"role": "system", "content": sysm}, {"role": "user", "content": "pending applications in Kingston since 1 October 2026"}],
                                          max_tokens=100, response_format={"type": "json_object"}),
        "chat_copy_spec (spec)": dict(messages=[{"role": "user", "content": "Repeat exactly twice: The clinic opens at 9 AM on Monday."}], max_tokens=48, spec=True),
        "chat_copy_nospec": dict(messages=[{"role": "user", "content": "Repeat exactly twice: The clinic opens at 9 AM on Monday."}], max_tokens=48),
    }
    out = {"backend": health["backend"], "model": health["model"], "load_avg_1m_start": os.getloadavg()[0],
           "reps": a.reps, "cases": {}}
    for name, body in cases.items():
        rows = []
        for _ in range(a.reps):
            d, ms, _f = post(B, body)
            tm = d["timings"]
            rows.append({"wall_ms": ms, "prefill_ms": tm["prefill_ms"], "decode_tok_s": tm["decode_tok_s"],
                         "ttft_ms": tm["ttft_ms"], "toks": d["usage"]["completion_tokens"]})
        out["cases"][name] = {k: stats([r[k] for r in rows]) for k in ("wall_ms", "prefill_ms", "decode_tok_s", "ttft_ms", "toks")}
    firsts, walls = [], []
    for _ in range(a.reps):
        d, ms, f = post(B, dict(cases["chat_short (max_tokens 48)"], stream=True, stream_options={"include_usage": True}), stream=True)
        firsts.append(f); walls.append(ms)
    out["cases"]["stream_first_chunk_ms"] = {"first_content_chunk_ms": stats(firsts), "wall_ms": stats(walls)}
    out["load_avg_1m_end"] = os.getloadavg()[0]
    print(json.dumps(out, indent=1))
    if a.out:
        json.dump(out, open(a.out, "w"), indent=1)

if __name__ == "__main__":
    main()
