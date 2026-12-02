#!/usr/bin/env bash
# 1 GiB cap test (a): SSE2 OS kernel under KVM -cpu Nehalem, sweeping guest RAM (-m) and ctx.
cd "$(dirname "$0")"
for ctx in 512 2048 4096; do for m in 1G 896M 768M 1280M 1536M; do
  sudo -n setfacl -m u:box:rw /dev/kvm
  n=mem-$m-ctx$ctx
  ACCEL=kvm CPU=Nehalem SMP=2 RAM=$m CTX=$ctx MAX_TOKENS=32 TIMEOUT=60 ./run_vm.sh $n >logs/$n.out 2>&1
  echo "== -m $m ctx=$ctx :: $(grep -E 'RAM  |Model' logs/$n.serial.log | tr -s ' ' | tr '\n' '|')"
  grep -E "^The |FATAL|rror|Out of|PANIC|prefill|decode " logs/$n.serial.log | head -5
  [ -s logs/$n.serial.log ] || echo "(empty serial)"; tail -n 3 logs/$n.out | head -2
done; done
