#!/usr/bin/env python3
"""Architecture diagram (graphviz). Numbers come from real runs: logs/min_sweep.txt, logs/mem_sweep.txt, bench/results.csv."""
import csv, os, subprocess
V = os.path.dirname(os.path.abspath(__file__)); B = f"{V}/../bench"
rows = list(csv.DictReader(open(f"{B}/results.csv")))
def g(mem, item):
    for r in rows:
        if r["config"] == "baseline" and r["mem_limit"] == mem and r["set"] == "speed" and r["item"] == item: return r
p4 = g("1G", "p4k"); p4txt = (f"native runner, ctx 4096, {p4['prompt_tokens']}-tok prompt: memory.peak {p4['mem_peak_mib']} MiB, OOM {'YES' if p4['oom']=='1' else 'no'}" if p4 else "native 4K bench: pending")
dot = f'''digraph G {{
  rankdir=TB; nodesep=0.35; ranksep=0.45; fontname="DejaVu Sans"; bgcolor="white"; compound=true;
  node [shape=box, style="rounded,filled", fontname="DejaVu Sans", fontsize=13, fillcolor="#eef3fb", color="#4a6fa5"];
  edge [color="#4a6fa5", fontname="DejaVu Sans", fontsize=11];
  labelloc=t; label=<<B>llm.asm no-AVX virtualization setup (SSE2 mini OS + Qwen3-0.6B Q8_0)</B>>; fontsize=18;
  subgraph cluster_host {{ label=<<B>Host: Linux 6.12, Xeon 8 vCPU, 16 GB<BR/>/dev/kvm enabled via ACL u:box:rw</B>>; style="rounded,dashed"; color="#777777"; fontsize=13;
    qemu [label=<<B>QEMU 10.0.13</B><BR/>accel: <B>KVM</B> (fallback TCG: 1-2 tok/s)<BR/>-cpu <B>Nehalem</B> (AVX / AVX2 / FMA hidden), -smp 2..4<BR/>-kernel asm-llm-os.elf<BR/>-initrd qwen3-0.6b-q8_0.asmbin>];
    native [label=<<B>Native Linux runner</B> build-avx1/asm-llm (AVX1)<BR/>run inside cgroup v2: <B>memory.max=1G</B>, swap 0>, fillcolor="#fdf1e3", color="#c9822b"];
    subgraph cluster_guest {{ label=<<B>Guest RAM  (-m 1G = 1 GiB boundary)</B>>; style="filled,dashed,rounded"; fillcolor="#fff8f0"; color="#d9534f"; penwidth=2.5; fontsize=13;
      grub [label=<<B>Multiboot 1 loader</B><BR/>(QEMU -kernel direct, or GRUB2 for the ISO)<BR/>puts model module at 0x0032B000>];
      kern [label=<<B>Mini OS kernel</B> asm-llm-os.elf (32 KB, SSE2 only)<BR/>shared/matmul_sse2.asm, SMP via INIT-SIPI-SIPI,<BR/>COM1 serial console, ACPI poweroff>];
      arena [label=<<B>Runner arena</B>: KV cache + scratch<BR/>ctx 512 = 113 MiB<BR/>ctx 2048 = 449 MiB<BR/>ctx 4096 = 898 MiB>, fillcolor="#fde7e7", color="#d9534f"];
      model [label=<<B>Qwen3-0.6B Q8_0 module</B><BR/>614 MiB, zero-copy, 28 layers>, fillcolor="#e6f4ea", color="#3d8b5a"];
    }}
  }}
  host_cpu [label=<<B>Serial log</B> (logs/*.serial.log)<BR/>"The capital of Jamaica is Kingston."<BR/>KVM Nehalem: prefill 44 tok/s<BR/>decode 31-46 tok/s>, shape=note, fillcolor="#f4f4f4", color="#999999"];
  qemu -> grub [label=" boot"]; grub -> kern; kern -> arena [label=" carve from largest RAM region"]; kern -> model [label=" bind"]; kern -> host_cpu [label=" COM1", style=dashed];
  cap [shape=note, fillcolor="#fff3cd", color="#c9a227", label=<<B>1 GiB cap test results (real runs)</B><BR ALIGN="LEFT"/>QEMU -m 1G, ctx=512: boots, loads model, answers Kingston (min working -m = 736M)<BR ALIGN="LEFT"/>QEMU -m 1G, ctx=2048: FATAL model_init failed (arena OOM)  (min -m = 1072M)<BR ALIGN="LEFT"/>QEMU -m 1G, ctx=4096: FATAL model_init failed (arena OOM)  (min -m = 1520M)<BR ALIGN="LEFT"/>cgroup memory.max=1G, native -c 512/2048/4096: answers, no OOM<BR ALIGN="LEFT"/>{p4txt}<BR ALIGN="LEFT"/>>];
  qemu -> native [style=invis];
  arena -> model [style=invis]; arena -> cap [style=invis]; model -> cap [style=invis]; native -> cap [style=dashed, color="#c9822b", label=" cgroup cap"];
}}'''
open(f"{V}/data/arch.dot", "w").write(dot)
subprocess.run(["dot", "-Tpng", "-Gdpi=100", f"{V}/data/arch.dot", "-o", f"{V}/architecture.png"], check=True)
from PIL import Image
im = Image.open(f"{V}/architecture.png"); print(im.size)
