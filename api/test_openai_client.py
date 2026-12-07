#!/usr/bin/env python3
"""Integration tests for llm-asm-api using the official `openai` Python client.

    pip install openai
    python3 api/server.py --port 8099 &
    python3 api/test_openai_client.py --base-url http://127.0.0.1:8099/v1 --out api/results/native.jsonl

Each test writes one JSON line: label = valid (ran, assertions held) | invalid (ran, an assertion failed;
row is kept) | pending (not run). All prompts are made-up or public. Exit code 1 if any row is invalid.
"""
import argparse, json, sys, time, threading, traceback
from openai import OpenAI, BadRequestError

FILTER_SYS = ("Today is 2026-12-07. Convert the request into a JSON search filter with keys parish, "
              "status (pending, approved, rejected or any), date_from and date_to (YYYY-MM-DD or null). "
              "Reply with JSON only.")
FILTER_REQS = [
    "approved applications in Kingston since 1 October 2026",
    "all pending files in St. James",
    "rejected requests from Manchester between 2026-09-01 and 2026-09-30",
    "all applications in Hanover, any status, any date",
]
TICKET_SCHEMA = {"type": "object", "properties": {
    "category": {"type": "string", "enum": ["billing", "technical", "account", "complaint", "other"]},
    "priority": {"type": "string", "enum": ["low", "medium", "high"]},
    "summary": {"type": "string"}}}

RESULTS = []


