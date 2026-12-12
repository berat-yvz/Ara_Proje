"""2. aşama raporu: Ollama + Unsloth GGUF (Q4_K_M) modelleri, 167 soruluk test seti.

Girdi : deneyler/dil_modeli_167/{ozet.csv, soru_bazli.csv, hakem.jsonl, <deney>.jsonl}
        deneyler/dil_modeli/{ozet.csv, hakem.jsonl}  (1. aşama ile 88 ortak soruda karşılaştırma)
Çıktı : dokumanlar/raporlar/dil_modeli_raporu_gguf.html (internetsiz açılır)

Kullanım:
    python scripts/generate_ollama.py 1 2 3
    python scripts/evaluate_answers.py --dizin dil_modeli_167 --anlamsal
    python scripts/llm_judge.py --dizin dil_modeli_167 --saglayici openrouter --model deepseek/deepseek-v4.1-flash --paralel 8 --bekleme 0
    python scripts/build_report_gguf.py
"""
import json
import statistics as st
from datetime import date
from pathlib import Path

import pandas as pd

import build_report as B
import evaluate_answers as E
import llm_judge as J
from build_report import esc, f2, yuzde

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dokumanlar" / "raporlar" / "dil_modeli_raporu_gguf.html"
ESKI = ROOT / "deneyler" / "dil_modeli"
HAKEM = J.HAKEMLER[0]
# aile -> (1. aşama full, 1. aşama bitsandbytes 4bit, 2. aşama GGUF)
AILELER = [("qwen35-4b", "01_qwen35-4b_full_bge-m3", "02_qwen35-4b_4bit_bge-m3", "o1_qwen35-4b_q4km_bge-m3"),
           ("gemma4-e4b", "03_gemma4-e4b_full_bge-m3", "04_gemma4-e4b_4bit_bge-m3", "o2_gemma4-e4b_q4km_bge-m3"),
           ("ministral3-3b", "05_ministral3-3b_full_bge-m3", "06_ministral3-3b_4bit_bge-m3", "o3_ministral3-3b_q4km_bge-m3")]


# Prompt deneyleri: (model adı, deney klasörü, v2 yanıt dosyası, aynı istekte hakeme verilen v1 yanıt dosyası)
PROMPT_DENEYLERI = [("Qwen3.5-4B", "qwen_prompt_v2", "qwen35-4b_v2", "o1_qwen35-4b_q4km_bge-m3"),
                    ("Gemma 4 E4B", "gemma_prompt_v2", "gemma4-e4b_v2", "o2_gemma4-e4b_q4km_bge-m3")]
V2_DEGISIKLIK = [
    "<b>Bulunamadı:</b> \"bilgi bulunamadı\" denince yanına tahmin, genel öneri ya da belgede geçmeyen bağlantı eklenmeyecek.",
    "<b>Birim genellemesi:</b> belge yalnızca bir birimden söz ediyorsa kural diğer birime genellenmeyecek; \"her ikisi için de geçerli\" yalnızca belgede yazıyorsa.",
    "<b>Evet/hayır:</b> yanıt \"Evet\"/\"Hayır\" ile başlamayacak; önce belgedeki hüküm aktarılacak, sonuç en sonda verilecek.",
    "<b>Kapsam:</b> yalnızca sorulan yanıtlanacak; başka bir süreç ya da programa ait değer bu soruya aktarılmayacak.",
]


