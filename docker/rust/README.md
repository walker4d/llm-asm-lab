# Rust path (scaffold / planned)

This tree is a **planned** reimplementation of the llm.asm mini OS loader,
allocators, and runner in Rust. It is **not functional**: it does not boot a
working kernel, it does not load `.asmbin` weights, and it does not generate
tokens. The assembly path is the one that runs.

It exists so the layout, the SSE2-only custom target, the Docker `rust`
image, and the ISA check have a concrete tree to ship.

## Why this path

| | Assembly (default) | Rust (this tree) |
|---|---|---|
| Status | Works (llm.asm @ 31ec3af, SSE2 OS) | Scaffold only |
| Footprint | ~27 KB Multiboot kernel | Expected much larger (core + rustc codegen) |
| Safety | Hand-written NASM | Memory safety in the safe subset; `unsafe` still needed for boot, MMIO, SIMD |
| Development | Expert-level asm | Faster iteration once the boot stub exists |
| Perf | Baseline to beat | Honest expectation: similar algorithm, typically somewhat slower until kernels are tuned; not measured |

Use **assembly** when you want the smallest image and the known-good SSE2
OS. Use **Rust** when you are developing the port (type-checked allocators,
tests on the host runner, fewer foot-guns in the parser). Do not switch
production boots to Rust until the port actually runs and passes parity.

## Workspace

```
rust/
  rust-toolchain.toml          nightly-2025-11-01 + rust-src, llvm-tools
  x86_64-unknown-none-sse2.json
  .cargo/config.toml           target-cpu=x86-64, -avx/-avx2/-fma/-f16c
  Cargo.toml                   workspace
  crates/loader/               Multiboot1 + .asmbin binder (no_std)
  crates/alloc/                bump / arena over mmap (no_std)
  crates/runner/               Q8 inference, SSE2 only (no_std)
  crates/kernel/               Multiboot1 entry, links the three above
  crates/linux-runner/         optional std host runner (mirrors asm-llm flags)
```

Shared with the assembly path (unchanged): the QEMU VM config (`CPU`,
`SMP`, `MEM=1G`, compose `mem_limit`), the `.asmbin` model, GRUB ISO +
QEMU `-kernel`/`-initrd` boot, and the COM1 serial console.

## Build steps (planned; expected to fail until `_start` exists)

From this directory, on a machine with the pinned nightly:

```bash
# Bare-metal kernel (custom target, build-std).
cargo build -p llm-asm-kernel --release --target x86_64-unknown-none-sse2.json \
  -Z build-std=core,compiler_builtins \
  -Z build-std-features=compiler-builtins-mem
objcopy -O elf32-i386 \
  target/x86_64-unknown-none-sse2/release/llm-asm-kernel \
  llm-asm-rust.elf

# Reject any VEX / AVX / SSE3+ instruction in the linked kernel.
../scripts/isa_check_sse2.sh llm-asm-rust.elf

# Optional ISO (same mkiso.sh as the assembly OS, once the kernel exists):
# bash /src/scripts/mkiso.sh llm-asm-rust.elf \
#     /models/qwen3-0.6b-q8_0.asmbin llm-asm-rust.iso 'ctx=512 think=0'

# Optional host runner (std, host triple — not the none target):
cargo build -p llm-asm-linux-runner --release --target x86_64-unknown-linux-gnu
```

`make kernel`, `make isa-check`, and `make linux-runner` wrap the same
commands. The Docker rust image already contains this tree and the
nightly toolchain (`WORKDIR /opt/llm-rust`).

## ISA restriction

The custom target and `.cargo/config.toml` rustflags both set

```text
-C target-cpu=x86-64
-C target-feature=+sse,+sse2,-sse3,-ssse3,-sse4.1,-sse4.2,-avx,-avx2,-fma,-f16c
```

so rustc/LLVM must not emit AVX. After every kernel link, run
`isa_check_sse2.sh` (objdump deny-list, including any `v*` VEX form).
That is the Rust counterpart of `make BUILD=build-sse2 SSE2=1 isa-check`.
