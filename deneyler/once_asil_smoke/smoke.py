"""Smoke test: yeniden yazım her soruda mı (A), yoksa yalnızca asıl soru eşiğin altında kaldığında mı (B)? Qwen3.5-4B.
Retrieval düzeyi: arama uygulamanın API'si üzerinden (mock backend = yeniden yazım yok), yeniden yazım doğrudan Ollama'ya
uygulamayla aynı ayarlarla (greedy, num_predict 80, düşünme kapalı, ilk satır)."""
import json, sys, httpx
sys.stdout.reconfigure(encoding="utf-8")
ROOT = "C:/Users/Public/yazilim/ara_proje"
sys.path.insert(0, ROOT + "/scripts")
import pipeline as SP, eval_takip as ET
QWEN = "hf.co/unsloth/Qwen3.5-4B-GGUF:Q4_K_M"
ESIK = 0.5
T = {r["id"]: r for r in map(json.loads, open(ROOT + "/veriseti/degerlendirme/test_seti.jsonl", encoding="utf-8"))}
Y = {r["id"]: r["yanit"] for r in map(json.loads, open(ET.ONCEKI_YANITLAR, encoding="utf-8"))}
H = httpx.Client(trust_env=False, timeout=300)

def ara(q, docs):
    r = H.post("http://127.0.0.1:8000/api/chat", json={"soru": q, "options": {"llm_backend": "mock"}}).json()
    ids = [k["chunk_id"].split("#")[0] for k in r.get("kaynaklar", [])[:5]]
    return {"skor": r.get("top_skor") or 0.0, "sira": next((i + 1 for i, d in enumerate(ids) if d in docs), None)}

def yaz(q, gecmis):
    body = {"model": QWEN, "messages": SP.yeniden_yaz_mesajlari(q, gecmis), "stream": False, "think": False,
            "keep_alive": -1, "options": {"temperature": 0, "top_k": 1, "seed": 0, "num_predict": 80, "num_ctx": 8192}}
    m = (H.post("http://127.0.0.1:11434/api/chat", json=body).json().get("message", {}).get("content") or "").strip()
    return " ".join(m.split("\n")[0].split()) if m else q

ornekler = []  # (grup, id, soru, gecmis, hedef belge kümesi)
GUNDELIK = json.load(open(ROOT + "/deneyler/yedek_arama_smoke/sonuc.json", encoding="utf-8"))
for d in GUNDELIK:
    ornekler.append(("gundelik", d["ts"], d["soru"], [], {h["belge_id"] for h in T[d["ts"]]["hedef_etiketler"]}))
for ad, S in (("takip_ayar", ET.SOHBETLER), ("takip_yeni", ET.SOHBETLER_YENI)):
    for ilk, takip, hedef_id, tur in S:
        grup = ad if tur == "takip" else "konu_degisimi"
        ornekler.append((grup, f"{ilk}->{hedef_id}", takip or T[hedef_id]["soru"], [{"soru": T[ilk]["soru"], "yanit": Y[ilk]}],
                         {h["belge_id"] for h in T[hedef_id]["hedef_etiketler"]}))
KULLANICI_YANIT = ("Belgelerde devamsızlık sınırı, ders sayısı üzerinden değil, dersin türüne (teorik veya uygulama) göre yüzdelik "
                   "oranlarla belirlenmiştir. Teorik dersler için devamsızlık sınırı %70'dir. Teorik ders dışındaki uygulama "
                   "çalışmaları için devamsızlık sınırı %80'dir. Yaz okulunda ise devam zorunluluğu vardır.")
ornekler.append(("kullanici", "devamsizlik", "buna göre dönemde 14 ders varsa kaçına gitmem gerekiyo en az",
                 [{"soru": "devamsızlık sınırı kaç dersler için", "yanit": KULLANICI_YANIT}], {h["belge_id"] for h in T["TS-004"]["hedef_etiketler"]}))

out = []
for grup, i, q, gecmis, docs in ornekler:
    asil = ara(q, docs)
    yeni = yaz(q, gecmis)
    yz = ara(yeni, docs) if yeni != q else asil
    b = asil if asil["skor"] >= ESIK else yz          # B: önce asıl soru
    d = dict(grup=grup, id=i, soru=q, yeni=yeni, asil=asil, yeniden=yz, A=yz, B=b, B_yazdi=asil["skor"] < ESIK)
    out.append(d)
    print(f"{grup:13} {i:14} asıl {asil['skor']:.2f}/{asil['sira']}  yeniden {yz['skor']:.2f}/{yz['sira']}  B_yazdı={d['B_yazdi']!s:5} | {q} -> {yeni}", flush=True)
json.dump(out, open("C:/Users/sezai/AppData/Local/Temp/claude/s/233244171940/scratchpad/once_asil/sonuc.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

print("\nÖZET (eşik geçen / hedef @1 / hedef @5 / B'de yeniden yazım çağrısı)")
for g in ["gundelik", "takip_ayar", "takip_yeni", "konu_degisimi", "kullanici"]:
    G = [d for d in out if d["grup"] == g]
    def m(k): return f"{sum(d[k]['skor'] >= ESIK for d in G)}/{sum(d[k]['sira'] == 1 for d in G)}/{sum((d[k]['sira'] or 99) <= 5 for d in G)}"
    print(f"{g:13} n={len(G):2}  asıl {m('asil')}   A (her zaman) {m('A')}   B (önce asıl) {m('B')}   B yazım: {sum(d['B_yazdi'] for d in G)}")
