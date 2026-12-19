"""Collect observations at runtime. No issue data, network requests, logging or retries."""

from __future__ import annotations

import hmac
import json
import math
import os
import re
import time
from collections import deque
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from threading import Lock
from typing import TypeVar

import httpx

from .diagnose import ACTIONS, basic, diagnose

_LIMIT = 64 * 1024
_MISSING = object()
_Config = TypeVar("_Config")


def _get(obj, name, default=None):
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


@dataclass(frozen=True)
class Finding:
    """A suggested investigation. Only fixed labels and an optional HTTP status leave the probe."""

    code: str
    baseline: str
    evidence: str
    status: int | None = None

    @property
    def action(self) -> str:
        return ACTIONS[self.code]


@dataclass(repr=False)
class _Operation:
    key: bytes | None = None
    effort: str | None = None
    thinking: str | None = None
    attempted: bool = False
    stream_text: bool = False
    empty_tail: bool = False


class _Tap(httpx.SyncByteStream):
    """Read only as the host reads. Forward the original chunks and close."""

    def __init__(
        self,
        upstream: httpx.SyncByteStream,
        on_bytes: Callable[[bytes], None],
        on_end: Callable[[], None],
    ) -> None:
        self.upstream = upstream
        self.on_bytes, self.on_end = on_bytes, on_end

    def __iter__(self) -> Iterator[bytes]:
        for chunk in self.upstream:
            with suppress(Exception):
                self.on_bytes(chunk)
            yield chunk
        with suppress(Exception):
            self.on_end()

    def close(self) -> None:
        # A response may outlive the client. Drop closures that hold partial content
        # and the observer, even when the caller stopped iterating early.
        self.on_bytes = lambda _: None
        self.on_end = lambda: None
        self.upstream.close()


