"""LoRA fine-tune + eval helpers for the llm.asm 'request -> filter JSON' job.
Used by the notebook (written out by a %%writefile cell) and by the CPU pilot (run_pilot.py).
Plain transformers + PEFT: no Unsloth, so it does not depend on Unsloth's fast-moving pins.
"""
import json, math, os, random, re, time
import torch

KEYS = ["parish", "status", "date_from", "date_to"]
IM_END = "<|im_end|>"


def load_jsonl(path):
    with open(path) as f:
        return [json.loads(l) for l in f if l.strip()]


def pick_device():
    return "cuda" if torch.cuda.is_available() else "cpu"


def load_model(model_id, device=None, dtype=None):
    """fp16 on a T4 (no bf16 there), fp32 on CPU."""
    from transformers import AutoModelForCausalLM, AutoTokenizer
    device = device or pick_device()
    dtype = dtype or (torch.float16 if device == "cuda" else torch.float32)
    tok = AutoTokenizer.from_pretrained(model_id)
    try:
        model = AutoModelForCausalLM.from_pretrained(model_id, dtype=dtype)
    except TypeError:  # older transformers
        model = AutoModelForCausalLM.from_pretrained(model_id, torch_dtype=dtype)
    model.to(device).eval()
    return model, tok


# ------------------------------------------------------------------ eval
def parse_json(text):
    """Return (strict_obj_or_None, lenient_obj_or_None) like the GB-22 test: strict = whole reply is a JSON object,
    lenient = first {...} found (also accepts a ```json fenced block)."""
    t = text.strip()
    strict = lenient = None
    try:
        o = json.loads(t)
        if isinstance(o, dict): strict = lenient = o
    except Exception:
        m = re.search(r"\{.*?\}", t, re.S)
        if m:
            try:
                o = json.loads(m.group(0))
                if isinstance(o, dict): lenient = o
            except Exception:
                pass
    return strict, lenient


def score_row(row, text):
    meta = row["meta"]
    strict, lenient = parse_json(text)
    exp = meta.get("label")
    acc = meta.get("accepted")
    fields = {}
    for k in KEYS:
        got = lenient.get(k, "MISSING") if lenient is not None else "MISSING"
        fields[k] = (got in acc[k]) if acc else (got == exp[k])
    return {"id": row["id"], "request": meta["request"], "ref_date": meta["ref_date"], "text": text,
            "strict_valid_json": strict is not None, "schema_exact": strict is not None and list(strict.keys()) == KEYS,
            "fields": fields, "n_correct": sum(fields.values()), "all_correct": all(fields.values()),
            "date_kind": meta.get("date_kind"), "heldout_style": meta.get("heldout_style", False)}


def summarize(scored):
    n = len(scored)
    if n == 0: return {"n": 0}
    out = {"n": n,
           "field_acc": sum(s["n_correct"] for s in scored) / (4 * n),
           "fields_correct": sum(s["n_correct"] for s in scored), "fields_total": 4 * n,
           "exact_all4": sum(s["all_correct"] for s in scored) / n,
           "strict_json": sum(s["strict_valid_json"] for s in scored) / n,
           "schema_exact": sum(s["schema_exact"] for s in scored) / n,
           "per_field": {k: sum(s["fields"][k] for s in scored) / n for k in KEYS}}
    if any(s["heldout_style"] for s in scored):
        for name, flag in (("in_distribution", False), ("heldout_style", True)):
            sub = [s for s in scored if bool(s["heldout_style"]) == flag]
            if sub:
                out[name] = {"n": len(sub), "field_acc": sum(s["n_correct"] for s in sub) / (4 * len(sub)),
                             "exact_all4": sum(s["all_correct"] for s in sub) / len(sub)}
    return out


