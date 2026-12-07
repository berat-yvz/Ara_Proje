"""Merkezi uygulama yapılandırması (Pydantic v2 + .env).

Öncelik sırası: `overrides` > `os.environ` > `.env` > model varsayılanları.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Mapping, Optional

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

from app import REPO_ROOT, ensure_scripts_path

logger = logging.getLogger(__name__)

# scripts/embed.py ve scripts/retrieval.py ile birebir uyumlu model anahtarları
VALID_EMB_KEYS: tuple[str, ...] = (
    "bge-m3",
    "e5-instruct",
    "gemma2",
    "qwen3-0.6b",
    "cosmos-tr",
)
VALID_RERANKER_KEYS: tuple[str, ...] = (
    "bge-v2-m3",
    "qwen3-0.6b",
    "cosmos-tr",
)

LLMBackend = Literal["mock", "ollama", "openai_compat", "hf_local"]
DevicePref = Literal["auto", "cpu", "cuda"]
HFPrecision = Literal["full", "8bit", "4bit"]

DEFAULT_CORS_ORIGINS: list[str] = [
    "http://localhost:7860",
    "http://127.0.0.1:7860",
    "http://localhost:8501",
]


def _normalize_optional_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned == "" or cleaned.lower() in {"none", "null", "false"}:
            return None
        return cleaned
    return str(value)


class Settings(BaseModel):
    """Uygulama genelindeki tüm erişim, LLM, yönlendirme ve sunucu ayarları."""

    model_config = ConfigDict(extra="ignore")

    # Dizin ve veri dosya yolları
    repo_root: Path = Field(default=REPO_ROOT)
    veriseti_dir: Optional[Path] = Field(default=None)
    chunks_path: Optional[Path] = Field(default=None)
    links_path: Optional[Path] = Field(default=None)
    embeddings_dir: Optional[Path] = Field(default=None)

    # Erişim, reranker ve karar eşiği
    emb_key: str = Field(default="bge-m3")
    reranker_key: Optional[str] = Field(default="bge-v2-m3")
    threshold: float = Field(default=0.83, ge=-50.0, le=50.0)
    top_k: int = Field(default=20, ge=1, le=200)
    top_n: int = Field(default=5, ge=1)
    retrieval_device: DevicePref = Field(default="auto")
    link_top_k: int = Field(default=3, ge=1, le=10)

    # Dil modeli (LLM) sağlayıcıları
    llm_backend: LLMBackend = Field(default="mock")
    llm_device: DevicePref = Field(default="auto")
    max_new_tokens: int = Field(default=400, ge=32, le=2048)

    ollama_base_url: str = Field(default="http://localhost:11434")
    ollama_model: str = Field(default="qwen3:4b")

    openai_base_url: str = Field(default="http://localhost:8001/v1")
    openai_api_key: SecretStr = Field(default=SecretStr(""))
    openai_model: str = Field(default="Qwen/Qwen3.5-9B")

    hf_model_id: str = Field(default="Qwen/Qwen3.5-4B")
    hf_precision: HFPrecision = Field(default="4bit")
    hf_adapter_path: Optional[Path] = Field(default=None)

    # API ve arayüz sunucu ayarları
    app_env: Literal["development", "production", "test"] = Field(default="development")
    api_host: str = Field(default="127.0.0.1")
    api_port: int = Field(default=8000, ge=1, le=65535)
    ui_port: int = Field(default=7860, ge=1, le=65535)
    cors_origins: list[str] = Field(default_factory=lambda: list(DEFAULT_CORS_ORIGINS))
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(default="INFO")

    @field_validator("emb_key")
    @classmethod
    def _validate_emb_key(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned not in VALID_EMB_KEYS:
            raise ValueError(
                f"Geçersiz EMB_KEY: {value!r}. Desteklenen değerler: {', '.join(VALID_EMB_KEYS)}"
            )
        return cleaned

    @field_validator("reranker_key", mode="before")
    @classmethod
    def _validate_reranker_key(cls, value: Any) -> Optional[str]:
        cleaned = _normalize_optional_str(value)
        if cleaned is None:
            return None
        if cleaned not in VALID_RERANKER_KEYS:
            raise ValueError(
                f"Geçersiz RERANKER_KEY: {value!r}. Desteklenen değerler: "
                f"{', '.join(VALID_RERANKER_KEYS)} veya 'none'"
            )
        return cleaned

    @field_validator("retrieval_device", "llm_device", mode="before")
    @classmethod
    def _normalize_device(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("llm_backend", "hf_precision", "app_env", mode="before")
    @classmethod
    def _normalize_lower_enum(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("ollama_base_url", "openai_base_url", mode="before")
    @classmethod
    def _strip_trailing_slash(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().rstrip("/")
        return value

    @field_validator("hf_adapter_path", mode="before")
    @classmethod
    def _normalize_adapter_path(cls, value: Any) -> Optional[Path]:
        cleaned = _normalize_optional_str(value)
        if cleaned is None:
            return None
        return Path(cleaned)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> list[str]:
        if value is None:
            return list(DEFAULT_CORS_ORIGINS)
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return list(DEFAULT_CORS_ORIGINS)
            if raw == "*":
                return ["*"]
            if raw.startswith("["):
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in raw.split(",") if item.strip()]
        if isinstance(value, (list, tuple, set)):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError(f"CORS_ORIGINS ayrıştırılamadı: {value!r}")

    @model_validator(mode="after")
    def _populate_derived_paths_and_check_bounds(self) -> "Settings":
        if self.veriseti_dir is None:
            self.veriseti_dir = self.repo_root / "veriseti"
        if self.chunks_path is None:
            self.chunks_path = self.veriseti_dir / "islenmis" / "chunks.jsonl"
        if self.links_path is None:
            self.links_path = self.veriseti_dir / "linkler.json"
        if self.embeddings_dir is None:
            self.embeddings_dir = self.veriseti_dir / "islenmis" / "embeddings"

        if self.top_n > self.top_k:
            raise ValueError(
                f"TOP_N ({self.top_n}), TOP_K ({self.top_k}) değerinden büyük olamaz."
            )
        return self

    @property
    def embedding_matrix_path(self) -> Path:
        return self.embeddings_dir / f"{self.emb_key}.npy"

    @property
    def embedding_meta_path(self) -> Path:
        return self.embeddings_dir / f"{self.emb_key}.json"

    @property
    def active_model_name(self) -> str:
        if self.llm_backend == "mock":
            return "mock"
        if self.llm_backend == "ollama":
            return self.ollama_model
        if self.llm_backend == "openai_compat":
            return self.openai_model
        return f"{self.hf_model_id} ({self.hf_precision})"

    @staticmethod
    def resolve_device(pref: DevicePref) -> str:
        """İstenen cihazı gerçek PyTorch CUDA durumuna göre güvenli biçimde çözümler."""
        if pref == "cpu":
            return "cpu"
        cuda_available = False
        try:
            import torch

            cuda_available = bool(torch.cuda.is_available())
        except Exception as exc:
            logger.warning("PyTorch CUDA kontrolü başarısız (%s); 'cpu' kullanılacak.", exc)

        if cuda_available:
            return "cuda"
        if pref == "cuda":
            logger.warning(
                "Cihaz tercihi 'cuda' ancak sistemde CUDA GPU bulunamadı; güvenli biçimde 'cpu'ya düşülüyor."
            )
        return "cpu"

    def validate_paths(self) -> dict[str, bool]:
        """Temel veri ve indeks dosyalarının varlığını kontrol eder."""
        status = {
            "chunks_path": self.chunks_path.is_file(),
            "links_path": self.links_path.is_file(),
            "embedding_matrix_path": self.embedding_matrix_path.is_file(),
            "embedding_meta_path": self.embedding_meta_path.is_file(),
        }
        if self.hf_adapter_path is not None:
            status["hf_adapter_path"] = self.hf_adapter_path.exists()
        return status

    def summary_dict(self) -> dict[str, Any]:
        """Gizli anahtarları maskeleyerek yapılandırma özetini sözlük olarak döner."""
        api_key_raw = self.openai_api_key.get_secret_value()
        return {
            "app_env": self.app_env,
            "emb_key": self.emb_key,
            "reranker_key": self.reranker_key,
            "threshold": self.threshold,
            "top_k": self.top_k,
            "top_n": self.top_n,
            "link_top_k": self.link_top_k,
            "retrieval_device": self.retrieval_device,
            "resolved_retrieval_device": self.resolve_device(self.retrieval_device),
            "llm_backend": self.llm_backend,
            "active_model": self.active_model_name,
            "llm_device": self.llm_device,
            "resolved_llm_device": self.resolve_device(self.llm_device),
            "max_new_tokens": self.max_new_tokens,
            "ollama_base_url": self.ollama_base_url,
            "openai_base_url": self.openai_base_url,
            "openai_api_key": "***" if api_key_raw else "",
            "hf_model_id": self.hf_model_id,
            "hf_precision": self.hf_precision,
            "hf_adapter_path": str(self.hf_adapter_path) if self.hf_adapter_path else None,
            "api_host": self.api_host,
            "api_port": self.api_port,
            "ui_port": self.ui_port,
            "cors_origins": self.cors_origins,
            "log_level": self.log_level,
            "dosyalar": self.validate_paths(),
        }

    @classmethod
    def from_env(
        cls,
        env_file: Optional[Path] = None,
        overrides: Optional[Mapping[str, Any]] = None,
    ) -> "Settings":
        """`.env` dosyası, `os.environ` ve `overrides` kaynaklarından Settings üretir."""
        field_lookup = {name.lower(): name for name in cls.model_fields}
        merged: dict[str, Any] = {}

        target_env = REPO_ROOT / ".env" if env_file is None else Path(env_file)
        if target_env.is_file():
            for key, val in dotenv_values(target_env).items():
                mapped = field_lookup.get(key.lower())
                if mapped is not None and val is not None:
                    merged[mapped] = val

        for key, val in os.environ.items():
            mapped = field_lookup.get(key.lower())
            if mapped is not None:
                merged[mapped] = val

        if overrides:
            for key, val in overrides.items():
                mapped = field_lookup.get(key.lower())
                if mapped is not None:
                    merged[mapped] = val

        return cls(**merged)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Önbelleğe alınmış tekil `Settings` örneğini döner."""
    return Settings.from_env()


def reload_settings() -> Settings:
    """Yapılandırma önbelleğini temizler ve `.env`/ortamdan yeniden yükler."""
    get_settings.cache_clear()
    return get_settings()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ensure_scripts_path()
    settings = get_settings()
    summary = settings.summary_dict()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    required_ok = all(
        summary["dosyalar"][k]
        for k in ("chunks_path", "links_path", "embedding_matrix_path", "embedding_meta_path")
    )
    raise SystemExit(0 if required_ok else 1)
