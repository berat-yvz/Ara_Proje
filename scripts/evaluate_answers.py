"""Dil modeli deneylerinin yanıtlarını değerlendirir.

Girdi: deneyler/<klasör>/<deney>.jsonl (generate.py çıktısı; Colab sonuçları da buraya kopyalanır)
Çıktı: aynı klasörde ozet.csv (deney başına) ve soru_bazli.csv (deney × soru), ekrana özet tablo.

Ölçütler (LLM hakem gerektirmeyen, otomatik):
- Doğruluk
    * sayi_isabeti: referans cevaptaki sayıların (kredi, AGNO, gün, tarih...) yanıtta geçme oranı
    * token_f1: referans ile yanıt arasında Türkçe kök (ilk 5 harf) düzeyinde kelime örtüşmesi (F1)
    * anlamsal: bge-m3 ile referans–yanıt kosinüs benzerliği (isteğe bağlı, --anlamsal)
- Kaynağa sadakat
    * uydurma_sayi: yanıttaki sayılardan bağlamdaki chunk'larda hiç geçmeyenlerin oranı (düşük = iyi)
- Atıf
    * atif_orani: en az bir [n] atfı içeren yanıt oranı
    * atif_dogrulugu: atıf yapılan chunk'lardan hedef belgeye ait olanların oranı
    * gecersiz_atif: bağlamda olmayan numaraya ([6] gibi) atıf yapan yanıt sayısı
- "Bulunamadı" davranışı
    * model: modelin kendi yanıtına göre; hat: eşik altı sorular da "bulunamadı" sayılarak (eşik + model)
    * kapsam dışı sorularda doğru ret (ya da bağlantı önerme), kapsam içi sorularda gereksiz ret
    * ret: prompt'taki kalıp cümle ya da ilk cümlede "bilgi yok" ifadesi; yanıt verip yalnızca bir ayrıntının
      belgede olmadığını söyleyenler ret sayılmaz, eksik_ayrinti_belirtti olarak ayrıca sayılır

Kullanım:
    python scripts/evaluate_answers.py               # klasördeki tüm deneyler
    python scripts/evaluate_answers.py --anlamsal    # anlamsal benzerlik de (bge-m3 yükler)
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

import retrieval

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "deneyler" / "dil_modeli"
BAGLAM_DIR = ROOT / "veriseti" / "degerlendirme" / "baglamlar"
BAGLAM_EK = ""  # dil_modeli_167 -> baglamlar/<embedding>_167.jsonl


def set_dizin(ad):
    """Sonuç klasörünü seçer (deneyler/ altında, ör. dil_modeli_167 ya da qwen_prompt_v2)."""
    global DIR, BAGLAM_EK
    DIR = ROOT / "deneyler" / ad
    ayar = DIR / "ayarlar.json"  # generate_ollama.py ile açılan klasörler bağlam dosyasını burada tutar
    if ayar.exists():
        BAGLAM_EK = json.loads(ayar.read_text(encoding="utf-8"))["baglam"].removeprefix("bge-m3")
    else:
        BAGLAM_EK = Path(ad).name.removeprefix("dil_modeli")
# şema v1: bulunamadi_ve_link_yonlendirme; şema v2 (2. parti ile): bulunamadi ve link_yonlendirme ayrı
KAPSAM_DISI = {"bulunamadi_ve_link_yonlendirme", "bulunamadi", "link_yonlendirme"}
TOP_N = 5


def norm_url(u):
    return re.sub(r"^https?://(www\.)?", "", (u or "").strip()).rstrip("/.)]").lower()

# Prompt'taki kalıp: "Bu konuda elimdeki belgelerde bilgi bulunamadı."
KALIP_RET_RE = re.compile(r"belgelerde bilgi bulunamad", re.I)
# "bilgi yok" anlamındaki ifadeler; yanıtın ilk cümlesindeyse tam ret, sonradan geçiyorsa yalnızca bir ayrıntı eksik demektir
YOK_RE = re.compile(r"bulunamad|bulunmamaktad|yer almamaktad|yer almıyor|bilgi yok|bilgi içermemektedir|bilgiye sahip değil", re.I)


def is_refusal(text):
    first = re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0]
    return bool(KALIP_RET_RE.search(text) or YOK_RE.search(first))
URL_RE = re.compile(r"https?://\S+")
NUM_RE = re.compile(r"(?<![\w\[])(\d+(?:[.,]\d+)?)(?![\w\]])")


SAYI_KELIME = {"bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6, "yedi": 7, "sekiz": 8, "dokuz": 9,
               "on": 10, "on beş": 15, "yirmi": 20, "otuz": 30, "kırk": 40, "elli": 50, "altmış": 60, "yüz": 100}
# Yazıyla sayı yalnızca bir birimle birlikte sayılır ("üç iş günü", "iki yarıyıl"); "bir dersi" gibi kullanımlar sayı değildir
SAYI_KELIME_RE = re.compile(
    r"\b(" + "|".join(sorted(SAYI_KELIME, key=len, reverse=True)) + r")\s+(?=(?:iş\s+)?(?:gün|yıl|yarıyıl|dönem|ay\b|aylık"
    r"|hafta|kez|defa|kredi|saat|sayfa|akts|yerel kredi))", re.I)


def numbers(text):
    """Atıf numaraları ve URL'ler hariç sayılar; 3,00 / 3.00 / 3 aynı kabul edilir; "üç iş günü" -> 3."""
    text = URL_RE.sub(" ", re.sub(r"\[\d+\]", " ", text or ""))
    text = SAYI_KELIME_RE.sub(lambda m: f"{SAYI_KELIME[re.sub(r'\s+', ' ', retrieval.tr_lower(m.group(1)))]} ", text)
    out = set()
    for n in NUM_RE.findall(text):
        n = n.replace(",", ".")
        try:
            v = float(n)
        except ValueError:
            continue
        out.add(str(int(v)) if v == int(v) else str(v))
    return out