@torch.no_grad()
def evaluate(model, tok, rows, bs=16, max_new_tokens=80, desc="eval", log=print):
    """Greedy decode from each row's prompt_text (user turn + empty think block, exactly what the engine feeds),
    then score the reply. Returns (summary, scored_rows)."""
    model.eval()
    dev = next(model.parameters()).device
    tok.padding_side = "left"
    eos = [tok.convert_tokens_to_ids(IM_END), tok.eos_token_id]
    scored = []
    t0 = time.time()
    order = sorted(range(len(rows)), key=lambda i: len(rows[i]["prompt_text"]))
    for b in range(0, len(order), bs):
        idx = order[b:b + bs]
        batch = [rows[i] for i in idx]
        enc = tok([r["prompt_text"] for r in batch], return_tensors="pt", padding=True, add_special_tokens=False).to(dev)
        with torch.autocast(dev.type, dtype=torch.float16, enabled=(dev.type == "cuda")):
            gen = model.generate(**enc, max_new_tokens=max_new_tokens, do_sample=False, eos_token_id=eos,
                                 pad_token_id=tok.pad_token_id, temperature=None, top_p=None, top_k=None)
        for r, g in zip(batch, gen[:, enc["input_ids"].shape[1]:]):
            scored.append(score_row(r, tok.decode(g, skip_special_tokens=True)))
        log("[%s] %d/%d  %.0fs" % (desc, len(scored), len(rows), time.time() - t0))
    scored.sort(key=lambda s: s["id"])
    return summarize(scored), scored


# ------------------------------------------------------------------ train
def encode_example(tok, row, max_len=320):
    p = tok(row["prompt_text"], add_special_tokens=False)["input_ids"]
    c = tok(row["completion_text"], add_special_tokens=False)["input_ids"]
    ids = (p + c)[:max_len]
    labels = ([-100] * len(p) + c)[:max_len]  # loss on the JSON + <|im_end|> only
    return ids, labels


def collate(batch, pad_id):
    m = max(len(i) for i, _ in batch)
    ids = torch.full((len(batch), m), pad_id, dtype=torch.long)
    lab = torch.full((len(batch), m), -100, dtype=torch.long)
    att = torch.zeros((len(batch), m), dtype=torch.long)
    for k, (i, l) in enumerate(batch):
        ids[k, :len(i)] = torch.tensor(i); lab[k, :len(l)] = torch.tensor(l); att[k, :len(i)] = 1
    return ids, lab, att


@torch.no_grad()
def val_loss(model, data, pad_id, bs=16):
    model.eval()
    dev = next(model.parameters()).device
    tot = n = 0
    for b in range(0, len(data), bs):
        ids, lab, att = [t.to(dev) for t in collate(data[b:b + bs], pad_id)]
        with torch.autocast(dev.type, dtype=torch.float16, enabled=(dev.type == "cuda")):
            out = model(input_ids=ids, attention_mask=att)
        logits = out.logits[:, :-1].float(); tgt = lab[:, 1:]
        l = torch.nn.functional.cross_entropy(logits.reshape(-1, logits.size(-1)), tgt.reshape(-1), ignore_index=-100, reduction="sum")
        tot += l.item(); n += (tgt != -100).sum().item()
    return tot / max(n, 1)


def add_lora(model, r=16, alpha=32, dropout=0.05):
    from peft import LoraConfig, get_peft_model
    cfg = LoraConfig(r=r, lora_alpha=alpha, lora_dropout=dropout, bias="none", task_type="CAUSAL_LM",
                     target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])
    model = get_peft_model(model, cfg)
    for n, p in model.named_parameters():  # adapters in fp32 (fp16 weights + fp16 grads would overflow / not train)
        if p.requires_grad and p.dtype != torch.float32:
            p.data = p.data.float()
    return model


