#!/usr/bin/env python3
"""OpenAI-compatible HTTP API for llm.asm (stdlib only, Python 3.8+).

Endpoints
  GET  /health
  GET  /v1/models            (and /v1/models/<id>)
  POST /v1/chat/completions  (stream=true gives SSE chunks)
  POST /v1/completions       (stream=true gives SSE chunks)

Backends (--accel)
  native  Linux AVX2 CLI (build-api-native/asm-llm). Fast. One process per request.
  tcg     QEMU + the bare-metal SSE2 kernel, software emulation (slow, works anywhere)
  whpx    same kernel, Windows Hypervisor Platform acceleration
  kvm     same kernel, Linux KVM acceleration (refused if ~/.llm-asm-no-kvm exists)

Engine features exposed
  response_format {"type":"json_object"}            -> json=1 / --json (grammar-constrained)
  response_format {"type":"json_schema", ...}       -> flat schema converted to the engine's spec
  "spec": true  or  header X-LLM-ASM-Spec: 1        -> spec=1 / --spec (prompt-lookup speculative decoding)
  json_object together with spec                    -> HTTP 400 (they cannot be combined yet)
Requests are serialised (one engine process at a time) and queued FIFO.
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, threading, time, uuid, codecs, signal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
IS_WIN = os.name == "nt"
NO_KVM_GUARD = os.path.join(os.path.expanduser("~"), ".llm-asm-no-kvm")
SPECIAL_RE = re.compile(r"<\|(im_start|im_end|endoftext)\|>|</?think>")
PRESETS = ("filter", "ticket")


class ApiError(Exception):
    def __init__(self, status, message, etype="invalid_request_error", param=None, code=None):
        super().__init__(message)
        self.status, self.message, self.etype, self.param, self.code = status, message, etype, param, code


# --------------------------------------------------------------------------- prompt building
def sanitize(text):
    """Stop user text from forging ChatML control tokens."""
    return SPECIAL_RE.sub(lambda m: "< " + m.group(0)[1:], text)


def content_text(c, param):
    if c is None:
        return ""
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        out = []
        for p in c:
            if isinstance(p, dict) and p.get("type") == "text":
                out.append(str(p.get("text", "")))
            else:
                raise ApiError(400, "only text content parts are supported", param=param)
        return "".join(out)
    raise ApiError(400, "content must be a string or a list of text parts", param=param)


def build_chatml(messages):
    if not isinstance(messages, list) or not messages:
        raise ApiError(400, "'messages' must be a non-empty array", param="messages")
    parts = []
    for i, m in enumerate(messages):
        if not isinstance(m, dict) or m.get("role") not in ("system", "developer", "user", "assistant"):
            raise ApiError(400, "message %d: role must be system, user or assistant (tools are not supported)" % i,
                           param="messages")
        role = "system" if m["role"] == "developer" else m["role"]
        parts.append("<|im_start|>%s\n%s<|im_end|>\n" % (role, sanitize(content_text(m.get("content"), "messages"))))
    if messages[-1].get("role") == "assistant":
        raise ApiError(400, "last message must be from user (assistant prefill is not supported)", param="messages")
    # Qwen3 with thinking off: empty think block, exactly what the engine's own template appends
    parts.append("<|im_start|>assistant\n<think>\n\n</think>\n\n")
    return "".join(parts)


def flatten_for_cmdline(messages):
    """QEMU backend: the kernel cmdline is one line and the kernel wraps it as a single user turn."""
    out = []
    sysm = [content_text(m.get("content"), "messages") for m in messages if m.get("role") in ("system", "developer")]
    convo = [m for m in messages if m.get("role") not in ("system", "developer")]
    if sysm:
        out.append(" ".join(sysm))
    if len(convo) == 1:
        out.append(content_text(convo[0].get("content"), "messages"))
    else:
        for m in convo:
            out.append("%s: %s" % ("User" if m.get("role") == "user" else "Assistant",
                                   content_text(m.get("content"), "messages")))
    s = " ".join(out)
    return cmdline_safe(sanitize(s))


def cmdline_safe(s):
    s = re.sub(r"\s+", " ", s).replace('"', "'").strip()
    return s


# --------------------------------------------------------------------------- JSON mode -> engine schema spec
def schema_from_json_schema(sch):
    """Convert a flat OpenAI JSON Schema into the engine's 'name:type[?][:opt|opt],...' spec."""
    if not isinstance(sch, dict) or sch.get("type") != "object" or not isinstance(sch.get("properties"), dict):
        raise ApiError(400, "json_schema.schema must be a flat object schema with 'properties'", param="response_format")
    props = sch["properties"]
    if not 1 <= len(props) <= 8:
        raise ApiError(400, "engine supports 1..8 properties", param="response_format")
    fields = []
    for name, p in props.items():
        if not re.fullmatch(r"[A-Za-z0-9_]{1,24}", name):
            raise ApiError(400, "property name %r must match [A-Za-z0-9_]{1,24}" % name, param="response_format")
        if not isinstance(p, dict):
            raise ApiError(400, "property %r must be an object" % name, param="response_format")
        t = p.get("type")
        nullable = False
        if "anyOf" in p:
            kinds = [x for x in p["anyOf"] if isinstance(x, dict) and x.get("type") != "null"]
            nullable = len(kinds) != len(p["anyOf"])
            if len(kinds) != 1:
                raise ApiError(400, "property %r: anyOf supports only <type> + null" % name, param="response_format")
            p = kinds[0]
            t = p.get("type")
        if isinstance(t, list):
            nullable = nullable or "null" in t
            t = [x for x in t if x != "null"]
            t = t[0] if len(t) == 1 else None
        if "enum" in p:
            opts = [o for o in p["enum"] if o is not None]
            nullable = nullable or len(opts) != len(p["enum"])
            if not opts or not all(isinstance(o, str) and o for o in opts):
                raise ApiError(400, "property %r: enum must hold non-empty strings" % name, param="response_format")
            for o in opts:
                if re.search(r"[|,:_\"\\]", o):
                    raise ApiError(400, "property %r: enum value %r may not contain | , : _ \" \\" % (name, o),
                                   param="response_format")
            ty = "e:" + "|".join(o.replace(" ", "_") for o in opts)
            fields.append("%s:%s" % (name, ty.replace("e:", "e?:" if nullable else "e:", 1)))
            continue
        if t == "string" and p.get("format") == "date":
            ty = "d"
        elif t == "string":
            ty = "s"
        elif t == "integer":
            ty = "n"
        else:
            raise ApiError(400, "property %r: only string, date (format=date), integer and enum are supported" % name,
                           param="response_format")
        fields.append("%s:%s%s" % (name, ty, "?" if nullable else ""))
    spec = ",".join(fields)
    if len(spec) > 480:
        raise ApiError(400, "schema too large for the engine (480 chars of spec)", param="response_format")
    return spec


