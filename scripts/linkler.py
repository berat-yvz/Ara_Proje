"""Link modülü: soru -> veriseti/linkler.json ağacındaki en ilgili sayfa/dosya bağlantıları.

Bilgi tabanında metni olmayan sayfa, form ve dosyalar için (ör. "tez şablonlarını nereden indirebilirim?")
kullanıcıya bağlantı önerir. Ana retrieval ile aynı bge-m3 + BM25 (RRF) + bge-reranker-v2-m3 hattı; modeller
Retriever'dan paylaşılır, ek bellek gerekmez.

Link belgesi: her benzersiz URL bir belge. Metni = o URL'ye götüren tüm menü yolları (site > menü > sayfa),
bu URL'den gelen chunk'ların belge başlıkları ve URL'deki dosya adı. Ağaçta aynı URL farklı başlıklarla
(ör. "?" ya da tarih) birden çok yerde geçebildiği için yollar birleştirilir.

    from linkler import LinkArama
    la = LinkArama(retriever)              # ilk çalıştırmada link embedding'leri üretilip kaydedilir
    la.ara("tez yazım şablonu nerede?")    # [(link_sozlugu, reranker_skoru), ...]
"""
import json
import re
import urllib.parse as up
from pathlib import Path

import numpy as np

import retrieval

ROOT = Path(__file__).resolve().parent.parent
LINKLER = ROOT / "veriseti" / "linkler.json"
EMB_DIR = ROOT / "veriseti" / "islenmis" / "embeddings"
TURLER = {"sayfa", "dosya", "menu", "dis_baglanti"}
LINK_ESIK = 0.3  # eval_linkler.py: doğru linkler >= 0,40, bulunamadı sorularının 22/23'ü < 0,15 (calisma_notlari.md 6.11)


def baslik(l):
    """Link için kısa görünen ad: belge başlığı, yoksa menü yolunun son halkası, yoksa dosya adı."""
    if l["belge_basliklari"]:
        return l["belge_basliklari"][0]
    for y in l["yollar"]:
        son = y.split(" > ")[-1].strip()
        if son and not re.fullmatch(r"\d{2} \w{3}|\?|TÜMÜ|Devamı", son):
            return son
    return _dosya_adi(l["url"]) or l["url"]


def norm_url(u):
    """Karşılaştırma için: decode, küçük harf, https, www'suz, sondaki / yok."""
    u = up.unquote(u or "").strip().lower().replace("http://", "https://").replace("://www.", "://")
    return u.split("#")[0].rstrip("/")


def gecerli(u):
    return bool(u) and u.startswith(("http://", "https://")) and bool(norm_url(u).split("://", 1)[-1])


def _dosya_adi(u):
    son = up.unquote(u.rstrip("/").split("/")[-1])
    if "." not in son[-6:]:
        return ""
    return re.sub(r"[_\-]+", " ", son.rsplit(".", 1)[0])


def link_belgeleri(chunks=None):
    """[{url, yollar, belge_basliklari, tur, metin}] (benzersiz URL başına bir kayıt)."""
    agac = json.loads(LINKLER.read_text(encoding="utf-8"))
    kayit = {}

    def gez(dugumler, yol):
        for d in dugumler:
            y = yol + [d["baslik"].strip()]
            if d["tur"] in TURLER and gecerli(d.get("url")):
                k = kayit.setdefault(norm_url(d["url"]), {"url": d["url"], "yollar": [], "tur": d["tur"],
                                                           "belge_basliklari": []})
                yol_metni = " > ".join(x for x in y if x and x != "?")
                if yol_metni not in k["yollar"]:
                    k["yollar"].append(yol_metni)
            gez(d.get("cocuklar", []), y)

    gez(agac["siteler"], [])
    for c in chunks or []:
        for alan in ("kaynak_url", "sayfa_url"):
            k = kayit.get(norm_url(c.get(alan)))
            if k and c["baslik"] not in k["belge_basliklari"]:
                k["belge_basliklari"].append(c["baslik"])
    out = []
    for k in kayit.values():
        parcalar = k["yollar"][:4] + k["belge_basliklari"][:3]
        if (ad := _dosya_adi(k["url"])):
            parcalar.append(ad)
        k["metin"] = "\n".join(parcalar)
        out.append(k)
    return out


class LinkArama:
    def __init__(self, retriever, k=20):
        self.r, self.k = retriever, k
        self.linkler = link_belgeleri(retriever.chunks)
        self.E = self._embeddingler()
        self.bm25 = retrieval.BM25([l["metin"] for l in self.linkler])

    def _embeddingler(self):
        yol = EMB_DIR / f"linkler_{self.r.emb_key}.npy"
        meta = yol.with_suffix(".json")
        urller = [l["url"] for l in self.linkler]
        metinler = [l["metin"] for l in self.linkler]
        if yol.exists() and json.loads(meta.read_text(encoding="utf-8")).get("metinler") == metinler:
            return np.load(yol).astype(np.float32)
        E = self.r.embed.encode(self.r.emb_model, self.r.emb_key, metinler, "doc", show_progress=True)
        np.save(yol, E.astype(np.float16))
        meta.write_text(json.dumps({"urller": urller, "metinler": metinler}, ensure_ascii=False), encoding="utf-8")
        return E

    def ara(self, soru, top_n=5):
        q = self.r.embed.encode(self.r.emb_model, self.r.emb_key, [soru], "query")[0]
        d_idx, _ = retrieval.dense_search(q, self.E, self.k)
        b_idx, _ = self.bm25.search(soru, self.k)
        aday, _ = retrieval.rrf([d_idx, b_idx], self.k)
        metinler = [l["metin"] for l in self.linkler]
        skor = np.asarray(self.r.reranker.predict([(soru, metinler[i]) for i in aday], batch_size=16,
                                                  show_progress_bar=False), dtype=float)
        sira = np.argsort(-skor)[:top_n]
        return [(self.linkler[int(aday[i])], float(skor[i])) for i in sira]

    def oneriler(self, soru, top_n=3, esik=LINK_ESIK):
        """UI için: skoru eşiği geçen ilk top_n link [{"baslik", "url", "skor"}]."""
        return [{"baslik": baslik(l), "url": l["url"], "skor": round(s, 4)}
                for l, s in self.ara(soru, top_n) if s >= esik]
