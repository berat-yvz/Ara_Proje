"""Uçtan uca test: test setindeki her soru pipeline.Pipeline üzerinden (canlı retrieval + eşik kapısı +
stream dil modeli) yanıtlanır. Önceki deneylerden farkı: bağlamlar önceden hesaplanmış dosyadan değil canlı
hattan gelir, eşik altındaki sorularda dil modeli çağrılmaz ve ilk token süresi (TTFT) ölçülür.

Çıktı: deneyler/<deney>/<model>_<prompt>.jsonl  (evaluate_answers.py / llm_judge.py ile uyumlu alanlar)
       deneyler/<deney>/ayarlar.json
Yarıda kalırsa aynı komutla devam eder (yazılmış soruları atlar).

    python scripts/run_e2e.py --deney uctan_uca_v1 --model gemma4-e4b
    python scripts/evaluate_answers.py --dizin uctan_uca_v1
    python scripts/llm_judge.py --dizin uctan_uca_v1 --ek dil_modeli_167/o2_gemma4-e4b_q4km_bge-m3.jsonl
"""
import argparse
import json
import statistics as st
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
import pipeline  # noqa: E402
from generate_ollama import gpu_mb  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DEG = ROOT / "veriseti" / "degerlendirme"
TEST_SET = DEG / "test_seti.jsonl"
BAGLAM = "bge-m3_167"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deney", required=True)
    ap.add_argument("--model", default=pipeline.VARSAYILAN_MODEL, choices=list(pipeline.MODELLER))
    ap.add_argument("--prompt", choices=list(pipeline.P.PROMPTLAR), help="varsayılan: pipeline.PROMPT[model]")
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    if a.prompt:
        pipeline.PROMPT[a.model] = a.prompt
    surum = pipeline.PROMPT[a.model]

    out_dir = ROOT / "deneyler" / a.deney
    out_dir.mkdir(parents=True, exist_ok=True)
    ad = f"{a.model}_{surum}"
    ayar_yolu = out_dir / "ayarlar.json"
    ayarlar = json.loads(ayar_yolu.read_text(encoding="utf-8")) if ayar_yolu.exists() else \
        {"baglam": BAGLAM, "tur": "uctan_uca", "calismalar": {}}
    calisma = {"model": pipeline.MODELLER[a.model], "prompt": surum, "esik": pipeline.retrieval.ESIK,
               "top_n": pipeline.TOP_N, "max_token": pipeline.MAX_TOKEN, "num_ctx": pipeline.NUM_CTX,
               "ornekleme": pipeline.SECENEKLER, "emb_device": pipeline.retrieval.EMB_DEVICE, "limit": a.limit}
    eski = ayarlar["calismalar"].get(ad)
    if eski and {k: v for k, v in eski.items() if k != "baslangic"} != calisma:
        sys.exit(f"{ad} bu klasörde farklı ayarlarla çalışmış; yeni bir --deney adı verin.\n{eski}")
    ayarlar["calismalar"][ad] = {**calisma, "baslangic": (eski or {}).get("baslangic", time.strftime("%Y-%m-%d %H:%M"))}
    ayar_yolu.write_text(json.dumps(ayarlar, ensure_ascii=False, indent=2), encoding="utf-8")

    sorular = [json.loads(l) for l in open(TEST_SET, encoding="utf-8")][:a.limit]
    referans = {r["id"]: [c["chunk_id"] for c in r["baglam"][:pipeline.TOP_N]]
                for r in map(json.loads, open(DEG / "baglamlar" / f"{BAGLAM}.jsonl", encoding="utf-8"))}
    out = out_dir / f"{ad}.jsonl"
    bitti = {json.loads(l)["id"] for l in open(out, encoding="utf-8")} if out.exists() else set()

    t0 = time.time()
    p = pipeline.Pipeline(model=a.model)
    print(f"retriever yüklendi: {time.time() - t0:.1f} sn")
    print("model:", p.model_yukle(a.model))

    with open(out, "a", encoding="utf-8") as f:
        for i, q in enumerate(sorular, 1):
            if q["id"] in bitti:
                continue
            r = p.yanitla(q["soru"])
            s = r["sureler"]
            kayit = {"deney": f"{a.deney}/{ad}", "model": pipeline.MODELLER[a.model], "id": q["id"], "soru": q["soru"],
                     "beklenen_davranis": q["beklenen_davranis"], "dogru_cevap": q.get("dogru_cevap"),
                     "yanit_ham": r["yanit_ham"], "yanit": r["yanit"], "atiflar": r["atiflar"],
                     "baglam_chunk_ids": r["baglam_chunk_ids"], "top_skor": r["top_skor"], "esik_gecti": r["esik_gecti"],
                     "kapi": r["kapi"], "girdi_token": r["girdi_token"], "cikti_token": r["cikti_token"],
                     "sure_sn": s["toplam_sn"], "retrieval_sn": s["retrieval_sn"], "ilk_token_sn": s["ilk_token_sn"],
                     "llm_sn": s["llm_sn"], "prompt_isleme_sn": s.get("prompt_isleme_sn"), "token_sn": r["token_sn"],
                     "bitis": r["bitis"], "vram_gb": round(gpu_mb() / 1024, 2),
                     "linkler": r.get("linkler", []),
                     "baglam_referansla_ayni": r["baglam_chunk_ids"] == referans.get(q["id"])}
            f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
            f.flush()
            print(f"[{i}/{len(sorular)}] {q['id']} {r['kapi']:9s} skor={r['top_skor']:.3f} "
                  f"ret={s['retrieval_sn']:.2f}s ttft={s['ilk_token_sn']:.2f}s toplam={s['toplam_sn']:.2f}s "
                  f"{r['token_sn'] or '-'} t/s", flush=True)

    kayitlar = [json.loads(l) for l in open(out, encoding="utf-8")]
    gecen = [k for k in kayitlar if k["kapi"] == "gecti"]
    print(f"\n{len(kayitlar)} soru | eşik altı (dil modeli çağrılmadı): {len(kayitlar) - len(gecen)}")
    for alan in ("retrieval_sn", "ilk_token_sn", "sure_sn"):
        v = sorted(k[alan] for k in gecen)
        if v:
            print(f"  {alan:13s} medyan {st.median(v):.2f}  p90 {v[int(len(v) * 0.9) - 1]:.2f}  max {v[-1]:.2f}")
    print(f"  bağlam referansla aynı: {sum(k['baglam_referansla_ayni'] for k in kayitlar)}/{len(kayitlar)}")


if __name__ == "__main__":
    main()
