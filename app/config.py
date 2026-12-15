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
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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

# deneyler/retrieval_167/esik.csv (tüm kapsam dışı sorulara göre kalibre eşikler)
# bge-v2-m3: 167 soruluk sette kalibre eşik 0,83 (deneyler/retrieval_167/esik.csv), ancak test sorularının dili
# belgelere yakın (kapsam içi 131/133 >= 0,83); gündelik sorularda doğru belge ilk sıralarda olduğu hâlde skor
# 0,5-0,8 aralığına düşüp yanıt engelleniyordu. Uygulamada 0,5: eşiği geçen alakasız soruları dil modeli kendisi
# reddeder (calisma_notlari.md 6.14). Diğer reranker'lar kalibre değerinde.
RERANKER_THRESHOLDS: dict[str, float] = {
    "bge-v2-m3": 0.5,
    "cosmos-tr": 0.97,
    "qwen3-0.6b": 5.76,
}

# scripts/generate_ollama.py ile uyumlu önerilen GGUF model kataloğu
# Varsayılan: görüntü katmanı (mmproj) çıkarılmış metin-only Gemma; aynı ağırlıklar, tamamı GPU'da (~3,2 GB,
# ilk token ~1,6 sn). Yoksa `python scripts/ollama_metin_modeli.py` ile oluşturulur (calisma_notlari.md 6.9-6.10).
# Orijinal Unsloth GGUF (hf.co/unsloth/gemma-4-E4B-it-GGUF:Q4_K_M) katalogda yok: GPU'ya sığmıyor (pay 0,56, ~25 t/s);
# yalnızca metin modelinin kaynağı olarak Ollama'da kurulu kalır.
OLLAMA_MODEL_CATALOG: list[dict[str, Any]] = [
    {
        "key": "gemma4-e4b-metin",
        "name": "gemma4-e4b-metin:latest",
        "label": "Gemma-4-E4B metin (Q4_K_M · Önerilen)",
        "default_prompt": "v1",
        "supports_thinking": False,
    },
    {
        "key": "qwen35-4b",
        "name": "hf.co/unsloth/Qwen3.5-4B-GGUF:Q4_K_M",
        "label": "Qwen3.5-4B (Q4_K_M)",
        "default_prompt": "v2",
        "supports_thinking": True,
    },
    {
        "key": "ministral3-3b",
        "name": "hf.co/unsloth/Ministral-3-3B-Instruct-2512-GGUF:Q4_K_M",
        "label": "Ministral-3-3B (Q4_K_M · Hızlı)",
        "default_prompt": "v1",
        "supports_thinking": False,
    },
]

DEFAULT_OLLAMA_MODEL = OLLAMA_MODEL_CATALOG[0]["name"]

LLMBackend = Literal["auto", "ollama", "mock"]
DevicePref = Literal["auto", "cpu", "cuda"]
PromptVersion = Literal["v1", "v2"]

DEFAULT_CORS_ORIGINS: list[str] = [
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]


def default_threshold_for(reranker_key: Optional[str]) -> Optional[float]:
    """Aktif reranker için kalibre kapsam-dışı eşiğini döner; reranker kapalıysa None."""
    if reranker_key is None:
        return None
    return RERANKER_THRESHOLDS.get(reranker_key)


def recommended_prompt_for(model_name: str) -> PromptVersion:
    """Bilinen modeller için deneylerde en yüksek doğruluk veren prompt sürümünü döner."""
    lower = (model_name or "").lower()
    if "gemma" in lower:
        return "v1"
    if "qwen" in lower:  # Ministral v1 ile daha iyi (deneyler/uctan_uca_v1, model_degisim)
        return "v2"
    return "v1"


def _normalize_optional_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned == "" or cleaned.lower() in {"none", "null", "false"}:
            return None
        return cleaned
    return str(value)


def _normalize_optional_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned == "" or cleaned.lower() in {"none", "null", "auto"}:
            return None
        return float(cleaned)
    return float(value)


