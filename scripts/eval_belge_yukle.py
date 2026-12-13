"""Sohbete PDF yükleme değerlendirmesi. Yüklenen belge bilgi tabanına girmez (belge_yukle.OturumBelgesi).

Belgeler (dışarıdan; repoda değil, --klasor ile verilir; A ve C FBE sitesinden indirilir):
  A  donem_projesi_2024.pdf   4 s.,  ~1.900 token -> tam metin kipi; bilgi tabanında 2026 sürümü var
     https://fbe.yildiz.edu.tr/sites/fbe.yildiz.edu.tr/files/donem-projesi-esaslari-2024.pdf
  B  EkoBot makalesi (dokumanlar/literatur/Kaynaklar/[05] ...) 10 s., ~10.900 token, iki sütun -> chunk kipi;
     içeriği bilgi tabanında yok
  C  usul_esaslar_2025.pdf    24 s., ~19.400 token -> chunk kipi; bilgi tabanında 2026 sürümü var
     https://fbe.yildiz.edu.tr/sites/fbe.yildiz.edu.tr/files/11.12.2025-lisansustu-egitim-ve-ogretim-yonetmeligi-uygulama-usul-ve-esaslari.pdf

Her soruda: hangi kaynaklar prompt'a girdi (yüklenen belge / bilgi tabanı), yanıt, beklenen anahtar ifadeler
(hepsi geçmeli; "|" ile alternatifler), süreler. Çıktı: deneyler/<deney>/{ayarlar.json, sonuclar.jsonl, ozet.json}

    python scripts/eval_belge_yukle.py --klasor <pdf klasörü> --deney belge_yukleme
"""
import argparse
import glob
import json
import re
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
import belge_yukle  # noqa: E402
import pipeline  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

# (belge, soru, beklenen: anahtar ifadeler | "RET" = belgede/bilgi tabanında yok demeli, kaynak: beklenen kaynak)
SORULAR = [
    ("A", "Yüklediğim belgeye göre bir öğretim üyesi bir dönemde en fazla kaç öğrenciye dönem projesi dersi verebilir?",
     ["beş|5"], "yuklenen"),
    ("A", "Bu belgeye göre dönem projesinin turnitin benzerlik oranı sınırları nedir?", ["%7|% 7|yüzde 7", "%25|% 25|yüzde 25"], "yuklenen"),
    ("A", "Belgeye göre dönem projesi grup çalışması olarak yapılabilir mi?", ["hayır|yürütülemez|yapılamaz"], "yuklenen"),
    ("A", "Dönem projesi dersine en erken hangi yarıyılda kayıt yaptırılabilir?", ["ikinci|2\\."], "yuklenen"),
    ("A", "Belgeye göre dönem projesinden başarısız olan öğrenci ne yapabilir?", ["farklı bir öğretim üyesi", "konu"], "yuklenen"),
    ("A", "Yüklediğim belgede yayın şartı ile ilgili ne yazıyor?", ["RET"], None),
    ("B", "Yüklediğim makalede EkoBot hangi büyük dil modelini kullanıyor?", ["gpt-4o"], "yuklenen"),
    ("B", "Makalede en iyi sonucu veren embedding modeli hangisi?", ["text-embedding-3-large"], "yuklenen"),
    ("B", "EkoBot'u değerlendirmek için kaç soru kullanılmış ve soru türleri nasıl dağılıyor?", ["100", "57", "31", "12"], "yuklenen"),
    ("B", "Makaleye göre LLM yanıtı ile bağlam arasındaki ortalama benzerlik kaçtır?", ["0,82|0.82"], "yuklenen"),
    ("B", "EkoBot hangi üniversitenin yönetmeliğini kullanıyor?", ["izmir ekonomi"], "yuklenen"),
    ("B", "Makaledeki sistem bağlam olarak kaç madde kullanıyor?", ["beş|5"], "yuklenen"),
    ("B", "Makalede modeli çalıştırmak için hangi GPU kullanılmış?", ["RET"], None),
    ("B", "YTÜ'de lisans öğrencileri bir yarıyılda en fazla kaç kredilik ders alabilir?", ["25", "28"], "bilgi_tabani"),
    ("C", "Yüklediğim belgeye göre tezli yüksek lisans programının azami süresi nedir?", ["altı|6"], "yuklenen"),
    ("C", "Yüklediğim belgeye göre doktora yeterlik sınavında başarısız olan öğrenci kaç kez daha sınava girebilir?",
     ["bir|1|ikinci"], "yuklenen"),
    (None, "EkoBot makalesinde hangi büyük dil modeli kullanılmış?", ["RET"], None),  # kontrol: belge yüklü değil
]
RET_RE = re.compile(r"bulunamad|yer almıyor|bulunmuyor|bilgi yok|bilgi bulunma|belirtilme|içermiyor|yoktur", re.I)


