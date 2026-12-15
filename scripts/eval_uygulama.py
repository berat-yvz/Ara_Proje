"""Uygulamanın (app/, FastAPI) uçtan uca testi: istekler arayüzün kullandığı /api/chat/stream ve /api/attachments/pdf
uç noktalarına gider. Uygulama ayakta olmalı (python -m app).

Bölümler (--bolum ile seçilir, varsayılan hepsi):
  e2e   : 167 soruluk test seti; deneyler/uctan_uca_v1 (aynı model/prompt, scripts/pipeline.py) ile bağlam ve yanıt
          karşılaştırması, kapı, "bulunamadı" ve link sonuçları, ilk token / toplam süre
  takip : eval_takip.py'deki iki set (ayar 28 + bağımsız 30 sohbet), geçmiş istekle gönderilir
  pdf   : eval_belge_yukle.py'deki 17 soru (3 PDF yüklenir)
  model : model değiştirme (3 model arasında geçiş ve geri dönüş; her modelde 2 soru, sonra yüklü modeller)

    python scripts/eval_uygulama.py --pdf-klasor <donem_projesi_2024.pdf, usul_esaslar_2025.pdf klasörü> --deney uygulama_v1
"""
import argparse
import glob
import json
import statistics as st
import sys
import time
from pathlib import Path

import httpx

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
import eval_belge_yukle as EB  # noqa: E402
import eval_takip as ET  # noqa: E402
import linkler  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DEG = ROOT / "veriseti" / "degerlendirme"
REFERANS = ROOT / "deneyler" / "uctan_uca_v1" / "gemma4-e4b-metin_v1.jsonl"
# Orijinal (görüntü katmanlı) Gemma uygulamadan çıkarıldı (GPU payı 0,56, ~25 t/s; deneyler/uygulama_v1)
MODELLER = ["gemma4-e4b-metin:latest", "hf.co/unsloth/Qwen3.5-4B-GGUF:Q4_K_M",
            "hf.co/unsloth/Ministral-3-3B-Instruct-2512-GGUF:Q4_K_M", "gemma4-e4b-metin:latest"]
MODEL_SORULARI = ["TS-086", "TS-053"]  # geçme notu, staj (ikisi de eşiği geçiyor)


def sor(api, soru, gecmis=None, ek=None, model=None):
    """Akışlı istek: done verisi + istemcide ölçülen ilk token / toplam süre + rewrite olayı."""
    body = {"soru": soru, "gecmis": gecmis or []}
    if ek:
        body["attachment_id"] = ek
    if model:
        body["options"] = {"ollama_model": model}
    t0 = time.perf_counter()
    ilk, done, hata, olaylar = None, None, None, []
    with httpx.stream("POST", f"{api}/api/chat/stream", json=body, timeout=600) as r:
        ev = None
        for line in r.iter_lines():
            if line.startswith("event:"):
                ev = line[6:].strip()
                olaylar.append(ev)
            elif line.startswith("data:"):
                d = json.loads(line[5:])
                if ev == "token" and ilk is None:
                    ilk = time.perf_counter() - t0
                elif ev == "done":
                    done = d
                elif ev == "error":
                    hata = d.get("mesaj")
    return {"done": done, "hata": hata, "ilk_token_sn": round(ilk, 3) if ilk else None,
            "toplam_sn": round(time.perf_counter() - t0, 3), "olaylar": sorted(set(olaylar))}


def kaynak_belgeler(done):
    return [k["belge_id"] for k in (done or {}).get("kaynaklar", [])]


def yaz(out, ad, kayitlar):
    with open(out / ad, "w", encoding="utf-8") as f:
        for k in kayitlar:
            f.write(json.dumps(k, ensure_ascii=False) + "\n")


def medyan(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 3) if xs else None


