"""FastAPI REST ve SSE uç noktaları."""

from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
from typing import Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from app import __version__, ensure_scripts_path
from app.config import (
    OLLAMA_MODEL_CATALOG,
    RERANKER_THRESHOLDS,
    VALID_EMB_KEYS,
    VALID_RERANKER_KEYS,
    reload_settings,
)
from app.schemas import AttachmentInfo, ChatRequest, ChatResponse, DocumentResponse, HealthResponse

ensure_scripts_path()
from prompt import BIRIM  # type: ignore  # noqa: E402

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["chatbot"])


def _get_state(request: Request) -> Any:
    return request.app.state


@router.get("/health", response_model=HealthResponse)
async def get_health(request: Request) -> HealthResponse:
    st = _get_state(request)
    settings = st.settings
    search_status = st.search.status()
    ollama_ok, ollama_models = await st.pipeline.ollama.status_and_models()
    files = settings.validate_paths()

    if not all(files.values()):
        durum = "degraded"
    elif search_status.get("yukleniyor") or (settings.preload_models and not search_status.get("hazir")):
        durum = "loading"
    else:
        durum = "ok"

    effective_backend = (
        "ollama"
        if (
            settings.llm_backend == "ollama"
            or (settings.llm_backend == "auto" and ollama_ok and settings.ollama_model in ollama_models)
        )
        else "mock"
    )
    active_model = settings.ollama_model if effective_backend == "ollama" else "mock"

    return HealthResponse(
        durum=durum,  # type: ignore[arg-type]
        surum=__version__,
        yukleme_durumu=search_status,
        llm_backend=effective_backend,
        aktif_model=active_model,
        ollama_erisilebilir=ollama_ok,
        ollama_modeller=ollama_models,
        emb_key=settings.emb_key,
        reranker_key=settings.reranker_key,
        threshold=settings.effective_threshold,
        emb_cihaz=search_status.get("emb_cihaz", settings.resolve_device(settings.emb_device)),
        reranker_cihaz=search_status.get(
            "reranker_cihaz", settings.resolve_device(settings.reranker_device)
        ),
        offline_mode=settings.offline_mode,
        dosyalar=files,
    )


@router.get("/options")
async def get_options(request: Request) -> dict[str, Any]:
    st = _get_state(request)
    settings = st.settings
    ollama_ok, installed_models = await st.pipeline.ollama.status_and_models()

    return {
        "birimler": [{"key": "tumu", "label": "Tüm Birimler"}]
        + [{"key": k, "label": v} for k, v in BIRIM.items()],
        "embedding_modelleri": list(VALID_EMB_KEYS),
        "hazir_embedding_modelleri": settings.available_embedding_keys(),
        "reranker_modelleri": [*VALID_RERANKER_KEYS, "none"],
        "reranker_esikleri": RERANKER_THRESHOLDS,
        "ollama_katalog": OLLAMA_MODEL_CATALOG,
        "ollama_kurulu_modeller": installed_models,
        "ollama_erisilebilir": ollama_ok,
        "prompt_surumleri": ["v1", "v2"],
        "llm_backends": ["auto", "ollama", "mock"],
        "pdf_limitleri": {
            "max_mb": settings.pdf_max_mb,
            "direct_max_chars": settings.pdf_direct_max_chars,
            "ttl_dakika": settings.pdf_ttl_minutes,
        },
        "varsayilanlar": {
            "emb_key": settings.emb_key,
            "reranker_key": settings.reranker_key or "none",
            "threshold": settings.effective_threshold,
            "top_n": settings.top_n,
            "llm_backend": settings.llm_backend,
            "ollama_model": settings.ollama_model,
            "prompt_version": settings.prompt_version,
            "max_new_tokens": settings.max_new_tokens,
            "enable_thinking": settings.enable_thinking,
        },
    }


@router.post("/chat", response_model=ChatResponse)
async def post_chat(payload: ChatRequest, request: Request) -> ChatResponse:
    st = _get_state(request)
    try:
        return await st.pipeline.aask(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Chat isteği sırasında hata")
        raise HTTPException(status_code=500, detail=f"Yanıt üretilirken hata oluştu: {exc}") from exc


@router.post("/chat/stream")
async def post_chat_stream(payload: ChatRequest, request: Request) -> StreamingResponse:
    st = _get_state(request)

    async def event_generator():
        try:
            async for item in st.pipeline.astream(payload):
                if await request.is_disconnected():
                    break
                ev_name = item["event"]
                ev_data = json.dumps(item["data"], ensure_ascii=False)
                yield f"event: {ev_name}\ndata: {ev_data}\n\n"
        except asyncio.CancelledError:
            return
        except Exception as exc:
            logger.exception("SSE akışı sırasında hata")
            err = json.dumps({"mesaj": str(exc)}, ensure_ascii=False)
            yield f"event: error\ndata: {err}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/documents/{belge_id}", response_model=DocumentResponse)
async def get_document(belge_id: str, request: Request) -> DocumentResponse:
    st = _get_state(request)
    doc = st.docs.get_document(belge_id)
    if doc is None:
        raise HTTPException(status_code=404, detail=f"Belge bulunamadı: {belge_id}")
    return doc


@router.get("/documents/{belge_id}/raw")
async def get_document_raw(belge_id: str, request: Request) -> FileResponse:
    st = _get_state(request)
    raw_path = st.docs.get_raw_file_path(belge_id)
    if raw_path is None:
        raise HTTPException(status_code=404, detail=f"Ham belge dosyası bulunamadı: {belge_id}")

    media_type, _ = mimetypes.guess_type(str(raw_path))
    return FileResponse(
        path=str(raw_path),
        media_type=media_type or "application/octet-stream",
        filename=raw_path.name,
        content_disposition_type="inline",
    )


@router.post("/attachments/pdf", response_model=AttachmentInfo)
async def upload_pdf_attachment(request: Request, file: UploadFile = File(...)) -> AttachmentInfo:
    st = _get_state(request)
    filename = file.filename or "ek_belge.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Yalnızca PDF (.pdf) dosyaları yüklenebilir.")
    raw = await file.read()
    try:
        return await st.attachments.add_pdf(raw, filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("PDF ayrıştırma hatası (%s)", filename)
        raise HTTPException(status_code=400, detail=f"PDF okunamadı: {exc}") from exc


@router.delete("/attachments/{attachment_id}")
async def delete_pdf_attachment(attachment_id: str, request: Request) -> dict[str, bool]:
    st = _get_state(request)
    return {"silindi": st.attachments.delete(attachment_id)}


@router.post("/reload")
async def post_reload(request: Request) -> dict[str, Any]:
    st = _get_state(request)
    new_settings = reload_settings()
    st.settings = new_settings
    st.search.settings = new_settings
    st.pipeline.settings = new_settings
    st.pipeline.ollama.settings = new_settings
    st.pipeline.ollama.base_url = new_settings.ollama_base_url
    st.attachments.settings = new_settings
    return {"durum": "yenilendi", "ozet": new_settings.summary_dict()}
