# How to run llm-asm-lab and chat with the model

This guide is for testing the Qwen3-0.6B model in [walker4d/llm-asm-lab](https://github.com/walker4d/llm-asm-lab) on a Windows PC. It covers two ways to run it:

1. **Docker**, using Docker Desktop on Windows.
2. **Linux**, using Ubuntu inside WSL (Windows Subsystem for Linux).

Both ways boot the same small operating system, the SSE2 mini OS, inside QEMU. You then type prompts at the `asm-llm>` prompt. You do not need AVX2 on your CPU. The SSE2 build runs on any x86-64 processor.

GitHub stores the code. It does not run the model. You run it on your PC.

The five biological flags are stored in `vm/design/bio_flags.patch` and are **not applied**. The question-type router is stored in `vm/design/router_flag.patch` and is also **not applied** to `upstream/`. A normal run of the repo kernel is the original engine, with every flag off. If you apply both patches to a copy, the router is on by default (`router=0` turns it off) and the biological flags stay off.

---

## Before you start

- A Windows PC with an internet connection.
- About 5 GB of free disk. The model file is about 614 MB, and Docker adds its own image on top.
- The model is **not** in the GitHub repo, because GitHub's file limit is 100 MB. You download it once.

On Windows, neither Docker Desktop nor a plain WSL install gives QEMU the fast virtualization called KVM. QEMU falls back to its slow emulator. Earlier slow-emulator measurements were about 0.4 to 1.6 tokens per second, against about 46 tokens per second with KVM on Linux. That is fine for checking that the model answers. It is not the speed to use for benchmarks.

---

## Part 1. Docker on Windows

Use this if you want the fewest tools installed by hand. Docker builds the mini OS and can download the model for you.

### 1. Install Docker Desktop

Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) and start it. Leave it running. It uses WSL 2 underneath.

### 2. Get the project

Open **PowerShell** and run:

```powershell
git clone https://github.com/walker4d/llm-asm-lab.git
cd llm-asm-lab\docker
```