def resolve_json_mode(rf, header_schema=None):
    """-> None or schema spec string ('filter', 'ticket' or a custom spec)."""
    if rf is None:
        return None
    if not isinstance(rf, dict):
        raise ApiError(400, "response_format must be an object", param="response_format")
    t = rf.get("type")
    if t in (None, "text"):
        return None
    if t == "json_object":
        sch = rf.get("schema") or header_schema or "filter"
        if isinstance(sch, dict):
            return schema_from_json_schema(sch)
        if sch in PRESETS or re.fullmatch(r"[A-Za-z0-9_:?|,.\- ]{1,480}", str(sch)):
            return str(sch).replace(" ", "_") if sch not in PRESETS else sch
        raise ApiError(400, "bad schema", param="response_format")
    if t == "json_schema":
        js = rf.get("json_schema") or {}
        return schema_from_json_schema(js.get("schema"))
    raise ApiError(400, "unsupported response_format type %r" % t, param="response_format")


# --------------------------------------------------------------------------- backends
class Params:
    def __init__(self, **kw):
        self.prompt_chatml = ""      # full ChatML (native)
        self.prompt_flat = ""        # single-line text (qemu)
        self.max_tokens = 256
        self.temperature = 0.0
        self.top_p = 0.95
        self.seed = None
        self.json_schema = None      # None or spec string
        self.spec = False
        self.__dict__.update(kw)


