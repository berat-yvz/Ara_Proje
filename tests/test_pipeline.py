"""Faz 4: RAGPipeline, iki aşamalı eşik/red kapısı ve PDF eki birim testleri."""

from __future__ import annotations

import asyncio

from app.config import Settings
from app.schemas import ChatOptions, ChatRequest, HistoryTurn
from app.services.links import DocumentStore, LinkRouter
from app.services.llm import LLMResult, _ThinkStreamFilter
from app.services.pipeline import (
    AttachmentStore,
    NOT_FOUND_TEXT,
    RAGPipeline,
    SP,
    _PdfAttachment,
    _PdfChunk,
    clean_invalid_citations,
    is_refusal,
)
from app.services.search import SearchResult


class _FakeSearch:
    def __init__(self, result: SearchResult) -> None:
        self._result = result

    async def asearch(self, query: str, **kwargs) -> SearchResult:
        return self._result

    async def arerank_texts(self, query: str, texts: list[str], top_n: int = 5):
        return [(i, 0.9 - i * 0.1) for i in range(min(top_n, len(texts)))]


def test_think_filter_and_citations():
    flt = _ThinkStreamFilter()
    out = flt.feed("Merhaba <think>gizli dü") + flt.feed("şünce</think> dünya [1] [99]") + flt.flush()
    assert "gizli" not in out
    assert "Merhaba" in out and "dünya" in out

    cleaned, cited = clean_invalid_citations("Staj 40 gündür [1, 2] ve [7] maddesi.", max_index=3)
    assert cited == [1, 2]
    assert "[1][2]" in cleaned
    assert "[7]" not in cleaned
    assert is_refusal(NOT_FOUND_TEXT) is True
    assert is_refusal("Staj süresi 40 iş günüdür [1].") is False
    # Geçerli cevap + ikinci cümlede eksik ayrıntı notu ret sayılmamalı
    assert is_refusal("Teorik derslerde devam zorunluluğu bulunmamaktadır [1].") is False
    assert (
        is_refusal("Staj süresi 40 iş günüdür [1]. Ancak sigorta prim tutarı belgede yer almamaktadır.")
        is False
    )


def test_effective_options_reranker_threshold_override():
    s = Settings(reranker_key="bge-v2-m3", threshold=0.83, llm_backend="mock")
    links = LinkRouter(s.links_path)
    docs = DocumentStore(s.veriseti_dir, s.belgeler_path, s.chunks_path)
    att_store = AttachmentStore(s)
    dummy_search = _FakeSearch(
        SearchResult([], None, 0.83, False, 0.0, 0.0, "bge-m3", "bge-v2-m3", "cpu", "cpu")
    )
    pipe = RAGPipeline(s, dummy_search, links, docs, att_store)  # type: ignore[arg-type]

    # Farklı reranker seçilip threshold verilmezse 0.83 ezmemeli (None -> SearchService kendi kalibre eşiğini seçer)
    eff_qwen = pipe._effective_options(
        ChatRequest(soru="test sorusu", options=ChatOptions(reranker_key="qwen3-0.6b"))
    )
    assert eff_qwen["threshold"] is None

    # Açık threshold verilirse korunmalı
    eff_custom = pipe._effective_options(
        ChatRequest(soru="test sorusu", options=ChatOptions(reranker_key="qwen3-0.6b", threshold=6.1))
    )
    assert eff_custom["threshold"] == 6.1


def test_pipeline_threshold_gate_and_mock_stream():
    s = Settings(llm_backend="mock")
    links = LinkRouter(s.links_path)
    docs = DocumentStore(s.veriseti_dir, s.belgeler_path, s.chunks_path)
    att_store = AttachmentStore(s)

    # 1) Eşik altı -> LLM çağrılmadan bulunamadi + önerilen linkler
    low_res = SearchResult(
        chunks=[],
        top_skor=0.21,
        esik=0.83,
        esik_gecti=False,
        retrieval_ms=5.0,
        rerank_ms=3.0,
        emb_key="bge-m3",
        reranker_key="bge-v2-m3",
        emb_cihaz="cpu",
        reranker_cihaz="cpu",
    )
    pipe_low = RAGPipeline(s, _FakeSearch(low_res), links, docs, att_store)  # type: ignore[arg-type]
    resp_low = asyncio.run(pipe_low.aask(ChatRequest(soru="Erasmus partner üniversiteler Fact Sheet nerede?")))
    assert resp_low.bulunamadi is True
    assert resp_low.esik_gecti is False
    assert resp_low.telemetri is not None and resp_low.telemetri.llm_ms == 0.0
    assert len(resp_low.onerilen_linkler) > 0

    # 2) Eşik üstü -> Mock LLM + atıf + streaming
    high_res = SearchResult(
        chunks=[
            (
                {
                    "chunk_id": "ce-staj#000",
                    "belge_id": "ce-staj",
                    "birim": "ce",
                    "baslik": "Staj Esasları",
                    "metin": "Zorunlu staj süresi toplam 40 iş günüdür.",
                },
                0.94,
            )
        ],
        top_skor=0.94,
        esik=0.83,
        esik_gecti=True,
        retrieval_ms=5.0,
        rerank_ms=4.0,
        emb_key="bge-m3",
        reranker_key="bge-v2-m3",
        emb_cihaz="cpu",
        reranker_cihaz="cpu",
    )
    pipe_high = RAGPipeline(s, _FakeSearch(high_res), links, docs, att_store)  # type: ignore[arg-type]

    async def _collect():
        events = []
        async for ev in pipe_high.astream(
            ChatRequest(soru="Staj kaç gün?", options=ChatOptions(llm_backend="mock"))
        ):
            events.append(ev)
        return events

    events = asyncio.run(_collect())
    event_names = [e["event"] for e in events]
    assert "sources" in event_names
    assert "token" in event_names
    assert event_names[-1] == "done"
    done_data = events[-1]["data"]
    assert done_data["bulunamadi"] is False
    assert done_data["atiflar"] == [1]


