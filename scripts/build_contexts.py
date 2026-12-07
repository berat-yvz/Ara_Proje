"""Dil modeli deneyleri için test sorularının bağlamlarını önceden hazırlar.

Her embedding modeli için: hibrit arama (dense + BM25, RRF, ilk 20) -> bge-reranker-v2-m3 -> ilk 10 chunk.
Sonuç veriseti/degerlendirme/baglamlar/<embedding>.jsonl dosyasına yazılır. Colab'deki dil modeli deneyleri
yalnızca bu dosyaları okur; böylece tüm dil modelleri birebir aynı bağlamla karşılaştırılır.

Kullanım:
    python scripts/build_contexts.py                  # bge-m3, gemma2, cosmos-tr
    python scripts/build_contexts.py bge-m3
    python scripts/build_contexts.py bge-m3 --etiket 167   # -> baglamlar/bge-m3_167.jsonl (eski dosyalar korunur)
"""
import json
import sys
from pathlib import Path

import embed
import retrieval

OUT_DIR = Path(__file__).resolve().parent.parent / "veriseti" / "degerlendirme" / "baglamlar"
EMBEDDINGS = ["bge-m3", "gemma2", "cosmos-tr"]
RERANKER = "bge-v2-m3"
TOP_N = 10
FIELDS = ["chunk_id", "belge_id", "baslik", "birim", "kategori", "tip", "bolum", "madde", "maddeler",
          "metin", "kaynak_url", "sayfa_url"]


def main(keys, etiket=None):
    chunks = embed.load_chunks()
    questions = retrieval.load_test_set()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for key in keys:
        r = retrieval.Retriever(key, RERANKER, chunks=chunks)
        out = OUT_DIR / (f"{key}_{etiket}.jsonl" if etiket else f"{key}.jsonl")
        with open(out, "w", encoding="utf-8") as f:
            for q in questions:
                hits = r.search(q["soru"], TOP_N)
                f.write(json.dumps({
                    "id": q["id"], "soru": q["soru"], "embedding": key, "reranker": RERANKER,
                    "top_skor": hits[0][1], "esik": retrieval.ESIK, "esik_gecti": hits[0][1] >= retrieval.ESIK,
                    "baglam": [{**{k: c[k] for k in FIELDS}, "skor": round(s, 4)} for c, s in hits],
                }, ensure_ascii=False) + "\n")
        print(f"{key}: {len(questions)} soru -> {out}")
        embed.free(r.emb_model)
        embed.free(r.reranker)


if __name__ == "__main__":
    args = sys.argv[1:]
    etiket = None
    if "--etiket" in args:
        i = args.index("--etiket")
        etiket = args[i + 1]
        del args[i:i + 2]
    main(args or EMBEDDINGS, etiket)
