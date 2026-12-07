"""Retrieval değerlendirmesi: embedding × reranker matrisi ve "bulunamadı" eşiği (güncel test seti).

notebooks/02_reranker_karsilastirma.ipynb ile aynı yöntem; yalnızca güncel test setinin etiketleri
(bulunamadi, link_yonlendirme) kullanılır ve sonuçlar bir deney klasörüne yazılır.

- Her embedding için hibrit aday listesi: dense ilk 20 + BM25 ilk 20, RRF ile birleştirilmiş ilk 20.
- Her reranker, bütün embedding'lerin adaylarının birleşimini bir kez puanlar; sıralamalar bu skorlardan çıkar.
- Metrikler retrieval.evaluate / summarize (kapsam içi sorular), ayrıca 1. ve 2. parti ayrı ayrı.
- Eşik: bge-m3 hibrit adayları üzerinde her reranker'ın top-1 skoru; kapsam içi ve kapsam dışı ayrımı.

Çıktı: deneyler/<deney>/{ayarlar.json, matris.csv, parti.csv, esik.csv, sure.csv, soru_bazli.csv, skorlar.json}

Kullanım:
    python scripts/eval_retrieval.py                       # deneyler/retrieval_167
    python scripts/eval_retrieval.py --deney retrieval_x
"""
import argparse
import gc
import json
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

import embed
import retrieval