If `git` is not installed, install [Git for Windows](https://git-scm.com/download/win) first.

### 3. Build and start the mini OS

```powershell
docker compose up --build
```

The first build takes a while. By default it also downloads and converts Qwen3-0.6B from Hugging Face.

When it is ready you will see a prompt like:

```text
asm-llm>
```

That is the model waiting for you to type.

### 4. Send a prompt

Type a question and press Enter:

```text
What is the capital of Jamaica?
```

The answer is printed in the same window. You can keep typing more questions. The conversation is kept until you clear it.

### 5. Stop

Type `/quit` and press Enter. That shuts the mini OS down.

If the window is stuck, press **Ctrl-A**, then **X**. That closes QEMU.

### Send one prompt and exit

From the `docker` folder in PowerShell:

```powershell
$env:PROMPT = "What is the capital of Jamaica?"
$env:MAX_TOKENS = "32"
$env:SHUTDOWN = "1"
docker compose run --rm asm
```

It boots, answers that one prompt, and shuts down. Do not put double quotes inside the prompt itself. The mini OS command line uses double quotes around the prompt.

To clear those settings afterwards:

```powershell
Remove-Item Env:PROMPT
Remove-Item Env:MAX_TOKENS
Remove-Item Env:SHUTDOWN
```

---

## Part 2. Linux on Windows, using WSL

Use this if you want to run the project as a Linux program, without Docker wrapping it.

### 1. Install Ubuntu

In **PowerShell**, run:

```powershell
wsl --install -d Ubuntu
```

Restart if Windows asks. Then open **Ubuntu** from the Start menu and create your Linux username when it asks.

All of the commands below are typed inside that Ubuntu window, not in PowerShell.

### 2. Install the build and run tools

```bash
sudo apt update
sudo apt install -y nasm binutils make git curl qemu-system-x86 python3 python3-numpy
```

### 3. Get the project

```bash
git clone https://github.com/walker4d/llm-asm-lab.git
cd llm-asm-lab
```

### 4. Download the model

```bash
cd upstream
bash scripts/ci_fetch_model.sh 0.6b
cd ..
```

This downloads the official Qwen3-0.6B checkpoint, checks it, and converts it to:

```text
upstream/models/qwen3-0.6b-q8_0.asmbin
```

### 5. Use the built kernel

The SSE2 mini OS is already built in the repo:

```text
build-sse2/asm-llm-os.elf
```

You only rebuild it if you change the code:

```bash
cd upstream
make BUILD=build-sse2 SSE2=1 os
cd ..
```

A rebuild inside `upstream/` writes the kernel to `upstream/build-sse2/asm-llm-os.elf`. If you do that, use that path in the next command instead of `build-sse2/asm-llm-os.elf`.

### 6. Boot it so you can type prompts

From the `llm-asm-lab` folder:

```bash
qemu-system-x86_64 -cpu Nehalem -m 1G -smp 4 \
  -kernel build-sse2/asm-llm-os.elf \
  -initrd upstream/models/qwen3-0.6b-q8_0.asmbin \
  -append "ctx=512" \
  -nographic
```

If this Linux has KVM, add `-enable-kvm` before `-cpu Nehalem`. On WSL, it usually does not, so leave it off. QEMU will use the slow emulator.

When you see `asm-llm>`, type a question and press Enter.

### 7. Send one prompt and shut down

```bash
qemu-system-x86_64 -cpu Nehalem -m 1G -smp 4 \
  -kernel build-sse2/asm-llm-os.elf \
  -initrd upstream/models/qwen3-0.6b-q8_0.asmbin \
  -append 'prompt="What is the capital of Jamaica?" max_tokens=32 ctx=512 think=0 shutdown=1' \
  -nographic
```

The answer appears in the terminal, then the mini OS powers off.

### 8. Stop an interactive session

Type `/quit` at `asm-llm>`.

Or press **Ctrl-A**, then **X**, to close QEMU.

---

## How to use the chat

Once you see `asm-llm>`, these are the commands:

| You type | What it does |
|---|---|
| any question, then Enter | One chat turn. Earlier turns stay in memory. |
| `/clear`, `/new`, or `/reset` | Forget the conversation and start fresh. |
| `/more` | Continue a reply that was cut off. |
| `/think` | Turn reasoning mode on. |
| `/nothink` | Turn reasoning mode off. This is the default. |
| `/bench` | Run the built-in speed prompt. |
| `/help` | List these commands. |
| `/quit` or `/halt` | Shut the mini OS down. |

To leave QEMU without using `/quit`, press **Ctrl-A**, then **X**.

---

## A simple test

This checks that you can run the model and get an answer. It is not a benchmark.

1. Start the mini OS with either Part 1 or Part 2, and wait for `asm-llm>`.
2. Type:

   ```text
   What is the capital of Jamaica?
   ```

3. The right answer is **Kingston**. The model can still get a question wrong, so read what it actually prints.
4. Type a second question, for example:

   ```text
   Name one thing Jamaica is known for.
   ```

5. Type `/clear` to start a new conversation.
6. Type `/quit` to stop.

If it never reaches `asm-llm>`, or it prints `[FATAL]`, the usual causes are:

- The model file is missing. Download it again with step 4 of Part 2.
- The guest memory is too small for a long context. Keep `ctx=512` with `-m 1G`. A context of 2,048 tokens does not fit in 1 GiB.
- You used the default AVX2 kernel instead of the SSE2 kernel. The SSE2 kernel is `build-sse2/asm-llm-os.elf`.

---

## What not to use for this test

`vm/run_vm.sh` sends one preset prompt to a log file and shuts down. It is a batch runner, not a chat. Its settings file, `vm/vm.conf`, points at folders on the computer where it was written (`/workspace/llm-asm-review`). Change those paths before using it from a fresh clone.

Do not use the Docker KVM option (`docker-compose.kvm.yml`) on Windows. Docker Desktop on Windows has no `/dev/kvm`.

The Rust image in `docker/` is only a scaffold. It does not run the model.
