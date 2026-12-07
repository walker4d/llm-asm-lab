#!/usr/bin/env python3
"""Builds llm_asm_filter_json_lora.ipynb from gen_dataset.py + finetune_lib.py (kept in sync, nothing is hand-pasted)."""
import nbformat as nbf
from nbformat.v4 import new_notebook, new_markdown_cell as md, new_code_cell as code

gen_src = open("gen_dataset.py").read()
lib_src = open("finetune_lib.py").read()
cells = []

cells.append(md("""# llm.asm: LoRA fine-tune of Qwen3-1.7B for "request -> filter JSON"

Teaches **Qwen/Qwen3-1.7B** to turn a request such as *"approved applications in Kingston since 1 October"* into
`{"parish": "Kingston", "status": "approved", "date_from": "2026-10-01", "date_to": null}`,
using the **exact same prompt the llm.asm GB-22 JSON test uses**, so the result can be run on the bare-metal engine and compared 1:1.

**Runtime:** Colab/Kaggle free **T4 GPU**, about 15-25 min top to bottom (training ~5-10 min). Run all cells in order.
**Data:** 100% synthetic (generated below). No real government or citizen data.

What it does: generate data -> field accuracy on the held-out test split **before** -> LoRA train -> accuracy **after** ->
merge the adapter into a Hugging Face **safetensors** folder (`merged-hf`). That folder is what the repo's `scripts/export_weights.py` reads (it does **not** read GGUF). The notebook then optionally exports a Q8_0 GGUF for llama.cpp, and optionally builds the `.asmbin` here if `export_weights.py` is in the session.

**Before running:** Colab: *Runtime -> Change runtime type -> T4 GPU*. Kaggle: *Settings -> Accelerator -> GPU T4 x1* and *Internet -> On*.
Optional: upload `export_weights.py` (from the repo's `scripts/`) to the session files if you want the notebook to also produce the `.asmbin`."""))

cells.append(md("## 1. Config"))
cells.append(code('''import os, sys, json, time, subprocess, shutil, glob

# ---- knobs (env vars exist only so the box CPU pilot can run this same notebook small; leave defaults on a T4) ----
MODEL_ID   = os.environ.get("FT_MODEL", "Qwen/Qwen3-1.7B")
EPOCHS     = int(os.environ.get("FT_EPOCHS", "3"))
MAX_STEPS  = int(os.environ["FT_STEPS"]) if os.environ.get("FT_STEPS") else None   # None = full epochs
BATCH      = int(os.environ.get("FT_BS", "8"))
GRAD_ACCUM = int(os.environ.get("FT_ACCUM", "2"))         # effective batch 16
LR         = float(os.environ.get("FT_LR", "2e-4"))
LORA_R     = int(os.environ.get("FT_R", "16"))
N_TRAIN    = int(os.environ["FT_NTRAIN"]) if os.environ.get("FT_NTRAIN") else None  # None = all 1500
EVAL_N     = int(os.environ["FT_EVAL_N"]) if os.environ.get("FT_EVAL_N") else None  # None = all 200 test rows
N_VAL     = int(os.environ["FT_NVAL"]) if os.environ.get("FT_NVAL") else None    # None = all 200 val rows
EVAL_BS    = int(os.environ.get("FT_EVAL_BS", "32"))
DO_PIP     = os.environ.get("FT_PIP", "auto")             # auto = install only on Colab/Kaggle
EXPORTER   = os.environ.get("FT_EXPORTER", "")            # path to export_weights.py (optional); also looks in ./
SKIP_GGUF  = os.environ.get("FT_SKIP_GGUF", "0") == "1"

IN_COLAB  = "google.colab" in sys.modules or os.path.exists("/content")
IN_KAGGLE = os.path.exists("/kaggle/working")
WORK = os.environ.get("FT_WORKDIR") or ("/kaggle/working/llm-asm-ft" if IN_KAGGLE else "/content/llm-asm-ft" if IN_COLAB else os.path.abspath("llm-asm-ft-run"))
os.makedirs(WORK, exist_ok=True); os.chdir(WORK)
print("workdir:", WORK, "| model:", MODEL_ID, "| colab:", IN_COLAB, "| kaggle:", IN_KAGGLE)'''))

