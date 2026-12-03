"""Credentials a draft needs, filled in when exactly one fits (fix/netz-architekt).

Cloud models, cloud embeddings and web search with Brave, Tavily or Exa run only with a
credential of the matching kind. When the draft leaves one out and the app has exactly one of
that kind, the draft takes it and the architect reads that in the tool result. With several or
none the field stays empty: the check names the gap, and the architect asks or says what to add.
A web search with a credential but no service takes the service of the credential's kind.
"""

from __future__ import annotations

from typing import Any

from app.architect.draft import Lookup, credential_fit, resolve_named
from app.common.types import EMBEDDING_NEEDS_CREDENTIAL, NEEDS_CREDENTIAL, SEARCH_PROVIDERS

# Search services that need a credential; SearXNG needs an address instead.
_KEYED_SEARCH = frozenset(("brave", "tavily", "exa"))


def _has(data: dict[str, Any], alias: str, target: str) -> bool:
    return bool(str(data.get(alias) or data.get(target) or "").strip())


def _only(credentials: list[dict[str, Any]], kinds: set[str] | frozenset[str]) -> dict[str, Any] | None:
    fitting = [row for row in credentials if row.get("kind") in kinds and row.get("name")]
    return fitting[0] if len(fitting) == 1 else None


def _reference(row: dict[str, Any], credentials: list[dict[str, Any]]) -> str:
    """The name, unless another credential of the same kind has it too: then the id."""
    name = str(row.get("name") or "").strip()
    twins = [
        item
        for item in credentials
        if str(item.get("name") or "").strip().lower() == name.lower() and item.get("kind") == row.get("kind")
    ]
    return name if len(twins) == 1 else str(row["id"])


def setup_credentials(draft: dict[str, Any], credentials: list[dict[str, Any]]) -> list[str]:
    """Set missing credentials of ``draft`` in place where exactly one fits; one note per node."""
    notes: list[str] = []
    for node in draft.get("nodes") or []:
        data = node.get("data")
        if not isinstance(data, dict):
            continue
        ref, node_type = node.get("ref"), node.get("type")
        if node_type == "llm":
            provider = str(data.get("provider") or "ollama")
            if provider in NEEDS_CREDENTIAL and not _has(data, "credential", "credentialId"):
                row = _only(credentials, {provider})
                if row:
                    data["credential"] = _reference(row, credentials)
                    notes.append(f"'{ref}': credential '{row['name']}', the only one for {provider}.")
        elif node_type == "knowledge":
            provider = str(data.get("embeddingProvider") or "ollama")
            if provider in EMBEDDING_NEEDS_CREDENTIAL and not _has(data, "embeddingCredential", "embeddingCredentialId"):
                row = _only(credentials, {provider})
                if row:
                    data["embeddingCredential"] = _reference(row, credentials)
                    notes.append(f"'{ref}': embedding credential '{row['name']}', the only one for {provider}.")
        elif node_type == "tool" and data.get("kind") == "web_search":
            provider = str(data.get("searchProvider") or "").strip().lower()
            if provider == "searxng":
                continue
            if not _has(data, "credential", "credentialId"):
                # Without a chosen service the one search credential decides it.
                row = _only(credentials, {provider} if provider else _KEYED_SEARCH)
                if row:
                    data["searchProvider"] = row["kind"]
                    data["credential"] = _reference(row, credentials)
                    notes.append(
                        f"'{ref}': web search with {row['kind']} and credential '{row['name']}', the only one that fits."
                    )
            elif not provider:
                # A credential without a service: its kind is the service (Reiseplaner, 2026-11-30).
                chosen = data.get("credential") or data.get("credentialId")
                found, _error = resolve_named(
                    "credentialId", chosen, Lookup(credentials=credentials), credential_fit("tool", "credentialId", data)
                )
                row = next((item for item in credentials if item.get("id") == found), None)
                if row is not None and row.get("kind") in SEARCH_PROVIDERS:
                    data["searchProvider"] = row["kind"]
                    notes.append(f"'{ref}': web search with {row['kind']}, the kind of credential '{row['name']}'.")
    return notes
