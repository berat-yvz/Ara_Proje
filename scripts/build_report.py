"""Dil modeli deneylerinin sonuç raporunu (danışman sunumu için) tek dosyalık HTML olarak üretir.

Girdi : deneyler/dil_modeli/{ozet.csv, soru_bazli.csv, hakem.jsonl, <deney>.jsonl}
Çıktı : dokumanlar/raporlar/dil_modeli_raporu.html (internetsiz açılır)

Kullanım:
    python scripts/evaluate_answers.py --anlamsal   # otomatik ölçütler
    python scripts/llm_judge.py ...                 # hakem puanları
    python scripts/build_report.py
"""
import html
import json
import math
from collections import defaultdict
from datetime import date
from pathlib import Path

import pandas as pd

import evaluate_answers as E
import llm_judge as J

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dokumanlar" / "raporlar" / "dil_modeli_raporu.html"

AILE = {"qwen35-4b": ("Qwen3.5-4B", "Qwen"), "qwen35-9b": ("Qwen3.5-9B", "Qwen"),
        "gemma4-e4b": ("Gemma 4 E4B", "Gemma"), "ministral3-3b": ("Ministral 3 3B", "Mistral"),
        "ministral3-8b": ("Ministral 3 8B", "Mistral")}
AILE_SIRA = ["Qwen", "Gemma", "Mistral"]
EMB_AD = {"bge-m3": "bge-m3", "gemma2": "EmbeddingGemma 2", "cosmos-tr": "COSMOS"}
CIFTLER_HASSASIYET = [("01", "02"), ("03", "04"), ("05", "06"), ("07", "08"), ("11", "12")]
CIFTLER_BOYUT = [("01", "07"), ("02", "08"), ("05", "11"), ("06", "12")]
esc = html.escape


def parca(d):
    no, model, hassas, emb = d.split("_", 3)
    ad, aile = AILE[model]
    return {"no": no, "model": ad, "aile": aile, "hassasiyet": hassas, "emb": emb}


def etiket(d, emb=False):
    p = parca(d)
    s = f"{p['model']} {p['hassasiyet']}"
    return s + (f" · {EMB_AD.get(p['emb'], p['emb'])}" if emb or p["emb"] != "bge-m3" else "")


def f2(x, n=2):
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.{n}f}".replace(".", ",")


def yuzde(x):
    return "–" if x is None else f"%{x * 100:.0f}"


def kappa_agirlikli(a, b, k=3):
    """İkinci dereceden ağırlıklı Cohen kappa (0/1/2 puanlar için)."""
    n = len(a)
    if not n:
        return None
    w = lambda i, j: 1 - (i - j) ** 2 / (k - 1) ** 2
    po = sum(w(x, y) for x, y in zip(a, b)) / n
    pa = [sum(x == i for x in a) / n for i in range(k)]
    pb = [sum(y == i for y in b) / n for i in range(k)]
    pe = sum(w(i, j) * pa[i] * pb[j] for i in range(k) for j in range(k))
    return None if pe == 1 else (po - pe) / (1 - pe)


def spearman(x, y):
    rx, ry = pd.Series(x).rank(), pd.Series(y).rank()
    return float(rx.corr(ry))


def hakem_yukle():
    """{hakem: {soru: {deney: puanlar}}}"""
    hk = defaultdict(dict)
    if J.OUT.exists():
        for l in open(J.OUT, encoding="utf-8"):
            r = json.loads(l)
            hk[r["hakem"]][r["id"]] = r["puanlar"]
    return dict(hk)


def hakem_adi(h):
    adlar = {"deepseek": "DeepSeek V4.1 Flash", "minimax": "MiniMax M3.1 Flash", "nemotron": "Nemotron 3 Ultra",
             "kimi": "Kimi K3.1 Pro", "gemini": "Gemini 3.5 Flash"}
    return adlar.get(next((k for k in adlar if k in h), ""), h)


# ---------------------------------------------------------------- grafikler (satır içi SVG)

def svg_yigin(satirlar):
    """Her deney için doğruluk 2/1/0 paylarını gösteren yatay yığılmış çubuk."""
    sol, gen, h, bosluk = 230, 460, 20, 10
    H = len(satirlar) * (h + bosluk) + 30
    renk = {2: "var(--c-dogru)", 1: "var(--c-kismen)", 0: "var(--c-yanlis)"}
    ad = {2: "doğru", 1: "kısmen doğru", 0: "yanlış"}
    out = [f'<svg viewBox="0 0 {sol + gen + 60} {H}" class="grafik" role="img" aria-label="Deney başına hakem doğruluk dağılımı">']
    for x in (0, 0.25, 0.5, 0.75, 1):
        X = sol + x * gen
        out.append(f'<line x1="{X}" y1="0" x2="{X}" y2="{H - 22}" class="izgara"/>'
                   f'<text x="{X}" y="{H - 6}" class="eksen" text-anchor="middle">%{x * 100:.0f}</text>')
    for i, (lab, pay, ort) in enumerate(satirlar):
        y = i * (h + bosluk) + 4
        out.append(f'<text x="{sol - 10}" y="{y + h / 2 + 4}" class="etiket" text-anchor="end">{esc(lab)}</text>')
        x = sol
        for k in (2, 1, 0):
            w = pay[k] * gen
            if w <= 0:
                continue
            tip = f"{lab}: {ad[k]} %{pay[k] * 100:.0f}"
            out.append(f'<rect x="{x + 1}" y="{y}" width="{max(w - 2, 0.5)}" height="{h}" rx="3" fill="{renk[k]}" data-tip="{esc(tip)}"/>')
            if k == 2 and w > 40:
                out.append(f'<text x="{x + 8}" y="{y + h / 2 + 4}" class="icetiket">%{pay[k] * 100:.0f}</text>')
            x += w
        out.append(f'<text x="{sol + gen + 8}" y="{y + h / 2 + 4}" class="deger">{f2(ort)}</text>')
    out.append("</svg>")
    return "".join(out)