ROOT = Path(__file__).resolve().parent.parent
KAPSAM_DISI = ("bulunamadi", "link_yonlendirme", "bulunamadi_ve_link_yonlendirme")
K = 20


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deney", default="retrieval_167")
    ap.add_argument("--embedding", nargs="*", default=list(embed.MODELS))
    ap.add_argument("--reranker", nargs="*", default=list(retrieval.RERANKERS))
    a = ap.parse_args()
    import torch

    out = ROOT / "deneyler" / a.deney
    if (out / "matris.csv").exists():
        raise SystemExit(f"{out} zaten var; yeni bir --deney adı verin.")
    out.mkdir(parents=True, exist_ok=True)
    chunks = embed.load_chunks()
    questions = retrieval.load_test_set()
    q_texts = [q["soru"] for q in questions]
    inscope = np.array([q["beklenen_davranis"] not in KAPSAM_DISI for q in questions])
    bulunamadi = np.array([q["beklenen_davranis"] == "bulunamadi" for q in questions])
    (out / "ayarlar.json").write_text(json.dumps({
        "test_seti": "veriseti/degerlendirme/test_seti.jsonl", "soru": len(questions), "kapsam_ici": int(inscope.sum()),
        "kapsam_disi": int((~inscope).sum()), "chunk": len(chunks), "aday_k": K, "embedding": a.embedding,
        "reranker": {k: retrieval.RERANKERS[k] for k in a.reranker}, "tarih": datetime.now().isoformat(timespec="seconds"),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(chunks)} chunk, {len(questions)} soru ({inscope.sum()} kapsam içi, {(~inscope).sum()} kapsam dışı)")

    # adaylar
    bm25 = retrieval.BM25([c["embed_metin"] for c in chunks])
    bm25_rank = [bm25.search(t, K)[0] for t in q_texts]
    dense, candidates, dense_top1 = {}, {}, {}
    for key in a.embedding:
        E, _ = embed.load_embeddings(key, chunks)
        model = embed.load_model(key)
        Q = embed.encode(model, key, q_texts, "query")
        embed.free(model)
        res = [retrieval.dense_search(q, E, K) for q in Q]
        dense[key] = [r[0] for r in res]
        dense_top1[key] = np.array([r[1][0] for r in res])
        candidates[key] = [retrieval.rrf([d, b], K)[0] for d, b in zip(dense[key], bm25_rank)]
        print("aday listesi hazır:", key, flush=True)

    # reranker skorları
    scores, timing = {}, {}
    for rk in a.reranker:
        model = retrieval.load_reranker(rk)
        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()
        per_q, t_total, n_pairs = [], 0.0, 0
        for qi, q in enumerate(q_texts):
            union = sorted({int(i) for src in candidates.values() for i in src[qi]})
            t0 = time.time()
            idx, sc = retrieval.rerank(model, q, union, chunks)
            t_total += time.time() - t0
            n_pairs += len(union)
            per_q.append(dict(zip(idx.tolist(), sc.tolist())))
        scores[rk] = per_q
        timing[rk] = {"20 aday için sn/soru": round(t_total / n_pairs * 20, 3),
                      "tepe VRAM (GB)": round(torch.cuda.max_memory_allocated() / 1e9, 2) if torch.cuda.is_available() else None}
        print(rk, timing[rk], flush=True)
        del model
        gc.collect()
        torch.cuda.empty_cache()
    pd.DataFrame(timing).T.to_csv(out / "sure.csv", encoding="utf-8-sig")

    # sıralamalar ve metrikler
    rankings = {}
    for key in a.embedding:
        rankings[(key, "dense")] = dense[key]
        rankings[(key, "hibrit")] = candidates[key]
        for rk in a.reranker:
            rankings[(key, rk)] = [sorted(c, key=lambda i: -scores[rk][qi][int(i)]) for qi, c in enumerate(candidates[key])]

    def madde_hit(rows, k):
        return round(float(np.mean([r["madde_rank"] is not None and r["madde_rank"] <= k for r in rows if r["madde_var"]])), 3)

    records, parti_rec, soru_rows = [], [], []
    parti = {p: [i for i, q in enumerate(questions) if q["parti"] == p] for p in (1, 2)}
    for (emb, rk), rank in rankings.items():
        rows = retrieval.evaluate(questions, rank, chunks, K)
        s = retrieval.summarize(rows)
        s["Madde Hit@3"] = madde_hit(rows, 3)
        records.append({"embedding": emb, "reranker": rk, **s})
        for p, idx in parti.items():
            sub = [rows[i] for i in idx]
            sp = retrieval.summarize(sub)
            parti_rec.append({"embedding": emb, "reranker": rk, "parti": p, **sp})
        for r in rows:
            soru_rows.append({"embedding": emb, "reranker": rk, "id": r["id"], "davranis": r["davranis"],
                              "birim": r["birim"], "doc_rank": r["doc_rank"], "madde_rank": r["madde_rank"],
                              "coklu_recall5": r["coklu_recall"][5]})
    pd.DataFrame(records).to_csv(out / "matris.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(parti_rec).to_csv(out / "parti.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(soru_rows).to_csv(out / "soru_bazli.csv", index=False, encoding="utf-8-sig")

    # eşik (bge-m3 hibrit adayları üzerinde top-1 reranker skoru)
    esik_rows, top1_kayit = {}, {}
    src = "bge-m3" if "bge-m3" in candidates else a.embedding[0]
    for rk in a.reranker:
        top1 = np.array([max(scores[rk][qi][int(i)] for i in candidates[src][qi]) for qi in range(len(questions))])
        top1_kayit[rk] = {questions[qi]["id"]: round(float(top1[qi]), 4) for qi in range(len(questions))}
        for ad, neg in (("tüm kapsam dışı", ~inscope), ("yalnızca bulunamadı", bulunamadi)):
            t, bal = retrieval.best_threshold(top1[inscope], top1[neg])
            r = {"AUC": round(retrieval.auc(top1[inscope], top1[neg]), 3),
                 "kapsam içi medyan": round(float(np.median(top1[inscope])), 3),
                 "kapsam dışı medyan": round(float(np.median(top1[neg])), 3),
                 "en iyi eşik": round(float(t), 3), "dengeli doğruluk": round(bal, 3),
                 "eşik altında kalan kapsam içi": f"{int((top1[inscope] < t).sum())}/{int(inscope.sum())}",
                 "eşiği geçen kapsam dışı": f"{int((top1[neg] >= t).sum())}/{int(neg.sum())}"}
            if rk == "bge-v2-m3":
                r["mevcut eşik (0,83): altında kalan kapsam içi"] = f"{int((top1[inscope] < retrieval.ESIK).sum())}/{int(inscope.sum())}"
                r["mevcut eşik (0,83): geçen kapsam dışı"] = f"{int((top1[neg] >= retrieval.ESIK).sum())}/{int(neg.sum())}"
            esik_rows[f"{rk} | {ad}"] = r
    for key in a.embedding:
        top1 = dense_top1[key]
        t, bal = retrieval.best_threshold(top1[inscope], top1[~inscope])
        esik_rows[f"embedding {key} | tüm kapsam dışı"] = {
            "AUC": round(retrieval.auc(top1[inscope], top1[~inscope]), 3), "en iyi eşik": round(float(t), 3),
            "dengeli doğruluk": round(bal, 3)}
    pd.DataFrame(esik_rows).T.to_csv(out / "esik.csv", encoding="utf-8-sig")
    (out / "skorlar.json").write_text(json.dumps({"kaynak_aday": src, "top1": top1_kayit}, ensure_ascii=False), encoding="utf-8")

    res = pd.DataFrame(records)
    pd.set_option("display.width", 250)
    for m in ["Madde Hit@5", "Belge Hit@3", "Belge MRR@20", "Lisans/Lisansüstü Recall@5"]:
        print(f"\n{m}")
        print(res.pivot(index="embedding", columns="reranker", values=m)[["dense", "hibrit"] + a.reranker].loc[a.embedding].to_string())
    print("\nEşik")
    print(pd.DataFrame(esik_rows).T.to_string())
    print("\n->", out)


if __name__ == "__main__":
    main()
