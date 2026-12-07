"""Dil modeli yükleme ve test seti üzerinde yanıt üretme (Colab ve lokal).

Bağlamlar `build_contexts.py` ile önceden hazırlanır (veriseti/degerlendirme/baglamlar/<embedding>.jsonl);
bu modül yalnızca dil modelini çalıştırır. Böylece bütün modeller birebir aynı bağlamı görür.

Hassasiyet seçenekleri:
    "full" : bf16 (GPU destekliyorsa) ya da fp16
    "8bit" : bitsandbytes LLM.int8
    "4bit" : bitsandbytes NF4 (double quantization, hesaplama bf16/fp16)
"""
import json
import sys
import time
from pathlib import Path

import prompt as P

ROOT = Path(__file__).resolve().parent.parent
BAGLAM_DIR = ROOT / "veriseti" / "degerlendirme" / "baglamlar"
TEST_SET = ROOT / "veriseti" / "degerlendirme" / "test_seti.jsonl"
SONUC_DIR = ROOT / "deneyler" / "dil_modeli"

# Deney listesi (Colab notebook'u ve lokal komut aynı listeyi kullanır)
MODELLER = {
    "qwen35-4b": "Qwen/Qwen3.5-4B",
    "gemma4-e4b": "google/gemma-4-E4B-it",
    "ministral3-3b": "mistralai/Ministral-3-3B-Instruct-2512-BF16",
    "qwen35-9b": "Qwen/Qwen3.5-9B",
    "gemma4-12b": "google/gemma-4-12B-it",
    "ministral3-8b": "mistralai/Ministral-3-8B-Instruct-2512-BF16",
}
PLAN = [  # (model, hassasiyet, embedding)
    ("qwen35-4b", "full", "bge-m3"),       # 1
    ("qwen35-4b", "4bit", "bge-m3"),       # 2  lokalde çalışır (RTX 4050, tepe ~5 GB)
    ("gemma4-e4b", "full", "bge-m3"),      # 3
    ("gemma4-e4b", "4bit", "bge-m3"),      # 4
    ("ministral3-3b", "full", "bge-m3"),   # 5
    ("ministral3-3b", "4bit", "bge-m3"),   # 6  lokalde çalışır
    ("qwen35-9b", "full", "bge-m3"),       # 7  A100
    ("qwen35-9b", "4bit", "bge-m3"),       # 8
    ("gemma4-12b", "full", "bge-m3"),      # 9  A100
    ("gemma4-12b", "4bit", "bge-m3"),      # 10
    ("ministral3-8b", "full", "bge-m3"),   # 11 A100
    ("ministral3-8b", "4bit", "bge-m3"),   # 12
    ("qwen35-4b", "8bit", "bge-m3"),       # 13 isteğe bağlı
    ("gemma4-e4b", "8bit", "bge-m3"),      # 14 isteğe bağlı
    ("qwen35-4b", "full", "gemma2"),       # 15 2. aşama: model 1. aşamadan sonra seçilecek
    ("qwen35-4b", "full", "cosmos-tr"),    # 16
]
DENEYLER = {i: {"ad": f"{i:02d}_{m}_{h}_{e}", "model_id": MODELLER[m], "hassasiyet": h, "embedding": e}
            for i, (m, h, e) in enumerate(PLAN, 1)}


def load_llm(model_id, hassasiyet="full"):
    import importlib.util
    import torch
    from transformers import AutoModelForCausalLM, AutoModelForImageTextToText, AutoProcessor, AutoTokenizer

    dtype = torch.bfloat16 if torch.cuda.is_available() and torch.cuda.is_bf16_supported() else torch.float16
    kw = {"dtype": dtype}
    if hassasiyet in ("4bit", "8bit"):
        from transformers import BitsAndBytesConfig
        kw["quantization_config"] = (
            BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
                               bnb_4bit_compute_dtype=dtype)
            if hassasiyet == "4bit" else BitsAndBytesConfig(load_in_8bit=True))
    has_accelerate = importlib.util.find_spec("accelerate") is not None
    if has_accelerate:
        kw["device_map"] = "auto"
    try:
        model = AutoModelForCausalLM.from_pretrained(model_id, **kw)
    except (ValueError, KeyError):
        # Qwen3.5 ve Gemma 4 gibi çok modlu modeller; yalnızca metin girdisiyle kullanılır
        model = AutoModelForImageTextToText.from_pretrained(model_id, **kw)
    if not has_accelerate and torch.cuda.is_available() and hassasiyet == "full":
        model = model.to("cuda")
    model.eval()
    # Mistral tokenizer'larındaki hatalı bölme kuralı (regex) yüklenirken düzeltilmezse metin yanlış token'lara ayrılır
    tok_kw = {"fix_mistral_regex": True} if "mistral" in model_id.lower() else {}
    tok = AutoTokenizer.from_pretrained(model_id, **tok_kw)
    if getattr(tok, "chat_template", None) is None:
        tok = AutoProcessor.from_pretrained(model_id, **tok_kw)
    return model, tok