cells.append(md("## 2. Install and check the GPU"))
cells.append(code('''if DO_PIP == "1" or (DO_PIP == "auto" and (IN_COLAB or IN_KAGGLE)):
    # torch is preinstalled on Colab/Kaggle; do not reinstall it
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "transformers>=4.51", "peft", "accelerate", "gguf", "sentencepiece", "numpy"], check=True)
import torch, transformers, peft
print("torch", torch.__version__, "| transformers", transformers.__version__, "| peft", peft.__version__)
if torch.cuda.is_available():
    print("GPU:", torch.cuda.get_device_name(0), "| %.1f GB" % (torch.cuda.get_device_properties(0).total_memory / 1e9))
else:
    msg = "NO GPU. On Colab pick Runtime -> Change runtime type -> T4 GPU, then Runtime -> Restart and run all."
    if IN_COLAB or IN_KAGGLE: raise SystemExit(msg)
    print("WARNING (CPU run, only OK for a tiny pilot):", msg)'''))

cells.append(md("## 3. Code files (written from the repo copies: dataset generator + training/eval helpers)"))
cells.append(code("%%writefile gen_dataset.py\n" + gen_src.rstrip("\n")))
cells.append(code("%%writefile finetune_lib.py\n" + lib_src.rstrip("\n")))

cells.append(md("""## 4. Synthetic data
~1,500 train / 200 val / 200 test rows, 14 parishes x 4 statuses x relative and absolute dates, Qwen3 chat format with thinking off.
About 45% of the **test** rows use sentence frames, status words and date phrasings that never appear in train/val (`heldout_style`), so the test measures generalisation, not memorising."""))
cells.append(code('''r = subprocess.run([sys.executable, "gen_dataset.py", "--out", "data"], capture_output=True, text=True); assert r.returncode == 0, r.stderr
stats = json.load(open("data/stats.json"))
for k, v in stats["splits"].items():
    print(k, "n=%d" % v["n"], "status", v["status"], "heldout_style=%d" % v["heldout_style"])
print("train/test overlap:", stats["overlap_train_test"], "| sha256:", stats["sha256"])
import random
from finetune_lib import *
train_rows, val_rows, test_rows, gb22_rows = [load_jsonl("data/%s.jsonl" % n) for n in ("train", "val", "test", "gb22_compat")]
if N_TRAIN: train_rows = train_rows[:N_TRAIN]
if EVAL_N: test_rows = test_rows[:EVAL_N]
if N_VAL: val_rows = val_rows[:N_VAL]
print(len(train_rows), len(val_rows), len(test_rows), len(gb22_rows))
print("\\n--- one training example, exactly as the model sees it ---")
print(train_rows[0]["text"])'''))

cells.append(md("## 5. Load the base model and measure accuracy BEFORE training"))
cells.append(code('''t0 = time.time()
model, tok = load_model(MODEL_ID)
print("loaded in %.0fs on %s, dtype %s, params %.2fB" % (time.time() - t0, next(model.parameters()).device, next(model.parameters()).dtype, sum(p.numel() for p in model.parameters()) / 1e9))
before_test, before_rows = evaluate(model, tok, test_rows, bs=EVAL_BS, desc="before/test")
before_gb22, before_gb22_rows = evaluate(model, tok, gb22_rows, bs=EVAL_BS, desc="before/gb22")
print("BEFORE test :", json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in before_test.items() if k != "per_field"}))
print("BEFORE gb22 : %d/%d fields correct, strict JSON %.0f%%" % (before_gb22["fields_correct"], before_gb22["fields_total"], 100 * before_gb22["strict_json"]))
print("(the GB-22 engine run of the 0.6B base model scored 33/40 fields with 0% strict JSON)")'''))

cells.append(md("## 6. LoRA fine-tune\nr=16 on all attention + MLP projections, lr 2e-4 cosine, 3 epochs, loss only on the JSON answer. Adapters train in fp32 on top of an fp16 base."))
cells.append(code('''model = add_lora(model, r=LORA_R, alpha=2 * LORA_R)
model.print_trainable_parameters()
tr = train(model, tok, train_rows, val_rows, epochs=EPOCHS, bs=BATCH, grad_accum=GRAD_ACCUM, lr=LR, max_steps=MAX_STEPS)
model.save_pretrained("adapter")      # the LoRA adapter alone (tens of MB)
print("adapter saved to", os.path.abspath("adapter"))'''))

