"""Arama (dense, BM25, hibrit) ve retrieval değerlendirmesi.

- Dense: soru embedding'i ile chunk matrisi arasında kosinüs benzerliği (tam arama).
- BM25: Türkçe küçük harf + ilk 5 karakter kök bulma (F5 stemming), `embed_metin` üzerinde.
- Hibrit: Reciprocal Rank Fusion (RRF).
- Değerlendirme: Berat'ın test setiyle belge düzeyinde Hit@k / MRR, madde düzeyinde Hit@k,
  lisans/lisansüstü sorularında çoklu belge Recall@k.
"""
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent / "veriseti"
TEST_SET = ROOT / "degerlendirme" / "test_seti.jsonl"
KS = (1, 3, 5, 10, 20)


# ---------------------------------------------------------------- dense

def dense_search(q_emb, matrix, k=20):
    """q_emb: (d,) normalize; matrix: (n, d) normalize. (indeksler, skorlar) döner."""
    scores = matrix @ q_emb
    top = np.argpartition(-scores, min(k, len(scores) - 1))[:k]
    top = top[np.argsort(-scores[top])]
    return top, scores[top]


# ---------------------------------------------------------------- BM25

def tr_lower(text):
    return text.replace("I", "ı").replace("İ", "i").lower()


def tr_tokens(text, stem=5):
    """Türkçe küçük harf, kelimelere ayırma ve ilk `stem` karakteri alma (Türkçe için basit ve etkili kök bulma)."""
    return [w[:stem] for w in re.findall(r"\w+", tr_lower(text)) if len(w) > 1]


class BM25:
    def __init__(self, texts, k1=1.5, b=0.75):
        self.k1, self.b = k1, b
        docs = [tr_tokens(t) for t in texts]
        self.n = len(docs)
        self.lens = np.array([len(d) for d in docs], dtype=np.float32)
        self.avg = float(self.lens.mean())
        self.post = defaultdict(list)  # terim -> [(belge, tf)]
        for i, d in enumerate(docs):
            for term, tf in Counter(d).items():
                self.post[term].append((i, tf))
        self.idf = {t: math.log(1 + (self.n - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self.post.items()}

    def scores(self, query):
        s = np.zeros(self.n, dtype=np.float32)
        for term in set(tr_tokens(query)):
            for i, tf in self.post.get(term, ()):
                s[i] += self.idf[term] * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * self.lens[i] / self.avg))
        return s

    def search(self, query, k=20):
        s = self.scores(query)
        top = np.argpartition(-s, min(k, self.n - 1))[:k]
        top = top[np.argsort(-s[top])]
        return top, s[top]


# ---------------------------------------------------------------- hibrit

def rrf(rankings, k=20, c=60):
    """Reciprocal Rank Fusion: her listedeki sıraya göre 1/(c + sıra) toplanır."""
    score = defaultdict(float)
    for ranking in rankings:
        for r, idx in enumerate(ranking):
            score[int(idx)] += 1 / (c + r + 1)
    top = sorted(score, key=score.get, reverse=True)[:k]
    return np.array(top), np.array([score[i] for i in top])


# ---------------------------------------------------------------- reranker

# Embedding aileleriyle eşleşen 1B altı reranker'lar. Hepsi Apache-2.0, trust_remote_code gerekmez.
# e5 ve Gemma ailesinin 1B altında reranker'ı yok (Gemma tabanlı bge-reranker-v2-gemma 2.5B, 6 GB'a sığmıyor).
RERANKERS = {
    "bge-v2-m3": "BAAI/bge-reranker-v2-m3",                  # 568M, çok dilli cross-encoder (raporda seçilen)
    "qwen3-0.6b": "Qwen/Qwen3-Reranker-0.6B",                 # 0.6B, LLM tabanlı; skorlar logit
    "cosmos-tr": "ytu-ce-cosmos/modernbert-tr-reranker",      # 150M, Türkçe; Qwen3-Reranker-8B'den damıtılmış
}


def load_reranker(key, max_length=1024, device=None):
    import torch
    from sentence_transformers import CrossEncoder
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    if device == "cpu":
        return CrossEncoder(RERANKERS[key], device=device, max_length=max_length)
    # device_map: ağırlıklar CPU'da fp32 kopya oluşturmadan doğrudan GPU'ya yüklenir (CPU belleği ~2,7 -> 1,4 GB)
    return CrossEncoder(RERANKERS[key], max_length=max_length,
                        model_kwargs={"torch_dtype": torch.float16, "device_map": device})


def rerank(model, query, cand_idx, chunks, batch_size=16, top_n=None):
    """Aday chunk'ları (query, embed_metin) çiftleriyle yeniden puanlar; (indeksler, skorlar) büyükten küçüğe döner."""
    cand_idx = list(cand_idx)
    scores = np.asarray(model.predict([(query, chunks[i]["embed_metin"]) for i in cand_idx],
                                      batch_size=batch_size, show_progress_bar=False), dtype=np.float32)
    order = np.argsort(-scores)[:top_n]
    return np.array(cand_idx)[order], scores[order]


def auc(pos, neg):
    """pos skorlarının neg skorlarından büyük olma olasılığı (ROC AUC); eşik seçiminden bağımsız ayrım ölçüsü."""
    pos, neg = np.asarray(pos), np.asarray(neg)
    return float(((pos[:, None] > neg[None, :]).sum() + 0.5 * (pos[:, None] == neg[None, :]).sum()) / (len(pos) * len(neg)))


