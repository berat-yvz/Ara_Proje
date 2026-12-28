"""Uçtan uca RAG hattı (`RAGPipeline`) ve isteğe bağlı geçici PDF eki deposu (`AttachmentStore`)."""

from __future__ import annotations

import io
import logging
import re
import time
import uuid
from types import SimpleNamespace
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Optional

from starlette.concurrency import run_in_threadpool

from app import ensure_scripts_path
from app.config import Settings, recommended_prompt_for
from app.schemas import (
    AttachmentInfo,
    ChatRequest,
    ChatResponse,
    SourceItem,
    SuggestedLink,
    TelemetryInfo,
)
from app.services.links import BIRIM_CONTACT_LINKS, DocumentStore, LinkRouter
from app.services.llm import LLMResult, MockClient, OllamaClient
from app.services.search import SearchService

ensure_scripts_path()
import belge_yukle as BY  # type: ignore  # noqa: E402
import chunk as CH  # type: ignore  # noqa: E402
import embed as E  # type: ignore  # noqa: E402
import linkler as LK  # type: ignore  # noqa: E402
import pipeline as SP  # type: ignore  # noqa: E402  (scripts/pipeline.py: takip sorusu prompt'u, PDF notu)
import prompt as P  # type: ignore  # noqa: E402

logger = logging.getLogger(__name__)

NOT_FOUND_TEXT = "Bu konuda elimdeki belgelerde bilgi bulunamadı."

# scripts/evaluate_answers.py ile hizalı ret (refusal) kalıpları:
# - Prompt kalıp cümlesi tüm metinde aranır.
# - Diğer "bilgi yok" ifadeleri yalnızca ilk cümlede aranır; böylece soruyu cevaplayıp
#   son cümlede "ek ayrıntı belgede yer almamaktadır" diyen geçerli yanıtlar ret sayılmaz.
_KALIP_RET_RE = re.compile(r"belgelerde\s+bilgi\s+bulunamad", re.IGNORECASE)
_FIRST_SENT_REFUSAL_RE = re.compile(
    r"(?:bilgi\s+(?:bulunamad|bulunmamaktad|yer\s+almamaktad|yer\s+almıyor|yok|içermemektedir|mevcut\s+değil))"
    r"|(?:belgelerde\s+.*?(?:bulunamad|yer\s+almamaktad|yer\s+almıyor|bulunmamaktad|mevcut\s+değil))"
    r"|(?:bilgiye\s+sahip\s+değil|kapsamında\s+değil)",
    re.IGNORECASE,
)

# ÖBS / kişisel akademik veri soruları için yardımcı sınır tespiti
_OBS_PERSONAL_RE = re.compile(
    r"\b(transkript|not\s*döküm|notum|notlarım|devamsızlığım|harç\s*borcu|kayıt\s*dondurma\s*durumum|"
    r"danışmanım\s*kim|gano'?m|agno'?m|obs\s*şifre|öğrenci\s*belgem)\b",
    re.IGNORECASE,
)

OBS_BOUNDARY_NOTE = (
    "Not: Kişisel not, transkript, devamsızlık ve kayıt durumu bilgilerinize yalnızca "
    "YTÜ Öğrenci Bilgi Sistemi (https://obs.yildiz.edu.tr) üzerinden erişebilirsiniz."
)


def is_refusal(text: str) -> bool:
    cleaned = (text or "").strip()
    if not cleaned:
        return True
    if _KALIP_RET_RE.search(cleaned):
        return True
    first_sentence = re.split(r"(?<=[.!?])\s+", cleaned, maxsplit=1)[0]
    return bool(_FIRST_SENT_REFUSAL_RE.search(first_sentence))


def clean_invalid_citations(text: str, max_index: int) -> tuple[str, list[int]]:
    """`[1, 2]` biçimli birleşik atıfları ayırır, geçersiz `[k]` atıflarını temizler ve geçerli listeyi döner."""
    # `[1, 2]` veya `[1, 3, 4]` -> `[1][2]`
    normalized = re.sub(
        r"\[(\d+(?:\s*,\s*\d+)+)\]",
        lambda m: "".join(f"[{n.strip()}]" for n in m.group(1).split(",")),
        text or "",
    )
    valid: set[int] = set()

    def _repl(match: re.Match[str]) -> str:
        num = int(match.group(1))
        if 1 <= num <= max_index:
            valid.add(num)
            return match.group(0)
        return ""

    cleaned = re.sub(r"\[(\d+)\]", _repl, normalized)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"[ \t]+([.,;:!?])", r"\1", cleaned).strip()
    return cleaned, sorted(valid)


