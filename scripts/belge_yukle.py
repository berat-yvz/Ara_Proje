"""Kullanıcının sohbete eklediği PDF: bilgi tabanına GİRMEZ, yalnızca o sohbetin bağlamında kalır.

Bellekte tutulur, diske hiçbir şey yazılmaz. Embedding hesaplanmaz:
  - Metin sayfa sayfa çıkarılır (pdfplumber; tablolar markdown, iki sütunlu sayfalar sütun sütun).
  - Kısa belge (<= TAM_METIN_SINIR token): her soruda tamamı, sayfa işaretleriyle prompt'a girer.
  - Uzun belge: sayfa/paragraf sınırından <= PARCA_TOKEN'lık parçalara bölünür (her parça sayfa numarasını taşır).
    Her soruda BM25 ilk 20 parça -> bge-reranker-v2-m3 (GPU) -> ilgililik sırasıyla PDF_BUTCE dolana kadar.
    (8 soruluk testte doğru parçanın sırası embedding + BM25 hibritiyle aynı çıktı; tüm parçaları reranker'a
    vermek de aynı sırayı veriyor ama soru başına 0,7-0,8 sn, BM25 ön elemesiyle ~0,3 sn.)

    depo = BelgeDeposu(pipeline.retriever)          # backend'de bir tane
    bid = depo.ekle("dosya.pdf")                      # -> attachment_id; taranmış PDF'te ValueError
    for olay in pipeline.sor(soru, belge=depo.al(bid)): ...
    depo.sil(bid)
"""
import re
import threading
import time
import uuid
from pathlib import Path

import chunk
import convert
import retrieval

# Dil modelinin bağlamı 8.192 token: sistem prompt'u + soru ~600, çıktı 400, bilgi tabanından 2 chunk ~1.000.
# Kalan ~5.000 token eklenen belgeye ayrılır.
PDF_BUTCE = 5000
TAM_METIN_SINIR = PDF_BUTCE  # token; üstü parça kipine geçer
PARCA_TOKEN = 400
BIRIM = "Yüklenen belge"
TTL_SN = 30 * 60
EN_FAZLA_BELGE = 5


def _iki_sutunlu_mu(page):
    """Ortadan geçen kelime yoksa ve iki yarıda da yeterince kelime varsa iki sütunlu sayfa."""
    words = page.extract_words()
    if not words:
        return False
    orta = page.width / 2
    kesen = sum(1 for w in words if w["x0"] < orta - 4 and w["x1"] > orta + 4)
    sol = sum(1 for w in words if w["x1"] <= orta)
    sag = sum(1 for w in words if w["x0"] >= orta)
    return kesen / len(words) < 0.03 and min(sol, sag) > 0.25 * len(words)


def _tablo_md(rows):
    d = convert.Doc()
    d.table(rows)
    return "\n\n".join(d.blocks)


def sayfa_metinleri(yol):
    """[(sayfa_no, metin)]. Tek sütunlu sayfada tablolar markdown olarak yerinde; iki sütunluda sütun sütun düz metin."""
    import pdfplumber
    out = []
    with pdfplumber.open(yol) as pdf:
        for no, page in enumerate(pdf.pages, 1):
            if _iki_sutunlu_mu(page):
                orta = page.width / 2
                satirlar = []
                for kutu in ((0, 0, orta, page.height), (orta, 0, page.width, page.height)):
                    satirlar += (page.crop(kutu).extract_text() or "").splitlines()
                paras = convert.pdf_lines_to_paras([s.replace("�", "i") for s in satirlar])
                out.append((no, "\n\n".join(n for n in (convert.norm(p) for p in paras) if n)))
                continue
            x0, top, x1, bottom = page.bbox
            ogeler, disari = [], page
            for t in page.find_tables():
                kutu = (max(t.bbox[0], x0), max(t.bbox[1], top), min(t.bbox[2], x1), min(t.bbox[3], bottom))
                if kutu[2] <= kutu[0] or kutu[3] <= kutu[1]:
                    continue
                rows = [[" ".join((c or "").split()) for c in r] for r in t.extract()]
                if len(rows) <= 2 or max(len(r) for r in rows) == 1:  # sahte tablo (çerçeve): düz metin kalsın
                    continue
                ogeler.append((t.bbox[1], "tablo", _tablo_md(rows)))
                disari = disari.outside_bbox(kutu)
            for line in disari.extract_text_lines():
                ogeler.append((line["top"], "satir", line["text"].replace("�", "i")))
            bloklar, bekleyen = [], []
            for _, tur, x in sorted(ogeler, key=lambda o: o[0]):
                if tur == "satir":
                    bekleyen.append(x)
                    continue
                bloklar += [convert.norm(p) for p in convert.pdf_lines_to_paras(bekleyen)]
                bekleyen = []
                bloklar.append(x)
            bloklar += [convert.norm(p) for p in convert.pdf_lines_to_paras(bekleyen)]
            out.append((no, "\n\n".join(b for b in bloklar if b)))
    return out


