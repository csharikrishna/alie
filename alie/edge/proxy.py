"""Inference provider protocol and transparent async Ollama passthrough."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
import json
import time
from typing import Any, Protocol, runtime_checkable

import httpx

from .config import EdgeConfig


@dataclass(frozen=True)
class UpstreamResponse:
    """Raw HTTP response returned by an inference provider."""

    status_code: int
    headers: dict[str, str]
    body: bytes


class UpstreamError(Exception):
    """Structured error raised before streaming starts or on transport failure."""

    def __init__(
        self,
        status_code: int,
        message: str,
        body: bytes | None = None,
        content_type: str = "application/json",
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.body = body
        self.content_type = content_type


@runtime_checkable
class InferenceProvider(Protocol):
    """Minimal async interface for local OpenAI-compatible inference backends."""

    async def list_models(self) -> UpstreamResponse:
        ...

    async def chat_completion(
        self,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> UpstreamResponse:
        ...

    def stream_chat_completion(
        self,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> AsyncIterator[bytes]:
        ...

    async def health(self) -> dict[str, Any]:
        ...

    def capabilities(self) -> dict[str, Any]:
        ...

    async def aclose(self) -> None:
        ...


def _pick_response_headers(headers: httpx.Headers) -> dict[str, str]:
    """Preserve safe content metadata headers without hop-by-hop headers."""
    out: dict[str, str] = {}
    for key in ("content-type", "x-request-id", "retry-after"):
        val = headers.get(key)
        if val is not None:
            out[key] = val
    return out


async def sse_with_keepalive(
    stream: AsyncIterator[bytes],
    keepalive_s: float,
) -> AsyncIterator[bytes]:
    """Yield upstream SSE chunks promptly; emit ``: keepalive`` only before first chunk."""
    if keepalive_s <= 0:
        async for chunk in stream:
            yield chunk
        return

    aiter = stream.__aiter__()
    first_chunk: bytes | None = None
    next_task: asyncio.Task[bytes] | None = None
    try:
        next_task = asyncio.create_task(aiter.__anext__())
        while True:
            try:
                done, _ = await asyncio.wait({next_task}, timeout=keepalive_s)
            except asyncio.CancelledError:
                next_task.cancel()
                try:
                    await next_task
                except (asyncio.CancelledError, StopAsyncIteration, Exception):
                    pass
                raise
            if next_task in done:
                try:
                    first_chunk = next_task.result()
                except StopAsyncIteration:
                    return
                break
            yield b": keepalive\n\n"

        if first_chunk is not None:
            yield first_chunk
        async for chunk in aiter:
            yield chunk
    finally:
        if next_task is not None and not next_task.done():
            next_task.cancel()
            try:
                await next_task
            except (asyncio.CancelledError, StopAsyncIteration, Exception):
                pass
        aclose = getattr(aiter, "aclose", None)
        if callable(aclose):
            await aclose()


class OllamaProvider:
    """Transparent async HTTP passthrough to an external Ollama ``/v1`` server.

    Uses a single reusable ``httpx.AsyncClient`` with ``trust_env=False`` and
    bounded pool limits. Health probes are strictly passive HTTP GET requests
    (``/api/tags`` falling back to ``/v1/models``) and never invoke the ``ollama`` CLI.
    """

    def __init__(self, config: EdgeConfig) -> None:
        self._config = config
        self._v1_url = config.upstream_v1_url
        self._root_url = config.upstream_root_url
        self._default_headers: dict[str, str] = {}
        if config.upstream_api_key:
            self._default_headers["Authorization"] = f"Bearer {config.upstream_api_key}"
        self._ps_cache_at: float = 0.0
        self._ps_cache_models: dict[str, int] = {}
        self._ps_cache_ttl_s: float = 10.0

        self._client = httpx.AsyncClient(
            trust_env=False,
            follow_redirects=False,
            limits=httpx.Limits(
                max_connections=config.upstream_max_connections,
                max_keepalive_connections=config.upstream_max_keepalive,
            ),
            timeout=httpx.Timeout(
                timeout=config.request_timeout_s,
                connect=min(10.0, config.request_timeout_s),
                read=config.request_timeout_s,
                write=min(30.0, config.request_timeout_s),
                pool=min(10.0, config.request_timeout_s),
            ),
        )

    def _build_headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        merged = dict(self._default_headers)
        if extra:
            merged.update(extra)
        return merged

    def capabilities(self) -> dict[str, Any]:
        return {
            "provider": "ollama",
            "openai_compatible": True,
            "streaming": True,
            "tools": True,
            "reasoning": True,
            "passive_probe": True,
            "upstream_base_url": self._v1_url,
        }

    async def health(self) -> dict[str, Any]:
        """Passive HTTP health probe via GET /api/tags (fallback: GET /v1/models)."""
        timeout = httpx.Timeout(timeout=self._config.health_timeout_s)
        headers = self._build_headers()

        for probe_path, url in (
            ("/api/tags", f"{self._root_url}/api/tags"),
            ("/v1/models", f"{self._v1_url}/models"),
        ):
            try:
                resp = await self._client.get(url, headers=headers, timeout=timeout)
            except httpx.HTTPError as exc:
                return {
                    "ok": False,
                    "probe": probe_path,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            if resp.status_code == 200:
                model_count: int | None = None
                try:
                    payload = resp.json()
                    if isinstance(payload, dict):
                        items = payload.get("models") if "models" in payload else payload.get("data")
                        if isinstance(items, list):
                            model_count = len(items)
                except ValueError:
                    pass
                return {
                    "ok": True,
                    "probe": probe_path,
                    "status_code": resp.status_code,
                    "model_count": model_count,
                }
            if resp.status_code != 404:
                return {
                    "ok": False,
                    "probe": probe_path,
                    "status_code": resp.status_code,
                }

        return {"ok": False, "probe": "/v1/models", "status_code": 404}

    async def loaded_models(self, *, force: bool = False) -> dict[str, int]:
        """Passive cached ``GET /api/ps`` returning ``{model_name: context_length}``.

        Never loads models or invokes the ``ollama`` CLI. Returns ``{}`` on error
        or when upstream is not Ollama so callers fall back safely.
        """
        now = time.monotonic()
        if not force and self._ps_cache_at and (now - self._ps_cache_at) < self._ps_cache_ttl_s:
            return dict(self._ps_cache_models)
        timeout = httpx.Timeout(timeout=min(2.0, self._config.health_timeout_s))
        found: dict[str, int] = {}
        try:
            async with self._client.stream(
                "GET",
                f"{self._root_url}/api/ps",
                headers=self._build_headers(),
                timeout=timeout,
            ) as resp:
                if resp.status_code == 200 and "json" in resp.headers.get("content-type", "").lower():
                    payload = json.loads((await resp.aread()).decode("utf-8"))
                    items = payload.get("models") if isinstance(payload, dict) else None
                    if isinstance(items, list):
                        for item in items:
                            if not isinstance(item, dict):
                                continue
                            ctx = item.get("context_length")
                            if isinstance(ctx, int) and not isinstance(ctx, bool) and ctx > 0:
                                for key in ("name", "model"):
                                    name = item.get(key)
                                    if isinstance(name, str) and name:
                                        found[name] = ctx
        except (httpx.HTTPError, ValueError, UnicodeDecodeError):
            found = {}
        self._ps_cache_at = now
        self._ps_cache_models = found
        return dict(found)

    async def loaded_context_length(self, model: str | None) -> int | None:
        if not model:
            return None
        models = await self.loaded_models()
        found = models.get(model)
        if found is None and self._config.upstream_kind == "ollama":
            canonical = model if ":" in model else model + ":latest"
            found = models.get(canonical)
            if found is None and canonical.endswith(":latest"):
                found = models.get(canonical[:-7])
        return found

    async def ensure_context_length(self, model: str, target_ctx: int) -> int | None:
        """Ask Ollama to reload ``model`` at ``target_ctx`` (no token generation).

        Returns the verified ``context_length`` from ``/api/ps`` after reload,
        or ``None`` if the reload failed or could not be confirmed.
        """
        timeout = httpx.Timeout(timeout=min(60.0, self._config.request_timeout_s))
        try:
            resp = await self._client.post(
                f"{self._root_url}/api/generate",
                json={
                    "model": model,
                    "prompt": "",
                    "stream": False,
                    "keep_alive": "30m",
                    "options": {"num_ctx": target_ctx},
                },
                headers=self._build_headers(),
                timeout=timeout,
            )
            if resp.status_code != 200:
                return None
        except httpx.HTTPError:
            return None
        models = await self.loaded_models(force=True)
        return models.get(model)

    async def list_models(self) -> UpstreamResponse:
        try:
            resp = await self._client.get(
                f"{self._v1_url}/models",
                headers=self._build_headers(),
            )
        except httpx.TimeoutException as exc:
            raise UpstreamError(504, f"Upstream timeout listing models: {exc}") from exc
        except httpx.HTTPError as exc:
            raise UpstreamError(502, f"Upstream error listing models: {exc}") from exc

        return UpstreamResponse(
            status_code=resp.status_code,
            headers=_pick_response_headers(resp.headers),
            body=resp.content,
        )

    async def chat_completion(
        self,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> UpstreamResponse:
        """Permissive JSON passthrough to POST /v1/chat/completions."""
        try:
            resp = await self._client.post(
                f"{self._v1_url}/chat/completions",
                json=payload,
                headers=self._build_headers(headers),
            )
        except httpx.TimeoutException as exc:
            raise UpstreamError(504, f"Upstream timeout during chat completion: {exc}") from exc
        except httpx.HTTPError as exc:
            raise UpstreamError(502, f"Upstream error during chat completion: {exc}") from exc

        return UpstreamResponse(
            status_code=resp.status_code,
            headers=_pick_response_headers(resp.headers),
            body=resp.content,
        )

    @asynccontextmanager
    async def open_chat_stream(
        self,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> AsyncIterator[AsyncIterator[bytes]]:
        """Validate upstream HTTP status before streaming any downstream bytes."""
        url = f"{self._v1_url}/chat/completions"
        try:
            async with self._client.stream("POST", url, json=payload, headers=self._build_headers(headers)) as resp:
                if resp.status_code != 200:
                    raise UpstreamError(
                        status_code=resp.status_code,
                        message=f"Upstream returned HTTP {resp.status_code}",
                        body=await resp.aread(),
                        content_type=resp.headers.get("content-type", "application/json"),
                    )
                if not resp.headers.get("content-type", "").lower().startswith("text/event-stream"):
                    raise UpstreamError(502, "Upstream did not return an SSE stream.")
                # aiter_bytes transparently decodes any HTTP content encoding.
                async def validated_stream() -> AsyncIterator[bytes]:
                    # Keep only a short suffix to detect a split terminal SSE line.
                    # Never rewrite or buffer the actual response.
                    suffix = b"\n"
                    done = False
                    async for chunk in resp.aiter_bytes():
                        if not chunk:
                            continue
                        scan = suffix + chunk
                        if b"\ndata: [DONE]\n" in scan or b"\ndata: [DONE]\r\n" in scan:
                            done = True
                        suffix = scan[-32:]
                        yield chunk
                    if not done:
                        raise UpstreamError(502, "Upstream SSE ended without a terminal DONE event.")

                yield validated_stream()
        except httpx.TimeoutException as exc:
            raise UpstreamError(504, "Upstream timeout during streaming.") from exc
        except httpx.HTTPError as exc:
            raise UpstreamError(502, "Upstream transport error during streaming.") from exc

    async def stream_chat_completion(
        self,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> AsyncIterator[bytes]:
        """Stream SSE, preserving event bytes without retries."""
        async with self.open_chat_stream(payload, headers) as stream:
            async for chunk in stream:
                if chunk:
                    yield chunk

    async def aclose(self) -> None:
        await self._client.aclose()


class LlamaCppProvider(OllamaProvider):
    """Pinned single-model llama-server; no Ollama probing or model reloads.

    Read-only native metadata is the context contract. Reject ambiguous/missing
    metadata, including multi-slot servers, rather than assume a context size.
    """

    def capabilities(self) -> dict[str, Any]:
        return {**super().capabilities(), "provider": "llamacpp", "context_probe": "/props"}

    async def _inspect(self) -> dict[str, Any]:
        timeout = self._config.health_timeout_s
        try:
            async def get(url: str) -> Any:
                response = await self._client.get(url, headers=self._build_headers(), timeout=timeout)
                response.raise_for_status()
                return response.json()

            health = await get(f"{self._root_url}/health")
            models = await get(f"{self._v1_url}/models")
            props = await get(f"{self._root_url}/props")
            model = self._config.runtime_model
            data = models["data"]
            if [item["id"] for item in data] != [model] or health.get("status") != "ok":
                raise ValueError("unexpected model or health")
            ctx = props["default_generation_settings"]["n_ctx"]
            if type(ctx) is not int or ctx < 1 or type(props.get("total_slots")) is not int or props["total_slots"] != 1:
                raise ValueError("single-slot context not verified")
            return {"ok": ctx >= self._config.context_window, "probe": "/props",
                    "model": model, "context_length": ctx, "context_source": "native"}
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            return {"ok": False, "probe": "/props", "error": "native model/single-slot context verification failed"}

    async def health(self) -> dict[str, Any]:
        # Fresh readiness; update the short-lived admission metadata simultaneously.
        result = await self._inspect()
        self._ps_cache_models = ({self._config.runtime_model: result["context_length"]} if result["ok"] else {})
        self._ps_cache_at = time.monotonic()
        return result

    async def loaded_models(self, *, force: bool = False) -> dict[str, int]:
        if force or not self._ps_cache_at or time.monotonic() - self._ps_cache_at >= self._ps_cache_ttl_s:
            await self.health()
        return dict(self._ps_cache_models)

    async def ensure_context_length(self, model: str, target_ctx: int) -> int | None:
        return None  # never mutate the server


def create_provider(config: EdgeConfig) -> OllamaProvider:
    return LlamaCppProvider(config) if config.upstream_kind == "llamacpp" else OllamaProvider(config)


def check_runtime_context(config: EdgeConfig, model: str, *, fix: bool = False) -> str:
    """Shared passive setup/startup check; only Ollama permits explicit alias repair."""
    if config.upstream_kind == "ollama":
        from .ollama_context import check_model_context
        return check_model_context(config, model, fix=fix)
    if fix or model != config.runtime_model:
        raise ValueError("llamacpp model must match runtime_model; alias repair is unsupported")

    async def verify() -> dict[str, Any]:
        provider = create_provider(config)
        try:
            return await provider.health()
        finally:
            await provider.aclose()

    result = asyncio.run(verify())
    if not result["ok"]:
        raise ValueError("llama.cpp must expose the exact model and sufficient single-slot context via /health, /v1/models and /props")
    return model
