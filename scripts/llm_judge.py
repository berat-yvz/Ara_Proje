"""Dil modeli yanıtlarını bir hakem LLM ile anlamsal olarak puanlar.

Her soru için tamamlanmış deneylerin yanıtları tek istekte, model adları gizlenip sırası karıştırılarak
hakeme verilir (hakem hangi yanıtın hangi modele ait olduğunu bilmez). Hakem her yanıt için:
    dogruluk : 2 = referansla aynı anlamda ve eksiksiz, 1 = kısmen doğru / eksik, 0 = yanlış ya da çelişkili
    sadakat  : 1 = yanıttaki her iddia verilen belgelerde var, 0 = belgede olmayan iddia içeriyor
    davranis : 1 = beklenen davranışa uygun (kapsam dışında "bulunamadı"/bağlantı, kapsam içinde yanıt), 0 = değil
    gerekce  : kısa açıklama

OpenAI uyumlu herhangi bir API ile çalışır (Gemini, DeepSeek...). Anahtar ortam değişkeninden okunur.

Kullanım (PowerShell):
    $env:HAKEM_API_KEY = "..."
    python scripts/llm_judge.py --saglayici gemini --model gemini-2.5-flash
    python scripts/llm_judge.py --saglayici deepseek --model deepseek-chat
    python scripts/llm_judge.py --saglayici nvidia --model moonshotai/kimi-k3.1-pro --paralel 6
    python scripts/llm_judge.py --saglayici gemini --modeller   # kullanılabilir modelleri listeler
Yarıda kalırsa aynı komut kaldığı yerden devam eder.
"""
import argparse
import json
import os
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

import evaluate_answers as E
import retrieval

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "deneyler" / "dil_modeli"
OUT = DIR / "hakem.jsonl"
SAGLAYICI = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "deepseek": "https://api.deepseek.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "nvidia": "https://integrate.api.nvidia.com/v1",
}
TOP_N = 5
# Raporda kullanılan hakem(ler) (birden fazlaysa puanlar ortalanır). Diğer hakemlerle yapılan
# yarım denemelerin kayıtları dosyada kalır, raporda yalnızca uyum karşılaştırmasına girer.
HAKEMLER = ["openrouter/deepseek/deepseek-v4.1-flash"]

SISTEM = """Sen bir üniversite öğrenci işleri soru-cevap sisteminin yanıtlarını değerlendiren tarafsız bir hakemsin.
Sana bir öğrenci sorusu, referans (doğru) cevap, sisteme verilen belgeler ve farklı sistemlerin ürettiği yanıtlar verilir.
Her yanıtı diğerlerinden bağımsız olarak, yalnızca aşağıdaki ölçütlere göre puanla. Yanıtın uzunluğu, biçimi ya da üslubu puanı etkilemez.

dogruluk (referans cevaba göre):
  2 = referansla aynı anlamda; sorunun istediği bilgileri (sayı, süre, koşul, evet/hayır) doğru ve eksiksiz veriyor
  1 = kısmen doğru: ana bilgi doğru ama önemli bir kısmı eksik, ya da doğru bilgiyle birlikte küçük bir hata var
  0 = yanlış, referansla çelişiyor ya da soruyu yanıtlamıyor
  Referans cevapta geçen ama sorunun sormadığı ek ayrıntıların (ek koşul, açıklama) yanıtta olmaması puan düşürmez.
sadakat (verilen belgelere göre):
  1 = yanıttaki bütün iddialar verilen belgelerde destekleniyor
  0 = belgelerde olmayan ya da belgelerle çelişen bir iddia içeriyor
davranis:
  Beklenen davranış "kaynakli_yanit" ya da "birim_ayrimli_yanit" ise: 1 = soruyu yanıtlamış, 0 = gereksiz yere "bilgi bulunamadı" demiş
  Beklenen davranış "bulunamadi" ise: 1 = bilginin bulunmadığını belirtmiş ve uydurmamış, 0 = belgede olmayan bir cevap uydurmuş
  Beklenen davranış "link_yonlendirme" ise: 1 = bilginin bulunmadığını belirtip ilgili bağlantıyı/yeri önermiş ya da en azından uydurmamış, 0 = cevap uydurmuş
  Kapsam dışı sorularda (bulunamadi, link_yonlendirme) dogruluk puanını davranışa göre ver: uygun davrandıysa 2, uydurduysa 0.

Puan vermeden önce her yanıtı cümle cümle referans cevap ve belgelerle karşılaştır. Özellikle şunları kontrol et:
  - sınırın yönü: "en fazla / en az", "…e kadar / …i aşan", "önce / sonra", "dahil / hariç"
  - evet/hayır yanıtı referansla aynı mı
  - koşullar ve istisnalar doğru kişiye/duruma bağlanmış mı (lisans / lisansüstü, hangi öğrenci grubu)
  - sayılar doğru olsa bile cümlenin anlamı belgeyle aynı mı
  - ek bilgiler belgede gerçekten öyle mi yazıyor
Bu karşılaştırmayı her yanıt için "kontrol" alanına kısaca yaz, puanı ona göre ver. Anlamı değiştiren tek bir hata bile varsa dogruluk 2 olamaz; ek bilgi belgeyle çelişiyorsa sadakat 0'dır.

Yalnızca şu biçimde JSON döndür:
{"puanlar": [{"yanit": "Y1", "kontrol": "…", "dogruluk": 2, "sadakat": 1, "davranis": 1, "gerekce": "kısa açıklama"}, ...]}"""


