#!/usr/bin/env bash
# KVM re-run matrix (calls run_vm.sh with different env). Output summary to logs/kvm_matrix.txt
cd "$(dirname "$0")"; sudo -n setfacl -m u:box:rw /dev/kvm; R=/workspace/llm-asm-review
run(){ n=$1; shift; sudo -n setfacl -m u:box:rw /dev/kvm; env ACCEL=kvm "$@" TIMEOUT=200 ./run_vm.sh $n >logs/$n.out 2>&1; echo "== $n ($*)"; grep -E "CPU  |Model|prefill|decode|FATAL" logs/$n.serial.log; head -1 logs/$n.cmd; }
P="Write a short paragraph about Jamaica."
run kvm-host-sse2k CPU=host SMP=4 MAX_TOKENS=64 PROMPT="$P"
run kvm-nehalem-sse2k CPU=Nehalem SMP=4 MAX_TOKENS=64 PROMPT="$P"
run kvm-host-avx2k CPU=host SMP=4 MAX_TOKENS=64 KERNEL=$R/build/asm-llm-os.elf PROMPT="$P"
run kvm-host-avx2k-capital CPU=host SMP=4 MAX_TOKENS=32 KERNEL=$R/build/asm-llm-os.elf
run kvm-nehalem-avx2k CPU=Nehalem SMP=4 MAX_TOKENS=16 KERNEL=$R/build/asm-llm-os.elf
run kvm-nehalem-sse2k-capital CPU=Nehalem SMP=4 MAX_TOKENS=32
run kvm-host-sse2k-capital CPU=host SMP=4 MAX_TOKENS=32
echo ALLDONE
