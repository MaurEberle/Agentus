from __future__ import annotations

import queue
import threading
from typing import Any

from app.common.secrets import mask_obj
from app.run.limits import SSE_QUEUE_MAX

_subscribers: list[queue.Queue] = []
_lock = threading.Lock()


def _offer(q: queue.Queue, item: tuple[str, dict[str, Any]]) -> None:
    """Put ``item``; a full queue drops its oldest events instead.

    Analysis 2026-12-07 (E3): the size check and the put were two steps. Two threads
    publishing into a nearly full queue raised queue.Full, and that subscriber was
    dropped as dead: its stream sent only pings from then on and the page showed
    "disconnected" for good. A slow client now misses old events, it is not cut off.
    """
    for _ in range(4):
        try:
            q.put_nowait(item)
            return
        except queue.Full:
            try:
                q.get_nowait()
            except queue.Empty:
                pass


def publish(event: str, data: dict[str, Any]) -> None:
    payload = mask_obj(data)
    with _lock:
        subscribers = list(_subscribers)
    for q in subscribers:
        _offer(q, (event, payload))


def subscribe() -> queue.Queue:
    q: queue.Queue = queue.Queue(maxsize=SSE_QUEUE_MAX)
    with _lock:
        _subscribers.append(q)
    return q


def unsubscribe(q: queue.Queue) -> None:
    with _lock:
        if q in _subscribers:
            _subscribers.remove(q)