# ------------------------------------------------------------------ Geçici PDF Eki (RAM)

@dataclass
class _PdfChunk:
    sayfa: int
    metin: str


@dataclass
class _PdfAttachment:
    attachment_id: str
    dosya_adi: str
    sayfa_sayisi: int
    karakter_sayisi: int
    mod: str  # "direct" (tamamı prompt'a) | "rerank" (en ilgili parçalar, token bütçesine kadar)
    tam_metin: str
    parcalar: list[_PdfChunk]
    created_at: float = field(default_factory=time.time)
    uyari: Optional[str] = None
    token: int = 0


def _extract_pdf_sync(raw_bytes: bytes, filename: str, butce_token: int) -> _PdfAttachment:
    """scripts/belge_yukle.py ile aynı çıkarım: tablolar markdown, iki sütunlu sayfalar sütun sütun okunur
    (aksi halde satırlar iki sütunu karıştırıyor). Bütçeyi aşmayan belge tamamen, aşan sayfa sınırını aşmayan
    <= 400 token'lık parçalara bölünür."""
    sayfalar = BY.sayfa_metinleri(io.BytesIO(raw_bytes))
    page_count = len(sayfalar)
    pages = [(no, m) for no, m in sayfalar if m.strip()]
    full_text = "\n\n".join(f"[Sayfa {p}]\n{t}" for p, t in pages)
    char_count = len(full_text)
    token = CH.ntok(full_text) if full_text else 0
    uyari = None
    if char_count < 50:
        uyari = (
            "Bu PDF'ten metin çıkarılamadı (taranmış/görsel PDF olabilir). "
            "Lütfen metin seçilebilir bir PDF yükleyin."
        )

    mod = "direct" if token <= butce_token else "rerank"
    if mod == "rerank":
        parcalar = [_PdfChunk(sayfa=no, metin=m) for no, m in BY._parcala(pages)]
    else:
        parcalar = [_PdfChunk(sayfa=p, metin=t) for p, t in pages]

    return _PdfAttachment(
        attachment_id=uuid.uuid4().hex[:12],
        dosya_adi=filename,
        sayfa_sayisi=page_count,
        karakter_sayisi=char_count,
        mod=mod,
        tam_metin=full_text,
        parcalar=parcalar,
        uyari=uyari,
        token=token,
    )


