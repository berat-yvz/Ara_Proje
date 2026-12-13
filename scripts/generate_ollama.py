"""Ollama ile lokalde çalışan GGUF (Unsloth quantize) modellerle test seti üzerinde yanıt üretme.

generate.py ile aynı prompt'u (prompt.py), aynı önceden hazırlanmış bağlamları ve aynı çıktı alanlarını kullanır;
yalnızca model transformers yerine Ollama HTTP API'si üzerinden çalışır. Greedy decoding (temperature 0);
düşünme modunda Qwen'in önerdiği örnekleme (sabit seed).

Her deney kendi klasörüne yazılır: deneyler/<deney>/<model>_<prompt>[_dusunme].jsonl
Klasördeki ayarlar.json, deneyin bütün ayarlarını (model, prompt sürümü, düşünme modu, bağlam dosyası) tutar.
Var olan bir dosyanın üzerine yazılmaz; yarıda kalan çalıştırma kaldığı yerden devam eder.

Kullanım:
    python scripts/generate_ollama.py liste
    python scripts/generate_ollama.py --deney qwen_prompt_v2 --model qwen35-4b --prompt v2
    python scripts/generate_ollama.py --deney qwen_prompt_v2 --model qwen35-4b --prompt v2 --dusunme
    python scripts/generate_ollama.py --deney deneme --model gemma4-e4b --limit 3

1. tur (dil_modeli_167/, v1 prompt) bu script'in önceki sürümüyle üretildi; aynı ayarlar:
    --model <ad> --prompt v1 (düşünme kapalı, 400 token).
"""
import argparse
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

import requests

import prompt as P

ROOT = Path(__file__).resolve().parent.parent
DEG = ROOT / "veriseti" / "degerlendirme"
TEST_SET = DEG / "test_seti.jsonl"
DENEY_DIR = ROOT / "deneyler"
OLLAMA = "http://127.0.0.1:11434"  # "localhost" Windows'ta önce IPv6 denediği için her istekte ~2 sn ekliyor
NUM_CTX = 8192  # en uzun girdi ~4000 token + çıktı
NUM_CTX_DUSUNME = 16384  # düşünme modunda çıktı (akıl yürütme + yanıt) uzun
# Qwen3.5 düşünme modu için önerilen örnekleme; greedy decoding'de akıl yürütme bitmeden token sınırına dayanıyor.
# seed sabit olduğu için çalıştırma tekrarlanabilir.
ORNEKLEME_DUSUNME = {"temperature": 0.6, "top_p": 0.95, "top_k": 20}

MODELLER = {
    "qwen35-4b": "hf.co/unsloth/Qwen3.5-4B-GGUF:Q4_K_M",
    "gemma4-e4b": "hf.co/unsloth/gemma-4-E4B-it-GGUF:Q4_K_M",
    "ministral3-3b": "hf.co/unsloth/Ministral-3-3B-Instruct-2512-GGUF:Q4_K_M",
}


def gpu_mb():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
        return int(out.split()[0])
    except Exception:
        return None


def gpu_payi(model):
    """Modelin ne kadarının GPU'da olduğu (1.0 = tamamı); CPU'ya taşma olursa < 1."""
    for m in requests.get(f"{OLLAMA}/api/ps", timeout=10).json().get("models", []):
        if m["name"] == model or m["model"] == model:
            return round(m["size_vram"] / m["size"], 3) if m["size"] else None
    return None


def chat(model, messages, max_tokens=400, dusunme=False):
    body = {"model": model, "messages": messages, "stream": False, "think": dusunme, "keep_alive": "30m",
            "options": {**(ORNEKLEME_DUSUNME if dusunme else {"temperature": 0, "top_k": 1}), "seed": 0,
                        "num_predict": max_tokens, "num_ctx": NUM_CTX_DUSUNME if dusunme else NUM_CTX}}
    t0 = time.time()
    r = requests.post(f"{OLLAMA}/api/chat", json=body, timeout=1800)
    if r.status_code == 400 and "think" in r.text and not dusunme:  # düşünme modunu desteklemeyen modeller
        body.pop("think")
        r = requests.post(f"{OLLAMA}/api/chat", json=body, timeout=1800)
    r.raise_for_status()
    d = r.json()
    dt = time.time() - t0
    text = d["message"].get("content", "")
    n_out = d.get("eval_count", 0)
    gen_s = d.get("eval_duration", 0) / 1e9
    return {"yanit_ham": text, "yanit": P.clean_answer(text), "dusunme": d["message"].get("thinking"),
            "girdi_token": d.get("prompt_eval_count"), "cikti_token": n_out, "sure_sn": round(dt, 2),
            "token_sn": round(n_out / gen_s, 1) if gen_s else None, "bitis": d.get("done_reason")}


