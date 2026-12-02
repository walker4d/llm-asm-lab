#!/usr/bin/env python3
"""Start QEMU with a QMP socket, run HMP commands (human-monitor-command) and QMP commands, print real output.
usage: qmp_capture.py --hmp "info kvm" --hmp "info cpus" [--qmp-json '{...}'] [--wait SECS] -- qemu-args...
"""
import argparse, json, os, socket, subprocess, sys, tempfile, time
ap = argparse.ArgumentParser(); ap.add_argument("--hmp", action="append", default=[]); ap.add_argument("--qmp", action="append", default=[])
ap.add_argument("--wait", type=float, default=0); ap.add_argument("rest", nargs=argparse.REMAINDER); a = ap.parse_args()
qargs = [x for x in a.rest if x != "--"]
sock = tempfile.mktemp(prefix="qmp", suffix=".sock", dir="/tmp")
p = subprocess.Popen(["qemu-system-x86_64", "-qmp", f"unix:{sock},server,nowait"] + qargs, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
for _ in range(100):
    if os.path.exists(sock) or p.poll() is not None: break
    time.sleep(0.1)
if p.poll() is not None:
    print("QEMU exited immediately, rc=%s:" % p.returncode); print(p.stdout.read().strip()); sys.exit(1)
s = socket.socket(socket.AF_UNIX); s.connect(sock); f = s.makefile("rw")
def rd():
    while True:
        l = json.loads(f.readline())
        if "return" in l or "error" in l: return l
def cmd(c, **args):
    f.write(json.dumps({"execute": c, "arguments": args}) + "\n"); f.flush(); return rd()
f.readline(); cmd("qmp_capabilities")
if a.wait: time.sleep(a.wait)
for h in a.hmp:
    print("(qemu) " + h); print(cmd("human-monitor-command", **{"command-line": h}).get("return", "").rstrip())
for q in a.qmp:
    j = json.loads(q); print("QMP> " + q); print(json.dumps(cmd(j["execute"], **j.get("arguments", {})), indent=1))
cmd("quit"); p.wait(timeout=10)
