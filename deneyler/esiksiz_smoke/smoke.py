import json, sys, httpx, time
sys.stdout.reconfigure(encoding="utf-8")
T = [json.loads(l) for l in open("C:/Users/Public/yazilim/ara_proje/veriseti/degerlendirme/test_seti.jsonl", encoding="utf-8")]
kd = [(r["id"], r["soru"]) for r in T if r["beklenen_davranis"] == "bulunamadi"]
ic = [("TS-011", next(r["soru"] for r in T if r["id"] == "TS-011"))]
gundelik = [
 ("G-ogrenebilir", "reis bana hızlıca bahar ders seçim gününü söylesene", True),
 ("G-haftasonu1", "hafta sonu staj yapabilir miyim", True),
 ("G-haftasonu2", "hafta sonları staj yapılıyor mu", True),
 ("G-kacgun", "mezun olmak için kaç gün staj yapmam lazım", True),
 ("G-ayniyer", "60 günlük stajımın hepsini aynı yerde yapabiliyom mu", None),
 ("G-pc", "pc mühendisliğinde mezun olmak için kaç kredi tamamlamak lazım", False),
 ("G-yemek", "yemekhane bugün ne çıkıyo", False),
 ("G-wifi", "kampüste eduroam şifresi ne", False),
 ("G-mac", "galatasaray dün kaç kaç bitti", False),
 ("G-hoca", "ahmet hoca derste çok sert, şikayet edebilir miyim", None),
]
MODEL = {"gemma": "gemma4-e4b-metin:latest", "ministral": None}
def sor(q, esik, model):
    o = {"threshold": esik}
    if model: o["ollama_model"] = model
    r = httpx.post("http://127.0.0.1:8000/api/chat", json={"soru": q, "options": o}, timeout=300, trust_env=False).json()
    t = r.get("telemetri", {})
    return dict(skor=t.get("top_skor", r.get("top_skor")), yeni=r.get("yeni_soru"), ret=r.get("bulunamadi"),
                yanit=r.get("yanit") or "", kaynak=[k.get("chunk_id") for k in r.get("kaynaklar", [])[:3]])
opts = httpx.get("http://127.0.0.1:8000/api/options", timeout=30, trust_env=False).json()
mins = [m for m in json.dumps(opts).split('"') if "inistral" in m and ":" in m]
model_list = [("gemma", "gemma4-e4b-metin:latest")] + ([("ministral", mins[0])] if mins else [])
out = []
for mad, m in model_list:
    sets = [("kapsam_disi", i, q, False) for i, q in kd] + ([("ic", i, q, True) for i, q in ic] + [("gundelik", i, q, b) for i, q, b in gundelik] if mad == "gemma" else [])
    for grup, i, q, beklenen in sets:
        d = sor(q, 0.0, m); d.update(model=mad, grup=grup, id=i, soru=q, beklenen_yanit=beklenen)
        out.append(d)
        print(f"{mad:9} {grup:11} {i:14} skor {d['skor']:.3f} ret {str(d['ret']):5} | {d['yanit'][:150].replace(chr(10),' ')}", flush=True)
json.dump(out, open("C:/Users/sezai/AppData/Local/Temp/claude/s/233244171940/scratchpad/esiksiz/sonuc.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
