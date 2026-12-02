#!/usr/bin/env bash
# Boot the llm.asm (or planned Rust) mini OS in QEMU, or run the native Linux
# asm-llm runner. Config is entirely via environment variables (see README).
set -euo pipefail

log() { printf '[llm-asm] %s\n' "$*" >&2; }
die() { log "error: $*"; exit 2; }

ENGINE=${ENGINE:-asm}          # asm | rust
MODE=${MODE:-kernel}           # kernel | iso | linux
CPU=${CPU:-Nehalem}            # no AVX; alternatives: Westmere, qemu64, Penryn, host
SMP=${SMP:-2}
MEM=${MEM:-1G}                 # QEMU guest RAM (1 GiB cap by default)
ACCEL=${ACCEL:-auto}           # auto | kvm | tcg
CTX=${CTX:-512}                # KV-cache length; 512 is the 1 GiB-guest suggestion
PROMPT=${PROMPT-}
MAX_TOKENS=${MAX_TOKENS:-128}
THINK=${THINK:-0}
RAW=${RAW:-0}
SHUTDOWN=${SHUTDOWN:-0}
TEMP=${TEMP:-0.0}
TOPP=${TOPP:-0.95}
SEED=${SEED:-42}
PRINT_TOKENS=${PRINT_TOKENS:-0}
SINGLE_TURN=${SINGLE_TURN:-0}
THREADS=${THREADS:-0}          # 0 = all online cores (kernel cmdline)
TIMEOUT=${TIMEOUT:-0}          # 0 = no timeout (interactive); seconds for batch
INTERACTIVE=${INTERACTIVE:-auto}

PREFIX=${PREFIX:-/opt/llm-asm}
KERNEL=${KERNEL:-$PREFIX/kernel/asm-llm-os.elf}
ISO=${ISO:-$PREFIX/images/asm-llm-os-sse2.iso}
RUST_KERNEL=${RUST_KERNEL:-$PREFIX/kernel/llm-asm-rust.elf}
LINUX_RUNNER=${LINUX_RUNNER:-$PREFIX/bin/asm-llm}
MODEL_NAME=qwen3-0.6b-q8_0.asmbin

# Volume mount (/models) wins over a model baked into the image.
if [[ -r /models/$MODEL_NAME ]]; then
  MODEL=${MODEL:-/models/$MODEL_NAME}
elif [[ -r $PREFIX/models/$MODEL_NAME ]]; then
  MODEL=${MODEL:-$PREFIX/models/$MODEL_NAME}
else
  MODEL=${MODEL:-}
fi

usage() {
  cat <<'EOF'
usage: entrypoint.sh [kernel|iso|linux|rust] [args...]

  kernel  (default)  QEMU -kernel/-initrd, serial on stdio. Cmdline knobs work.
  iso                QEMU -cdrom the GRUB hybrid ISO (BIOS). Cmdline is baked in.
  linux              Native Linux asm-llm runner (AVX1 build; needs host AVX).
  rust               QEMU-boot the Rust kernel if present; otherwise exits with
                     a scaffold message (the Rust path does not run the model).

Environment: ENGINE, MODE, CPU, SMP, MEM, ACCEL, CTX, PROMPT, MAX_TOKENS,
THINK, RAW, SHUTDOWN, TEMP, TOPP, SEED, PRINT_TOKENS, SINGLE_TURN, THREADS,
TIMEOUT, INTERACTIVE, MODEL, KERNEL, ISO, RUST_KERNEL, LINUX_RUNNER.
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

# First positional arg may select the mode (and, for rust, the engine).
case "${1:-}" in
  kernel|iso|linux)
    MODE=$1; shift
    ;;
  rust)
    ENGINE=rust
    MODE=${MODE:-kernel}
    shift
    ;;
esac

resolve_accel() {
  case "$ACCEL" in
    auto)
      if [[ -r /dev/kvm && -w /dev/kvm ]]; then
        ACCEL=kvm
      else
        ACCEL=tcg
        if [[ -e /dev/kvm && ( ! -r /dev/kvm || ! -w /dev/kvm ) ]]; then
          log " /dev/kvm exists but is not read-writable for this user; using TCG."
          log " Pass --device /dev/kvm and matching group_add (see docker-compose.kvm.yml)."
        fi
      fi
      ;;
    kvm)
      if [[ ! -r /dev/kvm || ! -w /dev/kvm ]]; then
        die "ACCEL=kvm but /dev/kvm is missing or not read-writable. On Linux use docker-compose.kvm.yml and export KVM_GID=\$(stat -c %g /dev/kvm). Docker Desktop for Mac/Windows has no KVM; use TCG."
      fi
      ;;
    tcg) ;;
    *) die "ACCEL must be auto, kvm, or tcg (got '$ACCEL')" ;;
  esac
}

qemu_accel_args() {
  if [[ "$ACCEL" == kvm ]]; then
    # Match run_vm.sh: -enable-kvm -cpu $CPU. For near-native, set CPU=host.
    ACC_ARGS=(-enable-kvm -cpu "$CPU")
  else
    ACC_ARGS=(-accel tcg,thread=multi -cpu "$CPU")
  fi
}