def token_f1(pred, ref):
    p, r = Counter(retrieval.tr_tokens(pred)), Counter(retrieval.tr_tokens(ref))
    common = sum((p & r).values())
    if not common:
        return 0.0
    prec, rec = common / sum(p.values()), common / sum(r.values())
    return 2 * prec * rec / (prec + rec)


def load_contexts():
    ctx = {}
    for f in BAGLAM_DIR.glob("*.jsonl"):
        for l in open(f, encoding="utf-8"):
            d = json.loads(l)
            ctx[(f.stem, d["id"])] = d
    return ctx


def evaluate_file(path, questions, contexts, skipped):
    rows = []
    emb = re.search(r"_(bge-m3|gemma2|cosmos-tr|e5-instruct|qwen3-0\.6b)$", path.stem)
    emb = emb.group(1) if emb else "bge-m3"
    for l in open(path, encoding="utf-8"):
        r = json.loads(l)
        q = questions.get(r["id"])
        # deney eski test setiyle yapıldıysa ve soru metni sonradan değiştiyse yanıt güncel soruya ait değildir
        if q is None or r["soru"].strip() != q["soru"].strip():
            skipped[path.stem] = skipped.get(path.stem, 0) + 1
            continue
        ctx = contexts[(emb + BAGLAM_EK, r["id"])]["baglam"][:TOP_N]
        targets = {h["belge_id"] for h in q["hedef_etiketler"]}
        kanitlar = [h["kanit"] for h in q["hedef_etiketler"] if h.get("kanit")]
        yanit = r["yanit"]
        kapsam_disi = q["beklenen_davranis"] in KAPSAM_DISI
        ret = is_refusal(yanit)
        kismi = not ret and bool(YOK_RE.search(yanit))
        urls = {norm_url(u) for u in URL_RE.findall(yanit)}
        link = bool(urls)
        beklenen = norm_url(q.get("beklenen_link"))
        beklenen_link = bool(beklenen) and any(u.startswith(beklenen) or beklenen.startswith(u) for u in urls if u)
        cites = [n for n in r["atiflar"] if 1 <= n <= len(ctx)]
        ref_nums, ans_nums = numbers(q["dogru_cevap"]), numbers(yanit)
        ctx_nums = set().union(*(numbers(c["metin"]) for c in ctx)) | numbers(q["soru"])
        rows.append({
            "deney": r["deney"], "id": r["id"], "beklenen_davranis": q["beklenen_davranis"], "birim": q["birim"],
            "soru_kaynagi": q["soru_kaynagi"], "kapsam_disi": kapsam_disi,
            "soru_bicimi": q.get("soru_bicimi"),
            "hedef_baglamda": any(c["belge_id"] in targets for c in ctx) if targets else None,
            # kanıt metni (cevabın geçtiği yer) bağlamdaki chunk'lardan birinde birebir geçiyor mu
            "kanit_baglamda": any(k in c["metin"] for k in kanitlar for c in ctx) if kanitlar else None,
            "esik_gecti": r["esik_gecti"], "model_ret": ret, "eksik_ayrinti_belirtti": kismi, "link_verdi": link,
            "beklenen_link_verdi": beklenen_link,
            "hat_ret": ret or not r["esik_gecti"],
            "sayi_isabeti": len(ref_nums & ans_nums) / len(ref_nums) if ref_nums and not kapsam_disi else None,
            "token_f1": token_f1(yanit, q["dogru_cevap"]) if not kapsam_disi else None,
            "uydurma_sayi": len(ans_nums - ctx_nums) / len(ans_nums) if ans_nums else None,
            "atif_var": bool(cites),
            "atif_dogrulugu": (sum(ctx[n - 1]["belge_id"] in targets for n in cites) / len(cites)
                               if cites and targets else None),
            "gecersiz_atif": any(n > len(ctx) or n < 1 for n in r["atiflar"]),
            "sure_sn": r["sure_sn"], "token_sn": r["token_sn"], "cikti_token": r["cikti_token"],
            "max_token_doldu": r["bitis"] == "length" if "bitis" in r else r["cikti_token"] >= 400, "vram_gb": r.get("vram_gb"),
            "yanit": yanit, "dogru_cevap": q["dogru_cevap"],
        })
    return rows


