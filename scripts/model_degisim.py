"""Model değiştirme deneyi: UI'daki "model seç" işleminin ne kadar sürdüğünü ve reranker'ın GPU'da kalıp
kalmadığını ölçer. Retriever (embedding CPU, reranker GPU) baştan yüklüdür, gerçek uygulamadaki gibi.

Her turda modeller sırayla seçilir (gemma -> qwen -> ministral -> gemma ...). Her seçimde:
  bosaltma_sn  önceki dil modelinin bellekten çıkması
  yukleme_sn   yeni modelin yüklenmesi (disk önbelleği sıcak; ilk tur, makine yeni açıldıysa soğuk sayılır)
  gpu_payi     modelin GPU'da kalan kısmı, vram_gb toplam GPU kullanımı
  ardından 3 soru sorulur: ilk soru (yüklemeden hemen sonra) ve sonraki sorular için ilk token / toplam süre,
  reranker cihazı ve rerank süresi (dil modeli yüklüyken reranker yavaşlıyor mu?)

    python scripts/model_degisim.py --deney model_degisim --tur 3
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
import pipeline  # noqa: E402
from generate_ollama import gpu_mb  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SORULAR = ["Kayıt dondurma için hangi belgeler gerekir?",
           "Lisans öğrencileri bir yarıyılda en fazla kaç kredilik ders alabilir?",
           "Yaz okulunda başka üniversiteden ders alınabilir mi?"]
SIRA = ["gemma4-e4b-metin", "qwen35-4b", "ministral3-3b", "gemma4-e4b"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deney", default="model_degisim")
    ap.add_argument("--tur", type=int, default=3)
    a = ap.parse_args()
    out_dir = ROOT / "deneyler" / a.deney
    if out_dir.exists():
        sys.exit(f"{out_dir} zaten var; başka bir --deney adı verin.")
    out_dir.mkdir(parents=True)

    for m in pipeline._ps():  # temiz başlangıç: yüklü dil modeli yok
        pipeline.requests.post(f"{pipeline.OLLAMA}/api/generate", json={"model": m["model"], "keep_alive": 0})
    while pipeline._ps():
        time.sleep(0.2)
    vram_bos = gpu_mb()
    t0 = time.time()
    p = pipeline.Pipeline()
    rr = p.retriever.reranker
    rr_cihaz = lambda: str(getattr(rr, "device", None) or next(rr.model.parameters()).device)  # noqa: E731
    ayar = {"sira": SIRA, "tur": a.tur, "sorular": SORULAR, "emb_device": pipeline.retrieval.EMB_DEVICE,
            "retriever_yukleme_sn": round(time.time() - t0, 1), "vram_bos_mb": vram_bos,
            "vram_retriever_mb": gpu_mb(), "reranker_cihaz": rr_cihaz(), "keep_alive": pipeline.KEEP_ALIVE,
            "baslangic": time.strftime("%Y-%m-%d %H:%M")}
    (out_dir / "ayarlar.json").write_text(json.dumps(ayar, ensure_ascii=False, indent=2), encoding="utf-8")
    print(ayar)

    with open(out_dir / "olcumler.jsonl", "w", encoding="utf-8") as f:
        onceki = None
        for tur in range(1, a.tur + 1):
            for ad in SIRA:
                y = p.model_yukle(ad)
                kayit = {"tur": tur, "onceki": onceki, "model": ad, **{k: y[k] for k in ("bosaltma_sn", "yukleme_sn",
                         "gpu_payi")}, "vram_gb": round(gpu_mb() / 1024, 2), "reranker_cihaz": rr_cihaz(), "sorular": []}
                for i, s in enumerate(SORULAR):
                    r = p.yanitla(s)
                    kayit["sorular"].append({"sira": i, "retrieval_sn": r["sureler"]["retrieval_sn"],
                                             "ilk_token_sn": r["sureler"]["ilk_token_sn"],
                                             "toplam_sn": r["sureler"]["toplam_sn"], "token_sn": r["token_sn"],
                                             "cikti_token": r["cikti_token"]})
                kayit["secimden_ilk_tokene_sn"] = round(y["bosaltma_sn"] + y["yukleme_sn"]
                                                        + kayit["sorular"][0]["ilk_token_sn"], 2)
                f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
                f.flush()
                q = kayit["sorular"]
                print(f"tur {tur} {onceki or '-':>13s} -> {ad:13s} boşaltma {y['bosaltma_sn']:5.2f}s "
                      f"yükleme {y['yukleme_sn']:6.2f}s gpu {y['gpu_payi']} vram {kayit['vram_gb']} GB | "
                      f"ilk soru ttft {q[0]['ilk_token_sn']:.2f}s, sonra {q[1]['ilk_token_sn']:.2f}/{q[2]['ilk_token_sn']:.2f}s | "
                      f"ret {q[1]['retrieval_sn']:.2f}s | reranker {kayit['reranker_cihaz']}", flush=True)
                onceki = ad


if __name__ == "__main__":
    main()