class Settings(BaseModel):
    """Uygulama genelindeki tüm erişim, LLM, yönlendirme, PDF eki ve sunucu ayarları."""

    model_config = ConfigDict(extra="ignore")

    # Dizin ve veri dosya yolları
    repo_root: Path = Field(default=REPO_ROOT)
    veriseti_dir: Optional[Path] = Field(default=None)
    chunks_path: Optional[Path] = Field(default=None)
    belgeler_path: Optional[Path] = Field(default=None)
    links_path: Optional[Path] = Field(default=None)
    embeddings_dir: Optional[Path] = Field(default=None)

    # Erişim, reranker ve karar eşiği
    emb_key: str = Field(default="bge-m3")
    reranker_key: Optional[str] = Field(default="bge-v2-m3")
    threshold: Optional[float] = Field(default=None, ge=-50.0, le=50.0)
    top_k: int = Field(default=20, ge=1, le=200)
    top_n: int = Field(default=5, ge=1, le=10)
    link_top_k: int = Field(default=3, ge=1, le=10)

    # Ayrık cihaz yerleşimi (6 GB VRAM: embedding CPU, reranker GPU/auto)
    emb_device: DevicePref = Field(default="cpu")
    reranker_device: DevicePref = Field(default="auto")

    # Çevrimdışı çalışma (HF_HUB_OFFLINE=1) ve açılışta ön yükleme
    offline_mode: bool = Field(default=False)
    preload_models: bool = Field(default=True)

    # Dil modeli (LLM) — yerel Ollama (+ servis yoksa/test için Mock)
    llm_backend: LLMBackend = Field(default="auto")
    ollama_base_url: str = Field(default="http://127.0.0.1:11434")  # localhost Windows'ta IPv6 denemesiyle istek başına ~2 sn ekliyor
    ollama_model: str = Field(default=DEFAULT_OLLAMA_MODEL)
    ollama_num_ctx: int = Field(default=8192, ge=2048, le=32768)
    ollama_keep_alive: str = Field(default="-1")  # -1: model bellekte kalır; "30m" gibi süre de olur
    ollama_timeout_s: float = Field(default=120.0, ge=5.0, le=1800.0)
    prompt_version: PromptVersion = Field(default="v1")
    max_new_tokens: int = Field(default=400, ge=32, le=2048)
    enable_thinking: bool = Field(default=False)

    # İsteğe bağlı sohbet PDF eki (yalnızca RAM, kalıcı kayıt/embed yok)
    pdf_max_mb: int = Field(default=15, ge=1, le=50)
    # Token bütçesi: PDF bunu aşmıyorsa tamamı, aşıyorsa en ilgili parçalar bu bütçe dolana kadar prompt'a girer
    # (sabit 3 parça 13/17, bütçe 17/17 doğru; calisma_notlari.md 6.12)
    pdf_butce_token: int = Field(default=5000, ge=1000, le=6000)
    pdf_ttl_minutes: int = Field(default=30, ge=5, le=240)
    pdf_max_items: int = Field(default=5, ge=1, le=20)

    # API sunucu ayarları
    app_env: Literal["development", "production", "test"] = Field(default="development")
    api_host: str = Field(default="127.0.0.1")
    api_port: int = Field(default=8000, ge=1, le=65535)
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

    @field_validator("threshold", mode="before")
    @classmethod
    def _parse_threshold(cls, value: Any) -> Optional[float]:
        return _normalize_optional_float(value)

    @field_validator("emb_device", "reranker_device", mode="before")
    @classmethod
    def _normalize_device(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("llm_backend", "prompt_version", "app_env", mode="before")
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

    @field_validator("ollama_base_url", mode="before")
    @classmethod
    def _strip_trailing_slash(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().rstrip("/")
        return value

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
        if self.belgeler_path is None:
            self.belgeler_path = self.veriseti_dir / "islenmis" / "belgeler.jsonl"
        if self.links_path is None:
            self.links_path = self.veriseti_dir / "linkler.json"
        if self.embeddings_dir is None:
            self.embeddings_dir = self.veriseti_dir / "islenmis" / "embeddings"

        if self.top_n > self.top_k:
            raise ValueError(
                f"TOP_N ({self.top_n}), TOP_K ({self.top_k}) değerinden büyük olamaz."
            )

        # Reranker açık ve özel eşik verilmemişse kalibre eşiği uygula;
        # reranker kapalıysa (None) yapay RRF eşiği uygulanmaz.
        if self.reranker_key is None:
            self.threshold = None
        elif self.threshold is None:
            self.threshold = default_threshold_for(self.reranker_key)

        return self

    @property
    def effective_threshold(self) -> Optional[float]:
        """Aktif reranker için uygulanacak eşik; reranker kapalıysa None."""
        if self.reranker_key is None:
            return None
        return self.threshold if self.threshold is not None else default_threshold_for(self.reranker_key)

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
        return self.ollama_model

    def apply_offline_env(self) -> None:
        """offline_mode aktifse HuggingFace Hub'ı çevrimdışı moda geçirir."""
        if self.offline_mode:
            os.environ["HF_HUB_OFFLINE"] = "1"
            os.environ["TRANSFORMERS_OFFLINE"] = "1"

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

    def available_embedding_keys(self) -> list[str]:
        """Diskte `.npy` ve `.json` dosyası hazır olan embedding modellerini listeler."""
        ready = []
        for key in VALID_EMB_KEYS:
            if (self.embeddings_dir / f"{key}.npy").is_file() and (
                self.embeddings_dir / f"{key}.json"
            ).is_file():
                ready.append(key)
        return ready

    def validate_paths(self) -> dict[str, bool]:
        """Temel veri ve indeks dosyalarının varlığını kontrol eder."""
        return {
            "chunks_path": self.chunks_path.is_file(),
            "belgeler_path": self.belgeler_path.is_file(),
            "links_path": self.links_path.is_file(),
            "embedding_matrix_path": self.embedding_matrix_path.is_file(),
            "embedding_meta_path": self.embedding_meta_path.is_file(),
        }

    def summary_dict(self) -> dict[str, Any]:
        """Yapılandırma özetini sözlük olarak döner."""
        return {
            "app_env": self.app_env,
            "emb_key": self.emb_key,
            "reranker_key": self.reranker_key,
            "threshold": self.effective_threshold,
            "top_k": self.top_k,
            "top_n": self.top_n,
            "link_top_k": self.link_top_k,
            "emb_device": self.emb_device,
            "resolved_emb_device": self.resolve_device(self.emb_device),
            "reranker_device": self.reranker_device,
            "resolved_reranker_device": self.resolve_device(self.reranker_device),
            "offline_mode": self.offline_mode or os.environ.get("HF_HUB_OFFLINE") == "1",
            "preload_models": self.preload_models,
            "llm_backend": self.llm_backend,
            "active_model": self.active_model_name,
            "ollama_base_url": self.ollama_base_url,
            "ollama_num_ctx": self.ollama_num_ctx,
            "prompt_version": self.prompt_version,
            "max_new_tokens": self.max_new_tokens,
            "enable_thinking": self.enable_thinking,
            "pdf_max_mb": self.pdf_max_mb,
            "pdf_butce_token": self.pdf_butce_token,
            "api_host": self.api_host,
            "api_port": self.api_port,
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

        settings = cls(**merged)
        settings.apply_offline_env()
        return settings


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
    required_ok = all(summary["dosyalar"].values())
    raise SystemExit(0 if required_ok else 1)