def run(name, fn, out, model, only):
    if only and name not in only:
        row = {"test": name, "label": "pending", "note": "not selected"}
    else:
        t0 = time.time()
        try:
            detail = fn() or {}
            row = {"test": name, "label": "valid", "pass": True, **detail}
        except AssertionError as e:
            row = {"test": name, "label": "invalid", "pass": False, "error": "assert: %s" % e}
        except Exception as e:
            row = {"test": name, "label": "invalid", "pass": False, "error": "%s: %s" % (type(e).__name__, e),
                   "trace": traceback.format_exc()[-600:]}
        row["elapsed_s"] = round(time.time() - t0, 2)
    row["model"] = model
    RESULTS.append(row)
    out.write(json.dumps(row) + "\n")
    out.flush()
    print("%-28s %-8s %6s s  %s" % (name, row["label"], row.get("elapsed_s", "-"),
                                    row.get("error", "") or {k: v for k, v in row.items()
                                                             if k in ("tok_s", "ttft_ms", "chunks", "note")}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8080/v1")
    ap.add_argument("--out", default="api/results/test_results.jsonl")
    ap.add_argument("--only", nargs="*", help="run only these tests; others recorded as pending")
    ap.add_argument("--max-tokens", type=int, default=48)
    ap.add_argument("--api-key", default="sk-local-not-checked")
    ap.add_argument("--json-requests", type=int, default=len(FILTER_REQS), help="how many filter prompts in json_mode")
    a = ap.parse_args()
    c = OpenAI(base_url=a.base_url, api_key=a.api_key, timeout=3600, max_retries=0)
    model = c.models.list().data[0].id
    out = open(a.out, "w")
    MT = a.max_tokens

    def t_models():
        ms = c.models.list().data
        assert ms and ms[0].id == model
        assert c.models.retrieve(model).id == model

    def t_plain_chat():
        t0 = time.time()
        r = c.chat.completions.create(model=model, max_tokens=MT, messages=[
            {"role": "system", "content": "You are a concise assistant."},
            {"role": "user", "content": "What is the capital of France?"}])
        ch = r.choices[0]
        assert ch.message.role == "assistant" and "Paris" in ch.message.content, ch.message.content
        assert ch.finish_reason in ("stop", "length")
        u = r.usage
        assert u.prompt_tokens > 5 and u.completion_tokens >= 1 and u.total_tokens == u.prompt_tokens + u.completion_tokens
        tm = getattr(r, "timings", None) or (r.model_extra or {}).get("timings", {})
        return {"text": ch.message.content, "usage": u.model_dump(), "wall_s": round(time.time() - t0, 2),
                "tok_s": tm.get("decode_tok_s"), "prefill_ms": tm.get("prefill_ms"), "ttft_ms": tm.get("ttft_ms")}

    def t_max_tokens_length():
        r = c.chat.completions.create(model=model, max_tokens=5, messages=[
            {"role": "user", "content": "Write a long story about a cat."}])
        assert r.choices[0].finish_reason == "length", r.choices[0].finish_reason
        assert r.usage.completion_tokens == 5, r.usage
        return {"usage": r.usage.model_dump()}

    def t_stop():
        r = c.chat.completions.create(model=model, max_tokens=MT, stop=["Paris"], messages=[
            {"role": "user", "content": "What is the capital of France? Answer in one sentence."}])
        assert "Paris" not in r.choices[0].message.content, r.choices[0].message.content
        assert r.choices[0].finish_reason == "stop"
        return {"text": r.choices[0].message.content}

    def t_completions():
        r = c.completions.create(model=model, max_tokens=12, prompt="Q: What is 2+2?\nA:")
        assert r.choices[0].text and r.usage.completion_tokens >= 1
        return {"text": r.choices[0].text}

    def t_json_mode():
        oks = []
        for q in FILTER_REQS[:a.json_requests]:
            r = c.chat.completions.create(model=model, max_tokens=100, response_format={"type": "json_object"},
                                          messages=[{"role": "system", "content": FILTER_SYS}, {"role": "user", "content": q}])
            txt = r.choices[0].message.content
            o = json.loads(txt)                       # strict parse of the whole reply
            assert list(o) == ["parish", "status", "date_from", "date_to"], txt
            assert o["status"] in ("pending", "approved", "rejected", "any"), txt
            assert r.choices[0].finish_reason == "stop", r.choices[0].finish_reason
            oks.append(o)
        return {"outputs": oks, "n": len(oks)}

    def t_json_schema():
        r = c.chat.completions.create(model=model, max_tokens=100, messages=[
            {"role": "system", "content": "Classify the support ticket as JSON."},
            {"role": "user", "content": "I was charged twice this month and need a refund today."}],
            response_format={"type": "json_schema", "json_schema": {"name": "ticket", "schema": TICKET_SCHEMA}})
        o = json.loads(r.choices[0].message.content)
        assert list(o) == ["category", "priority", "summary"], o
        assert o["category"] in TICKET_SCHEMA["properties"]["category"]["enum"]
        assert o["priority"] in TICKET_SCHEMA["properties"]["priority"]["enum"]
        return {"output": o}

    def t_streaming():
        t0 = time.time()
        s = c.chat.completions.create(model=model, max_tokens=MT, stream=True,
                                      stream_options={"include_usage": True},
                                      messages=[{"role": "user", "content": "Name three primary colors."}])
        parts, first, role0, fin, usage, n = [], None, None, None, None, 0
        for ev in s:
            n += 1
            if ev.usage:
                usage = ev.usage
            if not ev.choices:
                continue
            d = ev.choices[0].delta
            if role0 is None:
                role0 = d.role
            if d.content:
                if first is None:
                    first = time.time() - t0
                parts.append(d.content)
            if ev.choices[0].finish_reason:
                fin = ev.choices[0].finish_reason
        text = "".join(parts)
        assert role0 == "assistant" and fin in ("stop", "length") and len(parts) >= 2, (role0, fin, len(parts))
        assert usage and usage.completion_tokens >= 1, usage
        # same greedy prompt without streaming must give the same text
        r = c.chat.completions.create(model=model, max_tokens=MT,
                                      messages=[{"role": "user", "content": "Name three primary colors."}])
        assert r.choices[0].message.content == text, (r.choices[0].message.content, text)
        return {"text": text, "chunks": len(parts), "ttft_ms": round(first * 1000), "usage": usage.model_dump()}

    def t_spec_identical():
        msgs = [{"role": "user", "content": "Repeat this sentence exactly twice: The clinic opens at 9 AM on Monday."}]
        base = c.chat.completions.create(model=model, max_tokens=MT, messages=msgs)
        sp = c.chat.completions.create(model=model, max_tokens=MT, messages=msgs, extra_body={"spec": True})
        assert base.choices[0].message.content == sp.choices[0].message.content, (base.choices[0].message.content,
                                                                                  sp.choices[0].message.content)
        tm = (sp.model_extra or {}).get("timings", {})
        return {"text": sp.choices[0].message.content, "spec_engine": tm.get("engine"),
                "tok_s": tm.get("decode_tok_s"), "base_tok_s": (base.model_extra or {}).get("timings", {}).get("decode_tok_s")}

    def t_json_plus_spec_rejected():
        try:
            c.chat.completions.create(model=model, max_tokens=20, response_format={"type": "json_object"},
                                      extra_body={"spec": True}, messages=[{"role": "user", "content": "hi"}])
        except BadRequestError as e:
            assert "cannot be combined" in str(e), str(e)
            return {"note": "400 " + str(e)[:120]}
        raise AssertionError("expected HTTP 400")

    def t_seed_sampling():
        kw = dict(model=model, max_tokens=16, temperature=0.8, seed=7,
                  messages=[{"role": "user", "content": "Give me a random fruit."}])
        r1 = c.chat.completions.create(**kw)
        r2 = c.chat.completions.create(**kw)
        assert r1.choices[0].message.content == r2.choices[0].message.content
        return {"text": r1.choices[0].message.content}

    def t_queue_two_clients():
        res = []

        def go(i):
            cc = OpenAI(base_url=a.base_url, api_key=a.api_key, timeout=3600, max_retries=0)
            r = cc.chat.completions.create(model=model, max_tokens=12, messages=[{"role": "user", "content": "Say hi #%d" % i}])
            res.append((i, r.choices[0].message.content, (r.model_extra or {}).get("timings", {}).get("queue_ms")))
        ts = [threading.Thread(target=go, args=(i,)) for i in range(3)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert len(res) == 3
        return {"queue_ms": sorted(x[2] for x in res)}

    tests = [("models", t_models), ("plain_chat", t_plain_chat), ("max_tokens_length", t_max_tokens_length),
             ("stop_sequence", t_stop), ("completions", t_completions), ("json_mode", t_json_mode),
             ("json_schema", t_json_schema), ("streaming", t_streaming), ("spec_identical", t_spec_identical),
             ("json_plus_spec_rejected", t_json_plus_spec_rejected), ("seed_sampling", t_seed_sampling),
             ("queue_three_clients", t_queue_two_clients)]
    for name, fn in tests:
        run(name, fn, out, model, a.only)
    bad = [r for r in RESULTS if r["label"] == "invalid"]
    print("\n%d valid, %d invalid, %d pending" % (sum(r["label"] == "valid" for r in RESULTS), len(bad),
                                                 sum(r["label"] == "pending" for r in RESULTS)))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