class GenResult:
    def __init__(self):
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.finish = "stop"
        self.prefill_ms = None
        self.decode_ms = None
        self.decode_tps = None
        self.exact_tokens = True
        self.engine_lines = []


PF = re.compile(r"prefill: (\d+) tok in ([\d.]+) ms")
DC = re.compile(r"decode : (\d+) tok in ([\d.]+) ms \(([\d.]+) tok/s")


class Cancelled(Exception):
    pass


def kill_tree(p):
    try:
        if p.poll() is None:
            p.kill()
    except Exception:
        pass
    try:
        p.wait(timeout=5)
    except Exception:
        pass


class NativeBackend:
    name = "native"

    def __init__(self, a):
        self.exe, self.model, self.threads, self.ctx = a.native_bin, a.model, a.threads, a.ctx

    def check(self):
        if IS_WIN:
            raise SystemExit("--accel native needs Linux (x86-64 AVX2). On Windows use --accel whpx or tcg.")
        for p, what in ((self.exe, "native binary (make BUILD=build-api-native inference)"), (self.model, "model")):
            if not os.path.exists(p):
                raise SystemExit("missing %s: %s" % (what, p))

    def ctx_limit(self):
        return self.ctx

    def generate(self, prm, on_text, deadline):
        argv = [self.exe, "-m", self.model, "-p", prm.prompt_chatml, "--chatml", "-n", str(prm.max_tokens),
                "-c", str(self.ctx), "--print-tokens", "--temp", repr(float(prm.temperature)),
                "--topp", repr(float(prm.top_p))]
        if self.threads:
            argv += ["-t", str(self.threads)]
        if prm.seed is not None:
            argv += ["--seed", str(int(prm.seed) & 0xFFFFFFFF)]
        if prm.json_schema is not None:
            argv += ["--schema", prm.json_schema] if prm.json_schema not in ("filter",) else ["--json"]
        if prm.spec:
            argv += ["--spec"]
        res = GenResult()
        p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
        err = []
        t = threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True)
        t.start()
        dec = codecs.getincrementaldecoder("utf-8")(errors="replace")
        pending_nl = False
        nchunks = 0
        killed = False
        try:
            fd = p.stdout.fileno()
            while True:
                if time.time() > deadline:
                    kill_tree(p)
                    raise ApiError(504, "generation timed out", "server_error", code="timeout")
                b = os.read(fd, 4096)
                if not b:
                    break
                nchunks += 1
                s = dec.decode(b)
                if not s:
                    continue
                if pending_nl:
                    s = "\n" + s
                    pending_nl = False
                if s.endswith("\n"):          # engine always prints one final newline; hold one back
                    s, pending_nl = s[:-1], True
                if s and on_text(s):
                    killed = True
                    break
        except BaseException:
            kill_tree(p)
            raise
        if killed:
            kill_tree(p)
            res.exact_tokens = False
            res.completion_tokens = nchunks
        else:
            p.wait()
        t.join(timeout=5)
        stderr = (err[0] if err else b"").decode("utf-8", "replace")
        res.engine_lines = [l for l in stderr.splitlines() if l.startswith("[")]
        m = re.search(r"PROMPT_TOKENS:([\d,]*)", stderr)
        if m:
            res.prompt_tokens = len([x for x in m[1].split(",") if x])
        m = re.search(r"GEN_TOKENS:([\d,]*)", stderr)
        if m and not killed:
            res.completion_tokens = len([x for x in m[1].split(",") if x])
        m = PF.search(stderr)
        if m:
            res.prefill_ms = float(m[2])
        m = DC.search(stderr)
        if m:
            res.decode_ms, res.decode_tps = float(m[2]), float(m[3])
        if not killed and p.returncode not in (0, None):
            raise ApiError(500, "engine exited with status %s: %s" % (p.returncode, stderr[-300:]), "server_error")
        if not killed and not m and res.completion_tokens == 0 and not stderr:
            raise ApiError(500, "engine produced no output", "server_error")
        res.finish = "length" if (not killed and (res.completion_tokens >= prm.max_tokens or
                                                  res.prompt_tokens + res.completion_tokens >= self.ctx - 1)) else "stop"
        return res


