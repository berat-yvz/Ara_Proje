"""Yerel Ollama (GGUF) ve Mock dil modeli istemcileri (async + SSE streaming)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from dataclasses import dataclass
from typing import Any, AsyncIterator, Optional

import httpx

from app import ensure_scripts_path
from app.config import Settings

ensure_scripts_path()
import prompt as P  # type: ignore  # noqa: E402

logger = logging.getLogger(__name__)

ORNEKLEME_DUSUNME = {"temperature": 0.6, "top_p": 0.95, "top_k": 20}


@dataclass
class LLMResult:
    yanit: str
    yanit_ham: str
    dusunme: Optional[str] = None
    girdi_token: Optional[int] = None
    cikti_token: Optional[int] = None
    sure_ms: float = 0.0
    token_sn: Optional[float] = None
    gpu_payi: Optional[float] = None
    model: str = ""
    backend: str = ""
    ilk_token_ms: Optional[float] = None  # akışta istekten ilk görünür token'a kadar


class _ThinkStreamFilter:
    """Streaming sırasında `<think>...</think>` bloklarını canlı olarak ayıklar."""

    def __init__(self) -> None:
        self._in_think = False
        self._buf = ""

    def feed(self, chunk: str) -> str:
        self._buf += chunk
        out: list[str] = []
        while self._buf:
            if self._in_think:
                end_idx = self._buf.find("</think>")
                if end_idx == -1:
                    # Kapanış etiketi henüz gelmedi; son 8 karakteri sınır için sakla
                    if len(self._buf) > 8:
                        self._buf = self._buf[-8:]
                    break
                self._buf = self._buf[end_idx + len("</think>") :]
                self._in_think = False
            else:
                start_idx = self._buf.find("<think>")
                if start_idx == -1:
                    # Kısmi `<think` olasılığı için son 6 karakteri tut
                    safe_len = max(0, len(self._buf) - 6)
                    if safe_len > 0:
                        out.append(self._buf[:safe_len])
                        self._buf = self._buf[safe_len:]
                    break
                if start_idx > 0:
                    out.append(self._buf[:start_idx])
                self._buf = self._buf[start_idx + len("<think>") :]
                self._in_think = True
        return "".join(out)

    def flush(self) -> str:
        if self._in_think:
            self._buf = ""
            return ""
        rest = self._buf
        self._buf = ""
        return rest


class OllamaClient:
    """Yerel Ollama HTTP API istemcisi (`scripts/generate_ollama.py` ile uyumlu)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.base_url = settings.ollama_base_url
        self._model_lock = asyncio.Lock()
        self._yuklu_model: Optional[str] = None
        self._http_client: Optional[httpx.AsyncClient] = None
        self._http_loop: Any = None
        self._durum_onbellek: tuple[float, bool, list[str]] = (0.0, False, [])

    def _http(self) -> httpx.AsyncClient:
        """Paylaşılan HTTP istemcisi. Her çağrıda yeni AsyncClient açmak (SSL bağlamı yükleme) Windows'ta
        istemci başına ~0,2 sn sürüyordu; istek başına 3 istemciyle ilk token ~0,5 sn gecikiyordu."""
        loop = asyncio.get_running_loop()
        if self._http_client is None or self._http_loop is not loop or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.settings.ollama_timeout_s, connect=10.0), trust_env=False
            )
            self._http_loop = loop
        return self._http_client

    @contextlib.asynccontextmanager
    async def _istemci(self) -> AsyncIterator[httpx.AsyncClient]:
        yield self._http()

    def _keep_alive(self) -> Any:
        """Ollama sayı ("-1" -> -1) ya da birimli süre ("30m") kabul eder; birimsiz metin 400 hatası verir."""
        ka = str(self.settings.ollama_keep_alive).strip()
        try:
            return int(ka)
        except ValueError:
            return ka

    async def ensure_model(self, model: str) -> None:
        """Model değişiminde diğer modelleri VRAM'den boşaltır (6 GB kartta iki model birlikte sığmıyor;
        keep_alive=-1 iken eski model kendiliğinden inmez). Aynı model için maliyet yok."""
        if self._yuklu_model == model:
            return
        async with self._model_lock:
            if self._yuklu_model == model:
                return
            try:
                async with self._istemci() as client:
                    r = await client.get(f"{self.base_url}/api/ps")
                    r.raise_for_status()
                    for m in r.json().get("models", []):
                        ad = m.get("name") or m.get("model")
                        if ad and ad != model:
                            await client.post(f"{self.base_url}/api/generate", json={"model": ad, "keep_alive": 0})
                            logger.info("Model boşaltıldı: %s", ad)
                self._yuklu_model = model
            except Exception:
                logger.warning("Model boşaltma denetimi başarısız (%s)", model, exc_info=True)

    async def rewrite(self, messages: list[dict[str, str]], *, model: Optional[str] = None) -> str:
        """Takip sorusunu tek başına anlaşılır hale getiren kısa, greedy çağrı (num_predict 80, düşünme kapalı)."""
        use_model = model or self.settings.ollama_model
        await self.ensure_model(use_model)
        body = self._build_body(use_model, messages, max_tokens=80, enable_thinking=False, stream=False)
        timeout = httpx.Timeout(self.settings.ollama_timeout_s, connect=10.0)
        async with self._istemci() as client:
            resp = await client.post(f"{self.base_url}/api/chat", json=body)
            if resp.status_code == 400 and "think" in resp.text:
                body.pop("think", None)
                resp = await client.post(f"{self.base_url}/api/chat", json=body)
            resp.raise_for_status()
            data = resp.json()
        metin = (data.get("message", {}).get("content") or "").strip()
        return " ".join(metin.split("\n")[0].split()) if metin else ""

    async def status_and_models(self, max_yas_sn: float = 0.0) -> tuple[bool, list[str]]:
        """Tek HTTP çağrısıyla Ollama erişilebilirliğini ve kurulu model listesini döner.
        max_yas_sn > 0: o kadar yeni bir sonuç varsa tekrar sorulmaz (her sohbet isteğinde sormamak için)."""
        t, ok, models = self._durum_onbellek
        if max_yas_sn > 0 and ok and time.monotonic() - t < max_yas_sn:
            return ok, models
        try:
            async with self._istemci() as client:
                r = await client.get(f"{self.base_url}/api/tags", timeout=2.5)
                if r.status_code != 200:
                    return False, []
                models = [m.get("name", "") for m in r.json().get("models", []) if m.get("name")]
                self._durum_onbellek = (time.monotonic(), True, models)
                return True, models
        except Exception:
            return False, []

    async def is_available(self) -> bool:
        ok, _ = await self.status_and_models()
        return ok

    async def list_models(self) -> list[str]:
        _, models = await self.status_and_models()
        return models

    async def gpu_share(self, model: str) -> Optional[float]:
        try:
            async with self._istemci() as client:
                r = await client.get(f"{self.base_url}/api/ps", timeout=2.5)
                r.raise_for_status()
                for m in r.json().get("models", []):
                    if m.get("name") == model or m.get("model") == model:
                        size = m.get("size") or 0
                        return round(m.get("size_vram", 0) / size, 3) if size else None
        except Exception:
            return None
        return None

    def _build_body(
        self,
        model: str,
        messages: list[dict[str, str]],
        *,
        max_tokens: int,
        enable_thinking: bool,
        stream: bool,
    ) -> dict[str, Any]:
        num_ctx = max(self.settings.ollama_num_ctx, 16384) if enable_thinking else self.settings.ollama_num_ctx
        options = {
            **(ORNEKLEME_DUSUNME if enable_thinking else {"temperature": 0, "top_k": 1}),
            "seed": 0,
            "num_predict": max_tokens,
            "num_ctx": num_ctx,
        }
        return {
            "model": model,
            "messages": messages,
            "stream": stream,
            "think": enable_thinking,
            "keep_alive": self._keep_alive(),
            "options": options,
        }

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        model: Optional[str] = None,
        max_tokens: Optional[int] = None,
        enable_thinking: Optional[bool] = None,
    ) -> LLMResult:
        use_model = model or self.settings.ollama_model
        use_max = max_tokens or self.settings.max_new_tokens
        use_think = self.settings.enable_thinking if enable_thinking is None else enable_thinking

        await self.ensure_model(use_model)
        body = self._build_body(
            use_model, messages, max_tokens=use_max, enable_thinking=use_think, stream=False
        )
        t0 = time.perf_counter()
        timeout = httpx.Timeout(self.settings.ollama_timeout_s, connect=10.0)
        async with self._istemci() as client:
            resp = await client.post(f"{self.base_url}/api/chat", json=body)
            if resp.status_code == 400 and "think" in resp.text and not use_think:
                body.pop("think", None)
                resp = await client.post(f"{self.base_url}/api/chat", json=body)
            resp.raise_for_status()
            data = resp.json()
            if data.get("error"):
                raise RuntimeError(f"Ollama hatası: {data['error']}")

        dt_ms = (time.perf_counter() - t0) * 1000.0
        raw_text = data.get("message", {}).get("content", "")
        eval_count = data.get("eval_count")
        eval_ns = data.get("eval_duration") or 0
        tok_s = round(eval_count / (eval_ns / 1e9), 1) if eval_count and eval_ns else None
        gpu_p = await self.gpu_share(use_model)

        return LLMResult(
            yanit=P.clean_answer(raw_text),
            yanit_ham=raw_text,
            dusunme=data.get("message", {}).get("thinking"),
            girdi_token=data.get("prompt_eval_count"),
            cikti_token=eval_count,
            sure_ms=round(dt_ms, 1),
            token_sn=tok_s,
            gpu_payi=gpu_p,
            model=use_model,
            backend="ollama",
        )

    async def stream(
        self,
        messages: list[dict[str, str]],
        *,
        model: Optional[str] = None,
        max_tokens: Optional[int] = None,
        enable_thinking: Optional[bool] = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """NDJSON akışı üzerinden `{"type": "token", "text": ...}` ve finalde `{"type": "final", "result": LLMResult}` üretir."""
        use_model = model or self.settings.ollama_model
        use_max = max_tokens or self.settings.max_new_tokens
        use_think = self.settings.enable_thinking if enable_thinking is None else enable_thinking

        await self.ensure_model(use_model)
        body = self._build_body(
            use_model, messages, max_tokens=use_max, enable_thinking=use_think, stream=True
        )
        t0 = time.perf_counter()
        timeout = httpx.Timeout(self.settings.ollama_timeout_s, connect=10.0)
        think_filter = _ThinkStreamFilter()
        raw_parts: list[str] = []
        thinking_parts: list[str] = []
        prompt_tokens: Optional[int] = None
        eval_count: Optional[int] = None
        eval_ns: int = 0
        ilk_token_ms: Optional[float] = None

        async with self._istemci() as client:
            for attempt in range(2):
                async with client.stream("POST", f"{self.base_url}/api/chat", json=body) as resp:
                    if resp.status_code == 400 and attempt == 0 and not use_think:
                        err_text = (await resp.aread()).decode("utf-8", errors="ignore")
                        if "think" in err_text:
                            body.pop("think", None)
                            continue
                        resp.raise_for_status()
                    resp.raise_for_status()

                    async for line in resp.aiter_lines():
                        if not line:
                            continue
                        obj = json.loads(line)
                        if obj.get("error"):
                            raise RuntimeError(f"Ollama hatası: {obj['error']}")
                        msg = obj.get("message") or {}
                        t_piece = msg.get("thinking")
                        if t_piece:
                            thinking_parts.append(t_piece)
                        piece = msg.get("content") or ""
                        if piece:
                            if not raw_parts:
                                ilk_token_ms = (time.perf_counter() - t0) * 1000.0
                            raw_parts.append(piece)
                            visible = think_filter.feed(piece)
                            if visible:
                                yield {"type": "token", "text": visible}
                        if obj.get("done"):
                            prompt_tokens = obj.get("prompt_eval_count")
                            eval_count = obj.get("eval_count")
                            eval_ns = obj.get("eval_duration") or 0
                            break
                break

        tail = think_filter.flush()
        if tail:
            yield {"type": "token", "text": tail}

        dt_ms = (time.perf_counter() - t0) * 1000.0
        raw_text = "".join(raw_parts)
        tok_s = round(eval_count / (eval_ns / 1e9), 1) if eval_count and eval_ns else None
        gpu_p = await self.gpu_share(use_model)

        yield {
            "type": "final",
            "result": LLMResult(
                yanit=P.clean_answer(raw_text),
                yanit_ham=raw_text,
                dusunme="".join(thinking_parts) or None,
                girdi_token=prompt_tokens,
                cikti_token=eval_count,
                sure_ms=round(dt_ms, 1),
                token_sn=tok_s,
                gpu_payi=gpu_p,
                model=use_model,
                backend="ollama",
                ilk_token_ms=round(ilk_token_ms, 1) if ilk_token_ms is not None else None,
            ),
        }


class MockClient:
    """Ollama servisi yokken veya testlerde deterministik yanıt üreten hafif istemci."""

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        model: Optional[str] = None,
        max_tokens: Optional[int] = None,
        enable_thinking: Optional[bool] = None,
    ) -> LLMResult:
        t0 = time.perf_counter()
        user_msg = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        excerpt = self._extract_first_doc_excerpt(user_msg)
        if excerpt:
            answer = f"[Mock Mod] İlgili belgede yer alan temel bilgi: {excerpt} [1]"
        else:
            answer = "Bu konuda elimdeki belgelerde bilgi bulunamadı."
        dt_ms = (time.perf_counter() - t0) * 1000.0
        return LLMResult(
            yanit=answer,
            yanit_ham=answer,
            girdi_token=max(1, len(user_msg) // 4),
            cikti_token=max(1, len(answer) // 4),
            sure_ms=round(dt_ms, 1),
            token_sn=100.0,
            model="mock",
            backend="mock",
        )

    async def stream(
        self,
        messages: list[dict[str, str]],
        *,
        model: Optional[str] = None,
        max_tokens: Optional[int] = None,
        enable_thinking: Optional[bool] = None,
    ) -> AsyncIterator[dict[str, Any]]:
        res = await self.generate(
            messages, model=model, max_tokens=max_tokens, enable_thinking=enable_thinking
        )
        words = res.yanit.split(" ")
        for idx, word in enumerate(words):
            piece = word if idx == 0 else f" {word}"
            yield {"type": "token", "text": piece}
            await asyncio.sleep(0.01)
        yield {"type": "final", "result": res}

    @staticmethod
    def _extract_first_doc_excerpt(user_msg: str) -> str:
        marker = "[1] "
        pos = user_msg.find(marker)
        if pos == -1:
            return ""
        block = user_msg[pos + len(marker) :]
        # Bir sonraki belge veya Soru: sınırına kadar al
        for stop in ("\n\n[2] ", "\n\nSoru:"):
            s_idx = block.find(stop)
            if s_idx != -1:
                block = block[:s_idx]
        lines = [ln.strip() for ln in block.splitlines() if ln.strip() and not ln.startswith("Kaynak:")]
        body = " ".join(lines[1:]) if len(lines) > 1 else " ".join(lines)
        body = " ".join(body.split())
        if len(body) > 260:
            body = body[:257].rstrip() + "..."
        return body
