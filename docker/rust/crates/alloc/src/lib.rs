//! Physical bump allocator and KV/scratch arena.
//!
//! # Planned behaviour (not implemented)
//!
//! Mirrors `02-baremetal-os/runtime.asm` (`mem_init`, `sys_mmap_anon`):
//!
//! * Walk the Multiboot mmap and pick the largest usable region below
//!   `0xF0000000` (inside the 4 GiB identity map, below Local APIC MMIO)
//!   that does not overlap `[0, kernel_end)` or the `.asmbin` module.
//! * Expose a 64-byte-aligned bump allocator (`sys_mmap_anon` equivalent)
//!   used by the runner to place activation buffers and the KV cache.
//! * Arena size scales with `ctx=N` (max_seq override). For Qwen3-0.6B the
//!   assembly engine uses roughly:
//!
//!   | `ctx` | KV + scratch arena | model v2 + arena (no firmware overhead) |
//!   |------:|-------------------:|----------------------------------------:|
//!   | 2048  | ~449 MiB           | ~1063 MiB, **does not fit in 1 GiB**    |
//!   | 1024  | ~225 MiB           | ~839 MiB, tight                         |
//!   |  512  | ~113 MiB           | ~727 MiB, the 1 GiB-guest suggestion    |
//!
//! This crate is `no_std` and has no heap of its own.

#![no_std]

/// A bump pointer over a single contiguous physical region.
pub struct BumpArena {
    pub base: *mut u8,
    pub size: usize,
    pub used: usize,
}

/// Error from arena initialisation or allocation.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AllocError {
    NotImplemented,
    NoUsableRegion,
    OutOfMemory,
}

impl BumpArena {
    /// Carve an arena from a Multiboot mmap. **Not implemented.**
    pub fn from_multiboot_mmap(_mmap_base: *const u8, _mmap_len: usize) -> Result<Self, AllocError> {
        Err(AllocError::NotImplemented)
    }

    /// 64-byte-aligned bump allocation. **Not implemented.**
    pub fn alloc_aligned(&mut self, _size: usize) -> Result<*mut u8, AllocError> {
        Err(AllocError::NotImplemented)
    }
}