def svg_dagilim(noktalar):
    """x = tepe VRAM (GB), y = ortalama hakem doğruluğu. Renk aile, dolu = full, boş = 4bit, kare = GGUF."""
    W, H, sl, sa, ust, alt = 640, 340, 56, 20, 16, 44
    xs = [p["vram"] for p in noktalar] + [6]
    ys = [p["ort"] for p in noktalar]
    x0, x1 = 0, math.ceil(max(xs) / 2) * 2 + 1
    y0 = math.floor(min(ys) * 10) / 10 - 0.05
    y1 = math.ceil(max(ys) * 10) / 10 + 0.05
    X = lambda v: sl + (v - x0) / (x1 - x0) * (W - sl - sa)
    Y = lambda v: ust + (1 - (v - y0) / (y1 - y0)) * (H - ust - alt)
    out = [f'<svg viewBox="0 0 {W} {H}" class="grafik" role="img" aria-label="VRAM ile hakem doğruluğu">']
    v = y0
    while v <= y1 + 1e-9:
        out.append(f'<line x1="{sl}" x2="{W - sa}" y1="{Y(v)}" y2="{Y(v)}" class="izgara"/>'
                   f'<text x="{sl - 8}" y="{Y(v) + 4}" class="eksen" text-anchor="end">{f2(v)}</text>')
        v += 0.1
    for g in range(0, int(x1) + 1, 2):
        out.append(f'<text x="{X(g)}" y="{H - alt + 18}" class="eksen" text-anchor="middle">{g}</text>')
    out.append(f'<text x="{(sl + W - sa) / 2}" y="{H - 6}" class="eksen" text-anchor="middle">tepe VRAM (GB)</text>')
    out.append(f'<text x="14" y="{(ust + H - alt) / 2}" class="eksen" text-anchor="middle" transform="rotate(-90 14 {(ust + H - alt) / 2})">ort. hakem doğruluğu (0–2)</text>')
    out.append(f'<rect x="{sl}" y="{ust}" width="{X(6) - sl}" height="{H - ust - alt}" class="hedefbolge"/>'
               f'<line x1="{X(6)}" x2="{X(6)}" y1="{ust}" y2="{H - alt}" class="hedefcizgi"/>'
               f'<text x="{X(6) - 6}" y="{ust + 14}" class="eksen" text-anchor="end">hedef: 6 GB</text>')
    # etiket yerleşimi: sağ, sol, üst, alt sırasıyla; başka etiketle ya da noktayla çakışmayan ilk konum
    kutular = [(X(p["vram"]) - 8, Y(p["ort"]) - 8, X(p["vram"]) + 8, Y(p["ort"]) + 8) for p in noktalar]
    for p in sorted(noktalar, key=lambda p: Y(p["ort"])):
        cx, cy, w = X(p["vram"]), Y(p["ort"]), 7.5 * len(p["kisa"])
        adaylar = [(cx + 11, cy + 4, "start"), (cx - 11, cy + 4, "end"), (cx, cy - 13, "middle"), (cx, cy + 22, "middle")]
        for lx, ly, an in adaylar:
            bx = lx if an == "start" else lx - w if an == "end" else lx - w / 2
            k = (bx, ly - 11, bx + w, ly + 3)
            if bx + w > W - 2 or bx < sl:
                continue
            if not any(k[0] < o[2] and o[0] < k[2] and k[1] < o[3] and o[1] < k[3] for o in kutular):
                break
        kutular.append(k)
        p["lx"], p["ly"], p["an"] = lx, ly, an
    for p in noktalar:
        c = f"var(--s-{AILE_SIRA.index(p['aile']) + 1})"
        dolu = p["hassasiyet"] == "full"
        tip = f"{p['ad']}: doğruluk {f2(p['ort'])}, VRAM {f2(p['vram'], 1)} GB"
        if p["hassasiyet"] == "gguf":  # GGUF Q4_K_M: kare
            out.append(f'<rect x="{X(p["vram"]) - 6.5}" y="{Y(p["ort"]) - 6.5}" width="13" height="13" rx="2" fill="{c}" '
                       f'stroke="var(--yuzey)" stroke-width="2" class="nokta" data-tip="{esc(tip)}"/>')
            out.append(f'<text x="{p["lx"]}" y="{p["ly"]}" text-anchor="{p["an"]}" class="netiket">{esc(p["kisa"])}</text>')
            continue
        out.append(f'<circle cx="{X(p["vram"])}" cy="{Y(p["ort"])}" r="7" fill="{c if dolu else "var(--yuzey)"}" '
                   f'stroke="{c}" stroke-width="2.5" class="nokta" data-tip="{esc(tip)}"/>')
        out.append(f'<text x="{p["lx"]}" y="{p["ly"]}" text-anchor="{p["an"]}" class="netiket">{esc(p["kisa"])}</text>')
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------- rapor

