"""YTÜ resmi bağlantı yönlendirme (`LinkRouter`) ve yerel belge deposu (`DocumentStore`)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
from urllib.parse import unquote, urlparse

from app import ensure_scripts_path
from app.schemas import DocumentChunkSummary, DocumentResponse, SuggestedLink

ensure_scripts_path()
from prompt import BIRIM  # type: ignore  # noqa: E402
from retrieval import BM25, tr_lower  # type: ignore  # noqa: E402

SITE_TO_BIRIM: dict[str, str] = {
    "ogi.yildiz.edu.tr": "ogi",
    "fbe.yildiz.edu.tr": "fbe",
    "ce.yildiz.edu.tr": "ce",
    "elk.yildiz.edu.tr": "elk",
    "erasmus.yildiz.edu.tr": "erasmus",
}

_GENERIC_TITLES = {
    "",
    "?",
    "tümü",
    "devamı",
    "tıklayınız",
    "tiklayiniz",
    "için tıklayınız",
    "buraya tıklayınız",
    "buradan",
    "buradan ulaşabilirsiniz",
    "detaylı bilgi için tıklayınız",
    "anasayfa",
    "ana sayfa",
    "home",
    "more",
    "detay",
    "detaylar",
}

_FILE_EXT_RE = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|zip|rar|jpe?g|png)(?:$|\?)", re.IGNORECASE)

# FG-5 gereği bilgi tabanında ve link ağacında eşleşme bulunamayan tamamen kapsam dışı sorularda
# kullanılacak resmi YTÜ birim iletişim bağlantıları
BIRIM_CONTACT_LINKS: dict[str, SuggestedLink] = {
    "ogi": SuggestedLink(
        baslik="Öğrenci İşleri Daire Başkanlığı — İletişim",
        url="https://ogi.yildiz.edu.tr/iletisim",
        birim="ogi",
        yol="Öğrenci İşleri Daire Başkanlığı > İletişim",
    ),
    "fbe": SuggestedLink(
        baslik="Fen Bilimleri Enstitüsü — İletişim",
        url="https://fbe.yildiz.edu.tr/iletisim",
        birim="fbe",
        yol="Fen Bilimleri Enstitüsü > İletişim",
    ),
    "ce": SuggestedLink(
        baslik="Bilgisayar Mühendisliği Bölümü — İletişim",
        url="https://ce.yildiz.edu.tr/iletisim",
        birim="ce",
        yol="Bilgisayar Mühendisliği Bölümü > İletişim",
    ),
    "elk": SuggestedLink(
        baslik="Elektrik-Elektronik Fakültesi — İletişim",
        url="https://elk.yildiz.edu.tr/iletisim",
        birim="elk",
        yol="Elektrik-Elektronik Fakültesi > İletişim",
    ),
    "erasmus": SuggestedLink(
        baslik="Erasmus+ Koordinatörlüğü — İletişim",
        url="https://erasmus.yildiz.edu.tr/iletisim",
        birim="erasmus",
        yol="Erasmus+ Koordinatörlüğü > İletişim",
    ),
}

_DATE_ONLY_RE = re.compile(r"^\d{1,2}\s+[a-zçğıöşü]{3,9}$", re.IGNORECASE)
_YTU_WWW_SUBDOMAIN_RE = re.compile(r"^(https?://)www\.([a-z0-9-]+\.yildiz\.edu\.tr)", re.IGNORECASE)


def _normalize_ytu_url(url: str) -> str:
    """`https://www.ogi.yildiz.edu.tr/...` gibi TLS/host hatası veren alt alan adı `www.` önekini temizler."""
    return _YTU_WWW_SUBDOMAIN_RE.sub(r"\1\2", url)


def _infer_birim(url: str, root_url: str = "") -> Optional[str]:
    for candidate in (url, root_url):
        host = (urlparse(candidate).hostname or "").lower()
        if host in SITE_TO_BIRIM:
            return SITE_TO_BIRIM[host]
    return None


def _url_slug_text(url: str) -> str:
    parsed = urlparse(url)
    path = unquote(parsed.path or "")
    # Anlamsız sayısal düğüm id'lerini ayıkla
    parts = [p for p in re.split(r"[/\-_.\s]+", path) if len(p) > 2 and not p.isdigit()]
    host = (parsed.hostname or "").replace(".yildiz.edu.tr", "").replace("www.", "")
    return " ".join([host, *parts]).strip()


def _is_generic_title(title: str) -> bool:
    low = tr_lower(title.strip())
    return len(low) <= 2 or low in _GENERIC_TITLES or bool(_DATE_ONLY_RE.match(low))


@dataclass
class _LinkRecord:
    baslik: str
    url: str
    birim: Optional[str]
    yol: str
    index_text: str
    is_generic: bool
    tur: str = "dis_baglanti"
    is_ytu: bool = False
    is_file: bool = False
    has_children: bool = False


class LinkRouter:
    """`veriseti/linkler.json` üzerinden Türkçe F5-BM25 tabanlı resmi bağlantı önerici."""

    def __init__(self, links_path: Path) -> None:
        self.links_path = Path(links_path)
        self.records: list[_LinkRecord] = []
        self.emails: list[dict[str, str]] = []
        self._bm25: Optional[BM25] = None
        self._load()

    def _load(self) -> None:
        data = json.loads(self.links_path.read_text(encoding="utf-8"))
        by_url: dict[str, _LinkRecord] = {}
        seen_emails: set[str] = set()

        def walk(node: dict[str, Any], trail: list[str], root_url: str) -> None:
            baslik = " ".join(str(node.get("baslik") or "").split())
            url = str(node.get("url") or "").strip()
            new_trail = [*trail, baslik] if baslik else list(trail)

            if url.lower().startswith("mailto:"):
                addr = url[7:].split("?")[0].strip()
                if addr and addr.lower() not in seen_emails:
                    seen_emails.add(addr.lower())
                    self.emails.append(
                        {
                            "baslik": baslik or addr,
                            "email": addr,
                            "yol": " > ".join(trail),
                            "birim": _infer_birim(root_url) or "",
                        }
                    )
            elif url.startswith(("http://", "https://")):
                url = _normalize_ytu_url(url)
                norm_url = url.rstrip("/") if url.count("/") > 2 else url
                birim = _infer_birim(url, root_url)
                yol = " > ".join(trail)
                generic = _is_generic_title(baslik)
                tur = str(node.get("tur") or "dis_baglanti")
                has_children = bool(node.get("cocuklar"))
                host = (urlparse(url).hostname or "").lower()
                is_ytu = host.endswith("yildiz.edu.tr")
                is_file = bool(_FILE_EXT_RE.search(url))

                display_title = baslik
                if generic and trail:
                    display_title = f"{trail[-1]} — {baslik}" if baslik and baslik != "?" else trail[-1]

                slug = _url_slug_text(url)
                birim_adi = BIRIM.get(birim, "") if birim else ""
                extra_terms = ""
                if "bologna.yildiz.edu.tr" in host:
                    extra_terms = " müfredat ders içerikleri kataloğu öğretim planı lisans programları"
                # Başlığı 2 kez ekleyerek başlık eşleşmelerini öne çıkar
                index_text = f"{display_title} {display_title} {yol} {slug} {birim_adi}{extra_terms}"

                existing = by_url.get(norm_url)
                if existing is None or (existing.is_generic and not generic) or (
                    existing.is_generic == generic and (
                        (has_children and not existing.has_children)
                        or len(display_title) > len(existing.baslik)
                    )
                ):
                    by_url[norm_url] = _LinkRecord(
                        baslik=display_title or url,
                        url=url,
                        birim=birim,
                        yol=yol,
                        index_text=index_text,
                        is_generic=generic,
                        tur=tur,
                        is_ytu=is_ytu,
                        is_file=is_file,
                        has_children=has_children,
                    )

            for child in node.get("cocuklar") or []:
                if isinstance(child, dict):
                    walk(child, new_trail, root_url)

        for site in data.get("siteler") or []:
            if isinstance(site, dict):
                walk(site, [], str(site.get("url") or ""))

        self.records = list(by_url.values())
        if self.records:
            self._bm25 = BM25([r.index_text for r in self.records])

    def search(
        self,
        query: str,
        top_k: int = 3,
        birim: Optional[str] = None,
    ) -> list[SuggestedLink]:
        if not self.records or self._bm25 is None or not query.strip():
            return []

        scores = self._bm25.scores(query)
        candidates: list[tuple[float, _LinkRecord]] = []
        for idx, raw_score in enumerate(scores):
            score = float(raw_score)
            if score <= 0.0:
                continue
            rec = self.records[idx]
            if rec.is_generic:
                score *= 0.55
            if rec.is_ytu and rec.tur == "sayfa":
                score *= 1.35
            if rec.has_children:
                score *= 1.15
            if rec.is_file:
                score *= 0.90
            if not rec.is_ytu:
                score *= 0.75
            if birim and birim != "tumu" and rec.birim == birim:
                score *= 1.25
            candidates.append((score, rec))

        candidates.sort(key=lambda item: item[0], reverse=True)
        results = [
            SuggestedLink(
                baslik=rec.baslik,
                url=rec.url,
                birim=rec.birim,
                yol=rec.yol or None,
                skor=round(score, 3),
            )
            for score, rec in candidates[:top_k]
        ]

        # FG-5: Hiç eşleşme yoksa veya skor zayıfsa ilgili birimin resmi iletişim sayfasını ekle
        if not results or (results[0].skor or 0.0) < 5.0:
            contact = BIRIM_CONTACT_LINKS.get(birim or "ogi", BIRIM_CONTACT_LINKS["ogi"])
            if all(r.url != contact.url for r in results):
                results = [*results[: max(0, top_k - 1)], contact]

        return results


class DocumentStore:
    """`belgeler.jsonl` ve `chunks.jsonl` üzerinden yerel belge ve ham dosya erişimi."""

    def __init__(self, veriseti_dir: Path, belgeler_path: Path, chunks_path: Path) -> None:
        self.veriseti_dir = Path(veriseti_dir).resolve()
        self.belgeler_path = Path(belgeler_path)
        self.chunks_path = Path(chunks_path)
        self.belgeler: dict[str, dict[str, Any]] = {}
        self.chunks: list[dict[str, Any]] = []
        self.chunks_by_belge: dict[str, list[dict[str, Any]]] = {}
        self._load()

    def _load(self) -> None:
        if self.belgeler_path.is_file():
            with open(self.belgeler_path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    doc = json.loads(line)
                    doc_id = doc.get("id")
                    if doc_id:
                        self.belgeler[doc_id] = doc

        if self.chunks_path.is_file():
            with open(self.chunks_path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    chunk = json.loads(line)
                    self.chunks.append(chunk)
                    bid = chunk.get("belge_id")
                    if bid:
                        self.chunks_by_belge.setdefault(bid, []).append(chunk)

    def get_raw_file_path(self, belge_id: str) -> Optional[Path]:
        """Ham belge dosyasını path traversal korumasıyla döner."""
        doc = self.belgeler.get(belge_id)
        if not doc:
            return None
        rel = doc.get("dosya")
        if not rel:
            return None
        candidate = (self.veriseti_dir / rel).resolve()
        try:
            if not candidate.is_relative_to(self.veriseti_dir):
                return None
        except ValueError:
            return None
        return candidate if candidate.is_file() else None

    def get_local_file_rel(self, belge_id: str) -> Optional[str]:
        doc = self.belgeler.get(belge_id)
        return doc.get("dosya") if doc else None

    def get_document(self, belge_id: str) -> Optional[DocumentResponse]:
        doc = self.belgeler.get(belge_id)
        doc_chunks = self.chunks_by_belge.get(belge_id, [])
        if doc is None and not doc_chunks:
            return None

        birim = (doc or doc_chunks[0]).get("birim", "")
        baslik = (doc or doc_chunks[0]).get("baslik", belge_id)
        raw_path = self.get_raw_file_path(belge_id)
        metin = (
            doc.get("metin")
            if doc and doc.get("metin")
            else "\n\n".join(c.get("metin", "") for c in doc_chunks)
        )

        return DocumentResponse(
            belge_id=belge_id,
            baslik=baslik,
            birim=birim,
            birim_adi=BIRIM.get(birim, birim),
            tur=doc.get("kategori") if doc else doc_chunks[0].get("kategori"),
            kaynak_url=(doc or doc_chunks[0]).get("kaynak_url"),
            sayfa_url=(doc or doc_chunks[0]).get("sayfa_url"),
            ham_dosya_mevcut=raw_path is not None,
            ham_dosya_url=f"/api/documents/{belge_id}/raw" if raw_path is not None else None,
            metin=metin,
            parca_sayisi=len(doc_chunks),
            parcalar=[
                DocumentChunkSummary(
                    chunk_id=c["chunk_id"],
                    bolum=c.get("bolum"),
                    madde=c.get("madde"),
                    metin=c.get("metin", ""),
                )
                for c in doc_chunks
            ],
        )
