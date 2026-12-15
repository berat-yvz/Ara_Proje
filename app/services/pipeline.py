"""Uçtan uca RAG hattı (`RAGPipeline`) ve isteğe bağlı geçici PDF eki deposu (`AttachmentStore`)."""

from __future__ import annotations

import io
import logging
import re
import time
import uuid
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
from app.services.links import DocumentStore, LinkRouter
from app.services.llm import LLMResult, MockClient, OllamaClient
from app.services.search import SearchService

ensure_scripts_path()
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
    mod: str  # "direct" | "rerank"
    tam_metin: str
    parcalar: list[_PdfChunk]
    created_at: float = field(default_factory=time.time)
    uyari: Optional[str] = None


def _split_pdf_pages(pages: list[tuple[int, str]], chunk_size: int = 1500, overlap: int = 200) -> list[_PdfChunk]:
    chunks: list[_PdfChunk] = []
    for page_no, text in pages:
        cleaned = text.strip()
        if not cleaned:
            continue
        if len(cleaned) <= chunk_size:
            chunks.append(_PdfChunk(sayfa=page_no, metin=cleaned))
            continue
        start = 0
        while start < len(cleaned):
            end = min(len(cleaned), start + chunk_size)
            piece = cleaned[start:end].strip()
            if piece:
                chunks.append(_PdfChunk(sayfa=page_no, metin=piece))
            if end >= len(cleaned):
                break
            start = max(end - overlap, start + 1)
    return chunks