def test_pipeline_pdf_attachment_mode():
    s = Settings(llm_backend="mock")
    links = LinkRouter(s.links_path)
    docs = DocumentStore(s.veriseti_dir, s.belgeler_path, s.chunks_path)
    att_store = AttachmentStore(s)
    att_store._items["att-1"] = _PdfAttachment(
        attachment_id="att-1",
        dosya_adi="duyuru.pdf",
        sayfa_sayisi=2,
        karakter_sayisi=120,
        mod="direct",
        tam_metin="[Sayfa 1]\nYaz okulu başvuruları 10 Temmuz tarihinde başlar ve en fazla 3 ders alınabilir.",
        parcalar=[_PdfChunk(sayfa=1, metin="Yaz okulu başvuruları 10 Temmuz tarihinde başlar.")],
    )

    dummy_search = _FakeSearch(
        SearchResult([], None, 0.83, False, 0.0, 0.0, "bge-m3", "bge-v2-m3", "cpu", "cpu")
    )
    pipe = RAGPipeline(s, dummy_search, links, docs, att_store)  # type: ignore[arg-type]
    resp = asyncio.run(
        pipe.aask(ChatRequest(soru="Yaz okulu başvurusu ne zaman?", attachment_id="att-1"))
    )
    assert resp.ek_pdf_adi == "duyuru.pdf"
    assert resp.bulunamadi is False
    assert resp.telemetri is not None and resp.telemetri.ek_pdf_modu == "direct"
    assert "10 Temmuz" in resp.yanit


class _FakeOllama:
    def __init__(self, rewritten: str, answer: str = "Zorunlu staj en fazla ikiye bölünebilir [1].") -> None:
        self.rewritten = rewritten
        self.answer = answer
        self.rewrite_calls: list[list[dict[str, str]]] = []

    async def status_and_models(self, max_yas_sn: float = 0.0):
        return True, ["gemma4-e4b-metin:latest"]

    async def rewrite(self, messages: list[dict[str, str]], *, model=None) -> str:
        self.rewrite_calls.append(messages)
        return self.rewritten

    async def stream(self, messages, *, model=None, max_tokens=None, enable_thinking=None):
        yield {"type": "token", "text": self.answer}
        yield {
            "type": "final",
            "result": LLMResult(
                yanit=self.answer,
                yanit_ham=self.answer,
                sure_ms=5.0,
                model=model or "gemma4-e4b-metin:latest",
                backend="ollama",
            ),
        }