class QemuBackend:
    HOLD = "\nGEN_TOKENS:"

    def __init__(self, a):
        self.accel, self.model, self.kernel = a.accel, a.model, a.kernel
        self.qemu = a.qemu or shutil.which("qemu-system-x86_64") or shutil.which("qemu-system-x86_64.exe") or \
            ("C:\\Program Files\\qemu\\qemu-system-x86_64.exe" if IS_WIN else "/usr/bin/qemu-system-x86_64")
        self.ctx = min(a.ctx, 1024) if a.ctx else 1024
        self.smp = a.smp if a.smp else (1 if a.accel == "whpx" else 2)
        sz = os.path.getsize(self.model) if os.path.exists(self.model) else 700 << 20
        auto = int((sz * 1.25 + (128 << 20)) / (256 << 20) + 0.999) * 256
        self.mem = a.qemu_mem or "%dM" % max(1024, auto)
        self.name = "qemu-" + a.accel
        self.timeout_boot = a.timeout

    def check(self):
        if self.accel == "kvm":
            if os.path.exists(NO_KVM_GUARD) or os.environ.get("LLM_ASM_NO_KVM") == "1":
                raise SystemExit("--accel kvm is disabled on this machine (%s exists or LLM_ASM_NO_KVM=1): "
                                 "KVM_CREATE_VCPU crashes this host kernel. Use --accel tcg." % NO_KVM_GUARD)
            if not os.path.exists("/dev/kvm"):
                raise SystemExit("--accel kvm needs /dev/kvm")
        if self.accel == "whpx" and not IS_WIN:
            raise SystemExit("--accel whpx is for Windows hosts")
        for p, what in ((self.kernel, "kernel ELF (make BUILD=build-api-os SSE2=1 os)"), (self.model, "model")):
            if not os.path.exists(p):
                raise SystemExit("missing %s: %s" % (what, p))
        if not (os.path.exists(self.qemu) or shutil.which(self.qemu)):
            raise SystemExit("qemu-system-x86_64 not found; pass --qemu PATH")

    def ctx_limit(self):
        return self.ctx

    def accel_arg(self):
        if self.accel == "tcg":
            return "tcg,thread=multi"
        if self.accel == "whpx":
            return "whpx,kernel-irqchip=off"
        return "kvm"

    def generate(self, prm, on_text, deadline):
        app = 'prompt="%s" max_tokens=%d ctx=%d think=0 shutdown=1 print_tokens=1 raw=%d router=0' % (
            prm.prompt_flat, prm.max_tokens, self.ctx, 1 if getattr(prm, "raw_text", False) else 0)
        if prm.temperature > 0:
            app += " temp=%s topp=%s" % (prm.temperature, prm.top_p)
        if prm.seed is not None:
            app += " seed=%d" % (int(prm.seed) & 0xFFFFFFFF)
        if prm.json_schema is not None:
            app += " json=1" + ("" if prm.json_schema == "filter" else " schema=" + prm.json_schema)
        if prm.spec:
            app += " spec=1"
        fd, log = tempfile.mkstemp(prefix="llmasm_serial_", suffix=".log")
        os.close(fd)
        cmd = [self.qemu, "-accel", self.accel_arg(), "-cpu", "Nehalem", "-m", self.mem, "-smp", str(self.smp),
               "-kernel", self.kernel, "-initrd", self.model, "-append", app, "-display", "none", "-no-reboot",
               "-serial", "file:" + log.replace("\\", "/"), "-monitor", "none",
               "-device", "isa-debug-exit,iobase=0x501,iosize=0x02"]
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
        res = GenResult()
        buf = ""
        pos = 0
        mode = 0          # 0 waiting for PROMPT_TOKENS line, 1 streaming text, 2 finished text
        text_done = False
        killed = False
        raw_all = ""
        rawb = b""
        sent = 0          # chars of generated text already delivered
        try:
            with open(log, "rb") as f:
                while True:
                    if time.time() > deadline:
                        kill_tree(p)
                        raise ApiError(504, "generation timed out", "server_error", code="timeout")
                    data = f.read()
                    if data:
                        rawb += data
                        raw_all = rawb.decode("utf-8", "replace").replace("\r", "")
                    if mode == 0:
                        m = re.search(r"PROMPT_TOKENS:([\d,]*)\n", raw_all)
                        if m:
                            res.prompt_tokens = len([x for x in m[1].split(",") if x])
                            mode, base = 1, m.end()
                    if mode == 1:
                        body = raw_all[base:]
                        i = body.find(self.HOLD)
                        if i >= 0:
                            safe, mode = body[:i], 2
                        else:
                            keep = 0
                            for k in range(len(self.HOLD) - 1, 0, -1):
                                if body.endswith(self.HOLD[:k]):
                                    keep = k
                                    break
                            safe = body[:len(body) - keep]
                        if len(safe) > sent:
                            piece = safe[sent:]
                            sent = len(safe)
                            if on_text(piece):
                                killed = True
                                break
                    if p.poll() is not None and not data:
                        break
                    if not data:
                        time.sleep(0.05)
        except BaseException:
            kill_tree(p)
            raise
        finally:
            pass
        if killed:
            kill_tree(p)
            res.exact_tokens = False
        else:
            try:
                p.wait(timeout=30)
            except Exception:
                kill_tree(p)
            raw_all = open(log, "rb").read().decode("utf-8", "replace").replace("\r", "")
        try:
            os.remove(log)
        except OSError:
            pass
        m = re.search(r"GEN_TOKENS:([\d,]*)", raw_all)
        if m:
            res.completion_tokens = len([x for x in m[1].split(",") if x])
        m = PF.search(raw_all)
        if m:
            res.prompt_tokens = res.prompt_tokens or int(m[1])
            res.prefill_ms = float(m[2])
        m = DC.search(raw_all)
        if m:
            res.decode_ms, res.decode_tps = float(m[2]), float(m[3])
        res.engine_lines = [l.strip() for l in raw_all.splitlines() if l.startswith("[json]") or l.startswith("[spec]")]
        if not killed and "GEN_TOKENS" not in raw_all:
            raise ApiError(500, "QEMU guest produced no result (see serial tail): %s" % raw_all[-300:], "server_error")
        res.finish = "stop" if killed else ("length" if res.completion_tokens >= prm.max_tokens or
                                            res.prompt_tokens + res.completion_tokens >= self.ctx - 1 else "stop")
        return res


