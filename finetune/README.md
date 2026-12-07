# llm.asm: LoRA fine-tune of Qwen3-1.7B for "request -> filter JSON"

Goal: make the engine's small model reliable on **one narrow job**: turn a plain-English request into
`{"parish", "status", "date_from", "date_to"}` using the **same prompt as the GB-22 JSON test**, so the result drops
straight into the engine and compares 1:1 with the Qwen3-0.6B numbers (33/40 fields on the 10 hand-written cases).

All data is **synthetic**: generated from templates (invented requests, 14 Jamaican parish names, made-up dates).
No real government, citizen or application data is used or needed.

## What is in this folder

| File | What it is |
|---|---|
| `gen_dataset.py` | Synthetic dataset generator (seeded, deterministic). Date conventions are listed in its docstring. |
| `data/train.jsonl` `val.jsonl` `test.jsonl` | 1,500 / 200 / 200 examples in Qwen3 chat format. `stats.json` has the counts and checksums. |
| `data/gb22_compat.jsonl` | The 10 GB-22 cases (ref date 2026-12-05) with the GB-22 script's tolerant accepted answers. Evaluation only, never trained on. |
| `llm_asm_filter_json_lora.ipynb` | **The notebook to upload to Colab or Kaggle.** Self-contained (it writes out the generator and helpers itself). |
| `finetune_lib.py` | Training/eval helpers (embedded in the notebook; kept here so the notebook can be rebuilt). |
| `build_notebook.py` | Rebuilds the notebook from the two .py files: `python3 build_notebook.py` (needs `nbformat`). |
| `engine_eval.py` | Runs the json=1 test on the llm.asm engine against any `.asmbin` and scores it the same way as the notebook. |
| `upstream/scripts/export_weights.py` (this repo) | The engine converter. Upload this file to Colab/Kaggle if you want the notebook to write the `.asmbin` itself. Do not add a second copy under `finetune/`. |
| `pilot/results.json`, `pilot/predictions.json`, `pilot/engine/` | The CPU pilot outputs (see "Pilot" below). |

## Data format

One example = a **reference date** ("Today is 2026-12-05.") plus a **request**, mapped to the correct JSON.
The user turn is the GB-22 prompt word for word with only the date swapped:

```
Today is 2026-12-05. Convert the request into a JSON search filter with keys parish, status (pending, approved, rejected or any), date_from and date_to (YYYY-MM-DD or null). Reply with JSON only. Request: approved applications in Kingston since 1 October 2026
```