build_append() {
  # Multiboot cmdline. prompt= is omitted when empty so the REPL starts cleanly.
  local parts=()
  if [[ -n "$PROMPT" ]]; then
    # Kernel parser takes prompt="...". Reject embedded quotes rather than guess.
    if [[ "$PROMPT" == *\"* ]]; then
      die "PROMPT must not contain double quotes (kernel cmdline is prompt=\"...\")"
    fi
    parts+=("prompt=\"$PROMPT\"")
  fi
  parts+=("max_tokens=$MAX_TOKENS" "ctx=$CTX" "think=$THINK" "raw=$RAW")
  parts+=("shutdown=$SHUTDOWN" "temp=$TEMP" "topp=$TOPP" "seed=$SEED")
  parts+=("print_tokens=$PRINT_TOKENS" "single_turn=$SINGLE_TURN")
  if [[ "$THREADS" != "0" ]]; then
    parts+=("threads=$THREADS")
  fi
  APPEND="${parts[*]}"
}

is_interactive() {
  case "$INTERACTIVE" in
    1|yes|true) return 0 ;;
    0|no|false) return 1 ;;
    auto)
      if [[ -t 0 && -t 1 && -z "$PROMPT" && "$SHUTDOWN" != "1" ]]; then
        return 0
      fi
      return 1
      ;;
    *) die "INTERACTIVE must be auto, 1, or 0" ;;
  esac
}

run_qemu() {
  local extra=("$@")
  resolve_accel
  qemu_accel_args
  log "engine=$ENGINE mode=$MODE accel=$ACCEL cpu=$CPU smp=$SMP mem=$MEM ctx=$CTX"
  # -nographic: COM1 on stdio, QEMU monitor on mux. Detach / quit: Ctrl-A X.
  # isa-debug-exit matches the repo OS ACPI fallback (iobase 0x501).
  local cmd=(qemu-system-x86_64
    "${ACC_ARGS[@]}"
    -m "$MEM"
    -smp "$SMP"
    -nographic
    -no-reboot
    -device isa-debug-exit,iobase=0x501,iosize=0x02
    "${extra[@]}"
  )
  log "cmd: ${cmd[*]}"
  log "serial is the guest console (115200 8N1). Detach: Ctrl-A X. Guest halt: /halt or /quit."
  if [[ "${TIMEOUT}" != "0" ]]; then
    exec timeout -k 5 "$TIMEOUT" "${cmd[@]}"
  fi
  exec "${cmd[@]}"
}

require_model() {
  [[ -n "$MODEL" && -r "$MODEL" ]] || die \
    "model not found. Bake it with FETCH_MODEL=1 at build time, or mount it at /models/${MODEL_NAME} (see README)."
}

case "$MODE" in
  linux)
    [[ -x "$LINUX_RUNNER" ]] || die "Linux runner not in this image ($LINUX_RUNNER). The SSE2 build is OS-only; the runner is an AVX1 ELF and is copied when the builder could produce it."
    log "native Linux runner: $LINUX_RUNNER (needs AVX + SSE4.1 on the *container host* CPU, not the QEMU guest)."
    if [[ $# -gt 0 ]]; then
      exec "$LINUX_RUNNER" "$@"
    fi
    args=(-m "${MODEL:-/models/$MODEL_NAME}" -c "$CTX" -n "$MAX_TOKENS" --temp "$TEMP" --topp "$TOPP" --seed "$SEED")
    [[ -n "$MODEL" && -r "$MODEL" ]] || die "model not found for linux mode"
    if [[ "$THINK" == "1" ]]; then args+=(--think); fi
    if [[ "$RAW" == "1" ]]; then args+=(--raw); fi
    if [[ "$PRINT_TOKENS" == "1" ]]; then args+=(--print-tokens); fi
    if [[ -n "${LINUX_THREADS:-}" ]]; then args+=(-t "$LINUX_THREADS"); fi
    if [[ -n "$PROMPT" ]]; then
      args+=(-p "$PROMPT")
    else
      args+=(--chat)
    fi
    exec "$LINUX_RUNNER" "${args[@]}"
    ;;
  iso)
    if [[ "$ENGINE" == rust ]]; then
      ISO=${ISO_RUST:-$PREFIX/images/llm-asm-rust.iso}
    fi
    [[ -r "$ISO" ]] || die "ISO not found at $ISO (kernel mode does not need an ISO; or rebuild with BUILD_ISO=1)."
    log "ISO cmdline is baked into grub.cfg at image-build time; CTX/PROMPT env vars do not apply. Use MODE=kernel to pass them."
    run_qemu -cdrom "$ISO" -boot d
    ;;
  kernel)
    if [[ "$ENGINE" == rust ]]; then
      [[ -r "$RUST_KERNEL" ]] || {
        log "Rust kernel is not present at $RUST_KERNEL."
        log "The Rust path is a documented scaffold (loader / alloc / runner crates) and does not run Qwen3 yet."
        log "See /opt/llm-rust/README.md and the packaging README for the planned layout and build steps."
        exit 2
      }
      require_model
      build_append
      run_qemu -kernel "$RUST_KERNEL" -initrd "$MODEL" -append "$APPEND"
    else
      [[ -r "$KERNEL" ]] || die "assembly kernel not found at $KERNEL"
      require_model
      build_append
      run_qemu -kernel "$KERNEL" -initrd "$MODEL" -append "$APPEND"
    fi
    ;;
  *)
    die "unknown MODE='$MODE'"
    ;;
esac