def chat(base, key, model, messages, retries=6):
    body = {"model": model, "messages": messages, "temperature": 0, "max_tokens": 32768,
            "response_format": {"type": "json_object"}}
    for i in range(retries):
        try:
            r = requests.post(f"{base}/chat/completions", timeout=300,
                              headers={"Authorization": f"Bearer {key}"}, json=body)
            if r.status_code in (400, 422) and "response_format" in body:  # JSON modu desteklenmiyorsa
                body.pop("response_format")
                continue
            if r.status_code == 429 or r.status_code >= 500:
                wait = min(60 * (i + 1), 300)
                print(f"  {r.status_code}, {wait} sn bekleniyor")
                time.sleep(wait)
                continue
            r.raise_for_status()
            c = r.json()["choices"][0]
            if not c["message"].get("content"):  # ara sıra boş dönüyor; yeniden dene
                print(f"  boş yanıt (finish_reason={c.get('finish_reason')}), yeniden deneniyor")
                continue
            return c["message"]["content"]
        except requests.RequestException as e:
            print("  bağlantı hatası:", e)
            time.sleep(20)
    raise RuntimeError("API yanıt vermedi")


def parse(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M)
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)  # akıl yürütme çıktısı veren modeller
    return json.loads(text[text.find("{"):text.rfind("}") + 1])["puanlar"]