cells.append(md("## 7. Accuracy AFTER training (adapter still separate)"))
cells.append(code('''after_test, after_rows = evaluate(model, tok, test_rows, bs=EVAL_BS, desc="after/test")
after_gb22, after_gb22_rows = evaluate(model, tok, gb22_rows, bs=EVAL_BS, desc="after/gb22")
def line(name, s): return "%-26s field acc %5.1f%% | all 4 right %5.1f%% | strict JSON %5.1f%%" % (name, 100 * s["field_acc"], 100 * s["exact_all4"], 100 * s["strict_json"])
print(line("test BEFORE (n=%d)" % before_test["n"], before_test)); print(line("test AFTER", after_test))
for sub in ("in_distribution", "heldout_style"):
    if sub in after_test: print("   %-16s before %5.1f%%  after %5.1f%%  (n=%d, field acc)" % (sub, 100 * before_test[sub]["field_acc"], 100 * after_test[sub]["field_acc"], after_test[sub]["n"]))
print("   per field after:", {k: round(v, 3) for k, v in after_test["per_field"].items()})
print("GB-22 10 cases: before %d/40, after %d/40 fields (0.6B engine baseline: 33/40)" % (before_gb22["fields_correct"], after_gb22["fields_correct"]))
bad = [s for s in after_rows if not s["all_correct"]][:8]
print("\\nfirst misses:")
for s in bad: print(" ref", s["ref_date"], "|", s["request"], "\\n    got", s["text"].strip()[:150])'''))

cells.append(md("## 8. Merge the adapter and save plain HF weights\nThe repo's converter reads a Hugging Face folder of `.safetensors` (it does not read GGUF), so this folder is what becomes the `.asmbin`."))
cells.append(code('''merged = merge_and_save(model, tok, "merged-hf", dtype=torch.float16)
print(sorted(os.listdir("merged-hf")), "| %.2f GB" % (sum(os.path.getsize(f) for f in glob.glob("merged-hf/*.safetensors")) / 1e9))
# sanity: the merged model (no adapter) must score the same as the adapter version
merged.eval()
final_test, final_rows = evaluate(merged, tok, test_rows, bs=EVAL_BS, desc="merged/test")
final_gb22, _ = evaluate(merged, tok, gb22_rows, bs=EVAL_BS, desc="merged/gb22")
print(line("test MERGED", final_test), "| gb22 %d/40" % final_gb22["fields_correct"])
json.dump({"model": MODEL_ID, "device": str(next(merged.parameters()).device), "train": {k: v for k, v in tr.items() if k != "history"},
           "loss_history": tr["history"], "before_test": before_test, "after_test": after_test, "merged_test": final_test,
           "before_gb22": before_gb22, "after_gb22": after_gb22, "merged_gb22": final_gb22, "n_train": len(train_rows),
           "config": {"epochs": EPOCHS, "max_steps": MAX_STEPS, "batch": BATCH, "grad_accum": GRAD_ACCUM, "lr": LR, "lora_r": LORA_R}},
          open("results.json", "w"), indent=1)
json.dump({"before": before_rows, "after": after_rows, "merged": final_rows, "gb22_before": before_gb22_rows, "gb22_after": after_gb22_rows},
          open("predictions.json", "w"))
print("wrote results.json and predictions.json")'''))

cells.append(md("## 9. Export Q8_0 GGUF (llama.cpp's converter, no compile needed)"))
cells.append(code('''del model, merged
import gc; gc.collect(); torch.cuda.empty_cache() if torch.cuda.is_available() else None
GGUF = os.path.abspath("qwen3-filterjson-q8_0.gguf")
if SKIP_GGUF:
    print("skipped (FT_SKIP_GGUF=1)")
else:
    if not os.path.isdir("llama.cpp"):
        subprocess.run(["git", "clone", "--depth", "1", "https://github.com/ggml-org/llama.cpp", "llama.cpp"], check=True)
    env = dict(os.environ, PYTHONPATH=os.path.abspath("llama.cpp/gguf-py"))
    r = subprocess.run([sys.executable, "llama.cpp/convert_hf_to_gguf.py", "merged-hf", "--outfile", GGUF, "--outtype", "q8_0"], env=env, capture_output=True, text=True)
    print(r.stdout[-600:], r.stderr[-1200:])
    assert r.returncode == 0 and os.path.exists(GGUF), "GGUF conversion failed"
    print("GGUF:", GGUF, "%.2f GB" % (os.path.getsize(GGUF) / 1e9))'''))

