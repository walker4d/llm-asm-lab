# llm-asm-lab

Brian Walker's experiment built on top of [alesha-pro/llm.asm](https://github.com/alesha-pro/llm.asm) (MIT, commit 31ec3af). This is a separate repository; nothing here is pushed to the upstream project. The upstream MIT license and attribution are kept in `upstream/LICENSE`.

The goal is a low-level, memory-efficient AI inference runtime: running Qwen3-0.6B (Q8_0) in x86-64 assembly under tight memory limits (a 1 GiB cap), with an experimental biologically inspired optimization layer that is designed but not yet coded.

## Layout

| Folder | Contents |
|---|---|
| `upstream/` | Unmodified upstream llm.asm source at commit 31ec3af (license, build system, scripts). |
| `build-sse2/` | Built SSE2 (no-AVX) mini OS kernel, `asm-llm-os.elf`. |
| `vm/` | QEMU/KVM harness (`run_vm.sh`, `vm.conf`, memory sweeps), benchmark harness and results (`bench/`), logs, and the project handoff and phase tracker (`HANDOFF.md`, `PHASE_TRACKER.md`). |
| `docker/` | Dockerfile (assembly and Rust targets), docker-compose files, entrypoint, Rust scaffold and build logs. |
| `models/` | Empty. The 614 MB model file is not stored in git (GitHub's limit is 100 MB per file). |

## Getting the model

From `upstream/`, run:

```
scripts/ci_fetch_model.sh 0.6b
```

It downloads the official Qwen3-0.6B checkpoint from Hugging Face at a pinned revision, checks its SHA-256, and converts it to `models/qwen3-0.6b-q8_0.asmbin` with the repo's own exporter. Optionally set `HF_TOKEN` to avoid anonymous rate limits.

## Building the SSE2 mini OS

```
cd upstream
make BUILD=build-sse2 SSE2=1 os
```

## Status in brief

- SSE2 no-AVX mini OS builds and boots in QEMU; KVM gives about 46 tok/s decode.
- Native runner: 512 and 2,048-token contexts fit under a 1 GiB cap (2,048 peaks at 870.5 MiB); 4,096 does not.
- VM guest: only 512 tokens fits in 1 GiB; 2,048 needs 1,280 MiB and 4,096 about 1,520 MiB.
- 40-question pilot: 76.67% accuracy, 7.5% hallucination.
- Not done yet: INT8 KV cache (stub only), biological mechanisms, Rust build (needs a C compiler in the image), full 250-question evaluation.

See `vm/HANDOFF.md` for details.
