"""FastAPI ve sohbet arayüzü için Pydantic v2 istek/yanıt şemaları."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

DEFAULT_DISCLAIMER = (
    "Bu yanıt resmi YTÜ mevzuat dokümanlarına dayanarak otomatik üretilmiştir; "
    "bağlayıcı akademik/idari işlemler öncesinde verilen resmi kaynak bağlantısını doğrulayınız."
)

BirimFilter = Literal["tumu", "ogi", "fbe", "ce", "elk", "erasmus"]


class ChatOptions(BaseModel):
    """İstek bazlı isteğe bağlı model ve erişim ayarları."""

    birim: Optional[BirimFilter] = Field(default=None, description="Birim filtresi")
    emb_key: Optional[str] = Field(default=None, description="Embedding modeli anahtarı")
    reranker_key: Optional[str] = Field(
        default=None, description="Reranker anahtarı ('none' ile kapatılabilir)"
    )
    threshold: Optional[float] = Field(default=None, ge=-50.0, le=50.0)
    top_n: Optional[int] = Field(default=None, ge=1, le=10)
    llm_backend: Optional[Literal["auto", "ollama", "mock"]] = None
    ollama_model: Optional[str] = None
    prompt_version: Optional[Literal["v1", "v2"]] = None
    max_new_tokens: Optional[int] = Field(default=None, ge=32, le=2048)
    enable_thinking: Optional[bool] = None


class HistoryTurn(BaseModel):
    """Sohbetin önceki bir turu (takip soruları için)."""

    soru: str = Field(..., max_length=2000)
    yanit: str = Field(default="", max_length=20000)


class ChatRequest(BaseModel):
    """Öğrenci soru isteği (FG-1)."""

    soru: str = Field(..., min_length=2, max_length=2000, description="Öğrencinin Türkçe sorusu")
    top_n: Optional[int] = Field(default=None, ge=1, le=10, description="Üst parça sayısı")
    attachment_id: Optional[str] = Field(
        default=None, description="Opsiyonel geçici PDF eki kimliği"
    )
    options: Optional[ChatOptions] = Field(default=None, description="İstek bazlı ayarlar")
    gecmis: list[HistoryTurn] = Field(
        default_factory=list,
        max_length=20,
        description="Aynı sohbetin önceki turları (eskiden yeniye). Doluysa soru, geçmişe göre tek başına "
        "anlaşılır hale getirilip öyle aranır (takip soruları).",
    )

    @field_validator("soru")
    @classmethod
    def _clean_question(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("Soru en az 2 karakter olmalıdır.")
        return cleaned


class SourceItem(BaseModel):
    """Yanıta dayanak oluşturan mevzuat parçası veya ek PDF bölümü (FG-4)."""

    sira: int = Field(..., ge=1)
    chunk_id: str
    belge_id: str
    birim: str
    birim_adi: str
    baslik: str
    bolum: Optional[str] = None
    madde: Optional[str] = None
    url: Optional[str] = None
    yerel_dosya: Optional[str] = None
    skor: float
    atif_yapildi: bool = False
    snippet: str = ""
    metin: Optional[str] = None


class SuggestedLink(BaseModel):
    """Bilgi tabanı dışı sorularda `linkler.json` üzerinden önerilen resmi sayfa (FG-5)."""

    baslik: str
    url: str
    birim: Optional[str] = None
    yol: Optional[str] = None
    skor: Optional[float] = None


class TelemetryInfo(BaseModel):
    """Aşama bazlı süre, token ve cihaz telemetrisi."""

    retrieval_ms: float = 0.0
    rerank_ms: float = 0.0
    llm_ms: float = 0.0
    toplam_ms: float = 0.0
    girdi_token: Optional[int] = None
    cikti_token: Optional[int] = None
    token_sn: Optional[float] = None
    emb_cihaz: str = "cpu"
    reranker_cihaz: str = "cpu"
    gpu_payi: Optional[float] = None
    prompt_surumu: str = "v1"
    ek_pdf_modu: Optional[Literal["direct", "rerank"]] = None
    yeniden_yazim_ms: float = 0.0
    ilk_token_ms: Optional[float] = None


class ChatResponse(BaseModel):
    """Uçtan uca RAG sohbet yanıtı (FG-3, FG-4, FG-5)."""

    soru: str
    yanit: str
    bulunamadi: bool
    yeni_soru: Optional[str] = None  # geçmiş varsa: aramada ve yanıtta kullanılan yeniden yazılmış soru
    esik_gecti: bool
    top_skor: Optional[float] = None
    esik: Optional[float] = None
    atiflar: list[int] = Field(default_factory=list)
    kaynaklar: list[SourceItem] = Field(default_factory=list)
    onerilen_linkler: list[SuggestedLink] = Field(default_factory=list)
    kapsam_uyarisi: Optional[str] = None
    ek_pdf_adi: Optional[str] = None
    llm_backend: str
    model: str
    sure_ms: float = Field(..., ge=0.0)
    telemetri: Optional[TelemetryInfo] = None
    uyari: str = Field(default=DEFAULT_DISCLAIMER)


class HealthResponse(BaseModel):
    """Servis sağlık, canlı yükleme durumu, aktif model ve dosya bütünlüğü yanıtı."""

    durum: Literal["ok", "loading", "degraded"]
    surum: str
    yukleme_durumu: dict[str, Any] = Field(default_factory=dict)
    llm_backend: str
    aktif_model: str
    ollama_erisilebilir: bool = False
    ollama_modeller: list[str] = Field(default_factory=list)
    emb_key: str
    reranker_key: Optional[str] = None
    threshold: Optional[float] = None
    emb_cihaz: str
    reranker_cihaz: str
    offline_mode: bool = False
    dosyalar: dict[str, bool] = Field(default_factory=dict)


class DocumentChunkSummary(BaseModel):
    """Yerel belge görüntüleyici için parça özeti."""

    chunk_id: str
    bolum: Optional[str] = None
    madde: Optional[str] = None
    metin: str


class DocumentResponse(BaseModel):
    """Yerel mevzuat belgesi detayı (`/api/documents/{belge_id}`)."""

    belge_id: str
    baslik: str
    birim: str
    birim_adi: str
    tur: Optional[str] = None
    kaynak_url: Optional[str] = None
    sayfa_url: Optional[str] = None
    ham_dosya_mevcut: bool = False
    ham_dosya_url: Optional[str] = None
    metin: str
    parca_sayisi: int = 0
    parcalar: list[DocumentChunkSummary] = Field(default_factory=list)


class AttachmentInfo(BaseModel):
    """Sohbete eklenen geçici PDF belgesi metadata bilgisi."""

    attachment_id: str
    dosya_adi: str
    sayfa_sayisi: int
    karakter_sayisi: int
    mod: Literal["direct", "rerank"]
    uyari: Optional[str] = None
