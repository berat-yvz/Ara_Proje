"""Link modülü değerlendirmesi (167 soru).

- 11 link_yonlendirme sorusunda beklenen bağlantı ilk 1/3/5 öneride mi (Hit@k), iki yöntemle:
    a) link modülü (linkler.LinkArama, linkler.json ağacı)
    b) taban çizgisi: ana retrieval'ın getirdiği ilk 5 chunk'ın kaynak URL'leri
- Link skorunun soru tiplerine göre dağılımı ve eşik taraması: link sorularında doğru link önerilsin,
  bulunamadı sorularında (beklenen_link yok) mümkün olduğunca link önerilmesin.

Çıktı: deneyler/<deney>/{ayarlar.json, soru_bazli.csv, ozet.json, esik.csv}
    python scripts/eval_linkler.py --deney link_modulu
"""
import argparse
import csv
import json
import statistics as st
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
import linkler  # noqa: E402
import retrieval  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DEG = ROOT / "veriseti" / "degerlendirme"


def hit(urller, beklenen, k):
    b = linkler.norm_url(beklenen)
    return any(linkler.norm_url(u) == b for u in urller[:k])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deney", default="link_modulu")
    a = ap.parse_args()
    out = ROOT / "deneyler" / a.deney
    if out.exists():
        sys.exit(f"{out} zaten var; başka bir --deney adı verin.")

    sorular = [json.loads(l) for l in open(DEG / "test_seti.jsonl", encoding="utf-8")]
    baglam = {r["id"]: r for r in map(json.loads, open(DEG / "baglamlar" / "bge-m3_167.jsonl", encoding="utf-8"))}
    r = retrieval.Retriever()
    chunk = {c["chunk_id"]: c for c in r.chunks}
    t0 = time.time()
    la = linkler.LinkArama(r)
    print(f"{len(la.linkler)} link belgesi, hazırlık {time.time() - t0:.1f} sn")

    satirlar, sureler = [], []
    for q in sorular:
        t = time.time()
        sonuc = la.ara(q["soru"], top_n=5)
        sureler.append(time.time() - t)
        link_urller = [l["url"] for l, _ in sonuc]
        chunk_urller = []
        for c in baglam[q["id"]]["baglam"][:5]:
            u = chunk[c["chunk_id"]].get("kaynak_url") or chunk[c["chunk_id"]].get("sayfa_url")
            if u and u not in chunk_urller:
                chunk_urller.append(u)
        b = q.get("beklenen_link")
        satirlar.append({"id": q["id"], "beklenen_davranis": q["beklenen_davranis"], "soru": q["soru"],
                         "beklenen_link": b or "", "chunk_top_skor": round(baglam[q["id"]]["top_skor"], 4),
                         "link_top_skor": round(sonuc[0][1], 4),
                         **{f"link_hit@{k}": hit(link_urller, b, k) if b else "" for k in (1, 3, 5)},
                         **{f"chunk_hit@{k}": hit(chunk_urller, b, k) if b else "" for k in (1, 3, 5)},
                         "link_1": f"{sonuc[0][0]['url']} ({sonuc[0][1]:.3f})",
                         "link_2": f"{sonuc[1][0]['url']} ({sonuc[1][1]:.3f})",
                         "link_3": f"{sonuc[2][0]['url']} ({sonuc[2][1]:.3f})",
                         "link_1_metin": sonuc[0][0]["metin"].replace("\n", " | ")[:200]})

    out.mkdir(parents=True)
    with open(out / "soru_bazli.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(satirlar[0]))
        w.writeheader()
        w.writerows(satirlar)

    link = [s for s in satirlar if s["beklenen_davranis"] == "link_yonlendirme"]
    bul = [s for s in satirlar if s["beklenen_davranis"] == "bulunamadi"]
    ici = [s for s in satirlar if s["beklenen_davranis"] in ("kaynakli_yanit", "birim_ayrimli_yanit")]
    ozet = {"link_belgesi": len(la.linkler), "sure_sn_medyan": round(st.median(sureler), 3),
            "link_sorusu": len(link),
            **{f"link_modulu_hit@{k}": sum(s[f"link_hit@{k}"] for s in link) for k in (1, 3, 5)},
            **{f"chunk_url_hit@{k}": sum(s[f"chunk_hit@{k}"] for s in link) for k in (1, 3, 5)},
            "link_top_skor_medyan": {ad: round(st.median(s["link_top_skor"] for s in g), 3)
                                     for ad, g in (("link", link), ("bulunamadi", bul), ("kapsam_ici", ici))},
            "auc_link_vs_bulunamadi": round(retrieval.auc([s["link_top_skor"] for s in link],
                                                          [s["link_top_skor"] for s in bul]), 3)}
    esik = []
    for e in [x / 20 for x in range(1, 20)]:
        esik.append({"esik": e,
                     "link_dogru_top3_ve_gecti": sum(s["link_hit@3"] and s["link_top_skor"] >= e for s in link),
                     "link_gecti": sum(s["link_top_skor"] >= e for s in link),
                     "bulunamadi_gecti": sum(s["link_top_skor"] >= e for s in bul),
                     "kapsam_ici_gecti": sum(s["link_top_skor"] >= e for s in ici)})
    with open(out / "esik.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(esik[0]))
        w.writeheader()
        w.writerows(esik)
    (out / "ozet.json").write_text(json.dumps(ozet, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "ayarlar.json").write_text(json.dumps({"embedding": r.emb_key, "reranker": "bge-v2-m3", "k": la.k,
                                                  "turler": sorted(linkler.TURLER), "baglam": "bge-m3_167",
                                                  "tarih": time.strftime("%Y-%m-%d %H:%M")}, indent=2),
                                      encoding="utf-8")
    print(json.dumps(ozet, ensure_ascii=False, indent=2))
    for e in esik:
        print(e)
    for s in link:
        print(s["id"], "link", [s[f"link_hit@{k}"] for k in (1, 3, 5)], "chunk", [s[f"chunk_hit@{k}"] for k in (1, 3, 5)],
              s["link_top_skor"], "|", s["link_1"][:90])


if __name__ == "__main__":
    main()
