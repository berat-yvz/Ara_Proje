"""FastAPI uygulama fabrikası, iki aşamalı bloklamayan yaşam döngüsü ve statik arayüz sunumu."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import __version__, ensure_scripts_path
from app.api.routes import router as api_router
from app.config import Settings, get_settings
from app.services.links import DocumentStore, LinkRouter
from app.services.pipeline import AttachmentStore, RAGPipeline
from app.services.search import SearchService

logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parent.parent / "ui" / "static"


def create_app(
    settings: Optional[Settings] = None,
    *,
    preload: Optional[bool] = None,
) -> FastAPI:
    ensure_scripts_path()
    cfg = settings or get_settings()
    do_preload = cfg.preload_models if preload is None else preload

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        # Aşama 1: Hafif veri indeksleri hemen belleğe alınır
        cfg.apply_offline_env()
        doc_store = DocumentStore(cfg.veriseti_dir, cfg.belgeler_path, cfg.chunks_path)
        link_router = LinkRouter(cfg.links_path)
        attachment_store = AttachmentStore(cfg)
        search_service = SearchService(cfg, chunks=doc_store.chunks)
        pipeline = RAGPipeline(cfg, search_service, link_router, doc_store, attachment_store)

        application.state.settings = cfg
        application.state.docs = doc_store
        application.state.links = link_router
        application.state.attachments = attachment_store
        application.state.search = search_service
        application.state.pipeline = pipeline

        # Aşama 2: Ağır embedding + reranker modelleri arka planda (event loop'u bloklamadan) yüklenir
        warmup_task: Optional[asyncio.Task] = None
        if do_preload:
            async def _run_warmup():
                try:
                    await search_service.awarmup()
                    logger.info("Arka plan model ön yüklemesi tamamlandı.")
                except Exception as exc:
                    logger.warning("Model ön yüklemesi tamamlanamadı: %s", exc)
                # Dil modeli ısınması: reranker GPU'ya yüklendikten sonra kısa bir çağrı. Model önceden yüklüyse
                # Windows belleğinin bir kısmını sistem belleğine taşıyabiliyor; ilk soruda prompt işleme
                # 4 token/sn'ye düşüp ~1 dk sürdü (sonraki çağrılar ~2.800 token/sn).
                if cfg.llm_backend != "mock":
                    try:
                        backend, client = await pipeline.resolve_llm()
                        if backend == "ollama":
                            await client.generate([{"role": "user", "content": "Merhaba"}], max_tokens=1)
                            logger.info("Dil modeli ısındı (%s).", cfg.ollama_model)
                    except Exception as exc:
                        logger.warning("Dil modeli ısınması başarısız: %s", exc)

            warmup_task = asyncio.create_task(_run_warmup())

        yield

        if warmup_task is not None and not warmup_task.done():
            warmup_task.cancel()

    application = FastAPI(
        title="YTÜ Öğrenci İşleri RAG Chatbot API",
        version=__version__,
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(api_router)

    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @application.get("/logo.png", include_in_schema=False)
    async def serve_root_logo():
        logo_file = STATIC_DIR / "logo.png"
        if logo_file.is_file():
            return FileResponse(str(logo_file), media_type="image/png")
        return JSONResponse({"detail": "Logo bulunamadı"}, status_code=404)

    @application.get("/", include_in_schema=False)
    async def serve_index():
        index_file = STATIC_DIR / "index.html"
        if index_file.is_file():
            return FileResponse(str(index_file), media_type="text/html")
        return JSONResponse({"mesaj": "YTÜ Öğrenci İşleri RAG API çalışıyor.", "docs": "/docs"})

    return application


app = create_app()