def bolum_e2e(api, out):
    T = [json.loads(l) for l in open(DEG / "test_seti.jsonl", encoding="utf-8")]
    ref = {r["id"]: r for r in map(json.loads, open(REFERANS, encoding="utf-8"))}
    kayitlar = []
    for i, q in enumerate(T, 1):
        r = sor(api, q["soru"])
        d = r["done"] or {}
        rr = ref[q["id"]]
        baglam = [k["chunk_id"] for k in d.get("kaynaklar", [])]
        linkler_ = [l["url"] for l in d.get("onerilen_linkler", [])]
        b = q.get("beklenen_link")
        k = {"id": q["id"], "beklenen_davranis": q["beklenen_davranis"], "yanit": d.get("yanit"),
             "hata": r["hata"], "esik_gecti": d.get("esik_gecti"), "bulunamadi": d.get("bulunamadi"),
             "top_skor": d.get("top_skor"), "baglam_chunk_ids": baglam, "linkler": linkler_,
             "link_dogru": (any(linkler.norm_url(u) == linkler.norm_url(b) for u in linkler_) if b else None),
             "ref_esik_gecti": rr["esik_gecti"], "baglam_ayni": baglam == rr["baglam_chunk_ids"],
             "yanit_ayni": (d.get("yanit") or "").strip() == (rr["yanit"] or "").strip(),
             "ilk_token_sn": r["ilk_token_sn"], "toplam_sn": r["toplam_sn"],
             "ref_ilk_token_sn": rr.get("ilk_token_sn"), "ref_sure_sn": rr.get("sure_sn"),
             "telemetri": d.get("telemetri")}
        kayitlar.append(k)
        print(f"[e2e {i:3d}/{len(T)}] {q['id']} kapı={'geçti' if k['esik_gecti'] else 'altı '} "
              f"bağlam_aynı={k['baglam_ayni']} yanıt_aynı={k['yanit_ayni']} ttft={k['ilk_token_sn']} "
              f"toplam={k['toplam_sn']}{' HATA ' + k['hata'] if k['hata'] else ''}", flush=True)
    yaz(out, "e2e.jsonl", kayitlar)
    bul = [k for k in kayitlar if k["beklenen_davranis"] == "bulunamadi"]
    lnk = [k for k in kayitlar if k["beklenen_davranis"] == "link_yonlendirme"]
    llm = [k for k in kayitlar if k["esik_gecti"]]
    return {
        "soru": len(kayitlar), "hata": sum(bool(k["hata"]) for k in kayitlar),
        "baglam_referansla_ayni": sum(k["baglam_ayni"] for k in kayitlar),
        "yanit_referansla_ayni": sum(k["yanit_ayni"] for k in kayitlar),
        "kapi_referansla_ayni": sum(k["esik_gecti"] == k["ref_esik_gecti"] for k in kayitlar),
        "esik_gecen": len(llm),
        "bulunamadi_dogru_ret": f"{sum(bool(k['bulunamadi']) for k in bul)}/{len(bul)}",
        "bulunamadi_link_onerilen": sum(bool(k["linkler"]) and "ogi.yildiz.edu.tr/iletisim" not in k["linkler"][0]
                                        for k in bul),
        "link_sorusu_dogru_link": f"{sum(bool(k['link_dogru']) for k in lnk)}/{len(lnk)}",
        "ilk_token_sn_medyan": medyan(k["ilk_token_sn"] for k in llm),
        "toplam_sn_medyan_llm": medyan(k["toplam_sn"] for k in llm),
        "toplam_sn_medyan_esik_alti": medyan(k["toplam_sn"] for k in kayitlar if not k["esik_gecti"]),
        "ref_ilk_token_sn_medyan": medyan(k["ref_ilk_token_sn"] for k in llm),
        "ref_sure_sn_medyan": medyan(k["ref_sure_sn"] for k in llm),
    }


