"""Edits of an architect session are not lost to a parallel save (analysis 2026-12-07, E2).

save_session wrote the whole row. An edit saved between a turn's (or a start's) read
and its save was overwritten; a turn ending after Stop set the session active again.
"""

from __future__ import annotations

import threading

from app.architect import closing, loop
from app.architect import session as sessions
from app.db import architect as store


def test_a_starting_turn_waits_for_an_edit_and_reads_it(client, monkeypatch) -> None:
    row = sessions.create("anthropic", "claude", "cred")
    sessions.start(row.id)
    seen: list[store.ArchitectSessionRow] = []
    monkeypatch.setattr(loop, "_turn", lambda turn_row, text, locale, abort: seen.append(turn_row) or iter(()))
    try:
        with closing.idle(row.id) as editing:  # an edit in progress
            sender = threading.Thread(target=lambda: loop.send(row.id, "Hallo", "de"))
            sender.start()
            sender.join(0.3)
            assert sender.is_alive()  # the turn waits for the edit to be saved
            editing.brief = {"goal": "Ziel aus dem Steckbrief"}
            store.save_session(editing)
        sender.join(5)
        assert not sender.is_alive()
        assert seen and seen[0].brief == {"goal": "Ziel aus dem Steckbrief"}
        # Once the turn runs, an edit is refused rather than overwritten by the turn later.
        refused = client.patch(f"/api/architect/sessions/{row.id}", json={"title": "Neu"})
        assert refused.status_code == 409 and refused.json()["messageKey"] == "architect.busy"
    finally:
        sessions.set_generating(row.id, False)
        sessions.stop(row.id)


def test_a_turn_ending_after_stop_does_not_reopen_the_session(client) -> None:
    row = sessions.create("anthropic", "claude", "cred")
    sessions.start(row.id)
    turn_row = sessions.require(row.id)  # the turn's copy, read when it started
    sessions.stop(row.id)
    loop._finish(turn_row, "Antwort", [])
    saved = store.get_session(row.id)
    assert saved.state == "ended"
    assert [item.content for item in store.list_messages(row.id)] == ["Antwort"]


def test_start_keeps_an_edit_made_during_its_checks(client, monkeypatch) -> None:
    row = sessions.create("anthropic", "claude", "cred")
    real = sessions.check_model

    def _check(provider, model, credential_id):
        # The user edits the brief while the model is checked (that can take a minute).
        with closing.idle(row.id) as editing:
            editing.brief = {"goal": "Während des Starts"}
            store.save_session(editing)
        return real(provider, model, credential_id)

    monkeypatch.setattr(sessions, "check_model", _check)
    try:
        sessions.start(row.id)
        saved = store.get_session(row.id)
        assert saved.brief == {"goal": "Während des Starts"} and saved.state == "active"
    finally:
        sessions.stop(row.id)


def test_save_with_columns_leaves_the_others(client) -> None:
    row = sessions.create("anthropic", "claude", "cred")
    other = sessions.require(row.id)
    other.title = "Titel"
    store.save_session(other)
    row.state = "ended"
    store.save_session(row, columns=("state",))
    saved = store.get_session(row.id)
    assert (saved.state, saved.title) == ("ended", "Titel")