The assistant turn is `{"parish": "Kingston", "status": "approved", "date_from": "2026-10-01", "date_to": null}` (same key order and spacing the engine's json=1 mode emits).
The `text` field is the full Qwen3 chat string with thinking off, exactly what the engine feeds the model:
`<|im_start|>user\n...<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n{json}<|im_end|>`.
Loss is computed on the JSON + `<|im_end|>` only.

Coverage: all 14 parishes (with variants: "St Catherine", "Saint Mary", "ST. ANN", lower case, "X parish"), statuses
pending / approved / rejected / any (with synonyms, or no status word = any), and about two dozen date styles: today, yesterday,
this/last week, month, quarter, year, last N days/months, since/from/after/until/before X, on X, between X and Y, "in March",
"January to March", "Q3", "in 2025", plus no date at all. Dates are written ISO, "1 October 2026", "Oct 1st", "1st of October" etc.

About 45% of the 200 **test** rows (`heldout_style: true`) use sentence frames, status wordings ("awaiting review", "refused"), noun
words and date phrasings (e.g. "last 45 days", "third quarter of 2026", "past 4 months") that never appear in train or val. Train/val/test never share a (date, request) pair.

Date conventions the model is taught (so a miss is a real miss): "last month" = the previous calendar month; "this week/month/year" = the whole period
(Mon-Sun, 1st-last day, Jan 1-Dec 31); "since/from X" = date_from X, date_to null; "after X" = X+1; "before X" = X-1; "until X" = date_to X;
a month or "Q3" without a year = the most recent one that does not start after the reference date.
Regenerate any time: `python3 gen_dataset.py --out data` (same seed = same data on the same Python build).

## Steps (what Brian does)

### A. Train on Colab (about 20-30 min, free T4)
1. Open https://colab.research.google.com, **File -> Upload notebook**, pick `llm_asm_filter_json_lora.ipynb`.
2. **Runtime -> Change runtime type -> T4 GPU -> Save.**
3. Optional but recommended: click the folder icon in the left sidebar and drag in this repo's `upstream/scripts/export_weights.py` (so the notebook also produces the `.asmbin` itself and you do not have to download 3.4 GB of merged weights). After the engine design patches are applied, that same file is `scripts/export_weights.py` in the engine tree.
4. **Runtime -> Run all.** Nothing needs editing. When a popup asks to connect Google Drive, allow it (it saves the results to `MyDrive/llm-asm-ft`, which is more reliable than a browser download); skipping it is fine.
5. Watch for the prints: `BEFORE test ...`, training steps, `AFTER`, `test MERGED`, then either `ASMBIN:` (if you uploaded the converter) or a reminder of the convert command, and finally `DONE`. A `GGUF:` line is optional (llama.cpp only; the engine converter does not read GGUF).
6. Download from Drive (`MyDrive/llm-asm-ft`) or the Files sidebar (`/content/llm-asm-ft/deliver`). Priority:
   - `qwen3-1.7b-filterjson-q8_0.asmbin` — the engine file, only present if you uploaded `export_weights.py` in step 3.
   - `merged-hf.zip` — the merged Hugging Face **safetensors** folder. **This is what the engine converter reads.** Present whenever the `.asmbin` was not built in the notebook. Unzip it and run the command in section B.
   - `results.json` — before/after field accuracy.
   - `adapter.zip` — the LoRA adapter alone (tens of MB), optional keep.
   - `qwen3-filterjson-q8_0.gguf` — optional, for llama.cpp or other org use. **Do not feed this to `export_weights.py`.**

**Kaggle instead:** New Notebook -> File -> Import Notebook; Settings: **Accelerator = GPU T4 x1** and **Internet = On**; add this repo's `upstream/scripts/export_weights.py` via Add Input -> Upload if you want the `.asmbin`; Run All. Outputs are under `/kaggle/working/llm-asm-ft/deliver` (Output tab).
Free-tier notes: Colab may disconnect an idle tab; just re-run all (it is deterministic from the top). If the GPU is "not available" try again later or use Kaggle.

### B. Convert to `.asmbin`
If step A5 printed `ASMBIN:` you already have it, skip this. Otherwise (no exporter was uploaded) download `merged-hf.zip`, unzip it, and from the llm.asm repo root run:

```
python3 scripts/export_weights.py --model-dir /path/to/merged-hf --out models/qwen3-1.7b-filterjson-q8_0.asmbin --scale-dtype fp16
```

Important: the repo's converter reads the **Hugging Face safetensors folder** (`merged-hf`), it does **not** read the GGUF. The GGUF is for llama.cpp
(and org use); the `.asmbin` is for llm.asm. The notebook fixes `config.json` (adds the `rope_theta` key that newer transformers drops) so the converter accepts it. Output is about 1.9 GB.

### C. Run the json=1 test against it
Needs a Linux machine (or the Grok Bot box: give it the file) and the llm.asm build that has the json=1 mode (the GB-22 / walker4d/llm-asm-lab tree).

```
# fast: native CLI (real CPU, AVX2). The 10 GB-22 cases:
python3 engine_eval.py --model models/qwen3-1.7b-filterjson-q8_0.asmbin --native build-native/asm-llm --split gb22 --json 1
# the 200 held-out test rows (about 15 min on 4 threads), saved per row:
python3 engine_eval.py --model models/qwen3-1.7b-filterjson-q8_0.asmbin --native build-native/asm-llm --split test --json 1 --out ft1p7b_test.jsonl
# the bare-metal OS in QEMU (needs -m 3G; on a PC without KVM/WHPX this is very slow):
python3 engine_eval.py --model models/qwen3-1.7b-filterjson-q8_0.asmbin --kernel build/asm-llm-os.elf --mem 3G --split gb22 --json 1
```

For the comparison, run the same commands with the plain Qwen3-1.7B `.asmbin` (baseline) and the plain 0.6B. Do not use `--accel kvm` on the Grok Bot box.
`results.json` from the notebook has the same numbers measured in PyTorch (before vs after); the engine numbers should be close (Q8_0 rounding and the json=1 constraint cause small differences).

## How the notebook scores things
Field accuracy = share of the 4 fields (parish, status, date_from, date_to) that equal the label exactly, same style as the GB-22 "33 of 40".
It also reports "all 4 right" per request, strict-JSON rate (whole reply parses, no markdown fence) and exact key order. Test is greedy decoding, up to 80 tokens, **no** json=1 constraint (so it shows what the model itself learned; the engine's json=1 only adds format safety on top).
The notebook measures the base model before training, the adapter after, and the merged model (to prove the merge changed nothing).

Training recipe (changeable in cell 1): LoRA r=16, alpha=32, dropout 0.05 on q,k,v,o,gate,up,down; lr 2e-4 cosine, 3 epochs of 1,500 = about 280 optimizer steps (batch 8 x accumulation 2);
fp16 base, fp32 adapters, loss on answer tokens only. Plain transformers + PEFT (not Unsloth) so it does not break when Colab changes package pins.

## Pilot on the box (CPU, label: PILOT, valid)
Same notebook, run top to bottom by `nbconvert` on the Grok Bot box (CPU only, no GPU), shrunk through its env-var knobs:
**Qwen3-0.6B, 40 steps x batch 4 (160 examples, about 0.1 epoch), 693 s training**, evaluated on the first 32 test rows + the 10 GB-22 cases. Purpose: prove the pipeline and eval code, not a result.

| Qwen3-0.6B, PyTorch fp32 greedy | before | after 40 steps |
|---|---|---|
| test field accuracy (32 rows) | 53.1% (68/128) | **78.1%** (100/128) |
| test: all 4 fields right | 9.4% | 37.5% |
| strict JSON (no fence) | 0% | 100% |
| GB-22 10 cases, fields | 33/40 | **40/40** |
| held-out-style rows, field acc | 52.3% | 75.0% |

On the llm.asm native engine with json=1 and the converted pilot `.asmbin` (valid): GB-22 cases **40/40** (base 0.6B: 34/40); same 32 test rows **99/128 = 77.3%** (base 0.6B: 80/128 = 62.5%), strict JSON 32/32 for both.
Remaining misses are mostly date_from/date_to (about 53% / 63% after the pilot), which is what full training on 1,500 examples is meant to fix.
Files: `pilot/results.json`, `pilot/predictions.json`, `pilot/engine/*.txt`.
The pilot also exercised the GGUF export (Q8_0, 197 Q8_0 tensors, llama.cpp `convert_hf_to_gguf.py`) and the `.asmbin` converter.
Not measured: the real 1.7B run on a T4 (pending, Brian runs it; expect roughly 5-10 min of training by calculation, not measured).

## Honest limits
- Synthetic data teaches the conventions in this generator ("this week" = Mon-Sun, "after X" = X+1). If your users mean something else, change `gen_dataset.py` and regenerate before training.
- Every request names exactly one parish. Multi-parish or "all parishes" requests are not in the data yet.
- The test measures date arithmetic and phrasing generalisation on invented requests. Re-check on a sample of real wording (typed by staff, no personal data) before relying on it.