def bolum_takip(api, out):
    T = {r["id"]: r for r in map(json.loads, open(DEG / "test_seti.jsonl", encoding="utf-8"))}
    Y = {r["id"]: r["yanit"] for r in map(json.loads, open(REFERANS, encoding="utf-8"))}
    ozet, kayitlar = {}, []
    for set_ad, sohbetler in (("ayar", ET.SOHBETLER), ("yeni", ET.SOHBETLER_YENI)):
        for ilk, takip, hedef_id, tur in sohbetler:
            hedef = T[hedef_id]
            takip = takip or hedef["soru"]
            r = sor(api, takip, gecmis=[{"soru": T[ilk]["soru"], "yanit": Y[ilk]}])
            d = r["done"] or {}
            docs = {h["belge_id"] for h in hedef["hedef_etiketler"]}
            sira = next((i + 1 for i, b in enumerate(kaynak_belgeler(d)) if b in docs), None)
            k = {"set": set_ad, "ilk": ilk, "hedef": hedef_id, "tur": tur, "takip": takip,
                 "yeni_soru": d.get("yeni_soru"), "yedek_arama": d.get("yedek_arama"), "belge_sira": sira,
                 "esik_gecti": d.get("esik_gecti"), "top_skor": d.get("top_skor"), "yanit": d.get("yanit"),
                 "hata": r["hata"], "ilk_token_sn": r["ilk_token_sn"], "toplam_sn": r["toplam_sn"],
                 "yeniden_yazim_ms": (d.get("telemetri") or {}).get("yeniden_yazim_ms")}
            kayitlar.append(k)
            print(f"[takip {set_ad}] {ilk}->{hedef_id} sıra={sira} eşik={k['esik_gecti']} "
                  f"| {takip} => {k['yeni_soru']}", flush=True)
        for tur in ("takip", "konu_degisimi"):
            g = [k for k in kayitlar if k["set"] == set_ad and k["tur"] == tur]
            ozet[f"{set_ad}_{tur}"] = {"sohbet": len(g), "belge@1": sum(k["belge_sira"] == 1 for k in g),
                                      "belge@5": sum((k["belge_sira"] or 99) <= 5 for k in g),
                                      "esik_gecti": sum(bool(k["esik_gecti"]) for k in g),
                                      "yedek_arama": sum(bool(k["yedek_arama"]) for k in g)}
    yaz(out, "takip.jsonl", kayitlar)
    ozet["hata"] = sum(bool(k["hata"]) for k in kayitlar)
    ozet["yeniden_yazim_ms_medyan"] = medyan(k["yeniden_yazim_ms"] for k in kayitlar)
    ozet["ilk_token_sn_medyan"] = medyan(k["ilk_token_sn"] for k in kayitlar)
    return ozet


def bolum_pdf(api, out, pdf_klasor):
    yollar = {"A": Path(pdf_klasor) / "donem_projesi_2024.pdf",
              "B": Path(glob.glob(str(ROOT / "dokumanlar/literatur/Kaynaklar/[[]05]*"))[0]),
              "C": Path(pdf_klasor) / "usul_esaslar_2025.pdf"}
    ekler, bilgi = {}, {}
    for k, y in yollar.items():
        t0 = time.perf_counter()
        with open(y, "rb") as f:
            r = httpx.post(f"{api}/api/attachments/pdf", files={"file": (y.name, f, "application/pdf")}, timeout=300)
        r.raise_for_status()
        ekler[k] = r.json()["attachment_id"]
        bilgi[k] = {**r.json(), "yukleme_sn": round(time.perf_counter() - t0, 2)}
        print("PDF", k, bilgi[k], flush=True)
    kayitlar = []
    for k, soru, beklenen, kaynak in EB.SORULAR:
        r = sor(api, soru, ek=ekler.get(k))
        d = r["done"] or {}
        pdf_kaynak = [b for b in kaynak_belgeler(d) if b.startswith("pdf-")]
        kayit = {"belge": k, "soru": soru, "beklenen": beklenen, "yanit": d.get("yanit"), "hata": r["hata"],
                 "dogru": EB.kontrol(d.get("yanit") or "", beklenen), "pdf_kaynak": len(pdf_kaynak),
                 "bt_kaynak": len(kaynak_belgeler(d)) - len(pdf_kaynak), "ilk_token_sn": r["ilk_token_sn"],
                 "toplam_sn": r["toplam_sn"], "girdi_token": (d.get("telemetri") or {}).get("girdi_token")}
        kayitlar.append(kayit)
        print(f"[pdf {k}] {'OK ' if kayit['dogru'] else 'YOK'} pdf={kayit['pdf_kaynak']} bt={kayit['bt_kaynak']} "
              f"ttft={kayit['ilk_token_sn']} | {soru}\n      {(kayit['yanit'] or '')[:250].replace(chr(10), ' / ')}",
              flush=True)
    for k, ek in ekler.items():
        httpx.delete(f"{api}/api/attachments/{ek}", timeout=30)
    yaz(out, "pdf.jsonl", kayitlar)
    return {"belgeler": bilgi, "dogru": f"{sum(k['dogru'] for k in kayitlar)}/{len(kayitlar)}",
            "hata": sum(bool(k["hata"]) for k in kayitlar),
            "belge_bazinda": {str(b): f"{sum(k['dogru'] for k in kayitlar if k['belge'] == b)}/"
                                      f"{sum(1 for k in kayitlar if k['belge'] == b)}" for b in ("A", "B", "C", None)},
            "ilk_token_sn_medyan": {b: medyan(k["ilk_token_sn"] for k in kayitlar if k["belge"] == b)
                                    for b in ("A", "B", "C")}}