cells.append(md("""## 10. Build the engine file (`.asmbin`) here too (optional but saves a big download)
Needs the repo's `scripts/export_weights.py`: upload it to the Colab/Kaggle file area (it lands in the working dir or `/content`), or set it as the env var `FT_EXPORTER`. If it is not found this cell just prints the command to run on your own machine."""))
cells.append(code('''cands = [EXPORTER, "export_weights.py", "/content/export_weights.py", "/kaggle/working/export_weights.py", "/kaggle/input/export-weights/export_weights.py"]
exporter = next((c for c in cands if c and os.path.exists(c)), None)
ASMBIN = os.path.abspath("qwen3-1.7b-filterjson-q8_0.asmbin") if "1.7" in MODEL_ID else os.path.abspath("qwen3-filterjson-q8_0.asmbin")
if exporter:
    r = subprocess.run([sys.executable, exporter, "--model-dir", "merged-hf", "--out", ASMBIN, "--scale-dtype", "fp16"], capture_output=True, text=True)
    print(r.stdout[-800:], r.stderr[-800:])
    assert r.returncode == 0, "export failed"
    print("ASMBIN:", ASMBIN, "%.2f GB" % (os.path.getsize(ASMBIN) / 1e9))
else:
    print("export_weights.py not found. On your own machine run:\\n  python3 scripts/export_weights.py --model-dir <unzipped merged-hf> --out models/qwen3-1.7b-filterjson-q8_0.asmbin --scale-dtype fp16")'''))

cells.append(md("## 11. Package and download\nThe big files are the `.asmbin` (if built) and the GGUF (~1.8 GB each). Colab: the cell copies them to Google Drive if you allow it, which is more reliable than a browser download."))
cells.append(code('''OUT = os.path.abspath("deliver"); os.makedirs(OUT, exist_ok=True)
for f in ["results.json", "predictions.json", "qwen3-filterjson-q8_0.gguf", "qwen3-1.7b-filterjson-q8_0.asmbin", "qwen3-filterjson-q8_0.asmbin"]:
    if os.path.exists(f): shutil.copy(f, OUT)
shutil.make_archive(os.path.join(OUT, "adapter"), "zip", "adapter")
if not os.path.exists(ASMBIN) and os.environ.get("FT_ZIP_MERGED", "1") != "0":
    shutil.make_archive(os.path.join(OUT, "merged-hf"), "zip", "merged-hf")  # converter input (safetensors). Skip if the .asmbin was already built above.
print({f: "%.0f MB" % (os.path.getsize(os.path.join(OUT, f)) / 1e6) for f in sorted(os.listdir(OUT))})
if IN_COLAB and not os.environ.get("FT_NO_DRIVE"):
    try:
        from google.colab import drive
        drive.mount("/content/drive")
        dst = "/content/drive/MyDrive/llm-asm-ft"; os.makedirs(dst, exist_ok=True)
        for f in os.listdir(OUT): shutil.copy(os.path.join(OUT, f), dst)
        print("copied to Google Drive ->", dst)
    except Exception as e:
        print("Drive copy skipped:", e, "- use the Files panel (left sidebar) -> deliver/ to download instead")
elif IN_KAGGLE:
    print("Kaggle: files in", OUT, "-> download from the Output tab after the run, or use Save Version")
print("DONE")'''))

nb = new_notebook(cells=cells, metadata={"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                         "accelerator": "GPU", "colab": {"provenance": [], "gpuType": "T4"},
                                         "language_info": {"name": "python"}})
nb["metadata"]["colab"]["gpuType"] = "T4"
nbf.write(nb, "llm_asm_filter_json_lora.ipynb")
print("wrote notebook,", len(cells), "cells")