# --------------------------------------------------------------------------- FIFO serialiser
class Fifo:
    def __init__(self, max_waiting):
        self.cv = threading.Condition()
        self.next_ticket = 0
        self.serving = 0
        self.max_waiting = max_waiting

    def waiting(self):
        return self.next_ticket - self.serving

    def acquire(self):
        with self.cv:
            if self.waiting() > self.max_waiting:
                raise ApiError(503, "queue full (%d requests waiting)" % self.waiting(), "server_error", code="queue_full")
            t = self.next_ticket
            self.next_ticket += 1
            while self.serving != t:
                self.cv.wait()
        return t

    def release(self):
        with self.cv:
            self.serving += 1
            self.cv.notify_all()


# --------------------------------------------------------------------------- HTTP
class StopFilter:
    """Applies `stop` sequences and holds back text that might be the start of one."""

    def __init__(self, stops, emit):
        self.stops, self.emit = [s for s in stops if s], emit
        self.buf, self.out, self.hit = "", "", False
        self.hold = max([len(s) for s in self.stops], default=1) - 1

    def feed(self, s):
        self.buf += s
        for st in self.stops:
            i = self.buf.find(st)
            if i >= 0:
                self._send(self.buf[:i])
                self.buf, self.hit = "", True
                return True
        if len(self.buf) > self.hold:
            cut = len(self.buf) - self.hold
            self._send(self.buf[:cut])
            self.buf = self.buf[cut:]
        return False

    def flush(self):
        if not self.hit and self.buf:
            self._send(self.buf)
        self.buf = ""

    def _send(self, t):
        if t:
            self.out += t
            self.emit(t)


