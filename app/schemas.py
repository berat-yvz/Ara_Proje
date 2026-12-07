"""FastAPI ve sohbet arayüzü için Pydantic v2 istek/yanıt şemaları."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

DEFAULT_DISCLAIMER = (
    "Bu yanıt resmi YTÜ mevzuat dokümanlarına dayanarak otomatik üretilmiştir; "
    "bağlayıcı akademik/idari işlemler öncesinde verilen resmi kaynak bağlantısını doğrulayınız."
)


class ChatRequest(BaseModel):
    """Öğrenci soru isteği (FG-1)."""

    soru: str = Field(..., min_length=2, max_length=2000, description="Öğrencinin doğal dilde Türkçe sorusu")
    top_n: Optional[int] = Field(default=None, ge=1, le=10, description="Bağlam olarak kullanılacak üst parça sayısı")

    @field_validator("soru")
    @classmethod
    def _clean_question(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("Soru en az 2 karakter olmalıdır.")
        return cleaned


class SourceItem(BaseModel):
    """Yanıta dayanak oluşturan mevzuat parçası ve atıf bilgisi (FG-4)."""

    sira: int = Field(..., ge=1)
    chunk_id: str
    belge_id: str
    birim: str
    birim_adi: str
    baslik: str
    bolum: Optional[str] = None
    madde: Optional[str] = None
    url: Optional[str] = None
    skor: float
    atif_yapildi: bool = False


class SuggestedLink(BaseModel):
    """Bilgi tabanı dışı sorularda `linkler.json` üzerinden önerilen resmi sayfa (FG-5)."""

    baslik: str
    url: str
    birim: Optional[str] = None
    yol: Optional[str] = None
    skor: Optional[float] = None


class ChatResponse(BaseModel):
    """Uçtan uca RAG sohbet yanıtı (FG-3, FG-4, FG-5)."""

    soru: str
    yanit: str
    bulunamadi: bool
    esik_gecti: bool
    top_skor: Optional[float] = None
    esik: float
    atiflar: list[int] = Field(default_factory=list)
    kaynaklar: list[SourceItem] = Field(default_factory=list)
    onerilen_linkler: list[SuggestedLink] = Field(default_factory=list)
    llm_backend: str
    model: str
    sure_ms: float = Field(..., ge=0.0)
    uyari: str = Field(default=DEFAULT_DISCLAIMER)


class HealthResponse(BaseModel):
    """Servis sağlık, aktif model ve dosya bütünlüğü yanıtı."""

    durum: Literal["ok", "degraded"]
    surum: str
    llm_backend: str
    aktif_model: str
    emb_key: str
    reranker_key: Optional[str] = None
    threshold: float
    retrieval_cihaz: str
    llm_cihaz: str
    dosyalar: dict[str, bool] = Field(default_factory=dict)