def main():
    questions, ans, ortak = J.load_answers()
    contexts = E.load_contexts()
    ozet = pd.read_csv(J.DIR / "ozet.csv", index_col=0)
    sb = pd.read_csv(J.DIR / "soru_bazli.csv").set_index(["deney", "id"])
    hk = hakem_yukle()
    deneyler = sorted(ans)
    no2d = {d.split("_")[0]: d for d in deneyler}
    ana_h = [h for h in J.HAKEMLER if h in hk]
    hq = [q for q in ortak if ana_h and all(q in hk[h] for h in ana_h)]  # bütün hakemlerin puanladığı sorular
    print(f"{len(deneyler)} deney, {len(ortak)} ortak soru, hakemler {ana_h}, ortak puanlanan soru: {len(hq)}")
    if not hq:
        raise SystemExit("Hakem puanı yok; önce llm_judge.py çalıştırın.")
    birlesik = {q: {d: {"dogruluk": sum(hk[h][q][d]["dogruluk"] for h in ana_h) / len(ana_h),
                        "sadakat": sum(hk[h][q][d]["sadakat"] for h in ana_h) / len(ana_h),
                        "davranis": sum(hk[h][q][d]["davranis"] for h in ana_h) / len(ana_h),
                        "gerekce": [(hakem_adi(h), hk[h][q][d].get("gerekce") or "",
                                     hk[h][q][d]["dogruluk"]) for h in ana_h]}
                    for d in deneyler} for q in hq}
    P = lambda d, q: birlesik[q][d]
    oylar = lambda d, qs: [hk[h][q][d]["dogruluk"] for h in ana_h for q in qs]
    kapsam_ici = [q for q in hq if questions[q]["beklenen_davranis"] not in E.KAPSAM_DISI]
    kapsam_disi = [q for q in hq if questions[q]["beklenen_davranis"] in E.KAPSAM_DISI]

    # deney başına özet
    satir = {}
    for d in deneyler:
        dg = [P(d, q)["dogruluk"] for q in hq]
        ici = [P(d, q)["dogruluk"] for q in kapsam_ici]
        oy = oylar(d, hq)
        satir[d] = {
            "ort": sum(dg) / len(dg), "pay": {k: oy.count(k) / len(oy) for k in (0, 1, 2)},
            "ici_ort": sum(ici) / len(ici) if ici else None,
            "sadakat": sum(P(d, q)["sadakat"] for q in hq) / len(hq),
            "davranis_ici": sum(P(d, q)["davranis"] for q in kapsam_ici) / len(kapsam_ici) if kapsam_ici else None,
            "davranis_disi": (sum(P(d, q)["davranis"] for q in kapsam_disi), len(kapsam_disi)),
            "sayi": ozet.loc[d, "sayi_isabeti"], "anlamsal": ozet.loc[d, "anlamsal"],
            "vram": ozet.loc[d, "tepe_vram_gb"], "atif": ozet.loc[d, "atif_orani"],
        }
    ana = [d for d in deneyler if parca(d)["emb"] == "bge-m3"]
    ana.sort(key=lambda d: (AILE_SIRA.index(parca(d)["aile"]), parca(d)["model"], parca(d)["hassasiyet"] != "full"))
    en_iyi = max(ana, key=lambda d: satir[d]["ort"])

    # ikili karşılaştırmalar (soru bazında)
    def kiyas(a, b):
        da, db = no2d.get(a), no2d.get(b)
        if not da or not db:
            return None
        fark = [P(db, q)["dogruluk"] - P(da, q)["dogruluk"] for q in hq]
        return {"a": da, "b": db, "delta": sum(fark) / len(fark), "iyi": sum(f > 0 for f in fark),
                "kotu": sum(f < 0 for f in fark), "esit": sum(f == 0 for f in fark)}

    # hata kaynağı: düşük puanlı yanıtlarda kanıt bağlamda mıydı?
    hata = {"kanit_yok": 0, "kanit_var": 0}
    for d in ana:
        for q in kapsam_ici:
            if P(d, q)["dogruluk"] < 2 and (d, q) in sb.index:
                hata["kanit_var" if bool(sb.loc[(d, q), "kanit_baglamda"]) else "kanit_yok"] += 1

    # otomatik ölçütlerle uyum (yanıt düzeyinde)
    xs, ys, an = [], [], []
    for d in ana:
        for q in kapsam_ici:
            if (d, q) in sb.index:
                m = sb.loc[(d, q)]
                if not pd.isna(m["sayi_isabeti"]):
                    xs.append(float(m["sayi_isabeti"]))
                    ys.append(P(d, q)["dogruluk"])
                if not pd.isna(m["anlamsal"]):
                    an.append((float(m["anlamsal"]), P(d, q)["dogruluk"]))
    sayi_tam = [y for x, y in zip(xs, ys) if x == 1]
    sayi_eksik = [y for x, y in zip(xs, ys) if x < 1]
    model_sira = spearman([satir[d]["sayi"] for d in ana], [satir[d]["ort"] for d in ana])

    # hakemler arası uyum: ana hakemler kendi aralarında, ilk denemelerdeki hakemler ana hakemlere karşı
    def uyum_hesap(h1, h2):
        qs = [q for q in hk[h1] if q in hk[h2] and q in ortak]
        a = [hk[h1][q][d]["dogruluk"] for q in qs for d in deneyler]
        b = [hk[h2][q][d]["dogruluk"] for q in qs for d in deneyler]
        if not a:
            return None
        return {"h1": hakem_adi(h1), "h2": hakem_adi(h2), "soru": len(qs), "yanit": len(a),
                "ayni": sum(x == y for x, y in zip(a, b)) / len(a), "kappa": kappa_agirlikli(a, b),
                "ort1": sum(a) / len(a), "ort2": sum(b) / len(b)}
    ciftler = [(ana_h[i], ana_h[j]) for i in range(len(ana_h)) for j in range(i + 1, len(ana_h))]
    ciftler += [(h, a) for h in hk if h not in ana_h for a in ana_h]
    uyum = [u for u in (uyum_hesap(*c) for c in ciftler) if u]
    # hakemlerin model sıralamasında uyuşması
    sira_uyum = None
    if len(ana_h) == 2:
        o = [[sum(hk[h][q][d]["dogruluk"] for q in hq) for d in ana] for h in ana_h]
        sira_uyum = spearman(*o)

    # örnek sorular
    def yayilim(q):
        v = [P(d, q)["dogruluk"] for d in ana]
        return max(v) - min(v), -sum(v)
    ornek = []
    if "TS-028" in hq:
        ornek.append(("Evet/Hayır sorusunda anlam hatası", "TS-028"))
    for q in sorted(kapsam_ici, key=yayilim, reverse=True):
        if len(ornek) >= 3:
            break
        if q not in [o[1] for o in ornek]:
            ornek.append(("Modeller arasında en büyük fark", q))
    if kapsam_disi:
        q = min(kapsam_disi, key=lambda q: sum(P(d, q)["davranis"] for d in ana))
        ornek.append(("Belgede olmayan bilgi (bulunamadı)", q))
    zor = sorted(kapsam_ici, key=lambda q: sum(P(d, q)["dogruluk"] for d in ana))[:8]

    # ------------------------------------------------ HTML parçaları
    h = []
    h.append(f"""<header><p class="ust">YTÜ Bilgisayar Mühendisliği · BLM3010 Ara Proje</p>
<h1>RAG tabanlı öğrenci işleri chatbot'u: dil modeli karşılaştırması</h1>
<p class="alt">1. aşama sonuçları · {date.today().strftime('%d.%m.%Y')} · {len(ana)} model yapılandırması, {len(hq)} test sorusu, LLM hakem + otomatik ölçütler</p></header>""")

    # özet kutuları
    ki = kiyas("01", "02")
    h.append('<section><h2>Özet</h2><div class="kutular">')
    h.append(f'<div class="kutu"><div class="buyuk">{f2(satir[en_iyi]["ort"])}<small>/2</small></div><div>en yüksek ort. doğruluk<br><b>{esc(etiket(en_iyi))}</b></div></div>')
    q4 = no2d.get("02")
    if q4:
        h.append(f'<div class="kutu"><div class="buyuk">{f2(satir[q4]["ort"])}<small>/2</small></div><div>6 GB\'a sığan tek model<br><b>{esc(etiket(q4))}</b> ({f2(satir[q4]["vram"], 1)} GB)</div></div>')
    toplam_hata = hata["kanit_var"] + hata["kanit_yok"]
    if toplam_hata:
        h.append(f'<div class="kutu"><div class="buyuk">{yuzde(hata["kanit_yok"] / toplam_hata)}</div><div>tam doğru olmayan yanıtlarda<br><b>kanıt bağlama hiç girmemiş</b> (retrieval kaynaklı)</div></div>')
    h.append(f'<div class="kutu"><div class="buyuk">{yuzde(min(satir[d]["sadakat"] for d in ana))}–{yuzde(max(satir[d]["sadakat"] for d in ana))[1:]}</div><div>modellere göre<br><b>belgeye sadık yanıt oranı</b></div></div>')
    h.append("</div>")
    bulgu = [
        f"En yüksek ortalama doğruluk <b>{esc(etiket(en_iyi))}</b> modelinde ({f2(satir[en_iyi]['ort'])}/2). "
        f"Modeller arasındaki aralık {f2(min(satir[d]['ort'] for d in ana))}–{f2(max(satir[d]['ort'] for d in ana))}.",
    ]
    if ki:
        bulgu.append(f"Qwen3.5-4B'de 4bit quantize, full modele göre ortalama {f2(ki['delta'], 2)} puan fark yaratıyor "
                     f"({ki['iyi']} soruda daha iyi, {ki['kotu']} soruda daha kötü); bellek {f2(satir[ki['a']]['vram'], 1)} → {f2(satir[ki['b']]['vram'], 1)} GB.")
    boy = [k for k in (kiyas(a, b) for a, b in CIFTLER_BOYUT) if k]
    if boy:
        ort_boy = sum(k["delta"] for k in boy) / len(boy)
        bulgu.append(f"Büyük modellere (9B/8B) geçiş ortalama {'+' if ort_boy > 0 else ''}{f2(ort_boy)} puan fark yaratıyor "
                     f"({sum(k['delta'] > 0 for k in boy)}/{len(boy)} karşılaştırmada büyük model daha iyi).")
    if toplam_hata:
        oran = hata["kanit_yok"] / toplam_hata
        bulgu.append(f"Tam doğru olmayan yanıtların {yuzde(oran)} kadarında doğru kanıt bağlamda yok (retrieval kaynaklı); "
                     + ("hataların çoğu retrieval'dan geliyor." if oran >= 0.5 else
                        f"kalan {yuzde(1 - oran)} kanıt bağlamdayken yapılan dil modeli hatası."))
    bulgu.append(f"Sadakat ihlallerinin tipik biçimi: ana cevap doğru, ama yanına belgede olmayan bir ek iddia eklenmiş "
                 f"(örn. \"bu süre hem lisans hem lisansüstü için geçerlidir\"). En az Gemma'da (%{100 - max(satir[d]['sadakat'] for d in ana) * 100:.0f} ihlal), "
                 f"en çok Ministral 3B'de görülüyor; yanıt uzadıkça artıyor.")
    h.append("<ul class='bulgular'>" + "".join(f"<li>{b}</li>" for b in bulgu) + "</ul></section>")

    # yöntem
    h.append(f"""<section><h2>Yöntem</h2>
<div class="iki"><div><h3>Hat</h3><ol>
<li>Belgeler madde sınırları korunarak chunking (2678 chunk, en fazla 500 token).</li>
<li>Hibrit arama: bge-m3 dense + Türkçe BM25, RRF ile birleştirme.</li>
<li>bge-reranker-v2-m3 ile yeniden sıralama; ilk 5 chunk prompt'a giriyor. Eşik (0,83) altında sistem "bulunamadı" diyor.</li>
<li>Dil modeli yanıtı üretiyor: greedy decoding, en fazla 400 token, düşünme modu kapalı, her bilgi için [n] atfı.</li>
</ol>
<p>Bütün modeller birebir aynı bağlamı görüyor. Bağlamlar önceden hesaplanıp dosyaya yazıldığı için fark yalnızca dil modelinden geliyor.</p></div>
<div><h3>Değerlendirme</h3>
<p><b>Test seti:</b> {len(hq)} soru ({len(kapsam_ici)} kapsam içi, {len(kapsam_disi)} kapsam dışı: belgede olmayan bilgi / bağlantı yönlendirme). Her soruda referans cevap ve kaynak madde etiketli.</p>
<p><b>LLM hakem:</b> {" ve ".join(hakem_adi(h) for h in ana_h)} (OpenRouter API). Test edilen ailelerin (Qwen, Gemma, Mistral) dışından bir model{"; puanlar hakemlerin ortalaması" if len(ana_h) > 1 else ""}. Her soru için 12 yanıt tek istekte, <b>model adları gizlenip sırası karıştırılarak</b> veriliyor. Hakem soruyu, referans cevabı ve sisteme verilen 5 belgeyi görüyor; puan vermeden önce her yanıtı referans ve belgeyle cümle cümle karşılaştırıyor (sınırın yönü, evet/hayır, koşullar).</p>
<table class="kucuk"><tr><th>Ölçüt</th><th>Puan</th></tr>
<tr><td>Doğruluk</td><td>2 = referansla aynı anlamda ve eksiksiz · 1 = kısmen doğru / eksik · 0 = yanlış</td></tr>
<tr><td>Sadakat</td><td>1 = bütün iddialar verilen belgelerde var · 0 = belgede olmayan iddia</td></tr>
<tr><td>Davranış</td><td>1 = kapsam içinde yanıt verdi / kapsam dışında "bulunamadı" dedi</td></tr></table>
<p><b>Otomatik ölçütler:</b> sayı isabeti (referanstaki sayıların yanıtta geçmesi), bge-m3 anlamsal benzerlik, atıf oranı.</p></div></div></section>""")

    # ana tablo
    h.append("<section><h2>Sonuçlar</h2><h3>Hakem doğruluk dağılımı</h3>")
    h.append('<div class="lejant"><span><i style="background:var(--c-dogru)"></i>doğru (2)</span><span><i style="background:var(--c-kismen)"></i>kısmen (1)</span><span><i style="background:var(--c-yanlis)"></i>yanlış (0)</span><span class="sag">sağdaki sayı: ortalama (0–2)</span></div>')
    h.append(svg_yigin([(etiket(d), satir[d]["pay"], satir[d]["ort"]) for d in ana]))
    h.append("""<h3>Tablo</h3><div class="tablokap"><table><thead><tr><th>Model</th><th>Hassasiyet</th>
<th title="0–2">Hakem doğruluk</th><th>Tam doğru</th><th>Sadakat</th><th>Kapsam içi yanıt</th><th>Kapsam dışı doğru davranış</th>
<th>Sayı isabeti</th><th>Anlamsal</th><th>Atıf oranı</th><th>Tepe VRAM</th></tr></thead><tbody>""")
    eniyi = lambda k, ters=False: (min if ters else max)(satir[d][k] for d in ana)
    for d in ana:
        s, p = satir[d], parca(d)
        b = lambda k, v, ters=False: f"<b>{v}</b>" if s[k] == eniyi(k, ters) else v
        dd = (f2(s["davranis_disi"][0], 1).replace(",0", ""), s["davranis_disi"][1])
        h.append(f"<tr class='{'sigar' if s['vram'] <= 6.14 else ''}'><td>{p['model']}</td><td>{p['hassasiyet']}</td>"
                 f"<td>{b('ort', f2(s['ort']))}</td><td>{yuzde(s['pay'][2])}</td><td>{yuzde(s['sadakat'])}</td>"
                 f"<td>{yuzde(s['davranis_ici'])}</td><td>{dd[0]}/{dd[1]}</td>"
                 f"<td>{b('sayi', f2(s['sayi']))}</td><td>{b('anlamsal', f2(s['anlamsal']))}</td><td>{f2(s['atif'])}</td>"
                 f"<td>{b('vram', f2(s['vram'], 1) + ' GB', True)}</td></tr>")
    h.append("</tbody></table></div><p class='not'>Kalın: sütundaki en iyi değer. Yeşil satır: hedef donanıma (RTX 4050, 6 GB) sığan yapılandırma. "
             "Kapsam içi yanıt: yanıtlanabilir sorularda gereksiz yere \"bulunamadı\" dememe oranı.</p>")

    # VRAM - kalite
    nok = [{"vram": satir[d]["vram"], "ort": satir[d]["ort"], "aile": parca(d)["aile"], "hassasiyet": parca(d)["hassasiyet"],
            "ad": etiket(d), "kisa": parca(d)["model"].replace("Ministral 3 ", "Min. ").replace("Gemma 4 ", "Gemma ").replace("Qwen3.5-", "Qwen ")
            + (" 4b" if parca(d)["hassasiyet"] == "4bit" else "")} for d in ana]
    h.append("<h3>Bellek ve kalite</h3>")
    h.append('<div class="lejant">' + "".join(f'<span><i style="background:var(--s-{i + 1})"></i>{a}</span>' for i, a in enumerate(AILE_SIRA))
             + '<span><i class="dolu"></i>full</span><span><i class="bos"></i>4bit</span></div>')
    h.append(svg_dagilim(nok))
    h.append("<p class='not'>Gölgeli alan: 6 GB hedef donanım. Gemma 4 E4B ve Ministral 3 çok modlu modeller: görüntü kodlayıcısı ve büyük sözlüğün embedding katmanları 4bit'e çevrilmediği için quantize edilse de 6 GB'ı aşıyor. "
             "Süre ölçümleri farklı GPU'larda (T4, L4, A100, RTX 4050) yapıldığı için karşılaştırmaya alınmadı.</p>")

    # ikili karşılaştırmalar
    def kiyas_tablo(baslik, ciftler, aciklama):
        rows = [k for k in (kiyas(a, b) for a, b in ciftler) if k]
        if not rows:
            return ""
        t = [f"<h3>{baslik}</h3><table class='kucuk'><thead><tr><th>Karşılaştırma</th><th>Ort. fark</th><th>Daha iyi</th><th>Daha kötü</th><th>Aynı</th></tr></thead><tbody>"]
        for k in rows:
            t.append(f"<tr><td>{esc(etiket(k['a']))} → {esc(etiket(k['b']))}</td><td>{'+' if k['delta'] > 0 else ''}{f2(k['delta'])}</td>"
                     f"<td>{k['iyi']}</td><td>{k['kotu']}</td><td>{k['esit']}</td></tr>")
        t.append(f"</tbody></table><p class='not'>{aciklama}</p>")
        return "".join(t)
    h.append(kiyas_tablo("Full ve 4bit", CIFTLER_HASSASIYET,
                         "Soru bazında hakem doğruluk puanı farkı (sağdaki eksi soldaki). 4bit: bitsandbytes NF4."))
    h.append(kiyas_tablo("Küçük ve büyük model", CIFTLER_BOYUT, "Aynı aile ve hassasiyette 4B/3B → 9B/8B."))
    emb = [d for d in deneyler if parca(d)["model"] == "Qwen3.5-4B" and parca(d)["hassasiyet"] == "full"]
    if len(emb) > 1:
        h.append("<h3>Embedding değişimi (Qwen3.5-4B full)</h3><table class='kucuk'><thead><tr><th>Embedding</th><th>Hakem doğruluk</th><th>Sayı isabeti</th></tr></thead><tbody>")
        for d in emb:
            h.append(f"<tr><td>{EMB_AD.get(parca(d)['emb'])}</td><td>{f2(satir[d]['ort'])}</td><td>{f2(satir[d]['sayi'])}</td></tr>")
        h.append("</tbody></table><p class='not'>Reranker sonrası embedding seçiminin yanıt kalitesine etkisi yok; retrieval deneyindeki bulguyla tutarlı.</p>")

    # soru tiplerine göre
    gruplar = [("Kaynaklı yanıt", lambda q: questions[q]["beklenen_davranis"] == "kaynakli_yanit"),
               ("Birim ayrımlı (lisans/lisansüstü)", lambda q: questions[q]["beklenen_davranis"] == "birim_ayrimli_yanit"),
               ("Günlük dille sorulan", lambda q: questions[q].get("soru_bicimi") == "gunluk"),
               ("Kapsam dışı", lambda q: questions[q]["beklenen_davranis"] in E.KAPSAM_DISI)]
    h.append("<h3>Soru tipine göre ortalama doğruluk</h3><div class='tablokap'><table class='kucuk'><thead><tr><th>Model</th>")
    gq = [(g, [q for q in hq if f(q)]) for g, f in gruplar]
    h.append("".join(f"<th>{g} ({len(qs)})</th>" for g, qs in gq) + "</tr></thead><tbody>")
    for d in ana:
        h.append(f"<tr><td>{esc(etiket(d))}</td>" + "".join(
            f"<td>{f2(sum(P(d, q)['dogruluk'] for q in qs) / len(qs)) if qs else '–'}</td>" for _, qs in gq) + "</tr>")
    h.append("</tbody></table></div></section>")

    # hata analizi + uyum
    h.append("<section><h2>Hataların kaynağı ve ölçütlerin güvenilirliği</h2><div class='iki'><div>")
    if toplam_hata:
        h.append(f"<h3>Retrieval mı, dil modeli mi?</h3><p>Kapsam içi sorularda tam doğru (2) olmayan {toplam_hata} yanıtın "
                 f"<b>{hata['kanit_yok']}</b> tanesinde ({yuzde(hata['kanit_yok'] / toplam_hata)}) referans kanıt, modele verilen 5 chunk'ta yoktu. "
                 f"Bu yanıtlarda dil modelinin doğru cevap vermesi mümkün değildi. Kalan {hata['kanit_var']} yanıtta kanıt bağlamdaydı; bunlar dil modeli hatası.</p>")
    h.append("<h3>Zorlanılan sorular</h3><table class='kucuk'><thead><tr><th>Soru</th><th>Ort.</th><th>Kanıt bağlamda</th></tr></thead><tbody>")
    for q in zor:
        ort = sum(P(d, q)["dogruluk"] for d in ana) / len(ana)
        kb = bool(sb.loc[(ana[0], q), "kanit_baglamda"]) if (ana[0], q) in sb.index else None
        h.append(f"<tr><td><span class='kod'>{q}</span> {esc(questions[q]['soru'])}</td><td>{f2(ort)}</td><td>{'evet' if kb else 'hayır'}</td></tr>")
    h.append("</tbody></table></div><div>")
    h.append("<h3>Otomatik ölçütler hakemle ne kadar uyuşuyor?</h3><ul>")
    if sayi_tam and sayi_eksik:
        h.append(f"<li>Referanstaki bütün sayıları içeren yanıtların hakem ortalaması <b>{f2(sum(sayi_tam) / len(sayi_tam))}</b>, "
                 f"en az bir sayıyı kaçıranlarınki <b>{f2(sum(sayi_eksik) / len(sayi_eksik))}</b> ({len(xs)} yanıt). Sayı isabeti doğrulukla ilişkili ama yeterli değil: "
                 "sayılar doğru olup anlam yanlış olabiliyor (örn. evet/hayır ters).</li>")
    if an:
        h.append(f"<li>Anlamsal benzerlik ile hakem puanı arasındaki Spearman korelasyonu: <b>{f2(spearman(*zip(*an)))}</b>. Embedding benzerliği \"evet\" ile \"hayır\"ı ayırt edemiyor.</li>")
    h.append(f"<li>Model sıralaması: sayı isabeti ile hakem doğruluğu sıralamaları arasındaki Spearman korelasyonu <b>{f2(model_sira)}</b>.</li></ul>")
    if uyum:
        h.append("<h3>Hakemler arası uyum</h3><table class='kucuk'><thead><tr><th>Hakemler</th><th>Soru</th><th>Aynı puan</th><th>Ağırlıklı kappa</th><th>Ort. puanlar</th></tr></thead><tbody>")
        for u in uyum:
            h.append(f"<tr><td>{esc(u['h1'])} – {esc(u['h2'])}</td><td>{u['soru']}</td><td>{yuzde(u['ayni'])}</td><td>{f2(u['kappa'])}</td>"
                     f"<td>{f2(u['ort1'])} / {f2(u['ort2'])}</td></tr>")
        h.append("</tbody></table>")
        if sira_uyum is not None:
            h.append(f"<p>İki ana hakemin model sıralamaları arasındaki Spearman korelasyonu: <b>{f2(sira_uyum)}</b>.</p>")
        h.append("<p class='not'>Diğer hakemlerle (Gemini 3.5 Flash: ücretsiz kota günde 20 istek; Kimi, MiniMax, Nemotron: NVIDIA API) başlanan denemeler "
                 "kota ve sunucu yoğunluğu nedeniyle yarım kaldı. Bu puanlar (farklı talimat sürümleriyle) yalnızca karşılaştırma için tabloda. "
                 "Hakemler aynı yanıta farklı katılıkta puan verebiliyor: TS-001'de \"28 krediye kadar\" kuralını \"28 krediyi aşabilir\" diye ters aktaran yanıtı "
                 "Kimi ve DeepSeek yakaladı, Gemini ve MiniMax kaçırdı.</p>")
    h.append("</div></div></section>")

    # örnekler
    h.append("<section><h2>Örnek yanıtlar</h2><p class='not'>Her örnekte bütün modellerin yanıtı, hakem puanı (doğruluk/sadakat/davranış) ve hakemin gerekçesi var. Yanıtları açmak için tıklayın.</p>")
    for baslik, q in ornek:
        Q = questions[q]
        h.append(f"<div class='ornek'><p class='ust'>{esc(baslik)} · <span class='kod'>{q}</span> · {esc(Q['beklenen_davranis'])}</p>"
                 f"<p class='soru'>{esc(Q['soru'])}</p><p class='ref'><b>Referans:</b> {esc(Q['dogru_cevap'])}</p>")
        for d in ana:
            p = P(d, q)
            sinif = "iyi" if p["dogruluk"] >= 1.75 else "kotu" if p["dogruluk"] <= 0.5 else "orta"
            ger = "".join(f"<p class='not'><b>{esc(a)} ({pu}):</b> {esc(g)}</p>" for a, g, pu in p["gerekce"])
            h.append(f"<details><summary><span class='rozet {sinif}'>{f2(p['dogruluk'], 1)}</span> {esc(etiket(d))}</summary>"
                     f"<div class='yanit'>{esc(ans[d][q]['yanit'].strip())}</div>{ger}"
                     f"<p class='not'>sadakat {f2(p['sadakat'], 1)} · davranış {f2(p['davranis'], 1)}</p></details>")
        h.append("</div>")
    h.append("</section>")

    # sonuç
    h.append(f"""<section><h2>Sonuç ve sonraki adımlar</h2><ul class='bulgular'>
<li><b>Model seçimi:</b> bitsandbytes ile 6 GB'a sığan tek yapılandırma Qwen3.5-4B 4bit (ort. {f2(satir[q4]["ort"]) if q4 else "–"}; en iyi yapılandırma {esc(etiket(en_iyi))}: {f2(satir[en_iyi]["ort"])}). Seçim, kalite ile hedef donanıma sığma arasındaki dengeye göre yapılacak.</li>
<li><b>Quantize yöntemi:</b> Sonraki deneylerde bitsandbytes yerine hazır quantize edilmiş modeller (Unsloth GGUF Q4_K_M, llama.cpp/Ollama) denenecek. Bu yöntem bellek ve hızda daha fazla kazanç sağlıyor; Gemma ve Ministral'in de 6 GB'a sığıp sığmadığı yeniden ölçülecek.</li>
<li><b>Retrieval:</b> Tam doğru olmayan yanıtların {yuzde(hata["kanit_yok"] / toplam_hata) if toplam_hata else "–"} kadarında kanıt bağlama girmiyor. Bağlam sayısı (top-5 → top-8) ve chunk bağlam öneki gözden geçirilecek.</li>
<li><b>Prompt:</b> Modeller, prompt'taki "lisans/lisansüstü ayrımına dikkat et" kuralını belgede dayanağı olmadan "her ikisi için de geçerli" diye genellemeye çeviriyor. Kural, "belgede açıkça yazmıyorsa birim hakkında genelleme yapma" şeklinde netleştirilecek ve kısa yanıt talimatı güçlendirilecek.</li>
<li><b>Test seti:</b> Deneyler, 167 soruluk güncel test setiyle (11 bağlantı yönlendirme sorusu dâhil) tekrarlanacak.</li>
<li><b>Fine-tune:</b> 187 örneklik SFT veri setiyle (test sorularıyla örtüşme yok) seçilen model fine-tune edilip aynı protokolle değerlendirilecek.</li></ul>
<h3>Sınırlılıklar</h3><ul>
<li>Deneyler eski 105 soruluk setle yapıldı. Değerlendirmede, metni sonradan değişmeyen {len(ortak)} ortak soru kullanıldı.</li>
<li>LLM hakemin kendi yanlılıkları olabilir. Bu riski azaltmak için test edilen ailelerin dışından bir hakem seçildi, yanıtlar anonim ve karışık sırayla verildi, soruların bir kısmında başka hakemlerle uyum ölçüldü. İnce anlam hatalarını (sınırın yönü gibi) hakemler her zaman yakalayamıyor; kesin model seçimi öncesinde örneklem üzerinde elle kontrol yapılacak.</li>
<li>Gemma 4 12B deneyleri GPU kısıtı nedeniyle çalıştırılamadı. 8bit deneyler yarım kaldı ve rapora alınmadı.</li></ul></section>""")

    gov = "\n".join(h)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(TEMPLATE.replace("__GOVDE__", gov), encoding="utf-8")
    print("->", OUT)