def test_refusal_turns_filtered_from_rewrite_history():
    s = Settings(llm_backend="ollama")
    links = LinkRouter(s.links_path)
    docs = DocumentStore(s.veriseti_dir, s.belgeler_path, s.chunks_path)
    att_store = AttachmentStore(s)

    high_res = SearchResult(
        chunks=[
            (
                {
                    "chunk_id": "ogi-staj#001",
                    "belge_id": "ogi-staj",
                    "birim": "ogi",
                    "baslik": "YTÜ Staj Yönergesi",
                    "metin": "Zorunlu stajlar en fazla ikiye bölünebilir.",
                },
                0.88,
            )
        ],
        top_skor=0.88,
        esik=0.5,
        esik_gecti=True,
        retrieval_ms=3.0,
        rerank_ms=2.0,
        emb_key="bge-m3",
        reranker_key="bge-v2-m3",
        emb_cihaz="cpu",
        reranker_cihaz="cpu",
    )

    # 1) Geçmiş yalnızca "bulunamadı" turu içeriyorsa, yeni soru doğrudan tek başına aranır (yeniden yazım tetiklenmez)
    pipe = RAGPipeline(s, _FakeSearch(high_res), links, docs, att_store)  # type: ignore[arg-type]
    fake_ollama = _FakeOllama("AGNO'su 2'nin altında kalan öğrenci 30 günlük stajı bölebilir mi?")
    pipe.ollama = fake_ollama  # type: ignore[assignment]

    req_only_refusal = ChatRequest(
        soru="30 günlük stajı 15 15 diye bölebiliyor muyuz",
        gecmis=[
            HistoryTurn(
                soru="AGNO'su 2'nin altında kaldığı için 5. yarıyıl derslerini alamamış biri stajı saydırabilir mi?",
                yanit=f"{NOT_FOUND_TEXT} Belgelerde bu konuda bilgi bulunmamaktadır.",
            )
        ],
    )
    resp = asyncio.run(pipe.aask(req_only_refusal))
    assert fake_ollama.rewrite_calls == []
    assert resp.yeni_soru is None
    assert resp.bulunamadi is False

    # 2) Geçmişte hem geçerli hem ret turu varsa, yeniden yazıcıya yalnızca geçerli tur gönderilir
    req_mixed = ChatRequest(
        soru="Staj saydırma için hangi belgeler gerekli?",
        gecmis=[
            HistoryTurn(soru="Staj için e-posta adresi nedir?", yanit="erasmus-staj@yildiz.edu.tr adresidir [1]."),
            HistoryTurn(
                soru="AGNO'su iki dönem üst üste 2'nin altında olan öğrenci staj belgesi alabilir mi?",
                yanit=NOT_FOUND_TEXT,
            ),
        ],
    )
    fake_ollama2 = _FakeOllama("Staj saydırma için hangi belgeler gereklidir?")
    pipe.ollama = fake_ollama2  # type: ignore[assignment]
    asyncio.run(pipe.aask(req_mixed))
    assert len(fake_ollama2.rewrite_calls) == 1
    user_prompt = fake_ollama2.rewrite_calls[0][1]["content"]
    assert "Staj için e-posta adresi nedir?" in user_prompt
    assert "AGNO" not in user_prompt

    # 3) scripts/pipeline.py yeniden_yaz_mesajlari da ret turlarını ayıklayıp dil düzeltme moduna düşer
    msgs = SP.yeniden_yaz_mesajlari(
        "30 gunluk stajı 15 15 diye bölebiliyor muyuz",
        [{"soru": "AGNO'su 2'nin altında...", "yanit": NOT_FOUND_TEXT}],
    )
    assert msgs[0]["content"] == SP.SORU_DUZELT_SISTEM
    assert "AGNO" not in msgs[1]["content"]


def test_followup_rewrite_falls_back_to_original_when_below_threshold():
    s = Settings(llm_backend="ollama")
    links = LinkRouter(s.links_path)
    docs = DocumentStore(s.veriseti_dir, s.belgeler_path, s.chunks_path)
    att_store = AttachmentStore(s)

    low_res = SearchResult(
        chunks=[],
        top_skor=0.18,
        esik=0.5,
        esik_gecti=False,
        retrieval_ms=3.0,
        rerank_ms=2.0,
        emb_key="bge-m3",
        reranker_key="bge-v2-m3",
        emb_cihaz="cpu",
        reranker_cihaz="cpu",
    )
    high_res = SearchResult(
        chunks=[
            (
                {
                    "chunk_id": "ce-staj#002",
                    "belge_id": "ce-staj",
                    "birim": "ce",
                    "baslik": "Staj Saydırma Esasları",
                    "metin": "Staj saydırma için sigorta dökümü ve staj saydırma dilekçesi gerekir.",
                },
                0.86,
            )
        ],
        top_skor=0.86,
        esik=0.5,
        esik_gecti=True,
        retrieval_ms=3.0,
        rerank_ms=2.0,
        emb_key="bge-m3",
        reranker_key="bge-v2-m3",
        emb_cihaz="cpu",
        reranker_cihaz="cpu",
    )

    class _QueryAwareSearch:
        def __init__(self) -> None:
            self.queries: list[str] = []

        async def asearch(self, query: str, **kwargs) -> SearchResult:
            self.queries.append(query)
            if "AGNO" in query:
                return low_res
            return high_res

    search = _QueryAwareSearch()
    pipe = RAGPipeline(s, search, links, docs, att_store)  # type: ignore[arg-type]
    pipe.ollama = _FakeOllama(
        rewritten="AGNO'su 2'nin altında kalan öğrencinin staj saydırma için sigorta dökümü dışında ne lazım?",
        answer="Sigorta dökümü dışında staj saydırma dilekçesi gerekir [1].",
    )  # type: ignore[assignment]

    async def _collect():
        events = []
        async for ev in pipe.astream(
            ChatRequest(
                soru="Staj saydırmada sigorta dökümü dışında ne lazım?",
                gecmis=[HistoryTurn(soru="Staj için e-posta adresi nedir?", yanit="erasmus-staj@yildiz.edu.tr [1].")],
            )
        ):
            events.append(ev)
        return events

    events = asyncio.run(_collect())
    event_names = [e["event"] for e in events]
    done_data = events[-1]["data"]
    assert "rewrite" not in event_names
    assert done_data["yeni_soru"] is None
    assert done_data["esik_gecti"] is True
    assert done_data["bulunamadi"] is False
    assert len(search.queries) == 2
    assert "AGNO" in search.queries[0]
    assert search.queries[1] == "Staj saydırmada sigorta dökümü dışında ne lazım?"
