//! Multiboot 1 info parser and zero-copy `.asmbin` binder.
//!
//! # Planned behaviour (not implemented)
//!
//! The assembly OS (`02-baremetal-os`, commit 31ec3af) does the following,
//! which this crate is meant to reproduce:
//!
//! * Verify Multiboot 1 magic `0x2BADB002` and walk the Multiboot info
//!   structure (memory map, module list).
//! * Bind the first Multiboot *module* as the Qwen3 `.asmbin` at its
//!   physical address (the QEMU `-initrd` / GRUB `module` path). Validate
//!   the 128-byte header magic `ASML`, version 1 (FP32 scales) or 2
//!   (FP16 scales, `HDR_FLAG_FP16_SCALES = 4`), and the dimension fields
//!   (`dim=1024`, `hidden_dim=3072`, `n_layers=28`, … for Qwen3-0.6B).
//! * Hand the image base/length and the Multiboot mmap to [`llm_asm_alloc`]
//!   so the KV/scratch arena is carved from the largest usable region that
//!   does not overlap the kernel or the module.
//!
//! This crate is `no_std`. It does not yet parse anything.

#![no_std]

/// Multiboot 1 bootloader magic placed in EAX at entry.
pub const MULTIBOOT1_BOOTLOADER_MAGIC: u32 = 0x2BAD_B002;
/// Multiboot 1 header magic in the kernel image (`0x1BADB002`).
pub const MULTIBOOT1_HEADER_MAGIC: u32 = 0x1BAD_B002;
/// `.asmbin` file / module magic (`"ASML"`).
pub const ASMBIN_MAGIC: [u8; 4] = *b"ASML";

/// Placeholder for a validated, memory-resident `.asmbin`.
#[derive(Clone, Copy, Debug)]
pub struct AsmbinImage {
    pub base: *const u8,
    pub len: usize,
}

// Raw pointers are not Send/Sync by default; a future implementation will
// document the aliasing rules of the identity-mapped module.
unsafe impl Send for AsmbinImage {}
unsafe impl Sync for AsmbinImage {}

/// Bind a Multiboot module as an `.asmbin`. **Not implemented.**
pub fn bind_module(_base: *const u8, _len: usize) -> Result<AsmbinImage, LoadError> {
    Err(LoadError::NotImplemented)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum LoadError {
    NotImplemented,
    BadMultibootMagic,
    MissingModule,
    BadAsmbinHeader,
}

#[cfg(test)]
mod tests {
    // Tests would run on a std host; the crate itself stays no_std.
}
