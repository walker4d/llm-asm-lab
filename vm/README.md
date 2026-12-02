# llm.asm no-AVX VM scaffolding (outside the repo's core logic)
Repo: /workspace/llm-asm-review (alesha-pro/llm.asm @ 31ec3af, unmodified; only untracked build-sse2/, build-avx1/, models/ added).

## Build (SSE2 baseline = no AVX/AVX2/FMA/F16C/SSSE3; bare-metal OS only, Linux phases are not ported to SSE2)
    cd /workspace/llm-asm-review
    make BUILD=build-sse2 SSE2=1 os            # -> build-sse2/asm-llm-os.elf (uses shared/matmul_sse2.asm)
    make BUILD=build-sse2 SSE2=1 isa-check     # -> "5544 instructions, 0 beyond SSE2"
    # Linux runner fallback is AVX1 (Sandy Bridge+), not SSE2:
    make BUILD=build-avx1 AVX1=1 inference os && make BUILD=build-avx1 AVX1=1 isa-check
    bash scripts/ci_fetch_model.sh 0.6b        # -> models/qwen3-0.6b-q8_0.asmbin (643 MB, pinned HF rev, sha256-verified)
## Boot
    ./run_vm.sh [logname]      # -kernel/-initrd direct boot, serial -> logs/<name>.serial.log, vm.conf knobs
    CPU=qemu64 SMP=1 ./run_vm.sh qemu64-1cpu
    CPU=Westmere SMP=4 MAX_TOKENS=32 ./run_vm.sh westmere-4cpu
    CPU=Westmere SMP=4 ./run_iso.sh iso-westmere-4cpu     # GRUB ISO (BIOS); stays at interactive prompt, so timeout kills it
    # ISO built with: bash scripts/mkiso.sh build-sse2/asm-llm-os.elf models/qwen3-0.6b-q8_0.asmbin images/asm-llm-os-sse2.iso '<cmdline>'
Accel: KVM is used only if /dev/kvm is rw for the user. Here it is root:pulse-access 0660 and user `box` is not in it -> TCG (software emulation, very slow; tok/s here are NOT hardware numbers).
Negative control: default AVX2 kernel (build/asm-llm-os.elf) on -cpu Nehalem prints "[FATAL] CPU lacks AVX2+FMA+XSAVE".
