#!/usr/bin/env bash
# Boot the GRUB hybrid ISO (images/asm-llm-os-sse2.iso) headless; BIOS (SeaBIOS) only. Same vm.conf knobs.
set -u; cd "$(dirname "$0")"; . ./vm.conf
NAME=${1:-iso-$CPU-$SMP}; LOG=logs/$NAME.serial.log
ISO=${ISO:-images/asm-llm-os-sse2.iso}
if [ "$ACCEL" = auto ]; then [ -r /dev/kvm ] && [ -w /dev/kvm ] && ACCEL=kvm || ACCEL=tcg; fi
if [ "$ACCEL" = kvm ]; then ACC=(-enable-kvm -cpu "$CPU"); else ACC=(-accel tcg,thread=multi -cpu "$CPU"); fi
: > "$LOG"
timeout -k 5 "$TIMEOUT" qemu-system-x86_64 "${ACC[@]}" -m "$RAM" -smp "$SMP" -cdrom "$ISO" -boot d \
  -display none -no-reboot -serial "file:$LOG" -monitor none -device isa-debug-exit,iobase=0x501,iosize=0x02
echo "qemu exit=$? log=$LOG"