def run(a):
    model = MODELLER[a.model]
    ad = f"{a.model}_{a.prompt}" + ("_dusunme" if a.dusunme else "")
    klasor = DENEY_DIR / a.deney
    klasor.mkdir(parents=True, exist_ok=True)
    baglam = DEG / "baglamlar" / f"{a.baglam}.jsonl"
    ayar_yolu = klasor / "ayarlar.json"
    ayarlar = json.loads(ayar_yolu.read_text(encoding="utf-8")) if ayar_yolu.exists() else {"baglam": a.baglam, "calismalar": {}}
    if ayarlar["baglam"] != a.baglam:
        raise SystemExit(f"Bu deney klasörü {ayarlar['baglam']} bağlamıyla başlatılmış; başka bağlam için yeni --deney adı verin.")
    ayar = {"model": model, "prompt": a.prompt, "dusunme": a.dusunme, "max_token": a.max_token, "top_n": 5,
            "ornekleme": ORNEKLEME_DUSUNME if a.dusunme else {"temperature": 0, "top_k": 1}, "seed": 0,
            "num_ctx": NUM_CTX_DUSUNME if a.dusunme else NUM_CTX, "limit": a.limit}
    eski = ayarlar["calismalar"].get(ad)
    if eski and {k: v for k, v in eski.items() if k != "baslangic"} != ayar:
        raise SystemExit(f"{ad} bu klasörde farklı ayarlarla çalıştırılmış: {eski}. Yeni bir --deney adı verin.")
    ayarlar["calismalar"][ad] = {**ayar, "baslangic": (eski or {}).get("baslangic") or datetime.now().isoformat(timespec="seconds")}
    ayar_yolu.write_text(json.dumps(ayarlar, ensure_ascii=False, indent=2), encoding="utf-8")

    questions = {json.loads(l)["id"]: json.loads(l) for l in open(TEST_SET, encoding="utf-8")}
    contexts = [json.loads(l) for l in open(baglam, encoding="utf-8")]
    if a.limit:
        contexts = contexts[:a.limit]
    out = klasor / f"{ad}.jsonl"
    done = {json.loads(l)["id"] for l in open(out, encoding="utf-8")} if out.exists() else set()
    t0 = time.time()
    chat(model, [{"role": "user", "content": "Merhaba"}], max_tokens=1)  # modeli belleğe yükle
    print(f"=== {a.deney}/{ad} ({model}) yüklendi: {time.time() - t0:.0f} sn, GPU payı {gpu_payi(model)}, "
          f"{len(done)} soru daha önce yanıtlanmış")
    tepe = 0
    with open(out, "a", encoding="utf-8") as f:
        for i, ctx in enumerate(contexts, 1):
            if ctx["id"] in done:
                continue
            q = questions[ctx["id"]]
            r = chat(model, P.build_messages(q["soru"], ctx["baglam"], 5, a.prompt), a.max_token, a.dusunme)
            mb = gpu_mb()
            tepe = max(tepe, mb or 0)
            f.write(json.dumps({
                "deney": f"{a.deney}/{ad}", "model": model, "prompt": a.prompt, "id": q["id"], "soru": q["soru"],
                "beklenen_davranis": q["beklenen_davranis"], "dogru_cevap": q["dogru_cevap"], **r,
                "atiflar": P.cited(r["yanit"]), "baglam_chunk_ids": [c["chunk_id"] for c in ctx["baglam"][:5]],
                "top_skor": ctx["top_skor"], "esik_gecti": ctx["esik_gecti"],
                "vram_gb": round(tepe / 1024, 2) if tepe else None, "gpu_payi": gpu_payi(model),
            }, ensure_ascii=False) + "\n")
            f.flush()
            uyari = " [TOKEN SINIRI]" if r["bitis"] == "length" else ""
            print(f"[{i}/{len(contexts)}] {q['id']} {r['sure_sn']} sn, {r['cikti_token']} token, "
                  f"{r['token_sn']} t/s{uyari} | {r['yanit'][:80]!r}", flush=True)
    requests.post(f"{OLLAMA}/api/generate", json={"model": model, "keep_alive": 0}, timeout=60)  # GPU'yu boşalt
    print(f"-> {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("liste", nargs="?", help="modelleri listele")
    ap.add_argument("--deney", help="deney klasörü adı (deneyler/<ad>)")
    ap.add_argument("--model", choices=list(MODELLER))
    ap.add_argument("--prompt", default="v1", choices=list(P.PROMPTLAR))
    ap.add_argument("--dusunme", action="store_true", help="düşünme modunu aç (Qwen3.5)")
    ap.add_argument("--max-token", type=int, help="varsayılan: 400, düşünme modunda 8192")
    ap.add_argument("--baglam", default="bge-m3_167", help="baglamlar/<ad>.jsonl")
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    if a.liste == "liste" or not a.deney or not a.model:
        for k, v in MODELLER.items():
            print(k, v)
        print("\nKullanım: --deney <ad> --model <model> [--prompt v1|v2] [--dusunme]")
        raise SystemExit
    a.max_token = a.max_token or (8192 if a.dusunme else 400)
    run(a)