def best_threshold(pos, neg):
    """Kapsam içi (pos) ve kapsam dışı (neg) top-1 skorlarını en iyi ayıran eşik (dengeli doğruluğa göre)."""
    best = (0, None)
    for t in sorted(set(np.concatenate([pos, neg]))):
        bal = ((np.asarray(pos) >= t).mean() + (np.asarray(neg) < t).mean()) / 2
        if bal > best[0]:
            best = (bal, t)
    return best[1], best[0]


# ---------------------------------------------------------------- uçtan uca arama hattı

ESIK = 0.83  # bge-reranker-v2-m3 top-1 skoru; altında kalan soru "bulunamadı" sayılır (bkz. calisma_notlari.md 5.4)


# Cihaz yerleşimi (RTX 4050, 6 GB; dil modeli Ollama'da GPU'da):
#   embedding CPU'da: soru başına yalnızca 0,1-0,3 sn; GPU'da kalırsa dil modeline yer kalmıyor
#   (Gemma 40 -> 31 t/s, soru başına toplam 14 sn yerine 8 sn).
#   reranker GPU'da: CPU'da 20 aday 13-15 sn sürüyor, GPU'da 0,3 sn.
EMB_DEVICE = "cpu"


class Retriever:
    """Soru -> hibrit arama (dense + BM25, RRF) -> reranker -> sıralı chunk'lar ve skorlar."""

    def __init__(self, emb_key="bge-m3", reranker_key="bge-v2-m3", k=20, chunks=None, emb_device=EMB_DEVICE):
        import embed
        self.embed = embed
        self.chunks = chunks or embed.load_chunks()
        self.emb_key, self.k = emb_key, k
        self.E, _ = embed.load_embeddings(emb_key, self.chunks)
        import torch
        self.emb_model = embed.load_model(emb_key, emb_device, cpu_dtype=torch.bfloat16)
        self.bm25 = BM25([c["embed_metin"] for c in self.chunks])
        self.reranker = load_reranker(reranker_key) if reranker_key else None

    def search(self, query, top_n=10):
        q = self.embed.encode(self.emb_model, self.emb_key, [query], "query")[0]
        dense_idx, _ = dense_search(q, self.E, self.k)
        bm_idx, _ = self.bm25.search(query, self.k)
        cand, scores = rrf([dense_idx, bm_idx], self.k)
        if self.reranker is not None:
            cand, scores = rerank(self.reranker, query, cand, self.chunks)
        return [(self.chunks[int(i)], float(s)) for i, s in list(zip(cand, scores))[:top_n]]


# ---------------------------------------------------------------- değerlendirme

def load_test_set():
    return [json.loads(l) for l in open(TEST_SET, encoding="utf-8")]


def evaluate(questions, rankings, chunks, k_max=20):
    """rankings: her soru için sıralı chunk indeksleri (questions ile aynı sırada). Soru bazında sonuç listesi döner."""
    rows = []
    for q, ranking in zip(questions, rankings):
        idx = list(ranking)[:k_max]
        got = [chunks[i] for i in idx]
        docs = {h["belge_id"] for h in q["hedef_etiketler"]}
        maddeler = {(h["belge_id"], h["madde"].casefold()) for h in q["hedef_etiketler"]
                    if re.fullmatch(r"(Geçici )?Madde \d+", h.get("madde") or "")}
        doc_rank = next((r + 1 for r, c in enumerate(got) if c["belge_id"] in docs), None)
        madde_rank = next((r + 1 for r, c in enumerate(got)
                           if any((c["belge_id"], m.casefold()) in maddeler for m in c["maddeler"])), None)
        found_docs = [{c["belge_id"] for c in got[:k]} & docs for k in KS]
        rows.append({
            "id": q["id"], "davranis": q["beklenen_davranis"], "birim": q["birim"], "soru": q["soru"],
            "doc_rank": doc_rank, "madde_rank": madde_rank if maddeler else None, "madde_var": bool(maddeler),
            "coklu_recall": {k: len(f) / len(docs) if docs else None for k, f in zip(KS, found_docs)},
            "top1": got[0]["chunk_id"] if got else None,
        })
    return rows


def summarize(rows):
    """Belge/madde düzeyinde Hit@k ve MRR; kapsam dışı sorular hariç."""
    inscope = [r for r in rows if r["davranis"] not in ("bulunamadi_ve_link_yonlendirme", "bulunamadi", "link_yonlendirme")]
    madde_q = [r for r in inscope if r["madde_var"]]
    multi = [r for r in rows if r["davranis"] == "birim_ayrimli_yanit"]
    out = {}
    for k in KS:
        out[f"Belge Hit@{k}"] = np.mean([r["doc_rank"] is not None and r["doc_rank"] <= k for r in inscope])
    out["Belge MRR@20"] = np.mean([1 / r["doc_rank"] if r["doc_rank"] else 0 for r in inscope])
    for k in (1, 5, 10):
        out[f"Madde Hit@{k}"] = np.mean([r["madde_rank"] is not None and r["madde_rank"] <= k for r in madde_q])
    out["Madde MRR@20"] = np.mean([1 / r["madde_rank"] if r["madde_rank"] else 0 for r in madde_q])
    if multi:
        for k in (5, 10):
            out[f"Lisans/Lisansüstü Recall@{k}"] = np.mean([r["coklu_recall"][k] for r in multi])
    return {k: round(float(v), 3) for k, v in out.items()}
