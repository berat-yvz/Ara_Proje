"""Faz 2: LinkRouter ve DocumentStore birim testleri."""

from __future__ import annotations

import json

from app.config import Settings
from app.services.links import DocumentStore, LinkRouter


def test_link_router_loads_valid_http_links():
    s = Settings()
    router = LinkRouter(s.links_path)
    assert len(router.records) > 1000
    for rec in router.records:
        assert rec.url.startswith(("http://", "https://"))


def test_link_router_on_link_yonlendirme_questions():
    s = Settings()
    router = LinkRouter(s.links_path)
    test_set = s.veriseti_dir / "degerlendirme" / "test_seti.jsonl"
    link_qs = [
        json.loads(line)
        for line in open(test_set, encoding="utf-8")
        if json.loads(line).get("beklenen_davranis") == "link_yonlendirme"
    ]
    assert len(link_qs) == 11

    non_empty = 0
    for q in link_qs:
        results = router.search(q["soru"], top_k=3)
        if results:
            non_empty += 1
        assert len(results) <= 3
    assert non_empty == 11


def test_link_router_specific_queries():
    s = Settings()
    router = LinkRouter(s.links_path)

    res_erasmus = router.search("Erasmus partner üniversiteler Fact Sheet bilgi paketi", top_k=3)
    assert res_erasmus
    assert any("erasmus" in r.url.lower() for r in res_erasmus)

    res_form = router.search("FR-1153 Kayıp Diploma Başvuru Dilekçesi matbu formlar", top_k=3)
    assert res_form
    assert any("form" in (r.baslik + " " + r.url).lower() or "dilek" in r.baslik.lower() for r in res_form)

    res_bologna = router.search("lisans bölümümün müfredat ve ders içerikleri kataloğu nerede", top_k=3)
    assert any("bologna" in r.url.lower() for r in res_bologna)

    # FG-5: Bilgi tabanı ve link ağacında eşleşmeyen soruda ilgili birim iletişim bağlantısı fallback olarak gelmeli
    res_oos = router.search("xyzqwkj otopark sticker yemekhane", top_k=3, birim="fbe")
    assert len(res_oos) >= 1
    assert any("fbe.yildiz.edu.tr/iletisim" in r.url for r in res_oos)


def test_document_store_lookup_and_path_traversal():
    s = Settings()
    store = DocumentStore(s.veriseti_dir, s.belgeler_path, s.chunks_path)
    assert len(store.belgeler) >= 250
    assert len(store.chunks) >= 2500

    first_id = next(iter(store.belgeler))
    doc = store.get_document(first_id)
    assert doc is not None
    assert doc.belge_id == first_id
    assert doc.metin

    # Path traversal koruması: yapay kötü niyetli belge kaydı veriseti dışına çıkamaz
    store.belgeler["__malicious__"] = {"id": "__malicious__", "dosya": "../README.md"}
    assert store.get_raw_file_path("__malicious__") is None