def _extract_pdf_sync(raw_bytes: bytes, filename: str, direct_max_chars: int) -> _PdfAttachment:
    import pdfplumber

    pages: list[tuple[int, str]] = []
    with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
        page_count = len(pdf.pages)
        for i, page in enumerate(pdf.pages, start=1):
            parts: list[str] = []
            txt = (page.extract_text() or "").strip()
            if txt:
                parts.append(txt)
            tables = page.extract_tables() or []
            for tbl in tables:
                rows = [
                    " | ".join((cell or "").strip() for cell in row)
                    for row in tbl
                    if any((cell or "").strip() for cell in row)
                ]
                if rows:
                    parts.append("\n".join(rows))
            page_text = "\n\n".join(parts).strip()
            if page_text:
                pages.append((i, page_text))

    full_text = "\n\n".join(f"[Sayfa {p}]\n{t}" for p, t in pages)
    char_count = len(full_text)
    uyari = None
    if char_count < 50:
        uyari = (
            "Bu PDF'ten metin çıkarılamadı (taranmış/görsel PDF olabilir). "
            "Lütfen metin seçilebilir bir PDF yükleyin."
        )

    mod = "direct" if char_count <= direct_max_chars else "rerank"
    parcalar = _split_pdf_pages(pages) if mod == "rerank" else [_PdfChunk(sayfa=p, metin=t) for p, t in pages]

    return _PdfAttachment(
        attachment_id=uuid.uuid4().hex[:12],
        dosya_adi=filename,
        sayfa_sayisi=page_count,
        karakter_sayisi=char_count,
        mod=mod,
        tam_metin=full_text,
        parcalar=parcalar,
        uyari=uyari,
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

        att = await run_in_threadpool(
            _extract_pdf_sync, raw_bytes, filename, self.settings.pdf_direct_max_chars
        )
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
        return self._items.get(attachment_id)

    def delete(self, attachment_id: str) -> bool:
        return self._items.pop(attachment_id, None) is not None


# ------------------------------------------------------------------ RAG Pipeline

class RAGPipeline:
    """Erişim -> Eşik/Red Kapısı -> Ollama/Mock LLM -> Atıf & Link Yönlendirme hattı."""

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
        ollama_ok, models = await self.ollama.status_and_models()
        target_model = requested_model or self.settings.ollama_model
        if ollama_ok and models and (not target_model or target_model in models):
            return "ollama", self.ollama
        return "mock", self.mock

    def _build_sources(
        self,
        pairs: list[tuple[dict[str, Any], float]],
        cited_indices: Optional[list[int]] = None,
    ) -> list[SourceItem]:
        cited_set = set(cited_indices or [])
        items: list[SourceItem] = []
        for idx, (chunk, score) in enumerate(pairs, start=1):
            bid = chunk.get("belge_id", "")
            birim = chunk.get("birim", "")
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
                    birim_adi=P.BIRIM.get(birim, birim),
                    baslik=chunk.get("baslik", bid),
                    bolum=chunk.get("bolum"),
                    madde=chunk.get("madde"),
                    url=chunk.get("kaynak_url") or chunk.get("sayfa_url"),
                    yerel_dosya=self.docs.get_local_file_rel(bid),
                    skor=round(float(score), 4),
                    atif_yapildi=(idx in cited_set),
                    snippet=snippet,
                    metin=raw_text,
                )
            )
        return items

    async def _prepare_attachment_context(
        self,
        att: _PdfAttachment,
        soru: str,
        top_n: int,
    ) -> tuple[list[dict[str, Any]], list[SourceItem]]:
        """Geçici PDF ekini prompt.build_messages formatında chunk listesine çevirir."""
        if att.karakter_sayisi < 50:
            return [], []

        if att.mod == "direct":
            chunk = {
                "chunk_id": f"pdf-{att.attachment_id}#full",
                "belge_id": f"pdf-{att.attachment_id}",
                "birim": "ek_pdf",
                "baslik": f"Ek PDF: {att.dosya_adi}",
                "bolum": f"Tam Metin ({att.sayfa_sayisi} sayfa)",
                "madde": None,
                "metin": att.tam_metin,
            }
            src = SourceItem(
                sira=1,
                chunk_id=chunk["chunk_id"],
                belge_id=chunk["belge_id"],
                birim="ek_pdf",
                birim_adi="Sohbet PDF Eki",
                baslik=att.dosya_adi,
                bolum=f"1–{att.sayfa_sayisi}. sayfalar",
                skor=1.0,
                snippet=" ".join(att.tam_metin.split())[:220],
                metin=att.tam_metin,
            )
            return [chunk], [src]

        # Uzun PDF: BM25 + aktif GPU reranker ile en ilgili parçaları seç
        texts = [p.metin for p in att.parcalar]
        ranked = await self.search.arerank_texts(soru, texts, top_n=top_n)
        chunks: list[dict[str, Any]] = []
        sources: list[SourceItem] = []
        for sira, (idx, score) in enumerate(ranked, start=1):
            pc = att.parcalar[idx]
            c = {
                "chunk_id": f"pdf-{att.attachment_id}#{idx:03d}",
                "belge_id": f"pdf-{att.attachment_id}",
                "birim": "ek_pdf",
                "baslik": f"Ek PDF: {att.dosya_adi}",
                "bolum": f"Sayfa {pc.sayfa}",
                "madde": None,
                "metin": pc.metin,
            }
            chunks.append(c)
            sources.append(
                SourceItem(
                    sira=sira,
                    chunk_id=c["chunk_id"],
                    belge_id=c["belge_id"],
                    birim="ek_pdf",
                    birim_adi="Sohbet PDF Eki",
                    baslik=att.dosya_adi,
                    bolum=f"Sayfa {pc.sayfa}",
                    skor=round(float(score), 4),
                    snippet=" ".join(pc.metin.split())[:220],
                    metin=pc.metin,
                )
            )
        return chunks, sources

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
        # settings.threshold (0.83) ezmek yerine yeni reranker'ın kalibre eşiği (None -> SearchService default) kullanılır.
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

    def _postprocess_answer(
        self,
        soru: str,
        raw_answer: str,
        sources: list[SourceItem],
        birim: Optional[str],
        is_attachment_mode: bool,
    ) -> tuple[str, bool, list[int], list[SuggestedLink]]:
        cleaned, cited = clean_invalid_citations(raw_answer, len(sources))
        for src in sources:
            src.atif_yapildi = src.sira in cited

        refused = is_refusal(cleaned) or not cleaned
        if not cleaned:
            cleaned = NOT_FOUND_TEXT

        suggested: list[SuggestedLink] = []
        if refused and not is_attachment_mode:
            suggested = self.links.search(soru, top_k=self.settings.link_top_k, birim=birim)

        if refused and _OBS_PERSONAL_RE.search(soru) and OBS_BOUNDARY_NOTE not in cleaned:
            cleaned = f"{cleaned}\n\n{OBS_BOUNDARY_NOTE}"

        return cleaned, refused, cited, suggested

    async def aask(self, req: ChatRequest) -> ChatResponse:
        t_start = time.perf_counter()
        eff = self._effective_options(req)

        # Opsiyonel geçici PDF eki modu
        if req.attachment_id:
            att = self.attachments.get(req.attachment_id)
            if att is None:
                raise ValueError("Belirtilen PDF eki bulunamadı veya süresi doldu. Lütfen tekrar yükleyin.")

            chunks, sources = await self._prepare_attachment_context(att, req.soru, eff["top_n"])
            backend_name, client = await self.resolve_llm(eff["llm_backend"], eff["ollama_model"])
            if not chunks:
                total_ms = round((time.perf_counter() - t_start) * 1000.0, 1)
                return ChatResponse(
                    soru=req.soru,
                    yanit=att.uyari or NOT_FOUND_TEXT,
                    bulunamadi=True,
                    esik_gecti=False,
                    top_skor=None,
                    esik=None,
                    ek_pdf_adi=att.dosya_adi,
                    llm_backend=backend_name,
                    model=eff["ollama_model"] if backend_name == "ollama" else "mock",
                    sure_ms=total_ms,
                )

            messages = P.build_messages(req.soru, chunks, top_n=len(chunks), surum=eff["prompt_version"])
            llm_res: LLMResult = await client.generate(
                messages,
                model=eff["ollama_model"],
                max_tokens=eff["max_new_tokens"],
                enable_thinking=eff["enable_thinking"],
            )
            yanit, bulunamadi, atiflar, suggested = self._postprocess_answer(
                req.soru, llm_res.yanit, sources, eff["birim"], is_attachment_mode=True
            )
            total_ms = round((time.perf_counter() - t_start) * 1000.0, 1)
            return ChatResponse(
                soru=req.soru,
                yanit=yanit,
                bulunamadi=bulunamadi,
                esik_gecti=True,
                top_skor=sources[0].skor if sources else None,
                esik=None,
                atiflar=atiflar,
                kaynaklar=sources,
                onerilen_linkler=suggested,
                ek_pdf_adi=att.dosya_adi,
                llm_backend=llm_res.backend,
                model=llm_res.model,
                sure_ms=total_ms,
                telemetri=TelemetryInfo(
                    llm_ms=llm_res.sure_ms,
                    toplam_ms=total_ms,
                    girdi_token=llm_res.girdi_token,
                    cikti_token=llm_res.cikti_token,
                    token_sn=llm_res.token_sn,
                    gpu_payi=llm_res.gpu_payi,
                    prompt_surumu=eff["prompt_version"],
                    ek_pdf_modu=att.mod,  # type: ignore[arg-type]
                ),
            )

        # Standart YTÜ mevzuat RAG akışı
        search_res = await self.search.asearch(
            req.soru,
            emb_key=eff["emb_key"],
            reranker_key=eff["reranker_key"],
            threshold=eff["threshold"],
            top_n=eff["top_n"],
            birim=eff["birim"],
        )
        sources = self._build_sources(search_res.chunks)
        backend_name, client = await self.resolve_llm(eff["llm_backend"], eff["ollama_model"])

        # Aşama 1: Eşik altı -> LLM çağrısı yapmadan hızlı yönlendirme
        if not search_res.esik_gecti:
            suggested = self.links.search(req.soru, top_k=self.settings.link_top_k, birim=eff["birim"])
            yanit = NOT_FOUND_TEXT
            if _OBS_PERSONAL_RE.search(req.soru):
                yanit = f"{yanit}\n\n{OBS_BOUNDARY_NOTE}"
            total_ms = round((time.perf_counter() - t_start) * 1000.0, 1)
            return ChatResponse(
                soru=req.soru,
                yanit=yanit,
                bulunamadi=True,
                esik_gecti=False,
                top_skor=round(search_res.top_skor, 4) if search_res.top_skor is not None else None,
                esik=search_res.esik,
                atiflar=[],
                kaynaklar=sources,
                onerilen_linkler=suggested,
                kapsam_uyarisi=search_res.kapsam_uyarisi,
                llm_backend=backend_name,
                model=eff["ollama_model"] if backend_name == "ollama" else "mock",
                sure_ms=total_ms,
                telemetri=TelemetryInfo(
                    retrieval_ms=search_res.retrieval_ms,
                    rerank_ms=search_res.rerank_ms,
                    llm_ms=0.0,
                    toplam_ms=total_ms,
                    emb_cihaz=search_res.emb_cihaz,
                    reranker_cihaz=search_res.reranker_cihaz,
                    prompt_surumu=eff["prompt_version"],
                ),
            )

        # Aşama 2: Eşik geçti -> LLM yanıt üretimi + red kontrolü
        raw_chunks = [c for c, _ in search_res.chunks]
        messages = P.build_messages(req.soru, raw_chunks, top_n=len(raw_chunks), surum=eff["prompt_version"])
        llm_res = await client.generate(
            messages,
            model=eff["ollama_model"],
            max_tokens=eff["max_new_tokens"],
            enable_thinking=eff["enable_thinking"],
        )
        yanit, bulunamadi, atiflar, suggested = self._postprocess_answer(
            req.soru, llm_res.yanit, sources, eff["birim"], is_attachment_mode=False
        )
        total_ms = round((time.perf_counter() - t_start) * 1000.0, 1)
        return ChatResponse(
            soru=req.soru,
            yanit=yanit,
            bulunamadi=bulunamadi,
            esik_gecti=True,
            top_skor=round(search_res.top_skor, 4) if search_res.top_skor is not None else None,
            esik=search_res.esik,
            atiflar=atiflar,
            kaynaklar=sources,
            onerilen_linkler=suggested,
            kapsam_uyarisi=search_res.kapsam_uyarisi,
            llm_backend=llm_res.backend,
            model=llm_res.model,
            sure_ms=total_ms,
            telemetri=TelemetryInfo(
                retrieval_ms=search_res.retrieval_ms,
                rerank_ms=search_res.rerank_ms,
                llm_ms=llm_res.sure_ms,
                toplam_ms=total_ms,
                girdi_token=llm_res.girdi_token,
                cikti_token=llm_res.cikti_token,
                token_sn=llm_res.token_sn,
                emb_cihaz=search_res.emb_cihaz,
                reranker_cihaz=search_res.reranker_cihaz,
                gpu_payi=llm_res.gpu_payi,
                prompt_surumu=eff["prompt_version"],
            ),
        )

    async def astream(self, req: ChatRequest) -> AsyncIterator[dict[str, Any]]:
        """SSE akışı için sırasıyla `status`, `sources`, `token` ve `done` olayları üretir."""
        t_start = time.perf_counter()
        eff = self._effective_options(req)

        # Opsiyonel PDF eki akışı
        if req.attachment_id:
            att = self.attachments.get(req.attachment_id)
            if att is None:
                yield {"event": "error", "data": {"mesaj": "PDF eki bulunamadı veya süresi doldu."}}
                return

            yield {"event": "status", "data": {"asama": "pdf", "mesaj": f"PDF eki inceleniyor ({att.dosya_adi})..."}}
            chunks, sources = await self._prepare_attachment_context(att, req.soru, eff["top_n"])
            backend_name, client = await self.resolve_llm(eff["llm_backend"], eff["ollama_model"])

            if not chunks:
                total_ms = round((time.perf_counter() - t_start) * 1000.0, 1)
                resp = ChatResponse(
                    soru=req.soru,
                    yanit=att.uyari or NOT_FOUND_TEXT,
                    bulunamadi=True,
                    esik_gecti=False,
                    ek_pdf_adi=att.dosya_adi,
                    llm_backend=backend_name,
                    model=eff["ollama_model"] if backend_name == "ollama" else "mock",
                    sure_ms=total_ms,
                )
                yield {"event": "done", "data": resp.model_dump()}
                return

            yield {
                "event": "sources",
                "data": {
                    "kaynaklar": [s.model_dump() for s in sources],
                    "esik_gecti": True,
                    "top_skor": sources[0].skor if sources else None,
                    "esik": None,
                    "ek_pdf_adi": att.dosya_adi,
                },
            }
            yield {"event": "status", "data": {"asama": "llm", "mesaj": "Yanıt üretiliyor..."}}

            messages = P.build_messages(req.soru, chunks, top_n=len(chunks), surum=eff["prompt_version"])
            llm_res: Optional[LLMResult] = None
            async for item in client.stream(
                messages,
                model=eff["ollama_model"],
                max_tokens=eff["max_new_tokens"],
                enable_thinking=eff["enable_thinking"],
            ):
                if item["type"] == "token":
                    yield {"event": "token", "data": {"text": item["text"]}}
                elif item["type"] == "final":
                    llm_res = item["result"]

            if llm_res is None:
                raise RuntimeError("Dil modeli akışı beklenmedik biçimde sonlandı.")
            yanit, bulunamadi, atiflar, suggested = self._postprocess_answer(
                req.soru, llm_res.yanit, sources, eff["birim"], is_attachment_mode=True
            )
            total_ms = round((time.perf_counter() - t_start) * 1000.0, 1)
            resp = ChatResponse(
                soru=req.soru,
                yanit=yanit,
                bulunamadi=bulunamadi,
                esik_gecti=True,
                top_skor=sources[0].skor if sources else None,
                esik=None,
                atiflar=atiflar,
                kaynaklar=sources,
                onerilen_linkler=suggested,
                ek_pdf_adi=att.dosya_adi,
                llm_backend=llm_res.backend,
                model=llm_res.model,
                sure_ms=total_ms,
                telemetri=TelemetryInfo(
                    llm_ms=llm_res.sure_ms,
                    toplam_ms=total_ms,
                    girdi_token=llm_res.girdi_token,
                    cikti_token=llm_res.cikti_token,
                    token_sn=llm_res.token_sn,
                    gpu_payi=llm_res.gpu_payi,
                    prompt_surumu=eff["prompt_version"],
                    ek_pdf_modu=att.mod,  # type: ignore[arg-type]
                ),
            )
            yield {"event": "done", "data": resp.model_dump()}
            return

        # Standart mevzuat RAG akışı
        yield {"event": "status", "data": {"asama": "retrieval", "mesaj": "Mevzuat belgeleri aranıyor..."}}
        search_res = await self.search.asearch(
            req.soru,
            emb_key=eff["emb_key"],
            reranker_key=eff["reranker_key"],
            threshold=eff["threshold"],
            top_n=eff["top_n"],
            birim=eff["birim"],
        )
        sources = self._build_sources(search_res.chunks)
        backend_name, client = await self.resolve_llm(eff["llm_backend"], eff["ollama_model"])

        yield {
            "event": "sources",
            "data": {
                "kaynaklar": [s.model_dump() for s in sources],
                "esik_gecti": search_res.esik_gecti,
                "top_skor": round(search_res.top_skor, 4) if search_res.top_skor is not None else None,
                "esik": search_res.esik,
                "kapsam_uyarisi": search_res.kapsam_uyarisi,
            },
        }

        if not search_res.esik_gecti:
            suggested = self.links.search(req.soru, top_k=self.settings.link_top_k, birim=eff["birim"])
            yanit = NOT_FOUND_TEXT
            if _OBS_PERSONAL_RE.search(req.soru):
                yanit = f"{yanit}\n\n{OBS_BOUNDARY_NOTE}"
            total_ms = round((time.perf_counter() - t_start) * 1000.0, 1)
            resp = ChatResponse(
                soru=req.soru,
                yanit=yanit,
                bulunamadi=True,
                esik_gecti=False,
                top_skor=round(search_res.top_skor, 4) if search_res.top_skor is not None else None,
                esik=search_res.esik,
                atiflar=[],
                kaynaklar=sources,
                onerilen_linkler=suggested,
                kapsam_uyarisi=search_res.kapsam_uyarisi,
                llm_backend=backend_name,
                model=eff["ollama_model"] if backend_name == "ollama" else "mock",
                sure_ms=total_ms,
                telemetri=TelemetryInfo(
                    retrieval_ms=search_res.retrieval_ms,
                    rerank_ms=search_res.rerank_ms,
                    llm_ms=0.0,
                    toplam_ms=total_ms,
                    emb_cihaz=search_res.emb_cihaz,
                    reranker_cihaz=search_res.reranker_cihaz,
                    prompt_surumu=eff["prompt_version"],
                ),
            )
            yield {"event": "done", "data": resp.model_dump()}
            return

        yield {"event": "status", "data": {"asama": "llm", "mesaj": "Yanıt üretiliyor..."}}
        raw_chunks = [c for c, _ in search_res.chunks]
        messages = P.build_messages(req.soru, raw_chunks, top_n=len(raw_chunks), surum=eff["prompt_version"])
        llm_res = None
        async for item in client.stream(
            messages,
            model=eff["ollama_model"],
            max_tokens=eff["max_new_tokens"],
            enable_thinking=eff["enable_thinking"],
        ):
            if item["type"] == "token":
                yield {"event": "token", "data": {"text": item["text"]}}
            elif item["type"] == "final":
                llm_res = item["result"]

        if llm_res is None:
            raise RuntimeError("Dil modeli akışı beklenmedik biçimde sonlandı.")
        yanit, bulunamadi, atiflar, suggested = self._postprocess_answer(
            req.soru, llm_res.yanit, sources, eff["birim"], is_attachment_mode=False
        )
        total_ms = round((time.perf_counter() - t_start) * 1000.0, 1)
        resp = ChatResponse(
            soru=req.soru,
            yanit=yanit,
            bulunamadi=bulunamadi,
            esik_gecti=True,
            top_skor=round(search_res.top_skor, 4) if search_res.top_skor is not None else None,
            esik=search_res.esik,
            atiflar=atiflar,
            kaynaklar=sources,
            onerilen_linkler=suggested,
            kapsam_uyarisi=search_res.kapsam_uyarisi,
            llm_backend=llm_res.backend,
            model=llm_res.model,
            sure_ms=total_ms,
            telemetri=TelemetryInfo(
                retrieval_ms=search_res.retrieval_ms,
                rerank_ms=search_res.rerank_ms,
                llm_ms=llm_res.sure_ms,
                toplam_ms=total_ms,
                girdi_token=llm_res.girdi_token,
                cikti_token=llm_res.cikti_token,
                token_sn=llm_res.token_sn,
                emb_cihaz=search_res.emb_cihaz,
                reranker_cihaz=search_res.reranker_cihaz,
                gpu_payi=llm_res.gpu_payi,
                prompt_surumu=eff["prompt_version"],
            ),
        )
        yield {"event": "done", "data": resp.model_dump()}
