#!/usr/bin/env bash
# Boot the llm.asm bare-metal OS headless in QEMU, serial -> log file, batch prompt, then power off.
# usage: ./run_vm.sh [logname]      (config in vm.conf, override with env vars e.g. CPU=qemu64 SMP=1)
set -u
cd "$(dirname "$0")"
. ./vm.conf
NAME=${1:-boot-$CPU-$SMP}
LOG=logs/$NAME.serial.log
[ -r "$KERNEL" ] || { echo "missing kernel $KERNEL" >&2; exit 2; }
[ -r "$MODEL" ]  || { echo "missing model $MODEL (run: cd $REPO && bash scripts/ci_fetch_model.sh 0.6b)" >&2; exit 2; }
if [ "$ACCEL" = auto ]; then
  if [ -r /dev/kvm ] && [ -w /dev/kvm ]; then ACCEL=kvm; else ACCEL=tcg; fi
fi
if [ "$ACCEL" = kvm ]; then ACC=(-enable-kvm -cpu "$CPU"); else ACC=(-accel tcg,thread=multi -cpu "$CPU"); fi
APPEND="prompt=\"$PROMPT\" max_tokens=$MAX_TOKENS ctx=$CTX think=0 shutdown=1"
CMD=(qemu-system-x86_64 "${ACC[@]}" -m "$RAM" -smp "$SMP"
  -kernel "$KERNEL" -initrd "$MODEL" -append "$APPEND"
  -display none -no-reboot -serial "file:$LOG" -monitor none
  -device isa-debug-exit,iobase=0x501,iosize=0x02)
{ echo "# accel=$ACCEL cpu=$CPU smp=$SMP ram=$RAM"; printf '%q ' "${CMD[@]}"; echo; } | tee "logs/$NAME.cmd"
: > "$LOG"
start=$(date +%s)
timeout -k 5 "$TIMEOUT" "${CMD[@]}"; rc=$?
echo "qemu exit=$rc (timeout=124; isa-debug-exit gives odd codes e.g. 1/3) elapsed=$(( $(date +%s)-start ))s log=$LOG"
