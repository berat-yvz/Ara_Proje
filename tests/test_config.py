"""Faz 1: app.config ve app.schemas birim testleri."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import (
    DEFAULT_OLLAMA_MODEL,
    RERANKER_THRESHOLDS,
    Settings,
    default_threshold_for,
    recommended_prompt_for,
)
from app.schemas import AttachmentInfo, ChatOptions, ChatRequest, ChatResponse


def test_default_settings_and_paths():
    s = Settings()
    assert s.emb_key == "bge-m3"
    assert s.reranker_key == "bge-v2-m3"
    assert s.effective_threshold == pytest.approx(0.83)
    assert s.emb_device == "cpu"
    assert s.reranker_device == "auto"
    assert s.llm_backend == "auto"
    assert s.ollama_model == DEFAULT_OLLAMA_MODEL
    paths = s.validate_paths()
    assert paths["chunks_path"] is True
    assert paths["belgeler_path"] is True
    assert paths["links_path"] is True


def test_reranker_calibrated_thresholds():
    assert default_threshold_for("bge-v2-m3") == pytest.approx(0.83)
    assert default_threshold_for("cosmos-tr") == pytest.approx(0.97)
    assert default_threshold_for("qwen3-0.6b") == pytest.approx(5.76)
    assert default_threshold_for(None) is None

    s_cosmos = Settings(reranker_key="cosmos-tr", threshold=None)
    assert s_cosmos.effective_threshold == pytest.approx(RERANKER_THRESHOLDS["cosmos-tr"])

    s_qwen = Settings(reranker_key="qwen3-0.6b", threshold=None)
    assert s_qwen.effective_threshold == pytest.approx(5.76)

    # Reranker kapalıyken yapay RRF eşiği uygulanmaz
    s_none = Settings(reranker_key="none", threshold=0.83)
    assert s_none.reranker_key is None
    assert s_none.effective_threshold is None


def test_recommended_prompt_version():
    assert recommended_prompt_for("hf.co/unsloth/gemma-4-E4B-it-GGUF:Q4_K_M") == "v1"
    assert recommended_prompt_for("hf.co/unsloth/Qwen3.5-4B-GGUF:Q4_K_M") == "v2"
    assert recommended_prompt_for("hf.co/unsloth/Ministral-3-3B-Instruct-2512-GGUF:Q4_K_M") == "v2"


def test_invalid_keys_and_bounds():
    with pytest.raises(ValidationError):
        Settings(emb_key="unknown-emb")
    with pytest.raises(ValidationError):
        Settings(reranker_key="unknown-rr")
    with pytest.raises(ValidationError):
        Settings(top_k=5, top_n=10)


def test_offline_env_setting(monkeypatch):
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.delenv("TRANSFORMERS_OFFLINE", raising=False)
    s = Settings(offline_mode=True)
    s.apply_offline_env()
    assert os.environ.get("HF_HUB_OFFLINE") == "1"
    assert os.environ.get("TRANSFORMERS_OFFLINE") == "1"


def test_chat_request_and_schemas():
    req = ChatRequest(
        soru="  Staj   kaç   gün?  ",
        attachment_id="att-123",
        options=ChatOptions(birim="ce", prompt_version="v2"),
    )
    assert req.soru == "Staj kaç gün?"
    assert req.attachment_id == "att-123"
    assert req.options is not None and req.options.birim == "ce"

    with pytest.raises(ValidationError):
        ChatRequest(soru=" ")

    att = AttachmentInfo(
        attachment_id="a1",
        dosya_adi="duyuru.pdf",
        sayfa_sayisi=3,
        karakter_sayisi=4500,
        mod="direct",
    )
    assert att.mod == "direct"

    resp = ChatResponse(
        soru="test",
        yanit="cevap",
        bulunamadi=False,
        esik_gecti=True,
        top_skor=0.91,
        esik=0.83,
        llm_backend="mock",
        model="mock",
        sure_ms=12.5,
    )
    assert resp.esik_gecti is True
