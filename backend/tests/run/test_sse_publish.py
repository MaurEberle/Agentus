"""A full event queue drops old events, never the subscriber (analysis 2026-12-07, E3)."""

from __future__ import annotations

import queue
import threading

from app.run import sse
from app.run.limits import SSE_QUEUE_MAX


class _StaleSize(queue.Queue):
    """qsize() answers as if another thread's put had not landed yet: the moment of the race."""

    def qsize(self) -> int:
        return max(0, super().qsize() - 1)


def _drain(q: queue.Queue) -> list:
    items = []
    while True:
        try:
            items.append(q.get_nowait())
        except queue.Empty:
            return items


def test_queue_full_at_the_put_keeps_the_subscriber() -> None:
    # The size check and the put were two steps; between them another thread filled the
    # queue, put_nowait raised queue.Full and the subscriber was dropped as dead. Its
    # stream then sent only pings and the page showed "disconnected" for good.
    q = _StaleSize(maxsize=SSE_QUEUE_MAX)
    for index in range(SSE_QUEUE_MAX):
        q.put_nowait(("log", {"n": index}))
    with sse._lock:
        sse._subscribers.append(q)
    try:
        sse.publish("run", {"newest": True})
        assert q in sse._subscribers
        items = _drain(q)
        assert len(items) == SSE_QUEUE_MAX
        assert items[0][1] == {"n": 1}  # the oldest made room
        assert items[-1] == ("run", {"newest": True})
    finally:
        sse.unsubscribe(q)


def test_many_publishers_keep_a_full_queue_subscribed() -> None:
    q = sse.subscribe()
    try:
        for index in range(SSE_QUEUE_MAX):
            q.put_nowait(("log", {"n": index}))
        start = threading.Barrier(8)

        def burst(thread: int) -> None:
            start.wait()
            for index in range(200):
                sse.publish("log", {"thread": thread, "n": index})

        threads = [threading.Thread(target=burst, args=(number,)) for number in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert q in sse._subscribers
        items = _drain(q)
        # 1600 new events into a queue of 1000: the old ones made room, only new ones are left.
        assert len(items) == SSE_QUEUE_MAX
        assert all("thread" in data for _event, data in items)
    finally:
        sse.unsubscribe(q)
