//! Optional `std` Linux userland runner (planned).
//!
//! Intended to mirror `build/asm-llm` / `build-avx1/asm-llm` flags:
//! `-m -p -n -t -c --chat --think --raw --temp --topp --seed --print-tokens`.
//! Build this package for the *host* triple (it needs `std`); do not use
//! the `x86_64-unknown-none-sse2` target.
//!
//! There is no SSE2 port of the assembly Linux runner today (Phase 1 is
//! AVX2 or AVX1 only). A Rust host runner could legitimately target SSE2
//! with the same `target-cpu=x86-64` rustflags, which is one reason this
//! path exists.
//!
//! **Not implemented** — this binary only prints that fact.

fn main() {
    eprintln!(
        "llm-asm-linux-runner: scaffold only; it does not load .asmbin files or generate tokens."
    );
    eprintln!("Planned flags: -m <path> [-p <text>] [-n N] [-t N] [-c N] [--chat] [--think] ...");
    std::process::exit(2);
}
