"""Faz 3: SearchService birim testleri (mocklu hızlı + birim filtreleme + eşik kuralları)."""

from __future__ import annotations

import numpy as np
import pytest

from app.config import Settings
from app.services import search as search_mod
from app.services.search import SearchService


class _DummyEmbedModel:
    pass


class _DummyReranker:
    def __init__(self, fixed_score: float = 0.91) -> None:
        self.fixed_score = fixed_score

    def predict(self, pairs, batch_size=16, show_progress_bar=False):
        return np.array([self.fixed_score - i * 0.05 for i in range(len(pairs))], dtype=np.float32)


def _sample_chunks():
    return [
        {
            "chunk_id": "ce-staj#000",
            "belge_id": "ce-staj",
            "birim": "ce",
            "baslik": "Bilgisayar Mühendisliği Staj Esasları",
            "bolum": "Staj Süresi",
            "madde": "Madde 5",
            "metin": "Zorunlu staj süresi toplam 40 iş günüdür.",
            "embed_metin": "[CE] Staj Esasları: Zorunlu staj süresi toplam 40 iş günüdür.",
        },
        {
            "chunk_id": "fbe-tez#000",
            "belge_id": "fbe-tez",
            "birim": "fbe",
            "baslik": "Lisansüstü Eğitim Yönetmeliği",
            "bolum": "Tez Teslimi",
            "madde": "Madde 12",
            "metin": "Yüksek lisans azami süresi 6 yarıyıldır.",
            "embed_metin": "[FBE] Lisansüstü Yönetmeliği: Yüksek lisans azami süresi 6 yarıyıldır.",
        },
    ]


def test_search_service_hybrid_and_threshold(monkeypatch):
    chunks = _sample_chunks()
    emb_matrix = np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)

    monkeypatch.setattr(search_mod.E, "load_embeddings", lambda key, ch: (emb_matrix, {}))
    monkeypatch.setattr(search_mod.E, "load_model", lambda key, device=None, **kw: _DummyEmbedModel())
    monkeypatch.setattr(
        search_mod.E, "encode", lambda m, k, texts, kind: np.array([[0.95, 0.05]], dtype=np.float32)
    )
    monkeypatch.setattr(
        search_mod.R, "load_reranker", lambda key, max_length=1024, device=None: _DummyReranker(0.91)
    )

    svc = SearchService(Settings(emb_device="cpu", reranker_device="cpu"), chunks=chunks)
    res = svc.search_sync("Staj kaç iş günü?", top_k=2, top_n=2)
    assert res.esik_gecti is True
    assert res.esik == pytest.approx(0.5)
    assert res.top_skor == pytest.approx(0.91)
    assert res.chunks[0][0]["chunk_id"] == "ce-staj#000"

    # Reranker kapalıyken yapay eşik uygulanmaz
    res_no_rr = svc.search_sync("Staj kaç iş günü?", reranker_key=None, top_k=2, top_n=2)
    assert res_no_rr.esik is None
    assert res_no_rr.esik_gecti is True


def test_search_service_birim_filter_and_scope_hint(monkeypatch):
    chunks = _sample_chunks()
    emb_matrix = np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)

    monkeypatch.setattr(search_mod.E, "load_embeddings", lambda key, ch: (emb_matrix, {}))
    monkeypatch.setattr(search_mod.E, "load_model", lambda key, device=None, **kw: _DummyEmbedModel())
    monkeypatch.setattr(
        search_mod.E, "encode", lambda m, k, texts, kind: np.array([[0.98, 0.02]], dtype=np.float32)
    )
    monkeypatch.setattr(
        search_mod.R, "load_reranker", lambda key, max_length=1024, device=None: _DummyReranker(0.20)
    )

    svc = SearchService(Settings(emb_device="cpu", reranker_device="cpu"), chunks=chunks)
    res = svc.search_sync("Staj kaç gün?", birim="fbe", top_k=2, top_n=2)
    assert res.esik_gecti is False
    assert all(c["birim"] == "fbe" for c, _ in res.chunks)
    assert res.kapsam_uyarisi is not None
    assert "Bilgisayar Mühendisliği" in res.kapsam_uyarisi
