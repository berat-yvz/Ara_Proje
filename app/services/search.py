"""Hibrit arama (Dense + BM25 + RRF) ve Cross-Encoder yeniden sıralama servisi.

Tek kaynak ilkesi gereği tüm model yükleme ve puanlama çağrıları doğrudan
`scripts/embed.py` ve `scripts/retrieval.py` üzerinden yapılır; bloklamayan
FastAPI akışı için `starlette.concurrency.run_in_threadpool` ile sarılır.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np
from starlette.concurrency import run_in_threadpool

from app import ensure_scripts_path
from app.config import Settings, default_threshold_for

ensure_scripts_path()
import embed as E  # type: ignore  # noqa: E402
import retrieval as R  # type: ignore  # noqa: E402
from prompt import BIRIM  # type: ignore  # noqa: E402

logger = logging.getLogger(__name__)


@dataclass
class SearchResult:
    chunks: list[tuple[dict[str, Any], float]]
    top_skor: Optional[float]
    esik: Optional[float]
    esik_gecti: bool
    retrieval_ms: float
    rerank_ms: float
    emb_key: str
    reranker_key: Optional[str]
    emb_cihaz: str
    reranker_cihaz: str
    kapsam_uyarisi: Optional[str] = None


@dataclass
class _LoadingState:
    hazir: bool = False
    yukleniyor: bool = False
    mesaj: str = "Başlatılmadı"
    son_hata: Optional[str] = None
    aktif_emb: Optional[str] = None
    aktif_reranker: Optional[str] = None
    emb_cihaz: str = "cpu"
    reranker_cihaz: str = "cpu"


class SearchService:
    """Thread-safe, LRU=1 önbellekli ve async-uyumlu hibrit RAG arama servisi."""

    def __init__(self, settings: Settings, chunks: Optional[list[dict[str, Any]]] = None) -> None:
        self.settings = settings
        self.settings.apply_offline_env()
        self.chunks: list[dict[str, Any]] = chunks if chunks is not None else E.load_chunks()
        self.bm25 = R.BM25([c["embed_metin"] for c in self.chunks])
        self._birim_masks: dict[str, np.ndarray] = {}
        for b in BIRIM:
            self._birim_masks[b] = np.array([c.get("birim") == b for c in self.chunks], dtype=bool)

        self._lock = threading.Lock()
        self._emb_key: Optional[str] = None
        self._emb_model: Any = None
        self._emb_matrix: Optional[np.ndarray] = None

        self._reranker_key: Optional[str] = None
        self._reranker_model: Any = None

        self._state = _LoadingState(
            emb_cihaz=settings.resolve_device(settings.emb_device),
            reranker_cihaz=settings.resolve_device(settings.reranker_device),
        )

    def status(self) -> dict[str, Any]:
        return {
            "hazir": self._state.hazir,
            "yukleniyor": self._state.yukleniyor,
            "mesaj": self._state.mesaj,
            "son_hata": self._state.son_hata,
            "aktif_emb": self._state.aktif_emb,
            "aktif_reranker": self._state.aktif_reranker,
            "emb_cihaz": self._state.emb_cihaz,
            "reranker_cihaz": self._state.reranker_cihaz,
        }

    def _ensure_embedding_sync(self, emb_key: str) -> tuple[Any, np.ndarray]:
        if self._emb_key == emb_key and self._emb_model is not None and self._emb_matrix is not None:
            return self._emb_model, self._emb_matrix

        self._state.yukleniyor = True
        self._state.mesaj = f"Embedding modeli yükleniyor ({emb_key})..."
        self._state.son_hata = None
        try:
            if self._emb_model is not None:
                old = self._emb_model
                self._emb_model = None
                self._emb_key = None
                E.free(old)

            device = self.settings.resolve_device(self.settings.emb_device)
            matrix, _ = E.load_embeddings(emb_key, self.chunks)
            import torch

            # CPU'da bf16: bge-m3 bellek 2,4 -> 1,6 GB, sorgu 0,19 -> 0,08 sn, vektör fp32 ile kosinüs >= 0,998
            # (scripts/embed.py, calisma_notlari.md 5.9); 16 GB RAM'de dil modeliyle birlikte sayfalamayı önler
            model = E.load_model(emb_key, device=device, cpu_dtype=torch.bfloat16 if device == "cpu" else None)

            self._emb_matrix = matrix
            self._emb_model = model
            self._emb_key = emb_key
            self._state.aktif_emb = emb_key
            self._state.emb_cihaz = device
            self._state.mesaj = "Hazır"
            return model, matrix
        except Exception as exc:
            self._state.hazir = False
            self._state.son_hata = str(exc)
            self._state.mesaj = f"Embedding yükleme hatası: {exc}"
            logger.exception("Embedding modeli yüklenemedi (%s)", emb_key)
            raise
        finally:
            self._state.yukleniyor = False

    def _ensure_reranker_sync(self, reranker_key: Optional[str]) -> Any:
        if reranker_key is None:
            return None
        if self._reranker_key == reranker_key and self._reranker_model is not None:
            return self._reranker_model

        self._state.yukleniyor = True
        self._state.mesaj = f"Reranker yükleniyor ({reranker_key})..."
        self._state.son_hata = None
        try:
            if self._reranker_model is not None:
                old = self._reranker_model
                self._reranker_model = None
                self._reranker_key = None
                E.free(old)

            device = self.settings.resolve_device(self.settings.reranker_device)
            model = R.load_reranker(reranker_key, max_length=1024, device=device)

            self._reranker_model = model
            self._reranker_key = reranker_key
            self._state.aktif_reranker = reranker_key
            self._state.reranker_cihaz = device
            self._state.mesaj = "Hazır"
            return model
        except Exception as exc:
            self._state.hazir = False
            self._state.son_hata = str(exc)
            self._state.mesaj = f"Reranker yükleme hatası: {exc}"
            logger.exception("Reranker yüklenemedi (%s)", reranker_key)
            raise
        finally:
            self._state.yukleniyor = False

    def warmup_sync(self) -> None:
        with self._lock:
            self._ensure_embedding_sync(self.settings.emb_key)
            if self.settings.reranker_key:
                self._ensure_reranker_sync(self.settings.reranker_key)
            self._state.hazir = True
            self._state.mesaj = "Hazır"

    async def awarmup(self) -> None:
        await run_in_threadpool(self.warmup_sync)

    def _dense_top_k(self, q_emb: np.ndarray, matrix: np.ndarray, k: int, mask: Optional[np.ndarray]) -> np.ndarray:
        if mask is None:
            idx, _ = R.dense_search(q_emb, matrix, k=k)
            return idx
        scores = matrix @ q_emb
        scores = np.where(mask, scores, -np.inf)
        valid_count = int(mask.sum())
        if valid_count == 0:
            return np.array([], dtype=int)
        kk = min(k, valid_count)
        top = np.argpartition(-scores, kk - 1)[:kk]
        top = top[np.argsort(-scores[top])]
        return top

    def _bm25_top_k(self, query: str, k: int, mask: Optional[np.ndarray]) -> np.ndarray:
        if mask is None:
            idx, _ = self.bm25.search(query, k=k)
            return idx
        scores = self.bm25.scores(query)
        scores = np.where(mask, scores, -np.inf)
        valid_count = int(mask.sum())
        if valid_count == 0:
            return np.array([], dtype=int)
        kk = min(k, valid_count)
        top = np.argpartition(-scores, kk - 1)[:kk]
        top = top[np.argsort(-scores[top])]
        return top

    def search_sync(
        self,
        query: str,
        *,
        emb_key: Optional[str] = None,
        reranker_key: Optional[str] = "__DEFAULT__",
        threshold: Optional[float] = None,
        top_k: Optional[int] = None,
        top_n: Optional[int] = None,
        birim: Optional[str] = None,
    ) -> SearchResult:
        use_emb = emb_key or self.settings.emb_key
        if reranker_key == "__DEFAULT__":
            use_rr = self.settings.reranker_key
        elif reranker_key in (None, "", "none"):
            use_rr = None
        else:
            use_rr = reranker_key

        use_top_k = top_k or self.settings.top_k
        use_top_n = top_n or self.settings.top_n
        mask = self._birim_masks.get(birim) if birim and birim != "tumu" else None

        with self._lock:
            emb_model, emb_matrix = self._ensure_embedding_sync(use_emb)
            rr_model = self._ensure_reranker_sync(use_rr)
            self._state.hazir = True

            t0 = time.perf_counter()
            q_vec = E.encode(emb_model, use_emb, [query], "query")[0]
            dense_idx = self._dense_top_k(q_vec, emb_matrix, use_top_k, mask)
            bm_idx = self._bm25_top_k(query, use_top_k, mask)
            cand, scores = R.rrf([dense_idx, bm_idx], k=use_top_k)
            retrieval_ms = (time.perf_counter() - t0) * 1000.0

            rerank_ms = 0.0
            if rr_model is not None and len(cand) > 0:
                t1 = time.perf_counter()
                cand, scores = R.rerank(rr_model, query, cand, self.chunks)
                rerank_ms = (time.perf_counter() - t1) * 1000.0

            pairs = [(self.chunks[int(i)], float(s)) for i, s in list(zip(cand, scores))[:use_top_n]]
            top_skor = pairs[0][1] if pairs else None

            if use_rr is None:
                eff_threshold = None
                esik_gecti = bool(pairs)
            else:
                eff_threshold = threshold if threshold is not None else default_threshold_for(use_rr)
                esik_gecti = bool(top_skor is not None and (eff_threshold is None or top_skor >= eff_threshold))

            kapsam_uyarisi = None
            if mask is not None and not esik_gecti:
                # Seçili birimde eşik altı kaldıysa tüm birimlerde anlamlı bir eşleşme olup olmadığını kontrol et
                all_dense = self._dense_top_k(q_vec, emb_matrix, 5, None)
                if len(all_dense) > 0:
                    best_idx = int(all_dense[0])
                    best_sim = float(emb_matrix[best_idx] @ q_vec)
                    best_other_birim = self.chunks[best_idx].get("birim")
                    if best_other_birim and best_other_birim != birim and best_sim >= 0.62:
                        kapsam_uyarisi = (
                            f"Bu soru seçili birim yerine '{BIRIM.get(best_other_birim, best_other_birim)}' "
                            f"kapsamındaki belgelerle daha yakından ilgili görünüyor."
                        )

            return SearchResult(
                chunks=pairs,
                top_skor=top_skor,
                esik=eff_threshold,
                esik_gecti=esik_gecti,
                retrieval_ms=round(retrieval_ms, 1),
                rerank_ms=round(rerank_ms, 1),
                emb_key=use_emb,
                reranker_key=use_rr,
                emb_cihaz=self._state.emb_cihaz,
                reranker_cihaz=self._state.reranker_cihaz,
                kapsam_uyarisi=kapsam_uyarisi,
            )

    async def asearch(self, query: str, **kwargs: Any) -> SearchResult:
        return await run_in_threadpool(self.search_sync, query, **kwargs)

    def rerank_texts_sync(
        self, query: str, texts: list[str], top_n: int = 5, cand_k: int = 15
    ) -> list[tuple[int, float]]:
        """Uzun geçici PDF eki parçalarını BM25 + aktif GPU reranker ile sıralar."""
        if not texts:
            return []
        bm25 = R.BM25(texts)
        cand_k = min(len(texts), cand_k)
        cand_idx, bm_scores = bm25.search(query, k=cand_k)
        cand_list = [int(i) for i in cand_idx]
        if not cand_list:  # soruyla ortak kelime yok: ilk cand_k parça reranker'a
            cand_list = list(range(cand_k))

        with self._lock:
            rr_model = self._reranker_model
            if rr_model is None and self.settings.reranker_key:
                try:
                    rr_model = self._ensure_reranker_sync(self.settings.reranker_key)
                except Exception:
                    rr_model = None
            if rr_model is not None and cand_list:
                scores = np.asarray(
                    rr_model.predict(
                        [(query, texts[i]) for i in cand_list],
                        batch_size=16,
                        show_progress_bar=False,
                    ),
                    dtype=np.float32,
                )
                order = np.argsort(-scores)[:top_n]
                return [(cand_list[int(o)], float(scores[int(o)])) for o in order]

        return [(int(i), float(s)) for i, s in list(zip(cand_idx, bm_scores))[:top_n]]

    async def arerank_texts(
        self, query: str, texts: list[str], top_n: int = 5, cand_k: int = 15
    ) -> list[tuple[int, float]]:
        return await run_in_threadpool(self.rerank_texts_sync, query, texts, top_n, cand_k)