def kontrol(yanit, beklenen):
    y = yanit.replace("İ", "i").lower()
    if beklenen == ["RET"]:
        return bool(RET_RE.search(y))
    return all(re.search(b.lower(), y) for b in beklenen)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--klasor", required=True, help="donem_projesi_2024.pdf ve usul_esaslar_2025.pdf'in olduğu klasör")
    ap.add_argument("--deney", default="belge_yukleme")
    a = ap.parse_args()
    out = ROOT / "deneyler" / a.deney
    if out.exists():
        sys.exit(f"{out} zaten var; başka bir --deney adı verin.")
    yollar = {"A": Path(a.klasor) / "donem_projesi_2024.pdf",
              "B": Path(glob.glob(str(ROOT / "dokumanlar/literatur/Kaynaklar/[[]05]*"))[0]),
              "C": Path(a.klasor) / "usul_esaslar_2025.pdf"}

    p = pipeline.Pipeline()
    p.model_yukle()
    belgeler, bilgi = {}, {}
    for k, y in yollar.items():
        t0 = time.time()
        belgeler[k] = belge_yukle.OturumBelgesi(y, p.retriever)
        bilgi[k] = {**belgeler[k].bilgi(), "dosya": y.name, "toplam_sn": round(time.time() - t0, 2)}
        print(k, bilgi[k])

    kayitlar = []
    for k, soru, beklenen, kaynak in SORULAR:
        r = p.yanitla(soru, belge=belgeler.get(k))
        yuk = [c for c in r["baglam_chunk_ids"] if c.startswith("yuklenen-")]
        kayit = {"belge": k, "soru": soru, "beklenen": beklenen, "beklenen_kaynak": kaynak, "yanit": r["yanit"],
                 "dogru": kontrol(r["yanit"], beklenen), "kapi": r["kapi"], "top_skor": r["top_skor"],
                 "yuklenen_chunk": len(yuk), "bilgi_tabani_chunk": len(r["baglam_chunk_ids"]) - len(yuk),
                 "baglam_chunk_ids": r["baglam_chunk_ids"], "sureler": r["sureler"]}
        kayitlar.append(kayit)
        print(f"[{k}] {'OK ' if kayit['dogru'] else 'YOK'} {r['kapi']:9s} skor={r['top_skor']:.3f} "
              f"yüklenen={len(yuk)} bt={kayit['bilgi_tabani_chunk']} ttft={r['sureler']['ilk_token_sn']:.2f}s | {soru}\n"
              f"      {r['yanit'][:300].replace(chr(10), ' / ')}", flush=True)

    out.mkdir(parents=True)
    with open(out / "sonuclar.jsonl", "w", encoding="utf-8") as f:
        for k in kayitlar:
            f.write(json.dumps(k, ensure_ascii=False) + "\n")
    ozet = {"belgeler": bilgi, "dogru": sum(k["dogru"] for k in kayitlar), "soru": len(kayitlar),
            "belge_bazinda": {b: f"{sum(k['dogru'] for k in kayitlar if k['belge'] == b)}/"
                                 f"{sum(1 for k in kayitlar if k['belge'] == b)}" for b in ("A", "B", "C", None)}}
    (out / "ozet.json").write_text(json.dumps(ozet, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "ayarlar.json").write_text(json.dumps({"model": p.model, "tam_metin_sinir": belge_yukle.TAM_METIN_SINIR,
                                                  "esik": p.esik, "top_n": p.top_n,
                                                  "tarih": time.strftime("%Y-%m-%d %H:%M")}, indent=2),
                                      encoding="utf-8")
    print(json.dumps(ozet, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