def prompt_bolumu(questions):
    """v1 ve v2 yanıtları hakeme aynı istekte verildi; karşılaştırma bu puanlarla yapılır."""
    satirlar, ornek = [], []
    for model_ad, klasor, v2, v1 in PROMPT_DENEYLERI:
        k = ROOT / "deneyler" / klasor
        if not (k / "hakem.jsonl").exists():
            continue
        hk = hakem_oku(k / "hakem.jsonl")
        qs = sorted(q for q in hk if v1 in hk[q] and v2 in hk[q])
        oz = pd.read_csv(k / "ozet.csv", index_col=0)
        hk1 = hakem_oku(ROOT / "deneyler" / "dil_modeli_167" / "hakem.jsonl")
        oz1 = pd.read_csv(ROOT / "deneyler" / "dil_modeli_167" / "ozet.csv", index_col=0)
        m = lambda d, key, sub=None: st.mean(hk[q][d][key] for q in (sub if sub is not None else qs))
        grup = lambda t: [q for q in qs if questions[q]["beklenen_davranis"] == t]
        fark = [hk[q][v2]["dogruluk"] - hk[q][v1]["dogruluk"] for q in qs]
        satirlar.append({
            "ad": model_ad, "n": len(qs), "v1": m(v1, "dogruluk"), "v2": m(v2, "dogruluk"),
            "iyi": sum(f > 0 for f in fark), "kotu": sum(f < 0 for f in fark),
            "s1": m(v1, "sadakat"), "s2": m(v2, "sadakat"),
            "b1": m(v1, "dogruluk", grup("bulunamadi")), "b2": m(v2, "dogruluk", grup("bulunamadi")),
            "u1": m(v1, "sadakat", grup("birim_ayrimli_yanit")), "u2": m(v2, "sadakat", grup("birim_ayrimli_yanit")),
            "k1": m(v1, "dogruluk", grup("kaynakli_yanit")), "k2": m(v2, "dogruluk", grup("kaynakli_yanit")),
            "t1": oz1.loc[v1, "ort_cikti_token"], "t2": oz.loc[f"{Path(klasor).name}/{v2}", "ort_cikti_token"],
            "v1_once": st.mean(hk1[q][v1]["dogruluk"] for q in qs),  # aynı v1 yanıtlarının 1. turdaki puanı
            "r1": oz1.loc[v1, "bulunamadi_dogru_ret (model)"], "r2": oz.loc[f"{Path(klasor).name}/{v2}", "bulunamadi_dogru_ret (model)"],
        })
        if model_ad.startswith("Qwen"):
            yan = {d: {json.loads(l)["id"]: json.loads(l)["yanit"] for l in open(f, encoding="utf-8")}
                   for d, f in ((v1, ROOT / "deneyler" / "dil_modeli_167" / f"{v1}.jsonl"),
                                (v2, k / f"{v2}.jsonl"))}
            for baslik, q in (("Evet/hayır yönü", "TS-003"), ("Bulunamadı sorusunda uydurma", "TS-099"),
                              ("Birim genellemesi", "TS-010")):
                if q in hk:
                    ornek.append((baslik, q, [(f"Qwen v{i}", hk[q][d], yan[d][q]) for i, d in ((1, v1), (2, v2))]))
    if not satirlar:
        return ""
    h = ["<section><h2>Prompt iyileştirmesi (v2)</h2>",
         "<p>Qwen3.5-4B'nin hatalı yanıtları türlerine ayrıldı (belgede olmayan ek iddia, \"bulunamadı\" deyip yanına uydurma ekleme, "
         "evet/hayır yönünü ters verme, başka bir süreçten bilgi aktarma). Bu hatalara yönelik sistem prompt'una şu değişiklikler yapıldı:</p><ul>"
         + "".join(f"<li>{x}</li>" for x in V2_DEGISIKLIK) + "</ul>",
         "<p class='not'>Aynı 167 soru, aynı bağlamlar ve decoding ayarları. Her modelde v1 ve v2 yanıtları hakeme aynı istekte, anonim ve karışık sırayla verildi; "
         "karşılaştırma yalnızca bu puanlarla yapılıyor. Hakem yanıtları birbirine göre puanladığı için aynı v1 yanıtları yukarıdaki tablodan farklı puan aldı: "
         + ", ".join(f"{esc(r['ad'])} {f2(r['v1_once'])} → {f2(r['v1'])}" for r in satirlar)
         + ". Bu yüzden 0,1'in altındaki ortalama farklar tek başına anlamlı sayılmamalı; aynı istekte puanlanan v1–v2 farkı ve soru bazında iyi/kötü sayıları daha güvenilir.</p>",
         "<div class='tablokap'><table class='kucuk'><thead><tr><th>Model</th><th>Doğruluk v1 → v2</th><th>Daha iyi / kötü soru</th>"
         "<th>Sadakat</th><th>Kaynaklı yanıt</th><th>Bulunamadı (doğruluk)</th><th>Bulunamadı doğru ret (otomatik)</th>"
         "<th>Birim ayrımlı (sadakat)</th><th>Ort. çıktı token</th></tr></thead><tbody>"]
    ok = lambda a, b, fn=f2: f"{fn(a)} → <b>{fn(b)}</b>" if b > a else f"{fn(a)} → {fn(b)}"
    for r in satirlar:
        h.append(f"<tr><td>{esc(r['ad'])}</td><td>{ok(r['v1'], r['v2'])} ({'+' if r['v2'] >= r['v1'] else ''}{f2(r['v2'] - r['v1'])})</td>"
                 f"<td>{r['iyi']} / {r['kotu']}</td><td>{ok(r['s1'], r['s2'], yuzde)}</td><td>{ok(r['k1'], r['k2'])}</td>"
                 f"<td>{ok(r['b1'], r['b2'])}</td><td>{r['r1']} → {r['r2']}</td><td>{ok(r['u1'], r['u2'], yuzde)}</td>"
                 f"<td>{r['t1']:.0f} → {r['t2']:.0f}</td></tr>")
    h.append("</tbody></table></div>")
    bul = []
    for r in satirlar:
        d = r["v2"] - r["v1"]
        bul.append(f"<b>{esc(r['ad'])}:</b> doğruluk {'+' if d >= 0 else ''}{f2(d)} ({r['iyi']} soruda daha iyi, {r['kotu']} soruda daha kötü), "
                   f"sadakat {yuzde(r['s1'])} → {yuzde(r['s2'])}, birim ayrımlı sorularda sadakat {yuzde(r['u1'])} → {yuzde(r['u2'])}.")
    h.append("<ul class='bulgular'>" + "".join(f"<li>{b}</li>" for b in bul) + "</ul>")
    if ornek:
        h.append("<h3>Qwen: v1 ve v2 yanıtları</h3>")
        for baslik, q, ys in ornek:
            Q = questions[q]
            h.append(f"<div class='ornek'><p class='ust'>{esc(baslik)} · <span class='kod'>{q}</span> · {esc(Q['beklenen_davranis'])}</p>"
                     f"<p class='soru'>{esc(Q['soru'])}</p><p class='ref'><b>Referans:</b> {esc(Q['dogru_cevap'])}</p>")
            for et, p, y in ys:
                sinif = "iyi" if p["dogruluk"] == 2 else "kotu" if p["dogruluk"] == 0 else "orta"
                h.append(f"<details><summary><span class='rozet {sinif}'>{p['dogruluk']}</span> {et} · sadakat {p['sadakat']}</summary>"
                         f"<div class='yanit'>{esc(y.strip())}</div><p class='not'><b>Hakem:</b> {esc(p.get('gerekce') or '')}</p></details>")
            h.append("</div>")
    h.append("<p class='not'>Sınırlılık: v2 kuralları test setindeki hatalara bakılarak yazıldı; sonuç bu yüzden biraz iyimser olabilir. "
             "Bundan sonraki prompt değişiklikleri SFT veri setinden ayrılacak bir geliştirme kümesinde denenecek.</p></section>")
    return "\n".join(h)


