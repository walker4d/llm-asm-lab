# syntax=docker/dockerfile:1
# =============================================================================
# llm.asm mini OS — Docker packaging
#
# One Dockerfile, two targets (chosen over a pair of Dockerfiles so the QEMU
# runtime, guest CPU/memory knobs, and entrypoint stay in lock-step):
#
#   docker build --target asm  -t llm-asm:asm  .     # default; working path
#   docker build --target rust -t llm-asm:rust .     # scaffold / planned path
#
# The assembly target clones alesha-pro/llm.asm at a pinned commit, builds the
# no-AVX SSE2 Multiboot kernel, optionally fetches/converts Qwen3-0.6B, and
# runs `make isa-check`. The Rust target installs a pinned nightly toolchain
# and copies the Cargo workspace scaffold; it does NOT produce a model runner.
# =============================================================================

ARG DEBIAN_IMAGE=debian:bookworm-slim

# ---------------------------------------------------------------------------
# Shared QEMU runtime (no toolchain). Used by both asm and rust final stages.
# ---------------------------------------------------------------------------
FROM ${DEBIAN_IMAGE} AS runtime-base

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
        qemu-system-x86 \
        ca-certificates \
        tini \
    && rm -rf /var/lib/apt/lists/*

# Non-root for TCG. KVM access is granted at run time via --device /dev/kvm
# and group_add (see docker-compose.kvm.yml); the host kvm GID is not assumed.
RUN groupadd --system llm \
    && useradd --system --gid llm --create-home --home-dir /home/llm --shell /bin/bash llm \
    && mkdir -p /opt/llm-asm/kernel /opt/llm-asm/models /opt/llm-asm/images /opt/llm-asm/bin /models \
    && chown -R llm:llm /opt/llm-asm /models

COPY --chmod=755 entrypoint.sh /usr/local/bin/entrypoint.sh

WORKDIR /opt/llm-asm
USER llm
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/entrypoint.sh"]
CMD ["kernel"]

# ---------------------------------------------------------------------------
# Assembly toolchain + pinned repo (discarded after COPY into the asm image)
# ---------------------------------------------------------------------------
FROM ${DEBIAN_IMAGE} AS asm-builder

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        git \
        make \
        nasm \
        binutils \
        file \
        python3 \
        python3-numpy \
        grub-common \
        grub-pc-bin \
        grub-efi-amd64-bin \
        mtools \
        xorriso \
    && rm -rf /var/lib/apt/lists/*

# Pin the exact review commit (full hash of 31ec3af). Override with --build-arg.
ARG REPO_URL=https://github.com/alesha-pro/llm.asm.git
ARG REPO_REF=31ec3af03ce17c3179488357e24adcf0b3db738e
WORKDIR /src
RUN git init \
    && git remote add origin "${REPO_URL}" \
    && git fetch --depth 1 origin "${REPO_REF}" \
    && git checkout --detach FETCH_HEAD \
    && git rev-parse HEAD && git log -1 --oneline

# SSE2 bare-metal OS only (Linux phases are not ported to SSE2).
# Uses shared/matmul_sse2.asm; the default AVX2 kernel FATALS on -cpu Nehalem.
RUN make BUILD=build-sse2 SSE2=1 os \
    && make BUILD=build-sse2 SSE2=1 isa-check \
    && ls -la build-sse2/asm-llm-os.elf \
    && file build-sse2/asm-llm-os.elf

# Optional AVX1 Linux userland runner (Sandy Bridge+). There is no SSE2 port of
# Phase 1. This binary runs on the *container host* CPU, not the QEMU guest.
# Failure must not fail the image: the OS path is the supported one.
RUN make BUILD=build-avx1 AVX1=1 inference \
    && ls -la build-avx1/asm-llm \
    || echo "[asm-builder] AVX1 Linux runner not built; MODE=linux will be unavailable"

# Model: default off so a plain `docker build` stays small and offline-friendly.
# compose defaults FETCH_MODEL=1 for a one-shot "build and run" image.
# Optional BuildKit secret:  --secret id=hf_token,env=HF_TOKEN
ARG FETCH_MODEL=0
ARG BUILD_ISO=0
RUN --mount=type=secret,id=hf_token,required=false \
    set -e; \
    if [ "$FETCH_MODEL" = "1" ]; then \
        if [ -f /run/secrets/hf_token ]; then export HF_TOKEN="$(cat /run/secrets/hf_token)"; fi; \
        bash scripts/ci_fetch_model.sh 0.6b; \
        ls -la models/qwen3-0.6b-q8_0.asmbin; \
    else \
        echo "[asm-builder] FETCH_MODEL=0; runtime must mount /models/qwen3-0.6b-q8_0.asmbin"; \
    fi; \
    if [ "$BUILD_ISO" = "1" ]; then \
        test -f models/qwen3-0.6b-q8_0.asmbin || { echo "BUILD_ISO=1 requires FETCH_MODEL=1 or a pre-placed model" >&2; exit 2; }; \
        bash scripts/mkiso.sh \
            build-sse2/asm-llm-os.elf \
            models/qwen3-0.6b-q8_0.asmbin \
            /tmp/asm-llm-os-sse2.iso \
            'ctx=512 think=0'; \
        ls -lh /tmp/asm-llm-os-sse2.iso; \
    fi

# Staging dir so the final COPY is unconditional even when the model / ISO /
# AVX1 runner were skipped (Docker COPY fails if a source glob matches nothing).
RUN mkdir -p /staging/kernel /staging/models /staging/images /staging/bin \
    && cp -a build-sse2/asm-llm-os.elf /staging/kernel/asm-llm-os.elf \
    && if [ -x build-avx1/asm-llm ]; then cp -a build-avx1/asm-llm /staging/bin/asm-llm; fi \
    && if [ -f models/qwen3-0.6b-q8_0.asmbin ]; then cp -a models/qwen3-0.6b-q8_0.asmbin /staging/models/; fi \
    && if [ -f /tmp/asm-llm-os-sse2.iso ]; then cp -a /tmp/asm-llm-os-sse2.iso /staging/images/; fi \
    && find /staging -type f -ls

# ---------------------------------------------------------------------------
# asm  — final runnable image
# ---------------------------------------------------------------------------
FROM runtime-base AS asm

USER root
COPY --from=asm-builder --chown=llm:llm /staging/ /opt/llm-asm/
RUN chown -R llm:llm /opt/llm-asm && ls -laR /opt/llm-asm
USER llm

# ---------------------------------------------------------------------------
# rust-builder — nightly + build-std, copies the scaffold (no model runner)
# ---------------------------------------------------------------------------
FROM ${DEBIAN_IMAGE} AS rust-builder

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        build-essential \
        binutils \
        make \
        pkg-config \
    && rm -rf /var/lib/apt/lists/*

# Pin nightly so -Z build-std and a custom JSON target stay reproducible.
# Bump RUST_TOOLCHAIN after you have verified the scaffold still configures.
ARG RUST_TOOLCHAIN=nightly-2025-11-01
ENV RUSTUP_HOME=/opt/rustup CARGO_HOME=/opt/cargo
ENV PATH="/opt/cargo/bin:${PATH}"
RUN curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --default-toolchain none \
    && rustup toolchain install "${RUST_TOOLCHAIN}" --component rust-src,llvm-tools-preview \
    && rustup default "${RUST_TOOLCHAIN}" \
    && rustc --version && cargo --version

WORKDIR /opt/llm-rust
COPY rust /opt/llm-rust
COPY --chmod=755 scripts/isa_check_sse2.sh /usr/local/bin/isa_check_sse2.sh

# The workspace is a scaffold. Do not `cargo build` here by default: a failed
# stub would break image builds, and a successful stub must not be mistaken
# for a working Qwen3 runner. Set BUILD_RUST_STUB=1 to attempt a link.
ARG BUILD_RUST_STUB=0
ARG RUST_TOOLCHAIN=nightly-2025-11-01
RUN mkdir -p /staging-rust/kernel \
    && if [ "$BUILD_RUST_STUB" = "1" ]; then \
        if cargo +${RUST_TOOLCHAIN} build -p llm-asm-kernel \
            -Z build-std=core,compiler_builtins \
            -Z build-std-features=compiler-builtins-mem \
            --target /opt/llm-rust/x86_64-unknown-none-sse2.json \
            --release; then \
            ELF=/opt/llm-rust/target/x86_64-unknown-none-sse2/release/llm-asm-kernel; \
            objcopy -O elf32-i386 "$ELF" /staging-rust/kernel/llm-asm-rust.elf; \
            /usr/local/bin/isa_check_sse2.sh /staging-rust/kernel/llm-asm-rust.elf; \
        else \
            echo "[rust-builder] stub build failed (expected until the scaffold is implemented)"; \
        fi; \
    else \
        echo "[rust-builder] BUILD_RUST_STUB=0; toolchain + sources only (planned path, does not run)."; \
    fi

# ---------------------------------------------------------------------------
# rust — toolchain + scaffold on the same QEMU runtime
# ---------------------------------------------------------------------------
FROM runtime-base AS rust

USER root
# objcopy / make are required to wrap a linked kernel (elf64 -> elf32) and to
# run the Makefile inside the container. qemu is already in runtime-base.
RUN apt-get update && apt-get install -y --no-install-recommends \
        binutils \
        make \
    && rm -rf /var/lib/apt/lists/*

# Self-contained dev environment: nightly rustc/cargo plus the workspace.
# The model is *not* copied from asm-builder, so `docker build --target rust`
# does not compile the assembly kernel. Mount /models at run time, same as asm.
ENV RUSTUP_HOME=/opt/rustup CARGO_HOME=/opt/cargo
ENV PATH="/opt/cargo/bin:${PATH}"
COPY --from=rust-builder /opt/rustup /opt/rustup
COPY --from=rust-builder /opt/cargo  /opt/cargo
COPY --from=rust-builder --chown=llm:llm /opt/llm-rust /opt/llm-rust
COPY --from=rust-builder --chown=llm:llm /staging-rust/ /opt/llm-asm/
COPY --chmod=755 scripts/isa_check_sse2.sh /usr/local/bin/isa_check_sse2.sh
RUN mkdir -p /opt/llm-asm/kernel /opt/llm-asm/models /opt/llm-asm/images \
    && chown -R llm:llm /opt/llm-asm /opt/llm-rust /opt/rustup /opt/cargo \
    && ln -sf /opt/cargo/bin/rustc  /usr/local/bin/rustc \
    && ln -sf /opt/cargo/bin/cargo  /usr/local/bin/cargo \
    && ln -sf /opt/cargo/bin/rustup /usr/local/bin/rustup

ENV ENGINE=rust
USER llm
WORKDIR /opt/llm-rust
CMD ["rust"]
