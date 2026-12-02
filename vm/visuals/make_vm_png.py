#!/usr/bin/env python3
import json, re, os, shlex
from termrender import render
V = os.path.dirname(os.path.abspath(__file__)); L = f"{V}/../logs"; D = f"{V}/data"
def qmp_props(p):
    t = open(p).read(); return json.loads(t[t.index("QMP> ") + 5:].split("\n", 1)[1])["return"]["model"]["props"]
neh, host = qmp_props(f"{D}/qmp_nehalem.txt"), qmp_props(f"{D}/qmp_host.txt")
cmdline = open(f"{L}/kvm-nehalem-sse2k-capital.cmd").read().strip().split("\n")
hdr, cmd = cmdline[0], " ".join(shlex.split(cmdline[1]))
cmd = cmd.replace("/workspace/llm-asm-review/", "<repo>/")
serial = [l.rstrip("\r") for l in open(f"{L}/kvm-nehalem-sse2k-capital.serial.log").read().split("\n")]
while serial and not serial[0].strip(): serial.pop(0)
while serial and not serial[-1].strip(): serial.pop()
neg = [l for l in open(f"{L}/kvm-nehalem-avx2k.serial.log").read().split("\n") if "FATAL" in l]
_t = open(f"{D}/qmp_nehalem.txt").read(); _fv = _t[_t.index("FlatView #0"):_t.index("FlatView #1")].split("\n")
mt = ["FlatView #0 (system memory):"] + [l for l in _fv if "(prio" in l]
lines = [("# 1. QEMU command line (real, from logs/kvm-nehalem-sse2k-capital.cmd)", "dim"), (hdr, "dim"), ("$ " + cmd, "green"), ("", "fg"),
         ("# 2. CPU model the guest is given: QMP query-cpu-model-expansion (real output, -S paused VM)", "dim"),
         ("$ qmp_capture.py --qmp query-cpu-model-expansion{type=full, model=Nehalem|host}", "green"), ("", "fg"),
         (f"{'feature':10s} {'-cpu Nehalem':>14s}   {'-cpu host (this box)':>20s}", "head")]
for k, lab in [("sse2", "SSE2"), ("sse3", "SSE3"), ("ssse3", "SSSE3"), ("sse4-1", "SSE4.1"), ("sse4-2", "SSE4.2"), ("popcnt", "POPCNT"), ("avx", "AVX"), ("avx2", "AVX2"), ("fma", "FMA"), ("f16c", "F16C"), ("xsave", "XSAVE"), ("avx512f", "AVX-512F")]:
    a, b = neh.get(k), host.get(k)
    lines.append((f"{lab:10s} {('present' if a else 'ABSENT'):>14s}   {('present' if b else 'ABSENT'):>20s}", "red" if (not a and b) else "fg"))
lines += [("", "fg"), ("# 3. Guest serial console (COM1 -> logs/kvm-nehalem-sse2k-capital.serial.log), verbatim", "dim")]
for l in serial:
    c = "fg"
    if "CPU   :" in l or "Model :" in l or "RAM   :" in l: c = "yellow"
    if l.startswith("The capital"): c = "green"
    if "prefill:" in l or "decode :" in l: c = "cyan"
    lines.append((l, c))
lines += [("", "fg"), ("# 4. Guest RAM map (HMP `info mtree -f`, -m 2G, real) - kernel loads model module at 0x0032B000 inside pc.ram", "dim")]
lines += [(l.strip(), "fg") for l in mt]
lines += [("", "fg"), ("# 5. Negative control: the default AVX2 kernel on the same -cpu Nehalem (real serial line)", "dim")] + [(l, "red") for l in neg]
print(render(f"{V}/vm_noavx_boot.png", 1400, [("QEMU + KVM, AVX hidden: llm.asm SSE2 mini OS boots and answers (Qwen3-0.6B Q8_0)", "head", lines)], size=15, title="box@llm-asm-vm  -  serial console capture"))

def readf(p): return [(l.rstrip(), "fg") for l in open(p).read().split("\n") if l.strip() != "" and "(no extra user ACL" not in l]
def colour(ls, bad):
    out = []
    for t, c in ls:
        if t.startswith("$"): c = "green"
        elif any(w in t for w in ("Permission denied", "failed", "exited immediately")): c = "red"
        elif "kvm support: enabled" in t or "user:box:rw-" in t or t.startswith("(qemu)"): c = "green" if "(qemu)" not in t else "yellow"
        out.append((t, c))
    return out
bef, aft = colour(readf(f"{D}/kvm_before.txt"), 1), colour(readf(f"{D}/kvm_after.txt"), 0)
bef.append(("", "fg")); bef.append(("=> KVM NOT usable: user box lacks rw on /dev/kvm (root:pulse-access 0660)", "red"))
aft.append(("", "fg")); aft.append(("=> KVM usable: ACL user:box:rw added with sudo setfacl; info kvm = enabled", "green"))
print(render(f"{V}/kvm_before_after.png", 1400, [("BEFORE enabling KVM", "red", bef), ("AFTER  (sudo setfacl -m u:box:rw /dev/kvm)", "green", aft)], size=13, title="KVM status, same box, same commands", gap=20))