def _parcala(sayfalar):
    """Sayfa sınırını aşmayan, paragraf sınırından birleştirilmiş <= PARCA_TOKEN'lık parçalar: [(sayfa, metin)]."""
    out = []
    for no, metin in sayfalar:
        birimler = []
        for p in metin.split("\n\n"):
            birimler += [p] if chunk.ntok(p) <= PARCA_TOKEN else chunk.split_text(p, PARCA_TOKEN)
        cur = ""
        for b in birimler:
            if cur and chunk.ntok(cur + "\n\n" + b) > PARCA_TOKEN:
                out.append((no, cur))
                cur = ""
            cur = (cur + "\n\n" + b).strip()
        if cur:
            out.append((no, cur))
    return out


class OturumBelgesi:
    def __init__(self, yol, retriever, baslik=None):
        yol = Path(yol)
        self.r = retriever
        self.baslik = baslik or re.sub(r"[_\-]+", " ", yol.stem).strip()
        t0 = time.time()
        self.sayfalar = sayfa_metinleri(yol)
        if sum(len(m) for _, m in self.sayfalar) < 200:
            raise ValueError("Bu PDF'te metin katmanı yok (taranmış görüntü olabilir); metin çıkarılamadı.")
        self.donusum_sn = time.time() - t0
        t0 = time.time()
        kimlik = "yuklenen-" + convert.slug(self.baslik)
        tam_metin = "\n\n".join(f"[Sayfa {no}]\n{m}" for no, m in self.sayfalar if m)
        self.token = chunk.ntok(tam_metin)
        self.tam_metin = self.token <= TAM_METIN_SINIR
        self.tam = {"chunk_id": kimlik + "#tam", "baslik": self.baslik, "birim": BIRIM, "metin": tam_metin,
                    "sayfa": None, "yuklenen": True}
        self.chunks = []
        for i, (no, m) in enumerate(_parcala(self.sayfalar)):
            self.chunks.append({"chunk_id": f"{kimlik}#{i:03d}", "baslik": self.baslik, "birim": BIRIM,
                                "bolum": f"Sayfa {no}", "sayfa": no, "metin": m,
                                "embed_metin": f"[{BIRIM}] {self.baslik} > Sayfa {no}\n{m}", "yuklenen": True})
        self.bm25 = retrieval.BM25([c["embed_metin"] for c in self.chunks])
        self.parcalama_sn = time.time() - t0
        self.son_kullanim = time.time()

    def bilgi(self):
        return {"baslik": self.baslik, "sayfa": len(self.sayfalar), "token": self.token,
                "kip": "tam_metin" if self.tam_metin else "parca", "parca": len(self.chunks),
                "donusum_sn": round(self.donusum_sn, 2), "parcalama_sn": round(self.parcalama_sn, 2)}

    def sayfa_metni(self, no):
        """Kaynak kartına tıklanınca yan panelde gösterilecek sayfa metni."""
        return next((m for n, m in self.sayfalar if n == no), None)

    def ara(self, soru, top_n=5, k=20):
        """BM25 ilk k parça -> reranker. [(parça, skor)] skor sırasıyla. Reranker GPU'da; çağıran
        pipeline.kilit altında çağırmalı (pipeline.sor bunu yapıyor)."""
        self.son_kullanim = time.time()
        aday, _ = self.bm25.search(soru, min(k, len(self.chunks)))
        if len(aday) == 0:  # soruyla ortak kelime yok: ilk k parça
            aday = list(range(min(k, len(self.chunks))))
        aday, skor = retrieval.rerank(self.r.reranker, soru, aday, self.chunks)
        return [(self.chunks[int(i)], float(s)) for i, s in list(zip(aday, skor))[:top_n]]

    def baglam(self, soru, butce=PDF_BUTCE):
        """Prompt'a girecek [(parça, skor)]: kısa belgede tamamı, uzunda ilgililik sırasıyla bütçe dolana kadar."""
        self.son_kullanim = time.time()
        if self.tam_metin:
            return [(self.tam, None)]
        secilen, toplam = [], 0
        for c, s in self.ara(soru, top_n=len(self.chunks)):
            n = chunk.ntok(c["metin"])
            if toplam + n > butce:
                break
            secilen.append((c, s))
            toplam += n
        return secilen


class BelgeDeposu:
    """Sohbetlere eklenen PDF'ler: yalnızca bellekte; TTL_SN boyunca kullanılmayan silinir, en fazla
    EN_FAZLA_BELGE (aşılırsa en uzun süredir kullanılmayan çıkarılır)."""

    def __init__(self, retriever):
        self.r = retriever
        self.belgeler = {}
        self.kilit = threading.Lock()

    def _temizle(self, yer_ac=False):
        simdi = time.time()
        for bid in [b for b, d in self.belgeler.items() if simdi - d.son_kullanim > TTL_SN]:
            del self.belgeler[bid]
        while yer_ac and len(self.belgeler) >= EN_FAZLA_BELGE:
            del self.belgeler[min(self.belgeler, key=lambda b: self.belgeler[b].son_kullanim)]

    def ekle(self, yol, baslik=None):
        belge = OturumBelgesi(yol, self.r, baslik)  # GPU kullanmaz; pipeline kilidi gerekmez
        with self.kilit:
            self._temizle(yer_ac=True)
            bid = uuid.uuid4().hex[:12]
            self.belgeler[bid] = belge
        return bid, belge.bilgi()

    def al(self, bid):
        with self.kilit:
            self._temizle()
            return self.belgeler.get(bid)

    def sil(self, bid):
        with self.kilit:
            self.belgeler.pop(bid, None)
