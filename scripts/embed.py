"""chunks.jsonl -> embedding matrisleri (veriseti/islenmis/embeddings/<model>.npy)

Her model için chunk'ların `embed_metin` alanı encode edilir ve L2 normalize edilmiş matris olarak
(float16) kaydedilir. Satır sırası chunks.jsonl ile aynıdır; <model>.json dosyası model bilgisini ve
chunk_id sırasını tutar (chunks.jsonl değişirse embedding'in yeniden üretilmesi gerektiği buradan anlaşılır).

Kullanım:
    python scripts/embed.py                 # tüm modeller
    python scripts/embed.py bge-m3 e5-large # seçilenler
    python scripts/embed.py --force bge-m3  # var olanı yeniden üret
"""
import gc
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import torch
from sentence_transformers import SentenceTransformer

ROOT = Path(__file__).resolve().parent.parent / "veriseti" / "islenmis"
CHUNKS = ROOT / "chunks.jsonl"
EMB_DIR = ROOT / "embeddings"

# Her ailenin 1B altındaki en güncel embedding modeli.
# query/doc: modelin beklediği önekler (prompt) ya da model içinde tanımlı prompt adları (prompt_name).
RETRIEVAL_TASK = "Given a web search query, retrieve relevant passages that answer the query"
MODELS = {
    "bge-m3": {"hf": "BAAI/bge-m3", "dtype": torch.float16, "query": None, "doc": None},
    "e5-instruct": {"hf": "intfloat/multilingual-e5-large-instruct", "dtype": torch.float16,
                    "query": {"prompt": f"Instruct: {RETRIEVAL_TASK}\nQuery: "}, "doc": None, "max_len": 512},
    # model kartı float16 yerine bfloat16/float32 öneriyor
    "gemma2": {"hf": "google/embeddinggemma-2", "dtype": torch.bfloat16,
               "query": {"prompt_name": "Retrieval-query"}, "doc": {"prompt_name": "Retrieval-document"}},
    "qwen3-0.6b": {"hf": "Qwen/Qwen3-Embedding-0.6B", "dtype": torch.bfloat16,
                   "query": {"prompt_name": "query"}, "doc": None},
    # YTÜ CE COSMOS, ModernBERT-TR tabanlı Türkçe embedding modeli
    "cosmos-tr": {"hf": "ytu-ce-cosmos/modernbert-tr-embed", "dtype": torch.float16,
                  "query": {"prompt_name": "query"}, "doc": {"prompt_name": "document"}},
}


def load_chunks():
    return [json.loads(l) for l in open(CHUNKS, encoding="utf-8")]


def load_model(key, device=None, cpu_dtype=None):
    """device: None = varsa GPU; "cpu" ile GPU'yu dil modeline bırakmak için CPU'da yüklenir.
    cpu_dtype: CPU'da ağırlık tipi (None = fp32). Uygulamada torch.bfloat16: bge-m3 için bellek 2,4 -> 1,6 GB,
    sorgu süresi 0,19 -> 0,08 sn, sorgu vektörü fp32 ile kosinüs >= 0,998 (bkz. calisma_notlari.md 5.9)."""
    cfg = MODELS[key]
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    dtype = cfg["dtype"] if device == "cuda" else cpu_dtype
    model = SentenceTransformer(cfg["hf"], device=device, model_kwargs={"torch_dtype": dtype} if dtype else {})
    if cfg.get("max_len"):
        model.max_seq_length = cfg["max_len"]
    return model


def free(model):
    del model
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def encode(model, key, texts, kind, batch_size=16, show_progress=False):
    """kind: "query" ya da "doc". Normalize edilmiş float32 matris döner."""
    kwargs = MODELS[key][kind] or {}
    emb = model.encode(texts, batch_size=batch_size, normalize_embeddings=True,
                       convert_to_numpy=True, show_progress_bar=show_progress, **kwargs)
    return emb.astype(np.float32)


def embed_chunks(key, chunks=None, force=False, batch_size=16):
    out = EMB_DIR / f"{key}.npy"
    if out.exists() and not force:
        print(f"{key}: zaten var ({out.name}), atlandı. Yeniden üretmek için force=True.")
        return
    chunks = chunks or load_chunks()
    EMB_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    model = load_model(key)
    load_s = time.time() - t0
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()
    t0 = time.time()
    emb = encode(model, key, [c["embed_metin"] for c in chunks], "doc", batch_size, show_progress=True)
    enc_s = time.time() - t0
    peak = torch.cuda.max_memory_allocated() / 1e9 if torch.cuda.is_available() else 0
    np.save(out, emb.astype(np.float16))
    meta = {
        "model": MODELS[key]["hf"], "boyut": int(emb.shape[1]), "chunk_sayisi": len(chunks),
        "dtype": str(MODELS[key]["dtype"]), "yukleme_sn": round(load_s, 1), "encode_sn": round(enc_s, 1),
        "tepe_vram_gb": round(peak, 2), "tarih": datetime.now().isoformat(timespec="seconds"),
        "chunk_ids": [c["chunk_id"] for c in chunks],
    }
    (EMB_DIR / f"{key}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{key}: {emb.shape} -> {out.name} | encode {enc_s:.0f} sn, tepe VRAM {peak:.2f} GB")
    free(model)


def load_embeddings(key, chunks=None):
    """Kayıtlı matrisi yükler; chunk sırası değişmişse hata verir."""
    meta = json.loads((EMB_DIR / f"{key}.json").read_text(encoding="utf-8"))
    if chunks is not None and meta["chunk_ids"] != [c["chunk_id"] for c in chunks]:
        raise RuntimeError(f"{key}: chunks.jsonl değişmiş, embedding'i yeniden üretin (force=True).")
    return np.load(EMB_DIR / f"{key}.npy").astype(np.float32), meta


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    for k in args or MODELS:
        embed_chunks(k, force="--force" in sys.argv)
