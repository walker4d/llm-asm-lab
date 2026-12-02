//! Planned `no_std` / `no_main` Multiboot 1 kernel.
//!
//! This file is a **scaffold**. It does not enter long mode, parse Multiboot,
//! load Qwen3, or speak the `asm-llm>` protocol. A future port would:
//!
//! 1. Carry a Multiboot 1 header in `.multiboot` (magic `0x1BADB002`) so
//!    QEMU `-kernel` and GRUB2 accept the ELF32-wrapped image.
//! 2. Bootstrap 32-bit protected mode → 4-level identity map (0–4 GiB, 2 MiB
//!    pages, UC at `0xFE000000..`) → 64-bit long mode, as `boot.asm` does.
//! 3. Enable SSE2 (CR0.EM clear, CR0.MP, CR4.OSFXSR) and *not* require AVX.
//! 4. Call [`llm_asm_loader`], [`llm_asm_alloc`], [`llm_asm_runner`] and
//!    poll COM1 (`0x3F8`, 115200 8N1) for the same console commands as the
//!    assembly OS (`/clear`, `/think`, `/halt`, …).
//!
//! Build (from `rust/`):
//!
//! ```text
//! cargo +nightly-2025-11-01 build -p llm-asm-kernel --release \
//!   --target x86_64-unknown-none-sse2.json
//! objcopy -O elf32-i386 \
//!   target/x86_64-unknown-none-sse2/release/llm-asm-kernel \
//!   llm-asm-rust.elf
//! isa_check_sse2.sh llm-asm-rust.elf
//! ```
//!
//! Until that build exists, `docker compose --profile rust up rust` exits
//! with a clear "scaffold, not implemented" message from the entrypoint.

#![no_std]
#![no_main]

// A real `_start` must be a 32-bit Multiboot entry (see boot.asm). It is
// not provided here so a half-written stub cannot be mistaken for a bootable
// kernel. The linker script still names ENTRY(_start).

use core::panic::PanicInfo;

#[panic_handler]
fn panic(_info: &PanicInfo) -> ! {
    loop {
        // A completed kernel would write to COM1 and `hlt`.
    }
}