class AttachmentStore:
    """Sohbete eklenen geçici PDF belgelerini yalnızca RAM'de tutar (embed/eğitim/disk kaydı yok)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._items: dict[str, _PdfAttachment] = {}

    def _cleanup(self) -> None:
        now = time.time()
        ttl_s = self.settings.pdf_ttl_minutes * 60
        expired = [k for k, v in self._items.items() if now - v.created_at > ttl_s]
        for k in expired:
            self._items.pop(k, None)

        while len(self._items) > self.settings.pdf_max_items:
            oldest = min(self._items.values(), key=lambda v: v.created_at)
            self._items.pop(oldest.attachment_id, None)

    async def add_pdf(self, raw_bytes: bytes, filename: str) -> AttachmentInfo:
        max_bytes = self.settings.pdf_max_mb * 1024 * 1024
        if len(raw_bytes) > max_bytes:
            raise ValueError(f"PDF boyutu azami {self.settings.pdf_max_mb} MB olabilir.")
        if not raw_bytes[:5].startswith(b"%PDF-"):
            raise ValueError("Geçerli bir PDF dosyası yükleyiniz.")

        att = await run_in_threadpool(_extract_pdf_sync, raw_bytes, filename, self.settings.pdf_butce_token)
        self._items[att.attachment_id] = att
        self._cleanup()
        return AttachmentInfo(
            attachment_id=att.attachment_id,
            dosya_adi=att.dosya_adi,
            sayfa_sayisi=att.sayfa_sayisi,
            karakter_sayisi=att.karakter_sayisi,
            mod=att.mod,  # type: ignore[arg-type]
            uyari=att.uyari,
        )

    def get(self, attachment_id: str) -> Optional[_PdfAttachment]:
        self._cleanup()
        att = self._items.get(attachment_id)
        if att is not None:
            att.created_at = time.time()  # TTL son kullanımdan sayılır
        return att

    def delete(self, attachment_id: str) -> bool:
        return self._items.pop(attachment_id, None) is not None


# ------------------------------------------------------------------ RAG Pipeline

PDF_KB_CHUNK = 2  # PDF ekliyken bağlama ayrıca bilgi tabanının ilk 2 chunk'ı girer (YTÜ kuralı sorulursa)


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000.0, 1)


class RAGPipeline:
    """(Takip sorusu yeniden yazımı) -> Erişim -> Eşik/Red Kapısı -> Ollama/Mock LLM -> Atıf & Link Yönlendirme."""

    def __init__(
        self,
        settings: Settings,
        search_service: SearchService,
        link_router: LinkRouter,
        doc_store: DocumentStore,
        attachment_store: AttachmentStore,
    ) -> None:
        self.settings = settings
        self.search = search_service
        self.links = link_router
        self.docs = doc_store
        self.attachments = attachment_store
        self.ollama = OllamaClient(settings)
        self.mock = MockClient()
        self._link_arama: Any = None
        self._link_r: Any = None

    async def resolve_llm(
        self,
        requested_backend: Optional[str] = None,
        requested_model: Optional[str] = None,
    ) -> tuple[str, Any]:
        backend = requested_backend or self.settings.llm_backend
        if backend == "mock":
            return "mock", self.mock
        if backend == "ollama":
            return "ollama", self.ollama
        # auto: Ollama ayakta ve istenen model kuruluysa Ollama, değilse Mock
        ollama_ok, models = await self.ollama.status_and_models(max_yas_sn=30.0)
        target_model = requested_model or self.settings.ollama_model
        if ollama_ok and models and (not target_model or target_model in models):
            return "ollama", self.ollama
        return "mock", self.mock

    # ---------------------------------------------------------------- link önerisi

    def _link_search_sync(self, soru: str, birim: Optional[str], iletisim_yedek: bool = True) -> list[SuggestedLink]:
        """scripts/linkler.py LinkArama: linklerin menü yolu + belge başlığı + dosya adı metinleri üzerinde
        dense + BM25 + RRF + reranker; skor >= 0,3 olanlar (Hit@5 8/11, link/bulunamadı AUC 0,98;
        calisma_notlari.md 6.11). Modeller bge-m3 + bge-v2-m3 değilse ya da yüklenmediyse eski BM25 yönlendirici."""
        s = self.search
        emb_model = getattr(s, "_emb_model", None)
        rr_model = getattr(s, "_reranker_model", None)
        if not iletisim_yedek and (emb_model is None or rr_model is None):
            return []  # yanıt verilen soruda eşiksiz BM25 önerisi gürültü olur
        if (
            emb_model is None
            or rr_model is None
            or getattr(s, "_emb_key", None) != "bge-m3"
            or getattr(s, "_reranker_key", None) != "bge-v2-m3"
        ):
            return self.links.search(soru, top_k=self.settings.link_top_k, birim=birim)
        try:
            with s._lock:
                if self._link_r is None:
                    self._link_r = SimpleNamespace(chunks=s.chunks, emb_key="bge-m3", embed=E)
                self._link_r.emb_model, self._link_r.reranker = emb_model, rr_model
                if self._link_arama is None:
                    self._link_arama = LK.LinkArama(self._link_r)
                sonuc = self._link_arama.oneriler(soru, top_n=self.settings.link_top_k)
        except Exception:
            logger.warning("Link araması başarısız, BM25 yönlendiriciye dönülüyor", exc_info=True)
            return self.links.search(soru, top_k=self.settings.link_top_k, birim=birim)
        out = [SuggestedLink(baslik=l["baslik"], url=l["url"], skor=l["skor"]) for l in sonuc]
        if not out and iletisim_yedek:  # "bulunamadı" ve ilgili link yok: birimin iletişim sayfası
            out = [BIRIM_CONTACT_LINKS.get(birim or "ogi", BIRIM_CONTACT_LINKS["ogi"])]
        return out

    async def _link_search(self, soru: str, birim: Optional[str], iletisim_yedek: bool = True) -> list[SuggestedLink]:
        return await run_in_threadpool(self._link_search_sync, soru, birim, iletisim_yedek)

    # ---------------------------------------------------------------- kaynaklar ve PDF bağlamı

    def _build_sources(
        self,
        pairs: list[tuple[dict[str, Any], Optional[float]]],
        cited_indices: Optional[list[int]] = None,
    ) -> list[SourceItem]:
        cited_set = set(cited_indices or [])
        items: list[SourceItem] = []
        for idx, (chunk, score) in enumerate(pairs, start=1):
            bid = chunk.get("belge_id", "")
            ek = bool(chunk.get("ek_pdf"))
            birim = "ek_pdf" if ek else chunk.get("birim", "")
            raw_text = chunk.get("metin", "")
            snippet = " ".join(raw_text.split())
            if len(snippet) > 220:
                snippet = snippet[:217].rstrip() + "..."
            items.append(
                SourceItem(
                    sira=idx,
                    chunk_id=chunk.get("chunk_id", f"chunk-{idx}"),
                    belge_id=bid,
                    birim=birim,
                    birim_adi="Sohbet PDF Eki" if ek else P.BIRIM.get(birim, birim),
                    baslik=chunk.get("baslik", bid),
                    bolum=chunk.get("bolum"),
                    madde=chunk.get("madde"),
                    url=None if ek else (chunk.get("kaynak_url") or chunk.get("sayfa_url")),
                    yerel_dosya=None if ek else self.docs.get_local_file_rel(bid),
                    skor=round(float(score), 4) if score is not None else 1.0,
                    atif_yapildi=(idx in cited_set),
                    snippet=snippet,
                    metin=raw_text,
                )
            )
        return items

    async def _attachment_context(
        self, att: _PdfAttachment, soru: str
    ) -> list[tuple[dict[str, Any], Optional[float]]]:
        """PDF'in prompt'a girecek kısmı: kısaysa tamamı (skor None), uzunsa BM25 ilk 20 -> reranker sırasıyla
        token bütçesi dolana kadar parçalar (sabit parça sayısı yetmiyor: 3 parça 13/17, bütçe 17/17)."""
        if att.karakter_sayisi < 50:
            return []
        base = {
            "belge_id": f"pdf-{att.attachment_id}",
            "birim": BY.BIRIM,  # prompt başlığı "Yüklenen belge | ..." (SP.BELGE_NOTU buna atıf yapar)
            "baslik": att.dosya_adi,
            "madde": None,
            "ek_pdf": True,
        }
        if att.mod == "direct":
            return [(
                {**base, "chunk_id": f"pdf-{att.attachment_id}#full",
                 "bolum": f"Tam metin ({att.sayfa_sayisi} sayfa)", "metin": att.tam_metin},
                None,
            )]
        texts = [p.metin for p in att.parcalar]
        ranked = await self.search.arerank_texts(soru, texts, top_n=len(texts), cand_k=20)
        out: list[tuple[dict[str, Any], Optional[float]]] = []
        toplam = 0
        for idx, score in ranked:
            pc = att.parcalar[idx]
            n = CH.ntok(pc.metin)
            if out and toplam + n > self.settings.pdf_butce_token:
                break
            out.append((
                {**base, "chunk_id": f"pdf-{att.attachment_id}#{idx:03d}", "bolum": f"Sayfa {pc.sayfa}",
                 "sayfa": pc.sayfa, "metin": pc.metin},
                score,
            ))
            toplam += n
        return out

    # ---------------------------------------------------------------- seçenekler ve son işlem

    def _effective_options(self, req: ChatRequest) -> dict[str, Any]:
        opts = req.options
        ollama_model = (opts.ollama_model if opts and opts.ollama_model else self.settings.ollama_model)
        prompt_ver = (
            opts.prompt_version
            if opts and opts.prompt_version
            else recommended_prompt_for(ollama_model)
        )
        req_rr = (
            opts.reranker_key
            if opts is not None and opts.reranker_key is not None
            else "__DEFAULT__"
        )
        # İstekle farklı bir reranker seçildiyse ve açık eşik verilmediyse,
        # settings.threshold (0.5) ezmek yerine yeni reranker'ın kalibre eşiği (None -> SearchService default) kullanılır.
        if opts and opts.threshold is not None:
            eff_threshold = opts.threshold
        elif req_rr != "__DEFAULT__" and req_rr != self.settings.reranker_key:
            eff_threshold = None
        else:
            eff_threshold = self.settings.threshold

        return {
            "birim": opts.birim if opts and opts.birim else None,
            "emb_key": opts.emb_key if opts and opts.emb_key else self.settings.emb_key,
            "reranker_key": req_rr,
            "threshold": eff_threshold,
            "top_n": req.top_n or (opts.top_n if opts and opts.top_n else self.settings.top_n),
            "llm_backend": opts.llm_backend if opts and opts.llm_backend else self.settings.llm_backend,
            "ollama_model": ollama_model,
            "prompt_version": prompt_ver,
            "max_new_tokens": (
                opts.max_new_tokens if opts and opts.max_new_tokens else self.settings.max_new_tokens
            ),
            "enable_thinking": (
                opts.enable_thinking
                if opts and opts.enable_thinking is not None
                else self.settings.enable_thinking
            ),
        }

    @staticmethod
    def _postprocess_answer(raw_answer: str, sources: list[SourceItem]) -> tuple[str, bool, list[int]]:
        cleaned, cited = clean_invalid_citations(raw_answer, len(sources))
        for src in sources:
            src.atif_yapildi = src.sira in cited
        refused = is_refusal(cleaned) or not cleaned
        if not cleaned:
            cleaned = NOT_FOUND_TEXT
        return cleaned, refused, cited

    # ---------------------------------------------------------------- ana akış

    async def aask(self, req: ChatRequest) -> ChatResponse:
        """Senkron yanıt: akışın `done` olayını döner (aynı mantık tek yerde)."""
        done: Optional[dict[str, Any]] = None
        async for ev in self.astream(req):
            if ev["event"] == "error":
                raise ValueError(ev["data"].get("mesaj", "Bilinmeyen hata"))
            if ev["event"] == "done":
                done = ev["data"]
        if done is None:
            raise RuntimeError("Yanıt üretilemedi.")
        return ChatResponse(**done)

    async def astream(self, req: ChatRequest) -> AsyncIterator[dict[str, Any]]:
        """SSE olayları: `status`, (`rewrite`), `sources`, `token`, `done`."""
        t_start = time.perf_counter()
        eff = self._effective_options(req)
        att: Optional[_PdfAttachment] = None
        if req.attachment_id:
            att = self.attachments.get(req.attachment_id)
            if att is None:
                yield {"event": "error", "data": {"mesaj": "PDF eki bulunamadı veya süresi doldu. Lütfen tekrar yükleyin."}}
                return
        backend_name, client = await self.resolve_llm(eff["llm_backend"], eff["ollama_model"])
        model_adi = eff["ollama_model"] if backend_name == "ollama" else "mock"

        # 1) Erişim + yeniden yazım (~0,7 sn):
        #    - Takip sorusu (geçmiş var): her zaman yeniden yazılır; arama ve dil modeli tek başına anlaşılır soru ister.
        #    - İlk soru: önce asıl soruyla aranır; eşiğin altındaysa yeniden yazılıp tekrar aranır (hitap, argo,
        #      kısaltma düzeltmesi). Gerekmeyen yeniden yazım soruyu bozabiliyor (deneyler/once_asil_smoke).
        #    Geçmişteki önceki soru, o turda yeniden yazıldıysa yeniden yazılmış haliyle gelir (arayüz öyle saklar).
        asil = req.soru
        soru = asil
        # Bilgi bulunamayan (ret) turları geçmişten ayıkla: aksi halde yanıtsız sorunun koşulları
        # sonraki soruların yeniden yazımına sızarak zincirleme "bulunamadı" döngüsü oluşturuyor.
        gecmis = [
            {"soru": t.soru, "yanit": t.yanit}
            for t in req.gecmis
            if not (t.yanit.strip() and is_refusal(t.yanit))
        ]
        rewrite_ms = 0.0
        search_kw = dict(emb_key=eff["emb_key"], reranker_key=eff["reranker_key"], threshold=eff["threshold"],
                         top_n=eff["top_n"], birim=eff["birim"])
        search_res = None
        if not gecmis:
            yield {"event": "status", "data": {"asama": "retrieval", "mesaj": "Mevzuat belgeleri aranıyor..."}}
            search_res = await self.search.asearch(asil, **search_kw)
        if backend_name == "ollama" and (gecmis or not search_res.esik_gecti):
            yield {"event": "status", "data": {"asama": "yeniden_yazim", "mesaj": "Soru netleştiriliyor..."}}
            t0 = time.perf_counter()
            try:
                yeni = await self.ollama.rewrite(SP.yeniden_yaz_mesajlari(asil, gecmis), model=eff["ollama_model"])
                if len(yeni) >= 2:
                    soru = yeni
            except Exception:
                logger.warning("Soru yeniden yazımı başarısız; özgün soru kullanılıyor", exc_info=True)
            rewrite_ms = _ms(t0)
            if soru != asil or search_res is None:
                yield {"event": "status", "data": {"asama": "retrieval", "mesaj": "Mevzuat belgeleri aranıyor..."}}
                search_res = await self.search.asearch(soru, **search_kw)
                # Takip yeniden yazımı eski bağlamı yanlış taşıyıp skoru eşiğin altına düşürdüyse,
                # özgün soruyu tek başına dene; eşiği geçiyorsa bozulan yeniden yazımı geri al.
                if gecmis and soru != asil and not search_res.esik_gecti:
                    asil_res = await self.search.asearch(asil, **search_kw)
                    if asil_res.esik_gecti:
                        logger.info("Yeniden yazılan soru eşik altında kaldı; özgün soru kullanılıyor.")
                        soru = asil
                        search_res = asil_res
            if soru != asil:
                yield {"event": "rewrite", "data": {"soru": asil, "yeni_soru": soru, "sure_ms": rewrite_ms}}
        if search_res is None:  # geçmiş var ama dil modeli yok (mock)
            yield {"event": "status", "data": {"asama": "retrieval", "mesaj": "Mevzuat belgeleri aranıyor..."}}
            search_res = await self.search.asearch(soru, **search_kw)
        yeni_soru = soru if soru != asil else None

        tel = dict(
            retrieval_ms=search_res.retrieval_ms,
            rerank_ms=search_res.rerank_ms,
            emb_cihaz=search_res.emb_cihaz,
            reranker_cihaz=search_res.reranker_cihaz,
            prompt_surumu=eff["prompt_version"],
            yeniden_yazim_ms=rewrite_ms,
        )
        top_skor = round(search_res.top_skor, 4) if search_res.top_skor is not None else None
        ortak = dict(soru=asil, yeni_soru=yeni_soru, llm_backend=backend_name, model=model_adi)

        # 3) Bağlam: PDF ekliyse eşik kapısı yok, PDF (tamamı ya da bütçe kadar parça) + bilgi tabanından 2 chunk,
        #    reranker skoruna göre sıralı (en ilgili [1]); değilse eşik kapısı
        if att is not None:
            yield {"event": "status", "data": {"asama": "pdf", "mesaj": f"PDF eki inceleniyor ({att.dosya_adi})..."}}
            pdf_ctx = await self._attachment_context(att, soru)
            if not pdf_ctx:
                resp = ChatResponse(yanit=att.uyari or NOT_FOUND_TEXT, bulunamadi=True, esik_gecti=False,
                                    ek_pdf_adi=att.dosya_adi, sure_ms=_ms(t_start), **ortak)
                yield {"event": "done", "data": resp.model_dump()}
                return
            ctx = sorted(pdf_ctx + list(search_res.chunks[:PDF_KB_CHUNK]),
                         key=lambda x: -(x[1] if x[1] is not None else 2.0))
            sources = self._build_sources(ctx)
            esik_gecti, esik, top_skor = True, None, sources[0].skor
            tel["ek_pdf_modu"] = att.mod
        else:
            ctx = list(search_res.chunks)
            sources = self._build_sources(ctx)
            esik_gecti, esik = search_res.esik_gecti, search_res.esik

        yield {
            "event": "sources",
            "data": {
                "kaynaklar": [s.model_dump() for s in sources],
                "esik_gecti": esik_gecti,
                "top_skor": top_skor,
                "esik": esik,
                "kapsam_uyarisi": search_res.kapsam_uyarisi if att is None else None,
                "ek_pdf_adi": att.dosya_adi if att else None,
                "yeni_soru": yeni_soru,
            },
        }

        if not esik_gecti:  # eşik altı: dil modeli çağrılmadan "bulunamadı" + ilgili linkler
            suggested = await self._link_search(soru, eff["birim"])
            yanit = NOT_FOUND_TEXT
            if _OBS_PERSONAL_RE.search(asil):
                yanit = f"{yanit}\n\n{OBS_BOUNDARY_NOTE}"
            total_ms = _ms(t_start)
            resp = ChatResponse(
                yanit=yanit, bulunamadi=True, esik_gecti=False, top_skor=top_skor, esik=esik, atiflar=[],
                kaynaklar=sources, onerilen_linkler=suggested, kapsam_uyarisi=search_res.kapsam_uyarisi,
                sure_ms=total_ms, telemetri=TelemetryInfo(llm_ms=0.0, toplam_ms=total_ms, **tel), **ortak,
            )
            yield {"event": "done", "data": resp.model_dump()}
            return

        # 4) Dil modeli
        yield {"event": "status", "data": {"asama": "llm", "mesaj": "Yanıt üretiliyor..."}}
        raw_chunks = [c for c, _ in ctx]
        messages = P.build_messages(soru, raw_chunks, top_n=len(raw_chunks), surum=eff["prompt_version"])
        if att is not None:
            messages[1]["content"] += SP.BELGE_NOTU
        llm_res: Optional[LLMResult] = None
        ilk_token_ms: Optional[float] = None
        async for item in client.stream(
            messages,
            model=eff["ollama_model"],
            max_tokens=eff["max_new_tokens"],
            enable_thinking=eff["enable_thinking"],
        ):
            if item["type"] == "token":
                if ilk_token_ms is None:
                    ilk_token_ms = _ms(t_start)
                yield {"event": "token", "data": {"text": item["text"]}}
            elif item["type"] == "final":
                llm_res = item["result"]
        if llm_res is None:
            raise RuntimeError("Dil modeli akışı beklenmedik biçimde sonlandı.")

        yanit, bulunamadi, atiflar = self._postprocess_answer(llm_res.yanit, sources)
        # Linkler her soruda (yanıt akışından sonra; ilk token'ı geciktirmez): bilgi tabanında metni olmayan sayfa,
        # form ve dosyalar için. 7/11 link sorusu eşiği geçiyor; link yalnızca "bulunamadı"da verilince 1/11 doğru
        # link ulaşıyordu (deneyler/uygulama_v1). Yanıt verildiyse yalnızca skoru eşiği geçen linkler.
        suggested: list[SuggestedLink] = []
        if att is None:
            suggested = await self._link_search(soru, eff["birim"], iletisim_yedek=bulunamadi)
        if bulunamadi and _OBS_PERSONAL_RE.search(asil) and OBS_BOUNDARY_NOTE not in yanit:
            yanit = f"{yanit}\n\n{OBS_BOUNDARY_NOTE}"
        total_ms = _ms(t_start)
        ortak.update(llm_backend=llm_res.backend, model=llm_res.model)
        resp = ChatResponse(
            yanit=yanit, bulunamadi=bulunamadi, esik_gecti=True, top_skor=top_skor, esik=esik, atiflar=atiflar,
            kaynaklar=sources, onerilen_linkler=suggested,
            kapsam_uyarisi=search_res.kapsam_uyarisi if att is None else None,
            ek_pdf_adi=att.dosya_adi if att else None, sure_ms=total_ms,
            telemetri=TelemetryInfo(
                llm_ms=llm_res.sure_ms, toplam_ms=total_ms, girdi_token=llm_res.girdi_token,
                cikti_token=llm_res.cikti_token, token_sn=llm_res.token_sn, gpu_payi=llm_res.gpu_payi,
                ilk_token_ms=ilk_token_ms, **tel,
            ),
            **ortak,
        )
        yield {"event": "done", "data": resp.model_dump()}