def _inputs(tok, messages):
    kw = dict(add_generation_prompt=True, return_tensors="pt", return_dict=True)
    is_processor = not hasattr(tok, "convert_tokens_to_ids") or hasattr(tok, "image_processor")
    if is_processor:  # işlemciler içerik olarak parça listesi bekler
        messages = [{"role": m["role"], "content": [{"type": "text", "text": m["content"]}]} for m in messages]
    for msgs in (messages, _merge_system(messages)):
        for extra in ({"enable_thinking": False}, {}):  # düşünme modu kapalı
            try:
                return tok.apply_chat_template(msgs, **kw, **extra)
            except Exception as e:  # şablon sistem rolünü ya da enable_thinking'i desteklemiyor olabilir
                last = e
    raise last


def _merge_system(messages):
    """Sistem rolünü desteklemeyen şablonlar için sistem metnini kullanıcı mesajının başına ekler."""
    if messages[0]["role"] != "system":
        return messages
    sys_msg, user = messages[0], messages[1]
    if isinstance(user["content"], list):
        content = [{"type": "text", "text": sys_msg["content"][0]["text"] + "\n\n" + user["content"][0]["text"]}]
    else:
        content = sys_msg["content"] + "\n\n" + user["content"]
    return [{"role": "user", "content": content}] + messages[2:]


def generate(model, tok, messages, max_new_tokens=400):
    import torch
    inputs = _inputs(tok, messages).to(model.device)
    n_in = inputs["input_ids"].shape[1]
    t0 = time.time()
    with torch.no_grad():
        out = model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False)
    dt = time.time() - t0
    new = out[0][n_in:]
    decoder = tok.tokenizer if hasattr(tok, "tokenizer") else tok
    text = decoder.decode(new, skip_special_tokens=True)
    return {"yanit_ham": text, "yanit": P.clean_answer(text), "girdi_token": n_in, "cikti_token": int(len(new)),
            "sure_sn": round(dt, 2), "token_sn": round(len(new) / dt, 1) if dt else None}


def run_experiment(deney, out_path, top_n=5, max_new_tokens=400, model=None, tok=None, limit=None):
    """deney: {"ad", "model_id", "hassasiyet", "embedding"}. Yarıda kalan deney kaldığı yerden devam eder."""
    import torch
    questions = {json.loads(l)["id"]: json.loads(l) for l in open(TEST_SET, encoding="utf-8")}
    contexts = [json.loads(l) for l in open(BAGLAM_DIR / f"{deney['embedding']}.jsonl", encoding="utf-8")]
    if limit:
        contexts = contexts[:limit]
    out_path = Path(out_path)
    done = {json.loads(l)["id"] for l in open(out_path, encoding="utf-8")} if out_path.exists() else set()
    if model is None:
        t0 = time.time()
        model, tok = load_llm(deney["model_id"], deney["hassasiyet"])
        print(f"model yüklendi: {time.time() - t0:.0f} sn")
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()
    with open(out_path, "a", encoding="utf-8") as f:
        for i, ctx in enumerate(contexts, 1):
            if ctx["id"] in done:
                continue
            q = questions[ctx["id"]]
            msgs = P.build_messages(q["soru"], ctx["baglam"], top_n)
            r = generate(model, tok, msgs, max_new_tokens)
            f.write(json.dumps({
                "deney": deney["ad"], "id": q["id"], "soru": q["soru"], "beklenen_davranis": q["beklenen_davranis"],
                "dogru_cevap": q["dogru_cevap"], **r, "atiflar": P.cited(r["yanit"]),
                "baglam_chunk_ids": [c["chunk_id"] for c in ctx["baglam"][:top_n]],
                "top_skor": ctx["top_skor"], "esik_gecti": ctx["esik_gecti"],
                "vram_gb": round(torch.cuda.max_memory_allocated() / 1e9, 2) if torch.cuda.is_available() else None,
            }, ensure_ascii=False) + "\n")
            f.flush()
            print(f"[{i}/{len(contexts)}] {q['id']} {r['sure_sn']} sn, {r['cikti_token']} token | {r['yanit'][:90]!r}")
    return model, tok


if __name__ == "__main__":
    # Kullanım: python scripts/generate.py <deney no> [<deney no> ...]
    #           python scripts/generate.py liste
    if len(sys.argv) < 2 or sys.argv[1] == "liste":
        for i, d in DENEYLER.items():
            print(i, d["ad"], d["model_id"])
        sys.exit()
    SONUC_DIR.mkdir(parents=True, exist_ok=True)
    for no in map(int, sys.argv[1:]):
        d = DENEYLER[no]
        print("=== deney", no, d)
        model, tok = run_experiment(d, SONUC_DIR / f"{d['ad']}.jsonl")
        del model, tok
        import gc, torch
        gc.collect()
        torch.cuda.empty_cache()