def bolum_model(api, out, ollama):
    T = {r["id"]: r for r in map(json.loads, open(DEG / "test_seti.jsonl", encoding="utf-8"))}
    kayitlar = []
    for m in MODELLER:
        k = {"model": m, "sorular": []}
        for qid in MODEL_SORULARI:
            r = sor(api, T[qid]["soru"], model=m)
            d = r["done"] or {}
            k["sorular"].append({"id": qid, "model_yanitlayan": d.get("model"), "hata": r["hata"],
                                 "ilk_token_sn": r["ilk_token_sn"], "toplam_sn": r["toplam_sn"],
                                 "token_sn": (d.get("telemetri") or {}).get("token_sn"),
                                 "gpu_payi": (d.get("telemetri") or {}).get("gpu_payi"),
                                 "yanit": (d.get("yanit") or "")[:200]})
        ps = httpx.get(f"{ollama}/api/ps", timeout=10).json().get("models", [])
        k["yuklu_modeller"] = [{"ad": p["name"], "vram_gb": round(p.get("size_vram", 0) / 1e9, 2)} for p in ps]
        kayitlar.append(k)
        s1, s2 = k["sorular"]
        print(f"[model] {m}: 1. soru {s1['toplam_sn']} sn (ilk token {s1['ilk_token_sn']}), 2. soru {s2['toplam_sn']} sn, "
              f"{s2['token_sn']} t/s, GPU {s2['gpu_payi']}, yüklü: {k['yuklu_modeller']}"
              f"{' HATA ' + str(s1['hata'] or s2['hata']) if (s1['hata'] or s2['hata']) else ''}", flush=True)
    yaz(out, "model.jsonl", kayitlar)
    return {"gecis": [{"model": k["model"], "ilk_soru_sn": k["sorular"][0]["toplam_sn"],
                       "ikinci_soru_sn": k["sorular"][1]["toplam_sn"], "token_sn": k["sorular"][1]["token_sn"],
                       "yuklu_model_sayisi": len(k["yuklu_modeller"]),
                       "dogru_model": all(s["model_yanitlayan"] == k["model"] for s in k["sorular"]),
                       "hata": any(s["hata"] for s in k["sorular"])} for k in kayitlar]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--ollama", default="http://127.0.0.1:11434")
    ap.add_argument("--pdf-klasor", help="donem_projesi_2024.pdf ve usul_esaslar_2025.pdf'in olduğu klasör")
    ap.add_argument("--bolum", default="e2e,takip,pdf,model")
    ap.add_argument("--deney", default="uygulama_v1")
    a = ap.parse_args()
    out = ROOT / "deneyler" / a.deney
    if out.exists():
        sys.exit(f"{out} zaten var; başka bir --deney adı verin.")
    saglik = httpx.get(f"{a.api}/api/health", timeout=10).json()
    if not saglik.get("yukleme_durumu", {}).get("hazir"):
        sys.exit("Uygulama hazır değil (modeller yükleniyor olabilir); /api/health 'hazir' olunca tekrar deneyin.")
    out.mkdir(parents=True)
    ozet = {}
    for b in a.bolum.split(","):
        t0 = time.time()
        if b == "e2e":
            ozet[b] = bolum_e2e(a.api, out)
        elif b == "takip":
            ozet[b] = bolum_takip(a.api, out)
        elif b == "pdf":
            ozet[b] = bolum_pdf(a.api, out, a.pdf_klasor)
        elif b == "model":
            ozet[b] = bolum_model(a.api, out, a.ollama)
        ozet[b]["sure_dk"] = round((time.time() - t0) / 60, 1)
        (out / "ozet.json").write_text(json.dumps(ozet, ensure_ascii=False, indent=2), encoding="utf-8")
    secenekler = httpx.get(f"{a.api}/api/options", timeout=10).json()
    (out / "ayarlar.json").write_text(json.dumps({"saglik": saglik, "varsayilanlar": secenekler.get("varsayilanlar"),
                                                  "pdf_limitleri": secenekler.get("pdf_limitleri"),
                                                  "referans": str(REFERANS.relative_to(ROOT)),
                                                  "tarih": time.strftime("%Y-%m-%d %H:%M")},
                                                 ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(ozet, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