class App:
    def __init__(self, a, backend):
        self.a, self.backend = a, backend
        self.fifo = Fifo(a.max_queue)
        self.model_id = a.model_name or os.path.splitext(os.path.basename(a.model))[0]
        self.busy = False
        self.served = 0
        self.started = time.time()


def parse_request(app, body, chat, headers):
    if not isinstance(body, dict):
        raise ApiError(400, "body must be a JSON object")
    if int(body.get("n", 1) or 1) != 1:
        raise ApiError(400, "only n=1 is supported", param="n")
    p = Params()
    if chat:
        msgs = body.get("messages")
        p.prompt_chatml = build_chatml(msgs)
        p.prompt_flat = flatten_for_cmdline(msgs)
    else:
        pr = body.get("prompt")
        if isinstance(pr, list):
            if len(pr) != 1 or not isinstance(pr[0], str):
                raise ApiError(400, "prompt must be a string (or a one-element list)", param="prompt")
            pr = pr[0]
        if not isinstance(pr, str) or not pr:
            raise ApiError(400, "prompt must be a non-empty string", param="prompt")
        # /v1/completions: plain text. Use the base-text path (no chat template) via raw ChatML-less prompt.
        p.prompt_chatml = sanitize(pr)
        p.prompt_flat = cmdline_safe(sanitize(pr))
        p.raw_text = True
    mt = body.get("max_completion_tokens", body.get("max_tokens"))
    p.max_tokens = int(mt) if mt is not None else app.a.default_max_tokens
    if p.max_tokens < 1:
        raise ApiError(400, "max_tokens must be >= 1", param="max_tokens")
    p.max_tokens = min(p.max_tokens, app.a.max_tokens_cap)
    t = body.get("temperature")
    p.temperature = float(t) if t is not None else 0.0
    if not 0 <= p.temperature <= 2:
        raise ApiError(400, "temperature must be in [0, 2]", param="temperature")
    tp = body.get("top_p")
    p.top_p = float(tp) if tp is not None else 0.95
    if not 0 < p.top_p <= 1:
        raise ApiError(400, "top_p must be in (0, 1]", param="top_p")
    if body.get("seed") is not None:
        p.seed = int(body["seed"])
    stop = body.get("stop")
    stops = [] if stop is None else ([stop] if isinstance(stop, str) else list(stop))
    if len(stops) > 4 or not all(isinstance(s, str) for s in stops):
        raise ApiError(400, "stop must be a string or up to 4 strings", param="stop")
    p.stops = stops
    p.json_schema = resolve_json_mode(body.get("response_format"), headers.get("X-LLM-ASM-Schema"))
    spec = body.get("spec")
    if spec is None:
        spec = headers.get("X-LLM-ASM-Spec", "").strip().lower() in ("1", "true", "yes", "on")
    p.spec = bool(spec)
    if p.spec and p.json_schema is not None:
        raise ApiError(400, "json mode (response_format json_object/json_schema -> json=1) and spec=1 cannot be "
                            "combined yet: the engine disables speculative decoding when constrained JSON is on. "
                            "Send one of them.", param="spec", code="json_spec_unsupported")
    if p.spec and p.temperature > 0:
        raise ApiError(400, "spec=1 is greedy-only; set temperature to 0", param="spec", code="spec_needs_greedy")
    if len(p.prompt_chatml.encode("utf-8")) > app.backend.ctx_limit() * 8:
        raise ApiError(400, "prompt is too long for ctx=%d" % app.backend.ctx_limit(), code="context_length_exceeded")
    p.stream = bool(body.get("stream"))
    p.include_usage = bool((body.get("stream_options") or {}).get("include_usage"))
    return p