TEMPLATE = r"""<!DOCTYPE html>
<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dil modeli karşılaştırması</title>
<style>
:root{color-scheme:light;--zemin:#f7f7f5;--yuzey:#ffffff;--yazi:#191919;--soluk:#666666;--cizgi:#e4e3dd;--vurgu:#1b64be;
--s-1:#257de0;--s-2:#f47230;--s-3:#00b894;--c-dogru:#1b64be;--c-kismen:#9dc8f7;--c-yanlis:#ec4647;--sigar:#e8f4ea;--hedef:#eef5ee}
:root[data-theme=dark]{color-scheme:dark;--zemin:#111111;--yuzey:#191919;--yazi:#efefef;--soluk:#9c9c9c;--cizgi:#333333;--vurgu:#6aabf1;
--s-1:#338ced;--s-2:#e76624;--s-3:#00a888;--c-dogru:#338ced;--c-kismen:#1b4f8f;--c-yanlis:#eb6263;--sigar:#1d2b20;--hedef:#1a241b}
*{box-sizing:border-box}body{margin:0;background:var(--zemin);color:var(--yazi);font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1060px;margin:0 auto;padding:32px 24px 80px}
header{margin-bottom:28px}header .ust{color:var(--soluk);margin:0;font-size:13px;letter-spacing:.02em}
h1{font-size:28px;line-height:1.2;margin:6px 0 6px}header .alt{color:var(--soluk);margin:0}
section{background:var(--yuzey);border:1px solid var(--cizgi);border-radius:10px;padding:22px 26px;margin:0 0 20px}
h2{font-size:20px;margin:0 0 14px}h3{font-size:15px;margin:22px 0 8px}
.kutular{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-bottom:14px}
.kutu{border:1px solid var(--cizgi);border-radius:8px;padding:12px 14px;font-size:13px;color:var(--soluk)}
.kutu b{color:var(--yazi)}.buyuk{font-size:30px;font-weight:650;color:var(--yazi);line-height:1.1;margin-bottom:4px}.buyuk small{font-size:15px;color:var(--soluk)}
.bulgular li{margin:4px 0}.iki{display:grid;grid-template-columns:1fr 1fr;gap:28px}@media(max-width:800px){.iki{grid-template-columns:1fr}}
.tablokap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{padding:6px 8px;border-bottom:1px solid var(--cizgi);text-align:left;vertical-align:top}th{color:var(--soluk);font-weight:600;font-size:12.5px}
td:not(:first-child){font-variant-numeric:tabular-nums}tr.sigar td{background:var(--sigar)}table.kucuk{font-size:13px}
.not{color:var(--soluk);font-size:12.5px}.kod{font-family:ui-monospace,Consolas,monospace;font-size:12px;color:var(--soluk)}
.grafik{width:100%;height:auto;display:block;margin:4px 0}
.grafik text{fill:var(--soluk);font-size:12px}.grafik .etiket,.grafik .deger,.grafik .netiket{fill:var(--yazi)}.grafik .deger{font-weight:600}
.grafik .icetiket{fill:#fff;font-size:11px;font-weight:600}.izgara{stroke:var(--cizgi);stroke-width:1}
.hedefbolge{fill:var(--hedef)}.hedefcizgi{stroke:var(--soluk);stroke-dasharray:4 4}
.grafik [data-tip]{cursor:default}.grafik rect[data-tip]:hover{opacity:.8}.nokta:hover{stroke-width:4}
.lejant{display:flex;flex-wrap:wrap;gap:16px;font-size:12.5px;color:var(--soluk);margin:4px 0}
.lejant i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:6px;vertical-align:-1px}
.lejant i.kare{background:var(--soluk);border-radius:2px}.lejant i.dolu{background:var(--soluk);border-radius:50%}.lejant i.bos{border:2px solid var(--soluk);border-radius:50%}.lejant .sag{margin-left:auto}
.ornek{border-top:1px solid var(--cizgi);padding:14px 0 6px}.ornek .ust{margin:0;color:var(--soluk);font-size:12.5px}
.ornek .soru{font-weight:600;margin:4px 0}.ornek .ref{margin:4px 0 10px;font-size:13.5px}
details{border:1px solid var(--cizgi);border-radius:6px;margin:5px 0;padding:6px 10px}summary{cursor:pointer;font-size:13.5px}
.gerekce{color:var(--soluk);font-size:12.5px;margin-left:6px}
.rozet{display:inline-block;min-width:22px;text-align:center;border-radius:4px;font-weight:700;font-size:12px;padding:1px 6px;margin-right:4px;border:1.5px solid}
.rozet.iyi{border-color:var(--c-dogru);color:var(--c-dogru)}.rozet.orta{border-color:var(--soluk);color:var(--soluk)}.rozet.kotu{border-color:var(--c-yanlis);color:var(--c-yanlis)}
.yanit{white-space:pre-wrap;font-size:13.5px;margin:8px 0 0;padding:8px 10px;background:var(--zemin);border-radius:6px}
#ipucu{position:fixed;pointer-events:none;background:var(--yazi);color:var(--yuzey);font-size:12.5px;padding:5px 8px;border-radius:5px;display:none;z-index:9}
#tema{position:fixed;top:14px;right:16px;border:1px solid var(--cizgi);background:var(--yuzey);color:var(--yazi);border-radius:6px;padding:4px 10px;cursor:pointer;font-size:12.5px}
@media print{#tema{display:none}section{break-inside:avoid-page}details{border:none}details>*{display:block}}
</style></head><body>
<button id="tema">Koyu / açık</button><div id="ipucu"></div>
<main>
__GOVDE__
</main>
<script>
const R=document.documentElement;let t=null;try{t=localStorage.getItem("tema")}catch(e){}
if(t)R.dataset.theme=t;else if(!R.dataset.theme&&matchMedia("(prefers-color-scheme: dark)").matches)R.dataset.theme="dark";
document.getElementById("tema").onclick=()=>{R.dataset.theme=R.dataset.theme=="dark"?"light":"dark";try{localStorage.setItem("tema",R.dataset.theme)}catch(e){}};
const ip=document.getElementById("ipucu");
document.addEventListener("mousemove",e=>{const el=e.target.closest("[data-tip]");
 if(!el){ip.style.display="none";return}ip.textContent=el.dataset.tip;ip.style.display="block";
 ip.style.left=Math.min(e.clientX+12,innerWidth-ip.offsetWidth-8)+"px";ip.style.top=(e.clientY+14)+"px"});
</script></body></html>"""

if __name__ == "__main__":
    main()
