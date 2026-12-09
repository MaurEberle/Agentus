"""Single httpx factory. Runtime, tools, help, and Ollama tags all use this."""

from __future__ import annotations

import ssl
import threading
from typing import Any

import httpx

USER_AGENT = "Agentus-Network/1.0"

_ssl_lock = threading.Lock()
_ssl_context: ssl.SSLContext | None = None


def ssl_context() -> ssl.SSLContext:
    """One SSL context for every client.

    Building one reads the CA bundle: 0.45 s for each of the many short-lived clients
    (every model call, tool call and Ollama request), analysis 2026-12-07. A context is
    safe to share between threads. A changed CA bundle needs an app restart.
    """
    global _ssl_context
    with _ssl_lock:
        if _ssl_context is None:
            _ssl_context = httpx.create_ssl_context()
        return _ssl_context


def client(
    *,
    timeout_sec: float = 15.0,
    unbounded_read: bool = False,
    **kwargs: Any,
) -> httpx.Client:
    """Return a configured ``httpx.Client`` (context-manager capable).

    ``follow_redirects`` is always false — the http tool follows redirects itself.
    Extra kwargs go to ``httpx.Client`` (e.g. ``transport=`` in tests).
    ``unbounded_read`` waits on the body until the caller closes the client.
    The LLM stream uses that so a live generation is not cut off at the first
    quiet gap; its own idle watch closes the client.
    """
    kwargs.pop("follow_redirects", None)
    kwargs.pop("timeout", None)
    kwargs.setdefault("verify", ssl_context())
    headers = httpx.Headers(kwargs.pop("headers", None))
    headers["User-Agent"] = USER_AGENT
    # Long read waits (LLM generate) must not also block connect for minutes.
    if unbounded_read or timeout_sec > 15.0:
        timeout: float | httpx.Timeout = httpx.Timeout(
            connect=10.0,
            read=None if unbounded_read else timeout_sec,
            write=min(60.0, max(timeout_sec, 15.0)),
            pool=10.0,
        )
    else:
        timeout = timeout_sec
    return httpx.Client(
        timeout=timeout,
        follow_redirects=False,
        headers=headers,
        **kwargs,
    )
