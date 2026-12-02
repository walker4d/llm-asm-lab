# Docker packaging for the llm.asm mini OS

This directory packages the **no-AVX SSE2** QEMU-bootable mini OS that runs
Qwen3-0.6B (Multiboot 1 kernel, model as a Multiboot module, COM1 serial I/O).

It is **not** a fork of the upstream repo. The assembly image clones
[alesha-pro/llm.asm](https://github.com/alesha-pro/llm.asm) at the pinned
commit `31ec3af` (`31ec3af03ce17c3179488357e24adcf0b3db738e`) and builds
`make BUILD=build-sse2 SSE2=1 os && make BUILD=build-sse2 SSE2=1 isa-check`.

Two paths share the same QEMU VM configuration, 1 GiB guest-RAM cap, model
volume, and serial console:

| Path | Compose service | Status | When to use |
|---|---|---|---|
| **Assembly** (default) | `asm` | Working | Smallest footprint (~27 KB kernel), known-good SSE2 kernels, production / benchmarks |
| **Rust** (opt-in) | `rust` (`--profile rust`) | **Scaffold only — does not run the model** | Faster development and memory safety *once the port exists*; not a replacement today |

A single `docker compose up --build` starts the assembly VM with an
interactive serial console.

## Design: one Dockerfile, two targets

There is a single `Dockerfile` with `--target asm` (default) and
`--target rust`, rather than two Dockerfiles. The QEMU runtime base, the
entrypoint, and the guest knobs (`CPU`, `SMP`, `MEM`) then cannot drift
apart. `docker-compose.yml` selects the target per service.

## Prerequisites

On the **Docker host**:

- Docker Engine + Compose v2
- About 3 GB of disk for a model-free image, or ~4–5 GB if `FETCH_MODEL=1`
  (the `.asmbin` is 643 MB; the Hugging Face BF16 download is larger and is
  deleted after export)
- x86-64, or any host that can run `qemu-system-x86_64` (including Apple
  Silicon via TCG; see [KVM](#kvm-passthrough))
- Optional, for near-native speed on Linux: `/dev/kvm` readable and writable
  by you (KVM). Docker Desktop for Mac and Windows **has no `/dev/kvm`** —
  those hosts are TCG only, and TCG is far slower than KVM (on the order of
  0.4–1.6 tok/s in earlier TCG measurements; those are not hardware numbers)

Build-time packages (already installed in the image; listed so you can build
the repo outside Docker too) match the upstream READMEs and CI:

```text
nasm binutils make git curl
python3 python3-numpy          # weight export (scripts/export_weights.py)
grub-common grub-pc-bin grub-efi-amd64-bin mtools xorriso
qemu-system-x86                # runtime
```

## Build

From this directory:

```bash
# Assembly image, no model baked in (you will mount one at /models):
docker build --target asm -t llm-asm:asm --build-arg FETCH_MODEL=0 .

# Assembly image with Qwen3-0.6B fetched and converted at build time
# (needs network to Hugging Face; optional token to avoid rate limits):
mkdir -p secrets && touch secrets/hf_token   # or: printf '%s' "$HF_TOKEN" > secrets/hf_token
docker build --target asm -t llm-asm:asm --build-arg FETCH_MODEL=1 \
  --secret id=hf_token,src=secrets/hf_token .

# Also bake a GRUB hybrid ISO (requires the model):
docker build --target asm -t llm-asm:asm \
  --build-arg FETCH_MODEL=1 --build-arg BUILD_ISO=1 .

# Rust scaffold image (nightly toolchain + workspace; no model runner):
docker build --target rust -t llm-asm:rust .
```

`REPO_REF` defaults to the full hash of `31ec3af`. Override only if you
intend to move the pin.

If you already have `models/qwen3-0.6b-q8_0.asmbin` (from
`scripts/ci_fetch_model.sh 0.6b` in a clone of the repo), copy or bind-mount
it and skip the fetch:

```bash
mkdir -p models
cp /path/to/qwen3-0.6b-q8_0.asmbin models/
FETCH_MODEL=0 docker compose up --build
```

## Run the VM in the container

```bash
# Default: assembly kernel, interactive COM1 on stdio, guest RAM 1G, ctx=512.
docker compose up --build

# One-shot batch prompt, then ACPI shutdown:
PROMPT='What is the capital of Jamaica?' MAX_TOKENS=16 SHUTDOWN=1 \
  docker compose run --rm asm

# Boot the GRUB ISO instead of -kernel/-initrd (cmdline is baked into the ISO):
docker compose run --rm asm iso
```

Compose binds `./models` to `/models`. A file at
`/models/qwen3-0.6b-q8_0.asmbin` wins over a copy baked into the image.

The entrypoint boots with the same QEMU shape as the scaffolding
`run_vm.sh` (commit-time flags):

```text
qemu-system-x86_64
  -enable-kvm -cpu $CPU          # or, for TCG: -accel tcg,thread=multi -cpu $CPU
  -m $MEM -smp $SMP
  -kernel asm-llm-os.elf -initrd qwen3-0.6b-q8_0.asmbin
  -append 'prompt="..." max_tokens=N ctx=N think=0 ...'
  -nographic -no-reboot
  -device isa-debug-exit,iobase=0x501,iosize=0x02
```

Default CPU is `Nehalem` (SSE2, no AVX/AVX2/FMA/F16C). Alternatives used in
the VM scaffolding: `Westmere`, `qemu64` (SSE2 only), `Penryn`. Under KVM,
`CPU=host` is faster and still runs the SSE2 kernel.

### Environment knobs (shared by `asm` and `rust`)

| Variable | Default | Meaning |
|---|---|---|
| `CPU` | `Nehalem` | QEMU `-cpu` |
| `SMP` | `2` | QEMU `-smp` |
| `MEM` | `1G` | QEMU `-m` (guest RAM; the 1 GiB cap) |
| `MEM_LIMIT` | `2g` | Compose `mem_limit` (container cgroup; see below) |
| `ACCEL` | `auto` | `auto` (KVM if `/dev/kvm` is rw, else TCG), `kvm`, or `tcg` |
| `CTX` | `512` | Kernel cmdline `ctx=N` (KV-cache length) |
| `PROMPT` | empty | If set, batch `prompt="..."` (no double quotes inside) |
| `MAX_TOKENS` | `128` | `max_tokens=N` |
| `THINK` | `0` | Qwen3 reasoning mode |
| `SHUTDOWN` | `0` | ACPI poweroff after a batch prompt |
| `TIMEOUT` | `0` | Seconds; `0` means no `timeout(1)` wrapper |
| `FETCH_MODEL` | `1` (compose) / `0` (plain `docker build`) | Fetch + export the 0.6B model at image build |
| `BUILD_ISO` | `0` | Also run `scripts/mkiso.sh` at image build |
| `ENGINE` | set by the service | `asm` or `rust` |

### Serial console, prompts, and detach keys

`-nographic` attaches the guest COM1 serial port (`115200 8N1`) to the
container's stdio, which is why the compose services set `stdin_open: true`
and `tty: true`.

Once you see `asm-llm>` (assembly path):

| Input | Action |
|---|---|
| any text + Enter | One chat turn (KV-cache kept across turns) |
| `/clear`, `/new`, `/reset` | Reset conversation / KV-cache |
| `/more` | Continue a reply cut at `max_tokens` |
| `/think` / `/nothink` | Reasoning mode on / off |
| `/bench` | Built-in latency/throughput prompt |
| `/help` | List commands |
| `/halt` or `/quit` | Clean ACPI S5 poweroff |

Detach / kill QEMU from `-nographic`: **Ctrl-A then X**. Serial BREAK or
Ctrl-R hard-resets the guest (assembly OS).

`MODE=kernel` (the default) is required if you want `CTX` / `PROMPT` and
friends to reach the guest: they are passed with QEMU `-append`. `MODE=iso`
uses the cmdline baked into `grub.cfg` when the ISO was built.

## KVM passthrough

TCG is the safe default and is what you get on Mac/Windows Docker Desktop
and on any Linux host without a usable `/dev/kvm`. It is correct but slow.

On a Linux host with hardware virtualization:

```bash
# 1. Device exists and is a character device
ls -l /dev/kvm
# typically crw-rw---- 1 root kvm ...

# 2. Your user can use it (group kvm, or you are root)
#    If the mode is 0660 and you are not in group kvm: sudo usermod -aG kvm $USER
#    then log in again.

# 3. The CPU actually has VMX (Intel) or SVM (AMD)
#    grep -E 'vmx|svm' /proc/cpuinfo

# 4. Pass the device in, with the host kvm GID (often not 109 inside the image)
export KVM_GID=$(stat -c '%g' /dev/kvm)
docker compose -f docker-compose.yml -f docker-compose.kvm.yml up
```

The override file (`docker-compose.kvm.yml`) adds `--device /dev/kvm` and
`group_add: [$KVM_GID]`, and sets `ACCEL=kvm`. The entrypoint then uses
`-enable-kvm -cpu $CPU`. For near-native speed:

```bash
CPU=host KVM_GID=$(stat -c '%g' /dev/kvm) \
  docker compose -f docker-compose.yml -f docker-compose.kvm.yml up
```

which is `-enable-kvm -cpu host`, the same shape as `make os-run` on the
upstream tree.

**Mac / Windows Docker Desktop:** there is no `/dev/kvm`. Do not use the
KVM override; `ACCEL` will fall back to TCG. On Apple Silicon the guest is
still x86-64, emulated twice if the container itself is `linux/amd64`. Prefer
building the image for `linux/arm64` (the toolchain cross-assembles the
x86-64 kernel; `qemu-system-x86_64` then TCG-emulates the guest once).

This packaging never accesses `/dev/kvm` at *build* time.

## 1 GiB memory cap

Two different limits exist. They are easy to confuse.

1. **Guest RAM** — `MEM` (default `1G`) becomes QEMU `-m`. This is the cap
   the mini OS actually sees, and the one you use to test “does Qwen3-0.6B
   still load under 1 GiB?”
2. **Container cgroup** — compose `mem_limit` / `MEM_LIMIT`. This caps the
   QEMU *process* on the host. A 1 GiB cgroup is typically **too small** for
   QEMU plus a 1 GiB guest (the process also holds QEMU's own heap, ROM,
   and the memory-backed model/kernel files). The default `MEM_LIMIT` is
   therefore **`2g`**. Setting `MEM_LIMIT=1g` will usually have the kernel
   SIGKILL QEMU; use it only if you are deliberately testing cgroup pressure.

### Will the OS load under 1 GiB guest RAM?

The Qwen3-0.6B v2 `.asmbin` is **614 MiB** in memory (643 MB on disk). The
KV-cache + scratch **arena scales with `ctx=N`** (kernel cmdline; default in
the upstream OS is `2048`). Approximate sizes from the allocator in
`shared/transformer.asm` @ 31ec3af (Qwen3-0.6B dims, including 64-byte
alignments):

| `ctx` | Arena (KV + scratch) | Model + arena | Fits in 1 GiB guest? |
|------:|---------------------:|--------------:|---|
| 2048 (upstream default) | ~449 MiB | ~1063 MiB | **No.** Already over 1024 MiB before firmware, page tables, and the kernel. This is why the repo documents 2 GiB (`--balloon 0` “for the 649 MiB model + 449 MiB KV-cache arena”). |
| 1024 | ~225 MiB | ~839 MiB | Tight. Depends on Multiboot module placement and leftover contiguous RAM. Not relied on here. |
| **512 (this package's default)** | **~113 MiB** | **~727 MiB** | **Plausible**, not verified in this packaging tree. The kernel takes the *largest* usable mmap region that does not overlap the kernel or the module; a unfortunate layout can still OOM. |
| 256 | ~57 MiB | ~671 MiB | More headroom, shorter context. |

There is **no separate `arena=` cmdline switch**. Lower the arena by
lowering `ctx`. If the arena cannot be allocated the assembly OS prints
`[FATAL] model_init failed (arena OOM or bad header)` and stops.

The 1 GiB guest cap is **configured** here (`MEM=1G`, `CTX=512`) but was
**not empirically booted** as part of writing these files (a concurrent
worker owns QEMU/KVM on this machine). Treat the “plausible” line as
arithmetic, not a measured pass.

To run the upstream-comfortable 2 GiB guest instead:

```bash
MEM=2G CTX=2048 docker compose up
```

## Interact with the native Linux `asm-llm` runner

The bare-metal SSE2 kernel is OS-only: **Phase 1 (the Linux ELF) is not
ported to SSE2**. When the image build succeeds at
`make BUILD=build-avx1 AVX1=1 inference`, the AVX1 `asm-llm` binary is
copied to `/opt/llm-asm/bin/asm-llm`. It runs on the **container host
CPU**, not on the QEMU `Nehalem` guest, and needs AVX + SSE4.1 (Sandy
Bridge / Ivy Bridge or newer).

```bash
# Interactive chat (Linux runner):
docker compose run --rm asm linux --chat

# Equiv. flags (see 01-qwen3-inference/README.md):
docker compose run --rm asm linux \
  -m /models/qwen3-0.6b-q8_0.asmbin \
  -p "Explain how a CPU cache works in 3 concise sentences." \
  -n 128 -t 2 -c 512

# Or a one-liner without compose:
docker run --rm -it -v "$PWD/models:/models:ro" llm-asm:asm linux --chat
```

| Flag | Default | Meaning |
|---|---|---|
| `-m <path>` | required | Path to the `.asmbin` |
| `-p <text>` | built-in | User prompt |
| `-n <int>` | 128 | Max generated tokens |
| `-t <int>` | auto | Worker threads (`clone` + `futex`) |
| `-c <int>` | 2048 | KV-cache context length |
| `--chat` | off | Multi-turn chat on stdin/stdout (`/clear`, `/think`, `/quit`) |
| `--think` | off | Qwen3 reasoning mode |
| `--raw` | off | Skip the chat template |
| `--temp`, `--topp`, `--seed` | `0.0` / `0.95` / `42` | Sampling |
| `--print-tokens` | off | CSV token ids on stderr |
| `--dump-logits <path>` | none | Dump final prefill logits |
| `-h` | | Usage |

If you pass no extra args, `MODE=linux` synthesises `-m … -c $CTX -n $MAX_TOKENS`
and either `-p "$PROMPT"` or `--chat`.

## Rust path (scaffold)

See [`rust/README.md`](rust/README.md) for the Cargo workspace layout
(`loader`, `alloc`, `runner`, `kernel`, optional `linux-runner`), the
pinned nightly (`nightly-2025-11-01`), the custom
`x86_64-unknown-none-sse2` target (`-C target-cpu=x86-64`, AVX/FMA/F16C
disabled), and the `isa_check_sse2.sh` objdump scan (the counterpart of
`make … SSE2=1 isa-check`).

```bash
docker compose --profile rust up rust --build
```

Until a real `_start` and runner exist, the rust service's entrypoint
**exits with a message** and does not boot QEMU. That is intentional: this
path must not be mistaken for a working port. `BUILD_RUST_STUB=1` will
*attempt* a kernel link at image build and run the ISA check on the result;
failure is tolerated and still does not mean the model runs.

### Size and performance tradeoff (honest, unmeasured)

- **Size.** The assembly kernel is 27,164 bytes stripped. A Rust `no_std`
  kernel that pulls in `core`, a panic formatter, and the same algorithms
  will be substantially larger (typically hundreds of KB to a low-single-digit
  MB, depending on LTO and how much of the runner is ported). It will not
  approach 27 KB. The Linux rustc/cargo toolchain in the rust *image* also
  makes that image much larger than the assembly runtime image.
- **Speed.** The interesting work is the SSE2 Q8 matmul and attention. A
  careful port can get close to the assembly kernels; an idiomatic first
  port is often slower. Nothing in this tree measures that, because the
  Rust runner does not exist yet. Until there are numbers, treat “Rust is
  easier to work on, assembly is the performance and size baseline” as the
  guidance, not a claim that Rust is faster or as small.

## Layout

```text
Dockerfile                 --target asm | rust
docker-compose.yml         asm (default), rust (--profile rust)
docker-compose.kvm.yml     /dev/kvm override
entrypoint.sh              kernel | iso | linux | rust
scripts/isa_check_sse2.sh  objdump SSE2 deny-list (Rust kernel)
rust/                      Cargo workspace scaffold
models/                    optional host-provided .asmbin (bind-mounted)
secrets/hf_token           optional Hugging Face token (empty file is ok)
```

## What was not verified here

Docker is not installed on the machine these files were written on, so
`docker compose config`, a hadolint run, and a real image build were not
executed. Shell scripts were checked with `bash -n`. The Rust crates were
not compiled (the pinned nightly is not on that machine, and a successful
stub build would still not run the model). The 1 GiB guest-RAM experiment
was not booted from this tree. QEMU and `/dev/kvm` were deliberately left
alone (a concurrent worker is using them).