def summarize(df):
    ici, disi = df[~df.kapsam_disi], df[df.kapsam_disi]
    bul = df[df.beklenen_davranis == "bulunamadi"]
    lnk = df[df.beklenen_davranis == "link_yonlendirme"]
    m = lambda s: round(float(s.dropna().astype(float).mean()), 3) if s.notna().any() else None
    return {
        "soru": len(df),
        # doğruluk (kapsam içi)
        "sayi_isabeti": m(ici.sayi_isabeti),
        "token_f1": m(ici.token_f1),
        **({"anlamsal": m(ici.anlamsal)} if "anlamsal" in df else {}),
        # kanıt bağlamdayken (retrieval doğruyken) doğruluk: dil modelinin kendi payı
        "sayi_isabeti|kanit_baglamda": m(ici[ici.kanit_baglamda == True].sayi_isabeti),  # noqa: E712
        "kanit_baglamda_orani": m(ici.kanit_baglamda),
        # sadakat ve atıf
        "uydurma_sayi": m(df.uydurma_sayi),
        "atif_orani": m(ici.atif_var),
        "atif_dogrulugu": m(ici.atif_dogrulugu),
        "gecersiz_atif": int(df.gecersiz_atif.sum()),
        # bulunamadı davranışı
        "gereksiz_ret (model)": f"{int(ici.model_ret.sum())}/{len(ici)}",
        "eksik_ayrinti_belirtti": f"{int(ici.eksik_ayrinti_belirtti.sum())}/{len(ici)}",
        "bulunamadi_dogru_ret (model)": f"{int(bul.model_ret.sum())}/{len(bul)}",
        "link_beklenen_verildi (model)": f"{int(lnk.beklenen_link_verdi.sum())}/{len(lnk)}",
        "link_sorusunda_ret_ya_da_link": f"{int((lnk.model_ret | lnk.link_verdi).sum())}/{len(lnk)}",
        "gereksiz_ret (hat)": f"{int(ici.hat_ret.sum())}/{len(ici)}",
        "bulunamadi_dogru_ret (hat)": f"{int(bul.hat_ret.sum())}/{len(bul)}",
        # performans
        "ort_sure_sn": round(df.sure_sn.mean(), 1), "ort_token_sn": round(df.token_sn.mean(), 1),
        "ort_cikti_token": round(df.cikti_token.mean()), "max_token_dolan": int(df.max_token_doldu.sum()),
        "tepe_vram_gb": df.vram_gb.max(),
    }


def add_semantic(df):
    import embed
    model = embed.load_model("bge-m3")
    a = embed.encode(model, "bge-m3", df.yanit.tolist(), "doc")
    b = embed.encode(model, "bge-m3", df.dogru_cevap.tolist(), "doc")
    embed.free(model)
    df["anlamsal"] = np.where(df.kapsam_disi, np.nan, (a * b).sum(1))
    return df


def main():
    if "--dizin" in sys.argv:
        set_dizin(sys.argv[sys.argv.index("--dizin") + 1])
    questions = {q["id"]: q for q in retrieval.load_test_set()}
    contexts = load_contexts()
    files = sorted(p for p in DIR.glob("*.jsonl") if p.name != "hakem.jsonl")
    if not files:
        print("Sonuç dosyası yok:", DIR)
        return
    skipped = {}
    df = pd.DataFrame([row for f in files for row in evaluate_file(f, questions, contexts, skipped)])
    if "--anlamsal" in sys.argv:
        df = add_semantic(df)
    # Karşılaştırma, tamamlanmış deneylerin hepsinin yanıtladığı ortak sorular üzerinden yapılır
    counts = df.groupby("deney").id.nunique()
    complete = counts[counts == counts.max()].index
    ortak = set.intersection(*(set(df[df.deney == d].id) for d in complete))
    df["ortak"] = df.id.isin(ortak)
    summary = pd.DataFrame({d: summarize(g[g.ortak] if d in complete else g)
                            for d, g in df.groupby("deney")}).T
    summary.insert(0, "tamamlandi", [d in complete for d in summary.index])
    summary.to_csv(DIR / "ozet.csv", encoding="utf-8-sig")
    df.drop(columns=["yanit", "dogru_cevap"]).to_csv(DIR / "soru_bazli.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print(summary.T.to_string())
    print(f"\nOrtak soru: {len(ortak)} | güncel test setinde metni değişmiş olduğu için atlanan yanıt (deney başına):",
          sorted(set(skipped.values())))
    eksik = summary[~summary.tamamlandi]
    if len(eksik):
        print("Tamamlanmamış deneyler (kendi alt kümeleriyle):", dict(eksik.soru))
    print(f"\n-> {DIR / 'ozet.csv'}\n-> {DIR / 'soru_bazli.csv'}")


if __name__ == "__main__":
    main()