def train(model, tok, train_rows, val_rows, epochs=3, bs=16, grad_accum=1, lr=2e-4, warmup=0.05,
          max_steps=None, seed=0, eval_every_epoch=True, log=print):
    """Plain loop: AdamW on the LoRA params, cosine LR, fp16 autocast + GradScaler on CUDA, fp32 on CPU."""
    random.seed(seed); torch.manual_seed(seed)
    dev = next(model.parameters()).device
    use_amp = dev.type == "cuda"
    data = [encode_example(tok, r) for r in train_rows]
    vdata = [encode_example(tok, r) for r in val_rows]
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=lr, weight_decay=0.0, betas=(0.9, 0.999))
    steps_per_epoch = math.ceil(len(data) / (bs * grad_accum))
    total = max_steps or steps_per_epoch * epochs
    sched = lambda s: (s + 1) / max(1, int(warmup * total)) if s < int(warmup * total) else \
        0.5 * (1 + math.cos(math.pi * (s - int(warmup * total)) / max(1, total - int(warmup * total))))
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)
    pad = tok.pad_token_id
    hist = []
    step = 0; t0 = time.time()
    log("training: %d examples, bs=%d x accum=%d, %d steps total, lr=%g, device=%s" % (len(data), bs, grad_accum, total, lr, dev))
    log("val loss before training: %.4f" % val_loss(model, vdata, pad))
    done = False
    for ep in range(epochs if not max_steps else 10**6):
        model.train()
        order = list(range(len(data))); random.shuffle(order)
        micro = [order[i:i + bs] for i in range(0, len(order), bs)]
        for g in range(0, len(micro), grad_accum):
            group = micro[g:g + grad_accum]
            for pg in opt.param_groups: pg["lr"] = lr * sched(step)
            ntok = sum(sum(1 for x in data[i][1][1:] if x != -100) for m in group for i in m)
            lsum = 0.0
            for m in group:
                ids, lab, att = [t.to(dev) for t in collate([data[i] for i in m], pad)]
                with torch.autocast(dev.type, dtype=torch.float16, enabled=use_amp):
                    out = model(input_ids=ids, attention_mask=att)
                logits = out.logits[:, :-1].float(); tgt = lab[:, 1:]
                loss = torch.nn.functional.cross_entropy(logits.reshape(-1, logits.size(-1)), tgt.reshape(-1),
                                                         ignore_index=-100, reduction="sum") / max(ntok, 1)
                scaler.scale(loss).backward(); lsum += loss.item()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            scaler.step(opt); scaler.update(); opt.zero_grad(set_to_none=True)
            step += 1
            hist.append({"step": step, "loss": lsum, "lr": opt.param_groups[0]["lr"], "t": time.time() - t0})
            if step % 10 == 0 or step == 1 or step == total:
                log("step %d/%d  loss %.4f  lr %.2e  %.0fs" % (step, total, lsum, opt.param_groups[0]["lr"], time.time() - t0))
            if step >= total: done = True; break
        if eval_every_epoch and not done:
            log("epoch %d done, val loss %.4f" % (ep + 1, val_loss(model, vdata, pad))); model.train()
        if done: break
    vl = val_loss(model, vdata, pad)
    log("val loss after training: %.4f  (train time %.0fs)" % (vl, time.time() - t0))
    return {"history": hist, "val_loss_after": vl, "train_seconds": time.time() - t0, "steps": step}


def merge_and_save(model, tok, out_dir, dtype=torch.float16):
    """Fold the adapter into the base weights and write plain HF safetensors (what scripts/export_weights.py reads)."""
    merged = model.merge_and_unload()
    merged = merged.to(dtype)
    os.makedirs(out_dir, exist_ok=True)
    merged.save_pretrained(out_dir, safe_serialization=True, max_shard_size="2GB")
    tok.save_pretrained(out_dir)
    patch_config_for_asmbin(out_dir)
    return merged


def patch_config_for_asmbin(model_dir):
    """transformers 5.x writes rope_parameters{rope_theta} instead of the top-level rope_theta that the repo's
    scripts/export_weights.py reads (KeyError: 'rope_theta'). Add the classic keys; nothing about the model changes."""
    p = os.path.join(model_dir, "config.json")
    cfg = json.load(open(p))
    rp = cfg.get("rope_parameters") or {}
    if "rope_theta" not in cfg:
        cfg["rope_theta"] = rp.get("rope_theta", 1000000)
    cfg.setdefault("rope_scaling", None)
    cfg.setdefault("use_sliding_window", False)
    json.dump(cfg, open(p, "w"), indent=2)
