"""Tek komutla uygulama başlatıcı (`python -m app`) ve ortam doğrulayıcı (`--check`)."""

from __future__ import annotations

import argparse
import json
import sys

import httpx

from app import ensure_scripts_path
from app.config import get_settings


def _check_ollama(base_url: str) -> tuple[bool, list[str]]:
    try:
        resp = httpx.get(f"{base_url}/api/tags", timeout=3.0)
        resp.raise_for_status()
        models = [m.get("name", "") for m in resp.json().get("models", []) if m.get("name")]
        return True, models
    except Exception:
        return False, []


def run_check() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ensure_scripts_path()
    settings = get_settings()
    summary = settings.summary_dict()
    ollama_ok, ollama_models = _check_ollama(settings.ollama_base_url)
    summary["ollama_erisilebilir"] = ollama_ok
    summary["ollama_modeller"] = ollama_models
    summary["hazir_embedding_modelleri"] = settings.available_embedding_keys()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    files_ok = all(summary["dosyalar"].values())
    return 0 if files_ok else 1


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m app",
        description="YTÜ Öğrenci İşleri RAG Chatbot sunucusu",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Veri dosyaları, donanım cihazları ve Ollama erişimini kontrol edip çıkar.",
    )
    parser.add_argument("--host", default=None, help="Sunucu adresi (varsayılan .env API_HOST)")
    parser.add_argument("--port", type=int, default=None, help="Sunucu portu (varsayılan .env API_PORT)")
    parser.add_argument("--reload", action="store_true", help="Geliştirme için otomatik yeniden yükleme")
    args = parser.parse_args()

    if args.check:
        raise SystemExit(run_check())

    ensure_scripts_path()
    settings = get_settings()
    import uvicorn

    uvicorn.run(
        "app.api.main:app",
        host=args.host or settings.api_host,
        port=args.port or settings.api_port,
        reload=args.reload,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
