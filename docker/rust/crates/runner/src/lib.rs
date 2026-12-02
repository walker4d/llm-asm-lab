//! Qwen3 Q8_0 inference over the `.asmbin` v1/v2 format, SSE2 only.
//!
//! # Planned behaviour (not implemented)
//!
//! Port the kernels in `shared/math.asm`, `shared/matmul_sse2.asm`,
//! `shared/tokenizer.asm`, and `shared/transformer.asm` (`SSE2=1`,
//! `FAST_Q8=1`) to `core::arch::x86_64` / raw `asm!` under
//! `target-cpu=x86-64` and with AVX/AVX2/FMA/F16C disabled.
//!
//! The public surface should match the assembly engine's cmdline /
//! `asm-llm` flags enough that the same GRUB/QEMU `-append` string works:
//! `prompt=`, `max_tokens=`, `ctx=`, `threads=`, `think=`, `raw=`,
//! `temp=`, `topp=`, `seed=`, `print_tokens=`, `shutdown=`, `single_turn=`.
//!
//! A completed port must pass `isa_check_sse2.sh` (or
//! `scripts/check_isa.py --profile sse2`) on the linked kernel: no VEX
//! instruction, no SSSE3+, no BMI.
//!
//! This crate is `no_std`. It does not yet perform a forward pass.

#![no_std]

use llm_asm_loader::AsmbinImage;

/// Runtime options parsed from the Multiboot kernel cmdline.
#[derive(Clone, Debug)]
pub struct RunOptions {
    pub ctx: u32,
    pub max_tokens: u32,
    pub think: bool,
    pub raw: bool,
    pub temp: f32,
    pub topp: f32,
    pub seed: u64,
    pub shutdown: bool,
}

impl Default for RunOptions {
    fn default() -> Self {
        Self {
            ctx: 512,
            max_tokens: 128,
            think: false,
            raw: false,
            temp: 0.0,
            topp: 0.95,
            seed: 42,
            shutdown: false,
        }
    }
}

/// Run one prompt or enter the REPL. **Not implemented.**
pub fn run(_model: &AsmbinImage, _opts: &RunOptions) -> Result<(), RunError> {
    Err(RunError::NotImplemented)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RunError {
    NotImplemented,
    ArenaOom,
    BadHeader,
}