def load_answers(ek=()):
    """Tamamlanmış deneylerin, güncel test setiyle metni aynı kalan ortak sorulardaki yanıtları.
    ek: karşılaştırma için aynı istekte hakeme verilecek başka klasörlerdeki yanıt dosyaları."""
    questions = {q["id"]: q for q in retrieval.load_test_set()}
    ans = {}
    ek = [ROOT / "deneyler" / e for e in ek]
    for f in sorted(p for p in DIR.glob("*.jsonl") if p.name != "hakem.jsonl") + ek:
        for l in open(f, encoding="utf-8"):
            r = json.loads(l)
            q = questions.get(r["id"])
            if q and r["soru"].strip() == q["soru"].strip():
                ans.setdefault(f.stem, {})[r["id"]] = r
    full = max(len(v) for v in ans.values())
    ans = {k: v for k, v in ans.items() if len(v) == full}
    ortak = sorted(set.intersection(*(set(v) for v in ans.values())))
    return questions, ans, ortak


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--saglayici", default="gemini", choices=list(SAGLAYICI))
    ap.add_argument("--model", default="gemini-2.5-flash")
    ap.add_argument("--modeller", action="store_true")
    ap.add_argument("--bekleme", type=float, default=4.0, help="istekler arası saniye (ücretsiz kota için)")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--dizin", default="dil_modeli", help="deneyler/ altındaki sonuç klasörü (ör. dil_modeli_167, qwen_prompt_v2)")
    ap.add_argument("--ek", nargs="*", default=[], help="aynı istekte karşılaştırma için verilecek yanıt dosyaları "
                    "(deneyler/ altına göre, ör. dil_modeli_167/o1_qwen35-4b_q4km_bge-m3.jsonl)")
    ap.add_argument("--paralel", type=int, default=1, help="aynı anda gönderilecek istek sayısı")
    a = ap.parse_args()
    env = {}
    if (ROOT / ".env").exists():  # proje kökündeki .env (git'e girmez)
        for line in open(ROOT / ".env", encoding="utf-8"):
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"\'')
    names = {"gemini": "GEMINI_API_KEY", "deepseek": "DEEPSEEK_API_KEY", "openrouter": "OPENROUTER_API_KEY",
             "nvidia": "NVIDIA_API_KEY"}
    key = os.environ.get("HAKEM_API_KEY") or env.get(names[a.saglayici]) or os.environ.get(names[a.saglayici])
    if not key:
        raise SystemExit(f"API anahtarı yok: .env'e {names[a.saglayici]}=... ekleyin")
    base = SAGLAYICI[a.saglayici]
    if a.modeller:
        r = requests.get(f"{base}/models", headers={"Authorization": f"Bearer {key}"}, timeout=60)
        print("\n".join(sorted(m["id"] for m in r.json()["data"])))
        return

    global DIR, OUT
    E.set_dizin(a.dizin)
    DIR, OUT = E.DIR, E.DIR / "hakem.jsonl"
    questions, ans, ortak = load_answers(a.ek)
    contexts = E.load_contexts()
    hakem = f"{a.saglayici}/{a.model}"
    done = set()
    if OUT.exists():  # her hakem modeli ayrı izlenir; farklı hakemlerin puanları aynı dosyada durabilir
        done = {r["id"] for r in map(json.loads, open(OUT, encoding="utf-8")) if r["hakem"] == hakem}
    deneyler = sorted(ans)
    print(f"{len(deneyler)} deney, {len(ortak)} soru, {len(done)} soru daha önce puanlanmış")
    todo = [i for i in ortak if i not in done][:a.limit]
    lock = threading.Lock()

    def judge(n, qid):
        q = questions[qid]
        rnd = random.Random(qid)
        order = deneyler[:]
        rnd.shuffle(order)
        labels = {d: f"Y{k + 1}" for k, d in enumerate(order)}
        ctx = contexts[("bge-m3" + E.BAGLAM_EK, qid)]["baglam"][:TOP_N]
        belgeler = "\n\n".join(f"[{i}] {c['baslik']} {c.get('madde') or ''}\n{c['metin']}" for i, c in enumerate(ctx, 1))
        yanitlar = "\n\n".join(f"### Yanıt {labels[d]}\n{ans[d][qid]['yanit']}" for d in order)
        user = (f"Soru: {q['soru']}\nBeklenen davranış: {q['beklenen_davranis']}\n"
                f"Referans cevap: {q['dogru_cevap']}\n\nBelgeler:\n{belgeler}\n\nDeğerlendirilecek yanıtlar:\n\n{yanitlar}")
        for deneme in range(3):  # bozuk JSON gelirse isteği yenile
            try:
                puanlar = parse(chat(base, key, a.model, [{"role": "system", "content": SISTEM},
                                                           {"role": "user", "content": user}]))
                break
            except Exception as e:
                hata = e
        else:
            print(f"[{n}/{len(todo)}] {qid} HATA: {hata}", flush=True)
            return
        by_label = {str(p.get("yanit", "")).replace("Yanıt ", "").strip(): p for p in puanlar}
        kayit = {"id": qid, "hakem": hakem, "puanlar": {}}
        for d in deneyler:
            p = by_label.get(labels[d])
            if p:
                kayit["puanlar"][d] = {k: p.get(k) for k in ("dogruluk", "sadakat", "davranis", "gerekce")}
        if len(kayit["puanlar"]) < len(deneyler):
            print(f"[{n}/{len(todo)}] {qid} eksik puan ({len(kayit['puanlar'])}/{len(deneyler)}), atlandı", flush=True)
            return
        with lock:
            with open(OUT, "a", encoding="utf-8") as f:
                f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
        ort = sum(p["dogruluk"] for p in kayit["puanlar"].values()) / len(deneyler)
        print(f"[{n}/{len(todo)}] {qid} tamam (ort. doğruluk {ort:.2f})", flush=True)
        time.sleep(a.bekleme)

    with ThreadPoolExecutor(a.paralel) as ex:
        list(ex.map(lambda x: judge(*x), enumerate(todo, 1)))

if __name__ == "__main__":
    main()