class Handler(BaseHTTPRequestHandler):
    server_version = "llm-asm-api/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        if self.server.app.a.verbose:
            sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    # -- helpers
    def _json(self, status, obj, extra=None):
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _error(self, e):
        self._json(e.status, {"error": {"message": e.message, "type": e.etype, "param": e.param, "code": e.code}})

    def _auth(self):
        key = self.server.app.a.api_key
        if key and self.headers.get("Authorization", "") != "Bearer " + key:
            raise ApiError(401, "invalid API key", "invalid_request_error", code="invalid_api_key")

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "authorization, content-type, x-llm-asm-spec, x-llm-asm-schema")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        app = self.server.app
        try:
            path = self.path.split("?")[0].rstrip("/")
            if path == "/health":
                return self._json(200, {"status": "ok", "backend": app.backend.name, "model": app.model_id,
                                        "model_path": app.a.model, "busy": app.busy, "queued": max(0, app.fifo.waiting() - 1),
                                        "served": app.served, "uptime_s": round(time.time() - app.started, 1),
                                        "ctx": app.backend.ctx_limit(), "warm_process": False})
            self._auth()
            if path == "/v1/models":
                return self._json(200, {"object": "list", "data": [self._model()]})
            if path.startswith("/v1/models/"):
                if path.split("/")[-1] != app.model_id:
                    raise ApiError(404, "model not found", code="model_not_found")
                return self._json(200, self._model())
            raise ApiError(404, "not found: " + path, code="not_found")
        except ApiError as e:
            self._error(e)

    def _model(self):
        return {"id": self.server.app.model_id, "object": "model", "created": int(self.server.app.started),
                "owned_by": "llm-asm"}

    def do_POST(self):
        app = self.server.app
        try:
            self._auth()
            path = self.path.split("?")[0].rstrip("/")
            chat = path == "/v1/chat/completions"
            if not chat and path != "/v1/completions":
                raise ApiError(404, "not found: " + path, code="not_found")
            n = int(self.headers.get("Content-Length") or 0)
            if n > 1 << 20:
                raise ApiError(413, "body too large")
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                raise ApiError(400, "invalid JSON body")
            prm = parse_request(app, body, chat, self.headers)
            self.handle_gen(body, prm, chat)
        except ApiError as e:
            self._error(e)
        except (BrokenPipeError, ConnectionResetError):
            pass

    # -- generation
    def handle_gen(self, body, prm, chat):
        app = self.server.app
        t_in = time.time()
        app.fifo.acquire()
        try:
            queue_ms = (time.time() - t_in) * 1000
            app.busy = True
            rid = ("chatcmpl-" if chat else "cmpl-") + uuid.uuid4().hex[:24]
            created = int(time.time())
            model = body.get("model") or app.model_id
            obj = "chat.completion" if chat else "text_completion"
            sse = prm.stream

            def chunk(delta_text=None, finish=None, role=False):
                if chat:
                    d = {}
                    if role:
                        d = {"role": "assistant", "content": ""}
                    elif delta_text is not None:
                        d = {"content": delta_text}
                    ch = {"index": 0, "delta": d, "finish_reason": finish}
                else:
                    ch = {"index": 0, "text": delta_text or "", "finish_reason": finish}
                return {"id": rid, "object": obj + ".chunk" if chat else obj, "created": created, "model": model,
                        "choices": [ch]}

            started = [False]

            def start_sse():
                if started[0]:
                    return
                started[0] = True
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.close_connection = True
                if chat:
                    self._sse(chunk(role=True))

            def emit(t):
                if sse:
                    start_sse()
                    self._sse(chunk(t))

            sf = StopFilter(prm.stops, emit)
            t0 = time.time()
            first = [None]

            def on_text(s):
                if first[0] is None:
                    first[0] = time.time()
                return sf.feed(s)

            deadline = time.time() + app.a.timeout
            res = app.backend.generate(prm, on_text, deadline)
            sf.flush()
            if sf.hit:
                res.finish = "stop"
                if not res.completion_tokens:
                    res.completion_tokens = max(1, len(sf.out) // 4)   # engine was cancelled: estimate
            wall = (time.time() - t0) * 1000
            usage = {"prompt_tokens": res.prompt_tokens, "completion_tokens": res.completion_tokens,
                     "total_tokens": res.prompt_tokens + res.completion_tokens}
            timings = {"backend": app.backend.name, "queue_ms": round(queue_ms, 1), "wall_ms": round(wall, 1),
                       "ttft_ms": round((first[0] - t0) * 1000, 1) if first[0] else None,
                       "prefill_ms": res.prefill_ms, "decode_ms": res.decode_ms, "decode_tok_s": res.decode_tps,
                       "completion_tokens_exact": res.exact_tokens, "json_schema": prm.json_schema,
                       "spec": prm.spec, "engine": res.engine_lines}
            app.served += 1
            if sse:
                start_sse()
                self._sse(chunk(finish=res.finish))
                if prm.include_usage:
                    u = chunk()
                    u["choices"] = []
                    u["usage"] = usage
                    self._sse(u)
                self._sse(None)
            else:
                if chat:
                    ch = {"index": 0, "message": {"role": "assistant", "content": sf.out}, "finish_reason": res.finish}
                else:
                    ch = {"index": 0, "text": sf.out, "finish_reason": res.finish, "logprobs": None}
                self._json(200, {"id": rid, "object": obj, "created": created, "model": model, "choices": [ch],
                                 "usage": usage, "timings": timings},
                           {"X-Queue-Ms": str(round(queue_ms))})
        except ApiError as e:
            if sse and started[0]:
                self._sse({"error": {"message": e.message, "type": e.etype, "code": e.code}})
                self._sse(None)
            else:
                self._error(e)
        finally:
            app.busy = False
            app.fifo.release()

    def _sse(self, obj):
        data = "data: [DONE]\n\n" if obj is None else "data: " + json.dumps(obj) + "\n\n"
        self.wfile.write(data.encode())
        self.wfile.flush()


def main(argv=None):
    ap = argparse.ArgumentParser(description="OpenAI-compatible API for llm.asm")
    ap.add_argument("--accel", choices=["native", "tcg", "whpx", "kvm"], default="native",
                    help="native = Linux AVX2 CLI (default, fast); tcg|whpx|kvm = QEMU + bare-metal kernel")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--model", default=os.environ.get("LLM_ASM_MODEL", os.path.join(ROOT, "models", "qwen3-0.6b-q8_0.asmbin")),
                    help=".asmbin model path (env LLM_ASM_MODEL). Swap in a Qwen3-1.7B .asmbin here.")
    ap.add_argument("--model-name", help="id reported by /v1/models (default: model file stem)")
    ap.add_argument("--native-bin", default=os.path.join(ROOT, "build-api-native", "asm-llm"))
    ap.add_argument("--kernel", default=os.path.join(ROOT, "build-api-os", "asm-llm-os.elf"))
    ap.add_argument("--qemu", help="path to qemu-system-x86_64[.exe]")
    ap.add_argument("--qemu-mem", help="guest RAM, e.g. 1G (default: from model size; 1.7B needs ~3G)")
    ap.add_argument("--smp", type=int, default=0, help="QEMU vCPUs (default 2; 1 for whpx)")
    ap.add_argument("--threads", type=int, default=0, help="native threads (0 = engine auto)")
    ap.add_argument("--ctx", type=int, default=2048, help="context length (QEMU backend caps at 1024)")
    ap.add_argument("--default-max-tokens", type=int, default=256)
    ap.add_argument("--max-tokens-cap", type=int, default=1024)
    ap.add_argument("--max-queue", type=int, default=16)
    ap.add_argument("--timeout", type=float, default=None, help="per-request seconds (default 120 native, 1800 qemu)")
    ap.add_argument("--api-key", default=os.environ.get("LLM_ASM_API_KEY"), help="require 'Authorization: Bearer KEY'")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args(argv)
    if a.timeout is None:
        a.timeout = 120 if a.accel == "native" else 1800
    backend = NativeBackend(a) if a.accel == "native" else QemuBackend(a)
    backend.check()
    app = App(a, backend)
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.daemon_threads = True
    srv.app = app
    extra = ""
    if a.accel != "native":
        extra = " mem=%s smp=%s ctx=%s" % (backend.mem, backend.smp, backend.ctx)
    print("llm-asm-api: %s backend=%s model=%s%s  http://%s:%d/v1" % (app.model_id, backend.name, a.model, extra,
                                                                     a.host, a.port), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