def ad(d):
    return B.AILE[d.split("_")[1]][0]


def aile(d):
    return B.AILE[d.split("_")[1]][1]


def hakem_oku(path):
    return {r["id"]: r["puanlar"] for r in map(json.loads, open(path, encoding="utf-8")) if r["hakem"] == HAKEM}


def main():
    E.set_dizin("dil_modeli_167")
    J.DIR, J.OUT = E.DIR, E.DIR / "hakem.jsonl"
    questions, ans, ortak = J.load_answers()
    ozet = pd.read_csv(E.DIR / "ozet.csv", index_col=0)
    sb = pd.read_csv(E.DIR / "soru_bazli.csv").set_index(["deney", "id"])
    hk = hakem_oku(J.OUT)
    eski_hk = hakem_oku(ESKI / "hakem.jsonl")
    eski_ozet = pd.read_csv(ESKI / "ozet.csv", index_col=0)
    deneyler = [a[3] for a in AILELER if a[3] in ans]
    hq = [q for q in ortak if q in hk]
    print(f"{len(deneyler)} deney, {len(hq)} puanlanan soru")
    P = lambda d, q: hk[q][d]
    ici = [q for q in hq if questions[q]["beklenen_davranis"] not in E.KAPSAM_DISI]
    bul = [q for q in hq if questions[q]["beklenen_davranis"] == "bulunamadi"]
    lnk = [q for q in hq if questions[q]["beklenen_davranis"] == "link_yonlendirme"]
    ort = lambda xs: sum(xs) / len(xs) if xs else None

    # Ollama çıktılarından GPU payı ve hız
    ham = {d: [json.loads(l) for l in open(E.DIR / f"{d}.jsonl", encoding="utf-8")] for d in deneyler}
    satir = {}
    for d in deneyler:
        dg = [P(d, q)["dogruluk"] for q in hq]
        satir[d] = {
            "ort": ort(dg), "pay": {k: dg.count(k) / len(dg) for k in (0, 1, 2)}, "n2": dg.count(2), "n0": dg.count(0),
            "sadakat": ort([P(d, q)["sadakat"] for q in hq]),
            "davranis_ici": ort([P(d, q)["davranis"] for q in ici]),
            "bul": sum(P(d, q)["davranis"] for q in bul), "lnk": sum(P(d, q)["davranis"] for q in lnk),
            "sayi": ozet.loc[d, "sayi_isabeti"], "anlamsal": ozet.loc[d, "anlamsal"], "atif": ozet.loc[d, "atif_orani"],
            "vram": ozet.loc[d, "tepe_vram_gb"], "ts": ozet.loc[d, "ort_token_sn"], "sure": ozet.loc[d, "ort_sure_sn"],
            "uzun": int(ozet.loc[d, "max_token_dolan"]),
            "gpu": min(r["gpu_payi"] for r in ham[d] if r.get("gpu_payi") is not None),
        }
    en_iyi = max(deneyler, key=lambda d: satir[d]["ort"])

    # 1. aşamayla 88 ortak soruda karşılaştırma (bağlamlar birebir aynı)
    o88 = sorted(set(eski_hk) & set(hk))
    kiyas = []
    for a, full, bnb, gg in AILELER:
        m = lambda src, d: ort([src[q][d]["dogruluk"] for q in o88])
        fark = [hk[q][gg]["dogruluk"] - eski_hk[q][full]["dogruluk"] for q in o88]
        kiyas.append({"ad": ad(gg), "aile": aile(gg), "full": m(eski_hk, full), "bnb": m(eski_hk, bnb), "gguf": m(hk, gg),
                      "v_full": eski_ozet.loc[full, "tepe_vram_gb"], "v_bnb": eski_ozet.loc[bnb, "tepe_vram_gb"],
                      "v_gguf": satir[gg]["vram"], "iyi": sum(f > 0 for f in fark), "kotu": sum(f < 0 for f in fark),
                      "esit": sum(f == 0 for f in fark), "s_full": ort([eski_hk[q][full]["sadakat"] for q in o88]),
                      "s_gguf": ort([hk[q][gg]["sadakat"] for q in o88])})
    gg_fark = [k["gguf"] - k["full"] for k in kiyas]

    # hata kaynağı
    hata = {"kanit_yok": 0, "kanit_var": 0}
    for d in deneyler:
        for q in ici:
            if P(d, q)["dogruluk"] < 2 and (d, q) in sb.index and not pd.isna(sb.loc[(d, q), "kanit_baglamda"]):
                hata["kanit_var" if bool(sb.loc[(d, q), "kanit_baglamda"]) else "kanit_yok"] += 1
    toplam_hata = sum(hata.values())

    # otomatik ölçüt uyumu
    xs, an = [], []
    for d in deneyler:
        for q in ici:
            m = sb.loc[(d, q)]
            if not pd.isna(m["sayi_isabeti"]):
                xs.append((float(m["sayi_isabeti"]), P(d, q)["dogruluk"]))
            if not pd.isna(m["anlamsal"]):
                an.append((float(m["anlamsal"]), P(d, q)["dogruluk"]))
    sayi_tam = [y for x, y in xs if x == 1]
    sayi_eksik = [y for x, y in xs if x < 1]

    h = []
    h.append(f"""<header><p class="ust">YTÜ Bilgisayar Mühendisliği · BLM3010 Ara Proje</p>
<h1>Dil modeli karşılaştırması, 2. aşama: lokal GGUF modeller</h1>
<p class="alt">{date.today().strftime('%d.%m.%Y')} · Ollama + Unsloth Q4_K_M · {len(deneyler)} model, {len(hq)} soruluk güncel test seti · RTX 4050 Laptop (6 GB)</p></header>""")

    # özet
    g = next(k for k in kiyas if k["aile"] == "Gemma")
    h.append('<section><h2>Özet</h2><div class="kutular">')
    h.append(f'<div class="kutu"><div class="buyuk">{f2(satir[en_iyi]["ort"])}<small>/2</small></div><div>en yüksek ort. doğruluk<br><b>{esc(ad(en_iyi))} Q4_K_M</b></div></div>')
    h.append(f'<div class="kutu"><div class="buyuk">{f2(g["v_gguf"], 1)} GB</div><div>Gemma 4 E4B tepe VRAM<br><b>bitsandbytes 4bit: {f2(g["v_bnb"], 1)} GB</b></div></div>')
    h.append(f'<div class="kutu"><div class="buyuk">{"+" if ort(gg_fark) >= 0 else ""}{f2(ort(gg_fark))}</div><div>GGUF − full (bf16) doğruluk farkı<br><b>3 model ortalaması, 88 ortak soru</b></div></div>')
    if toplam_hata:
        h.append(f'<div class="kutu"><div class="buyuk">{yuzde(hata["kanit_yok"] / toplam_hata)}</div><div>tam doğru olmayan yanıtlarda<br><b>kanıt bağlamda yok</b> (retrieval kaynaklı)</div></div>')
    h.append("</div>")
    sira = sorted(deneyler, key=lambda d: -satir[d]["ort"])
    q, mn = next(d for d in deneyler if aile(d) == "Qwen"), next(d for d in deneyler if aile(d) == "Mistral")
    bulgu = [
        f"Sıralama: " + " &gt; ".join(f"<b>{esc(ad(d))}</b> ({f2(satir[d]['ort'])})" for d in sira)
        + ". 1. aşamadaki sıralamayla aynı.",
        f"Üç model de 6 GB'a sığıyor (tepe {f2(min(satir[d]['vram'] for d in deneyler), 1)}–{f2(max(satir[d]['vram'] for d in deneyler), 1)} GB). "
        f"Gemma 4 E4B, bitsandbytes ile {f2(g['v_bnb'], 1)} GB isterken GGUF ile {f2(g['v_gguf'], 1)} GB'ta çalışıyor; "
        f"Ollama modelin bir kısmını CPU'da tutuyor (GPU payı {f2(satir[en_iyi]['gpu'])}) ama hız {f2(satir[en_iyi]['ts'], 0)} token/sn, soru başına ~{f2(satir[en_iyi]['sure'], 0)} sn.",
        "GGUF Q4_K_M kalite kaybettirmiyor: aynı 88 soruda full modellere göre farklar "
        + ", ".join(f"{esc(k['ad'])} {'+' if k['gguf'] - k['full'] >= 0 else ''}{f2(k['gguf'] - k['full'])}" for k in kiyas)
        + " (hakem gürültüsü içinde). bitsandbytes 4bit'ten hem daha az bellek kullanıyor hem de en az onun kadar iyi.",
        f"Kapsam dışı sorularda fark büyük: \"bulunamadı\" sorularında doğru davranış Gemma {satir[en_iyi]['bul']}/{len(bul)}, "
        f"Qwen {satir[q]['bul']}/{len(bul)}, Ministral {satir[mn]['bul']}/{len(bul)}. Ministral belgede olmayan bilgi, bağlantı ve kontenjan sayısı uyduruyor.",
        f"Sadakat: Gemma {yuzde(satir[en_iyi]['sadakat'])}, Qwen {yuzde(satir[q]['sadakat'])}, Ministral {yuzde(satir[mn]['sadakat'])}. "
        "Qwen'de tipik ihlal doğru ana cevabın yanına belgede olmayan bir ek iddia (çoğunlukla lisansüstü hakkında genelleme) eklenmesi.",
    ]
    if toplam_hata:
        bulgu.append(f"Tam doğru olmayan yanıtların yalnızca {yuzde(hata['kanit_yok'] / toplam_hata)} kadarında kanıt bağlamda yok; "
                     "hataların çoğu dil modelinden geliyor.")
    h.append("<ul class='bulgular'>" + "".join(f"<li>{b}</li>" for b in bulgu) + "</ul></section>")

    # yöntem
    h.append(f"""<section><h2>Yöntem</h2><div class="iki"><div><h3>1. aşamadan farkı</h3><ul>
<li><b>Modeller:</b> Unsloth'un hazır quantize ettiği GGUF dosyaları (Q4_K_M), Ollama ile lokalde (RTX 4050 Laptop, 6 GB).
1. aşamada transformers + bitsandbytes (NF4) kullanılmıştı.</li>
<li><b>Test seti:</b> güncel 167 soru (1. parti 105 + 2. parti 62). 1. aşamada metni değişmeyen 88 soru kullanılabilmişti.</li>
<li><b>Değişmeyenler:</b> aynı prompt, aynı retrieval hattı (bge-m3 + BM25, RRF, bge-reranker-v2-m3, ilk 5 chunk), greedy decoding
(temperature 0), en fazla 400 token, düşünme modu kapalı. Bağlamlar önceden dosyaya yazıldı; 88 ortak soruda 1. aşamayla birebir aynı.</li>
<li><b>Ölçüm:</b> tepe VRAM nvidia-smi ile tüm GPU için (CUDA bağlamı dâhil; 1. aşamada PyTorch ayırdığı bellek ölçülmüştü).
GPU payı: modelin GPU'da tutulan kısmı (Ollama /api/ps).</li></ul></div>
<div><h3>Değerlendirme</h3>
<p><b>LLM hakem:</b> {esc(B.hakem_adi(HAKEM))} (OpenRouter), 1. aşamayla aynı talimat. Her soruda 3 modelin yanıtı tek istekte,
model adları gizli ve sırası karışık. Hakem soruyu, referans cevabı ve sisteme verilen 5 belgeyi görüyor.</p>
<table class="kucuk"><tr><th>Ölçüt</th><th>Puan</th></tr>
<tr><td>Doğruluk</td><td>2 = referansla aynı anlamda ve eksiksiz · 1 = kısmen · 0 = yanlış</td></tr>
<tr><td>Sadakat</td><td>1 = bütün iddialar verilen belgelerde var · 0 = belgede olmayan iddia</td></tr>
<tr><td>Davranış</td><td>1 = kapsam içinde yanıt verdi / kapsam dışında "bulunamadı" dedi ya da doğru yere yönlendirdi</td></tr></table>
<p><b>Test seti dağılımı:</b> {len(ici)} kapsam içi ({sum(questions[q]['beklenen_davranis'] == 'birim_ayrimli_yanit' for q in hq)} birim ayrımlı),
{len(bul)} bulunamadı, {len(lnk)} bağlantı yönlendirme.</p></div></div></section>""")

    # sonuçlar
    h.append("<section><h2>Sonuçlar</h2><h3>Hakem doğruluk dağılımı (167 soru)</h3>")
    h.append('<div class="lejant"><span><i style="background:var(--c-dogru)"></i>doğru (2)</span><span><i style="background:var(--c-kismen)"></i>kısmen (1)</span><span><i style="background:var(--c-yanlis)"></i>yanlış (0)</span><span class="sag">sağdaki sayı: ortalama (0–2)</span></div>')
    h.append(B.svg_yigin([(f"{ad(d)} Q4_K_M", satir[d]["pay"], satir[d]["ort"]) for d in deneyler]))
    h.append("""<h3>Tablo</h3><div class="tablokap"><table><thead><tr><th>Model</th><th>Hakem doğruluk</th><th>Tam doğru / yanlış</th>
<th>Sadakat</th><th>Kapsam içi yanıt</th><th>Bulunamadı</th><th>Bağlantı</th><th>Sayı isabeti</th><th>Anlamsal</th><th>Atıf oranı</th>
<th>Tepe VRAM</th><th>GPU payı</th><th>Hız</th><th>Ort. süre</th></tr></thead><tbody>""")
    for d in deneyler:
        s = satir[d]
        b = lambda k, v, ters=False: f"<b>{v}</b>" if s[k] == (min if ters else max)(satir[x][k] for x in deneyler) else v
        h.append(f"<tr class='sigar'><td>{esc(ad(d))}</td><td>{b('ort', f2(s['ort']))}</td><td>{s['n2']} / {s['n0']}</td>"
                 f"<td>{b('sadakat', yuzde(s['sadakat']))}</td><td>{yuzde(s['davranis_ici'])}</td>"
                 f"<td>{b('bul', s['bul'])}/{len(bul)}</td><td>{b('lnk', s['lnk'])}/{len(lnk)}</td>"
                 f"<td>{b('sayi', f2(s['sayi']))}</td><td>{b('anlamsal', f2(s['anlamsal']))}</td><td>{f2(s['atif'])}</td>"
                 f"<td>{b('vram', f2(s['vram'], 1) + ' GB', True)}</td><td>{f2(s['gpu'])}</td>"
                 f"<td>{b('ts', f2(s['ts'], 0) + ' t/s')}</td><td>{f2(s['sure'], 1)} sn</td></tr>")
    h.append(f"</tbody></table></div><p class='not'>Kalın: sütundaki en iyi değer. Bütün satırlar 6 GB hedefine sığıyor. "
             f"Bulunamadı / bağlantı: hakemin doğru davranış verdiği soru sayısı. 400 token sınırına dayanan yanıt: "
             + ", ".join(f"{esc(ad(d))} {satir[d]['uzun']}" for d in deneyler) + ".</p>")

    # 1. aşama ile karşılaştırma
    nok = []
    for k in kiyas:
        kisa = k["ad"].replace("Ministral 3 ", "Min. ").replace("Gemma 4 ", "Gemma ").replace("Qwen3.5-", "Qwen ")
        for has, o, v, ek in (("full", k["full"], k["v_full"], ""), ("4bit", k["bnb"], k["v_bnb"], " 4b"), ("gguf", k["gguf"], k["v_gguf"], " Q4")):
            nok.append({"vram": v, "ort": o, "aile": k["aile"], "hassasiyet": has, "kisa": kisa + ek,
                        "ad": f"{k['ad']} {'GGUF Q4_K_M' if has == 'gguf' else has}"})
    h.append(f"<h3>Quantize yöntemi: full, bitsandbytes 4bit ve GGUF ({len(o88)} ortak soru)</h3>")
    h.append('<div class="lejant">' + "".join(f'<span><i style="background:var(--s-{i + 1})"></i>{a}</span>' for i, a in enumerate(B.AILE_SIRA))
             + '<span><i class="dolu"></i>full (bf16)</span><span><i class="bos"></i>bitsandbytes 4bit</span><span><i class="kare"></i>GGUF Q4_K_M</span></div>')
    h.append(B.svg_dagilim(nok))
    h.append("<div class='tablokap'><table class='kucuk'><thead><tr><th>Model</th><th>full</th><th>bnb 4bit</th><th>GGUF Q4_K_M</th>"
             "<th>GGUF − full</th><th>GGUF daha iyi / kötü / aynı</th><th>Sadakat full → GGUF</th><th>VRAM full / bnb / GGUF</th></tr></thead><tbody>")
    for k in kiyas:
        dl = k["gguf"] - k["full"]
        h.append(f"<tr><td>{esc(k['ad'])}</td><td>{f2(k['full'])}</td><td>{f2(k['bnb'])}</td><td><b>{f2(k['gguf'])}</b></td>"
                 f"<td>{'+' if dl >= 0 else ''}{f2(dl)}</td><td>{k['iyi']} / {k['kotu']} / {k['esit']}</td>"
                 f"<td>{yuzde(k['s_full'])} → {yuzde(k['s_gguf'])}</td>"
                 f"<td>{f2(k['v_full'], 1)} / {f2(k['v_bnb'], 1)} / <b>{f2(k['v_gguf'], 1)}</b> GB</td></tr>")
    h.append("</tbody></table></div><p class='not'>Aynı 88 soru ve birebir aynı bağlamlar; tek fark modelin biçimi. "
             "1. aşama puanları hakeme 12 yanıt birlikte verilerek, 2. aşama puanları 3 yanıt birlikte verilerek alındı. "
             "Full ve 4bit VRAM: PyTorch'un ayırdığı tepe bellek (A100/L4 üzerinde); GGUF: RTX 4050'de nvidia-smi.</p>")

    # soru tipleri
    gruplar = [("Kaynaklı yanıt", lambda q: questions[q]["beklenen_davranis"] == "kaynakli_yanit"),
               ("Birim ayrımlı", lambda q: questions[q]["beklenen_davranis"] == "birim_ayrimli_yanit"),
               ("Günlük dil", lambda q: questions[q].get("soru_bicimi") == "gunluk"),
               ("Birleşik soru", lambda q: questions[q].get("soru_bicimi") == "birlesik"),
               ("Bulunamadı", lambda q: questions[q]["beklenen_davranis"] == "bulunamadi"),
               ("Bağlantı", lambda q: questions[q]["beklenen_davranis"] == "link_yonlendirme"),
               ("1. parti", lambda q: questions[q]["parti"] == 1), ("2. parti", lambda q: questions[q]["parti"] == 2)]
    gq = [(gad, [q for q in hq if f(q)]) for gad, f in gruplar]
    h.append("<h3>Soru tipine göre ortalama doğruluk</h3><div class='tablokap'><table class='kucuk'><thead><tr><th>Model</th>"
             + "".join(f"<th>{gad} ({len(qs)})</th>" for gad, qs in gq) + "</tr></thead><tbody>")
    for d in deneyler:
        h.append(f"<tr><td>{esc(ad(d))}</td>" + "".join(
            f"<td>{f2(ort([P(d, q)['dogruluk'] for q in qs]))}</td>" for _, qs in gq) + "</tr>")
    h.append("</tbody></table></div><p class='not'>Birim ayrımlı sorular (lisans ve lisansüstü kuralını ayrı ayrı vermesi gereken) "
             "üç model için de en zor grup.</p></section>")

    # hata kaynağı ve ölçütler
    zor = sorted(ici, key=lambda q: sum(P(d, q)["dogruluk"] for d in deneyler))[:8]
    h.append("<section><h2>Hataların kaynağı ve ölçütlerin güvenilirliği</h2><div class='iki'><div>")
    if toplam_hata:
        h.append(f"<h3>Retrieval mı, dil modeli mi?</h3><p>Kapsam içi sorularda tam doğru olmayan {toplam_hata} yanıtın "
                 f"<b>{hata['kanit_yok']}</b> tanesinde ({yuzde(hata['kanit_yok'] / toplam_hata)}) referans kanıt modele verilen 5 chunk'ta yoktu. "
                 f"Kalan {hata['kanit_var']} yanıtta kanıt bağlamdaydı; bunlar dil modeli hatası.</p>")
    h.append("<h3>Zorlanılan sorular</h3><table class='kucuk'><thead><tr><th>Soru</th><th>Ort.</th><th>Kanıt bağlamda</th></tr></thead><tbody>")
    for q in zor:
        kb = sb.loc[(deneyler[0], q), "kanit_baglamda"]
        kb = "–" if pd.isna(kb) else "evet" if bool(kb) else "hayır"
        h.append(f"<tr><td><span class='kod'>{q}</span> {esc(questions[q]['soru'])}</td>"
                 f"<td>{f2(ort([P(d, q)['dogruluk'] for d in deneyler]))}</td><td>{kb}</td></tr>")
    h.append("</tbody></table></div><div><h3>Otomatik ölçütler hakemle ne kadar uyuşuyor?</h3><ul>")
    if sayi_tam and sayi_eksik:
        h.append(f"<li>Referanstaki bütün sayıları içeren yanıtların hakem ortalaması <b>{f2(ort(sayi_tam))}</b>, "
                 f"en az bir sayıyı kaçıranlarınki <b>{f2(ort(sayi_eksik))}</b> ({len(xs)} yanıt).</li>")
    if an:
        h.append(f"<li>Anlamsal benzerlik ile hakem puanı arasında Spearman korelasyonu <b>{f2(B.spearman(*zip(*an)))}</b>.</li>")
    h.append(f"<li>Sayı isabetinde en yüksek değer Ministral 3B'de ({f2(satir[mn]['sayi'])}), ama hakeme göre en zayıf model. "
             "Uzun yanıt yazıp çok sayı sıraladığı için sayı isabeti yükseliyor; doğruluğu ölçmek için tek başına yeterli değil.</li>"
             f"<li>Otomatik ölçüte göre beklenen bağlantı 11 sorunun en fazla 1'inde verildi; hakem ise Gemma ve Qwen'in davranışını "
             f"{satir[en_iyi]['lnk']}/{len(lnk)} doğru buldu. Modeller uygun sayfaya yönlendiriyor ama beklenen URL'yi birebir yazmıyor; "
             "bağlantı modülü eklenince ayrıca ölçülecek.</li></ul></div></div></section>")

    # örnekler
    def yayilim(q):
        v = [P(d, q)["dogruluk"] for d in deneyler]
        return max(v) - min(v), -sum(v)
    ornek = [("Evet/hayır sorusunda anlam hatası", "TS-003")] if "TS-003" in hq else []
    for q in sorted(ici, key=yayilim, reverse=True):
        if len(ornek) >= 3:
            break
        if q not in [o[1] for o in ornek]:
            ornek.append(("Modeller arasında en büyük fark", q))
    for baslik, q in (("Belgede olmayan bilgi (bulunamadı)", "TS-100"), ("Bağlantı yönlendirme", "TS-098"),
                      ("Tablo okuma", "TS-114")):
        if q in hq:
            ornek.append((baslik, q))
    h.append("<section><h2>Örnek yanıtlar</h2><p class='not'>Yanıtları ve hakem gerekçesini açmak için tıklayın. "
             "Bütün sorular için yanit_inceleme_167.html görüntüleyicisi.</p>")
    for baslik, q in ornek:
        Q = questions[q]
        h.append(f"<div class='ornek'><p class='ust'>{esc(baslik)} · <span class='kod'>{q}</span> · {esc(Q['beklenen_davranis'])}</p>"
                 f"<p class='soru'>{esc(Q['soru'])}</p><p class='ref'><b>Referans:</b> {esc(Q['dogru_cevap'])}</p>")
        for d in deneyler:
            p = P(d, q)
            sinif = "iyi" if p["dogruluk"] == 2 else "kotu" if p["dogruluk"] == 0 else "orta"
            h.append(f"<details><summary><span class='rozet {sinif}'>{p['dogruluk']}</span> {esc(ad(d))} Q4_K_M</summary>"
                     f"<div class='yanit'>{esc(ans[d][q]['yanit'].strip())}</div>"
                     f"<p class='not'><b>Hakem:</b> {esc(p.get('gerekce') or '')}</p>"
                     f"<p class='not'>sadakat {p['sadakat']} · davranış {p['davranis']}</p></details>")
        h.append("</div>")
    h.append("</section>")

    h.append(prompt_bolumu(questions))

    # sonuç
    h.append(f"""<section><h2>Sonuç ve sonraki adımlar</h2><ul class='bulgular'>
<li><b>Model seçimi:</b> Lokal dağıtım için <b>Gemma 4 E4B Q4_K_M</b>: en yüksek doğruluk ({f2(satir[en_iyi]['ort'])}), en yüksek sadakat
({yuzde(satir[en_iyi]['sadakat'])}), kapsam dışı sorularda en doğru davranış ve 6 GB GPU'da soru başına ~{f2(satir[en_iyi]['sure'], 0)} sn.</li>
<li><b>Quantize:</b> Bundan sonra bitsandbytes yerine GGUF kullanılacak; kalite full modelle aynı, bellek çok daha düşük.</li>
<li><b>Prompt:</b> v2 prompt Qwen'de sadakat ihlallerini azaltıyor (özellikle birim ayrımlı ve \"bulunamadı\" sorularında), genel doğruluğu ise gürültü sınırında artırıyor; Gemma'da doğruluk değişmiyor. Qwen ile Gemma arasındaki fark prompt'la kapanmıyor; Gemma v1 prompt'la da en iyi model. Sonraki prompt denemeleri ayrı bir geliştirme kümesinde yapılacak.</li>
<li><b>Birim ayrımlı sorular:</b> En zor grup. İlk 5 bağlamda iki birimin (ÖİDB ve FBE) belgesinin birlikte bulunması sağlanacak.</li>
<li><b>Bağlantı modülü:</b> Bağlantı sorularında beklenen sayfaya yönlendirme ayrı bir modülle yapılacak ve ayrıca ölçülecek.</li>
<li><b>Fine-tune:</b> 187 örneklik SFT veri setiyle seçilen model fine-tune edilip aynı protokolle değerlendirilecek.</li></ul>
<h3>Sınırlılıklar</h3><ul>
<li>Tek hakem (DeepSeek V4.1 Flash) kullanıldı; 1. aşamada başka hakemlerle yapılan kısmi karşılaştırmada hakemlerin ince anlam hatalarını her zaman yakalayamadığı görüldü.</li>
<li>1. ve 2. aşama puanları hakeme farklı sayıda yanıt birlikte verilerek alındı (12 ve 3). 88 ortak sorudaki karşılaştırma tutarlı çıktı, ama küçük farklar yorumlanmamalı.</li>
<li>VRAM ölçüm yöntemleri iki aşamada farklı. Gemma'da modelin bir kısmı CPU'da; sistem RAM kullanımı ölçülmedi.</li>
<li>Qwen3.5-9B GGUF (5,7 GB) 6 GB'a tam sığmayacağı için bu aşamada denenmedi.</li></ul></section>""")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(B.TEMPLATE.replace("__GOVDE__", "\n".join(h)).replace(
        "<title>Dil modeli karşılaştırması</title>", "<title>Dil modeli karşılaştırması: GGUF</title>"), encoding="utf-8")
    print("->", OUT)


if __name__ == "__main__":
    main()
