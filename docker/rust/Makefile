# Helpers for the planned Rust path. A successful recipe is not a working OS.
# Requires the pinned nightly from rust-toolchain.toml (rust-src, llvm-tools).
RUST_TARGET := x86_64-unknown-none-sse2.json
KERNEL_ELF64 := target/x86_64-unknown-none-sse2/release/llm-asm-kernel
KERNEL_ELF32 := ../images/llm-asm-rust.elf
# In the Docker rust image the script is on PATH; in the packaging tree it
# lives at ../scripts/isa_check_sse2.sh.
ISA_CHECK ?= $(shell command -v isa_check_sse2.sh 2>/dev/null || echo ../scripts/isa_check_sse2.sh)

.PHONY: help kernel linux-runner isa-check clean

help:
	@echo "Rust scaffold (does not run Qwen3)."
	@echo "  make kernel        # attempt no_std kernel link + elf32 wrap"
	@echo "  make isa-check     # objdump SSE2 deny-list scan"
	@echo "  make linux-runner  # host std binary (prints 'not implemented')"
	@echo "  make clean"

kernel:
	cargo build -p llm-asm-kernel --release --target $(RUST_TARGET) \
		-Z build-std=core,compiler_builtins \
		-Z build-std-features=compiler-builtins-mem
	mkdir -p $(dir $(KERNEL_ELF32))
	objcopy -O elf32-i386 $(KERNEL_ELF64) $(KERNEL_ELF32)
	@echo "wrote $(KERNEL_ELF32); this is a scaffold, not a model runner"

isa-check: kernel
	$(ISA_CHECK) $(KERNEL_ELF32)

linux-runner:
	cargo build -p llm-asm-linux-runner --release --target x86_64-unknown-linux-gnu

clean:
	cargo clean
	rm -f $(KERNEL_ELF32)
