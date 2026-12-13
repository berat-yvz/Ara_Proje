"""Faz 5: FastAPI uç noktaları (health, options, chat, stream, documents, pdf eki) testleri."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.api.main import create_app
from app.config import Settings
from app.services.search import SearchResult


def _make_test_client():
    cfg = Settings(llm_backend="mock", preload_models=False)
    app = create_app(cfg, preload=False)
    return app


def test_health_options_and_documents():
    app = _make_test_client()
    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        data = r.json()
        assert data["durum"] == "ok"
        assert data["llm_backend"] == "mock"

        opt = client.get("/api/options")
        assert opt.status_code == 200
        opt_data = opt.json()
        assert "bge-v2-m3" in opt_data["reranker_esikleri"]
        assert opt_data["reranker_esikleri"]["cosmos-tr"] == 0.97

        first_doc_id = next(iter(app.state.docs.belgeler))
        doc_resp = client.get(f"/api/documents/{first_doc_id}")
        assert doc_resp.status_code == 200
        assert doc_resp.json()["belge_id"] == first_doc_id

        not_found = client.get("/api/documents/olmayan-belge-id-999")
        assert not_found.status_code == 404


def test_chat_and_stream_endpoints():
    app = _make_test_client()
    with TestClient(app) as client:
        async def _fake_asearch(query: str, **kwargs):
            return SearchResult(
                chunks=[
                    (
                        {
                            "chunk_id": "ce-staj#000",
                            "belge_id": "ce-staj",
                            "birim": "ce",
                            "baslik": "Staj Esasları",
                            "metin": "Zorunlu staj süresi 40 iş günüdür.",
                        },
                        0.92,
                    )
                ],
                top_skor=0.92,
                esik=0.83,
                esik_gecti=True,
                retrieval_ms=4.0,
                rerank_ms=3.0,
                emb_key="bge-m3",
                reranker_key="bge-v2-m3",
                emb_cihaz="cpu",
                reranker_cihaz="cpu",
            )

        app.state.search.asearch = _fake_asearch  # type: ignore[method-assign]

        r = client.post("/api/chat", json={"soru": "Staj süresi kaç iş günüdür?"})
        assert r.status_code == 200
        body = r.json()
        assert body["bulunamadi"] is False
        assert body["atiflar"] == [1]

        with client.stream("POST", "/api/chat/stream", json={"soru": "Staj süresi kaç gün?"}) as s_resp:
            assert s_resp.status_code == 200
            raw = "".join(s_resp.iter_text())
            assert "event: sources" in raw
            assert "event: token" in raw
            assert "event: done" in raw


def test_pdf_attachment_validation_and_delete():
    app = _make_test_client()
    with TestClient(app) as client:
        # PDF olmayan dosya reddedilir
        bad = client.post(
            "/api/attachments/pdf",
            files={"file": ("notlar.txt", b"merhaba", "text/plain")},
        )
        assert bad.status_code == 400

        # Sahte PDF başlığı olmayan .pdf reddedilir
        bad_magic = client.post(
            "/api/attachments/pdf",
            files={"file": ("sahte.pdf", b"not a pdf", "application/pdf")},
        )
        assert bad_magic.status_code == 400

        # Olmayan ek silme
        del_r = client.delete("/api/attachments/yok-123")
        assert del_r.status_code == 200
        assert del_r.json()["silindi"] is False


def test_real_pdf_attachment_and_ui_serving():
    app = _make_test_client()
    with TestClient(app) as client:
        # Web arayüzü ve statik logo sunuluyor
        idx = client.get("/")
        assert idx.status_code == 200
        assert "YTÜ Öğrenci İşleri Asistanı" in idx.text
        logo = client.get("/static/logo.png")
        assert logo.status_code == 200

        # Gerçek bir YTÜ PDF dosyasını geçici ek olarak yükle, soru sor ve sil
        pdf_path = app.state.settings.veriseti_dir / "ce.yildiz.edu.tr" / "ara_bitirme" / "2627_Ara&Bitirme_Proje-TAKVİM.pdf"
        if pdf_path.is_file():
            up = client.post(
                "/api/attachments/pdf",
                files={"file": (pdf_path.name, pdf_path.read_bytes(), "application/pdf")},
            )
            assert up.status_code == 200
            info = up.json()
            assert info["sayfa_sayisi"] >= 1
            assert info["karakter_sayisi"] > 100
            assert info["mod"] in ("direct", "rerank")

            chat_r = client.post(
                "/api/chat",
                json={"soru": "1. Ara Rapor teslim tarihi nedir?", "attachment_id": info["attachment_id"]},
            )
            assert chat_r.status_code == 200
            assert chat_r.json()["ek_pdf_adi"] == pdf_path.name

            rm = client.delete(f"/api/attachments/{info['attachment_id']}")
            assert rm.status_code == 200 and rm.json()["silindi"] is True