class Probe:
    """Use one instance per user/provider configuration. The callback gets fixed labels only."""

    def __init__(self, emit: Callable[[Finding], object], *, window_seconds: float = 120) -> None:
        if not callable(emit):
            raise TypeError("emit must be a callback")
        if not math.isfinite(window_seconds) or window_seconds < 0:
            raise ValueError("window_seconds must be finite and non-negative")
        self._emit = emit
        self._salt = os.urandom(32)
        self._op: ContextVar[_Operation | None] = ContextVar("byok_operation", default=None)
        self._recent: deque[tuple[float, bytes]] = deque(maxlen=64)
        self._lock = Lock()
        self._window = window_seconds

    def _tag(self, value: str) -> bytes:
        return hmac.digest(self._salt, value.encode(), "sha256")

    def _remember(self, tag: bytes) -> None:
        with self._lock:
            self._recent.append((time.monotonic(), tag))

    def _seen(self, tag: bytes) -> bool:
        cutoff = time.monotonic() - self._window
        with self._lock:
            return any(t >= cutoff and x == tag for t, x in self._recent)

    def _report(self, evidence, **facts):
        code = diagnose(facts)
        if code != "unknown":
            event = Finding(code, basic(facts), evidence, facts.get("status"))
            with suppress(Exception):
                self._emit(event)

    def attach(self, client: httpx.Client) -> Callable[[], None]:
        """Install once, before using the client. Returns a function to remove the hooks."""
        if not isinstance(client, httpx.Client):
            raise TypeError("A synchronous httpx.Client is required")
        hooks = client.event_hooks
        for name, callback in (("request", self._start), ("response", self._response)):
            if callback not in hooks[name]:
                hooks[name].append(callback)

        def detach() -> None:
            for name, callback in (("request", self._start), ("response", self._response)):
                with suppress(ValueError):
                    hooks[name].remove(callback)

        return detach

    @contextmanager
    def operation(self, settings: object | None = None) -> Iterator[None]:
        """Wrap a single operation, including iteration. Settings are pre-adapter values."""
        op = _Operation()
        with suppress(Exception):
            key = _get(settings, "api_key") or _get(settings, "llm_api_key")
            if isinstance(key, str) and key:
                op.key = self._tag(key)
            op.effort = _get(settings, "reasoning_effort")
            op.thinking = _get(_get(settings, "thinking"), "type")
        token = self._op.set(op)
        try:
            yield
        except (IndexError, AttributeError, TypeError):
            if op.stream_text and op.empty_tail:
                self._report("stream_tail_exception", stream_content=True, stream_error=True)
            raise
        finally:
            self._op.reset(token)

    @contextmanager
    def preflight(self) -> Iterator[None]:
        """Use only around a local-only launch or setup block, never a remote RPC."""
        op = _Operation()
        token = self._op.set(op)
        try:
            yield
        except Exception as exc:
            if not op.attempted:
                self._report(
                    "local_setup_exception", sent=False, local_error=True, error=type(exc).__name__
                )
            raise
        finally:
            self._op.reset(token)

    def resolved(self, config: _Config) -> _Config:
        """Observe an already resolved provider configuration before validation."""
        with suppress(Exception):
            op = self._op.get()
            actual = _get(config, "api_key", _MISSING)
            if op and op.key and actual is not _MISSING:
                if not actual or self._tag(actual) != op.key:
                    self._report("resolver_key_differs", configured_source=1, used_source=2)
        return config

    def _start(self, request: httpx.Request) -> None:
        op = self._op.get()
        if op:
            op.attempted = True
            op.stream_text = op.empty_tail = False

    def _response(self, response: httpx.Response) -> None:
        # Observability must never invalidate a provider response.
        with suppress(Exception):
            self._inspect(response)

    def _inspect(self, response: httpx.Response) -> None:
        req, status = response.request, response.status_code
        url = req.url
        listing = req.method == "GET" and url.path.endswith("/models")
        inference = req.method == "POST" and url.path.endswith(("/chat/completions", "/responses"))
        if not listing and not inference:
            return
        op = self._op.get()
        auth = req.headers.get("authorization", "")
        key = auth[7:] if auth.lower().startswith("bearer ") else req.headers.get("api-key")
        key_tag = self._tag(key or "")
        body = {}
        if inference and req.headers.get("content-type", "").startswith("application/json"):
            with suppress(ValueError, httpx.RequestNotRead):
                if len(req.content) <= _LIMIT:
                    body = json.loads(req.content)
        if not isinstance(body, dict):
            return
        facts = {"status": status}
        evidence = "provider_error"
        if op and op.key and key is not None and op.key != key_tag:
            facts.update(configured_source=1, used_source=2)
            evidence = "outgoing_key_differs"
        elif op and inference and body:
            effort = body.get("reasoning_effort", _get(body.get("reasoning"), "effort"))
            thinking = _get(body.get("thinking"), "type")
            if op.effort is not None and effort != op.effort:
                facts.update(configured_option=op.effort, sent_option=effort)
                evidence = "reasoning_effort_changed"
            elif op.thinking is not None and thinking != op.thinking:
                facts.update(configured_option=op.thinking, sent_option=thinking)
                evidence = "thinking_changed"

        if status < 300 and evidence != "provider_error":
            self._report(evidence, **facts)

        # Never record request text or endpoint URLs. Fingerprint comparable pairs in memory.
        scope = (
            url.scheme,
            url.host,
            url.port,
            url.query,
            key_tag,
            self._tag(req.headers.get("openai-project", "")),
            self._tag(req.headers.get("openai-organization", "")),
        )
        chat_tag = None
        if inference and body.get("model") and not body.get("stream"):
            common = {
                k: v
                for k, v in body.items()
                if k not in ("tools", "tool_choice", "parallel_tool_calls")
            }
            chat_tag = self._tag(repr((scope, url.path, json.dumps(common, sort_keys=True))))
        tools = bool(body.get("tools"))
        if status == 400 and tools and chat_tag and self._seen(chat_tag):
            facts.update(simple_call_ok=True, feature_failed="tools")
            if evidence == "provider_error":
                evidence = "matching_plain_chat"

        if "text/event-stream" in response.headers.get("content-type", "") and op:
            if response.headers.get("content-encoding", "identity") == "identity":
                self._stream(response, op)
            return

        def done(data):
            if status >= 400:
                err = _get(data, "error", data)
                if isinstance(err, dict):
                    err = err.get("message", "")
                self._report(evidence, error=err if isinstance(err, str) else "", **facts)
            if (
                status == 200
                and chat_tag
                and not tools
                and (_get(data, "choices") or _get(data, "output"))
            ):
                self._remember(chat_tag)
            if listing:
                entries = _get(data, "data")
                path = url.path
                prefix = re.sub(r"/v[0-9]+(?=/models$)", "", path)
                tag = self._tag(repr((scope, prefix)))
                if prefix == path and (status == 404 or (status == 200 and entries == [])):
                    self._remember(tag)
                elif (
                    prefix != path
                    and status == 200
                    and isinstance(entries, list)
                    and entries
                    and self._seen(tag)
                ):
                    self._report(
                        "versioned_discovery_worked",
                        same_request_changed_only="endpoint",
                        alternate_ok=True,
                    )

        if status >= 400 or listing or (chat_tag and not tools):
            self._json(response, done)

    @staticmethod
    def _json(response, done):
        if response.is_stream_consumed:
            raw = response.content
            done(_decode(raw) if len(raw) <= _LIMIT else {})
            return
        if response.headers.get("content-encoding", "identity") != "identity":
            done({})
            return
        buf = bytearray()

        def feed(chunk):
            if len(buf) <= _LIMIT:
                buf.extend(chunk[: _LIMIT + 1 - len(buf)])

        def finish():
            data = _decode(buf) if len(buf) <= _LIMIT else {}
            buf.clear()
            done(data)

        response.stream = _Tap(response.stream, feed, finish)

    @staticmethod
    def _stream(response, op):
        # Observe framing without changing the timing or chunk boundaries of iteration.
        partial = b""

        def feed(chunk):
            nonlocal partial
            if len(partial) + len(chunk) > _LIMIT:
                partial = b""
                return
            *lines, partial = (partial + chunk).split(b"\n")
            for line in lines:
                if not line.startswith(b"data:"):
                    continue
                data = _decode(line[5:].strip())
                choices = _get(data, "choices")
                if choices:
                    if _get(_get(choices[0], "delta"), "content"):
                        op.stream_text = True
                    op.empty_tail = False
                elif choices == [] and _get(data, "usage") is not None:
                    op.empty_tail = True

        response.stream = _Tap(response.stream, feed, lambda: None)


def _decode(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return {}
