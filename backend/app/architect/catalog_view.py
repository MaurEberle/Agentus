"""What the architect knows about components: the catalog plus what is set up right now.

The fixed part comes from ``resources/catalog/components.json``; the living part (MCP servers,
built-in tool parameters, guides) is read when asked. Models are not in the catalog; the
architect asks for them with its own tools (entwurf.md, 5.2).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from app.common.components import catalog_dir, catalog_hash, load_components, node_spec, node_types, tool_kinds

log = logging.getLogger("agentus.architect")

GUIDES = ("linear", "orchestrator", "knowledge", "router")

# What a server from each recipe is for, so the architect can weigh it against the built-in tools.
RECIPE_PURPOSE = {
    "excel": "Excel workbooks (.xlsx): list sheets, read ranges, write cells, create tables, copy sheets, format ranges. "
    "The only way to produce real Excel files; the built-in file_access tool writes plain text such as CSV.",
    "git": "Git in its root folder: status, diff, log, branches, commits. Alternative: terminal with git in restricted mode.",
    "github": "GitHub: repositories, issues, pull requests, code search (token from Settings).",
    "gitlab": "GitLab: projects, issues, merge requests (token from Settings).",
    "playwright": "A real browser: open pages, click, fill forms, read rendered pages, screenshots. "
    "For plain page fetches the built-in http and web_search tools are lighter.",
    "postgres": "PostgreSQL: inspect schemas and run SQL queries.",
    "atlassian": "Jira and Confluence: issues, pages, search.",
    "azure": "Azure resources and services.",
    "context7": "Current documentation of libraries and frameworks, for coding agents.",
    "linear": "Linear: issues, projects, comments.",
    "notion": "Notion pages and databases.",
    "sentry": "Sentry: errors, issues, events.",
    "slack": "Slack: channels, messages, users.",
}


def _short(text: object, limit: int = 140) -> str | None:
    value = " ".join(str(text or "").split())
    if not value:
        return None
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


def mcp_servers() -> list[dict[str, Any]]:
    """Configured MCP servers: id, name, enabled, status, recipe, purpose, root folder, tools.

    Tools carry their description once the server has run; before that the recipe's names.
    Empty when MCP is missing.
    """
    try:
        from app.db.settings import list_mcp_servers
        from app.mcp.recipe_loader import load_recipes
        from app.mcp.service import list_servers

        servers = list_servers()
        rows = {str(row.get("id")): row for row in list_mcp_servers()}
        recipes = {recipe.id: recipe for recipe in load_recipes()}
    except Exception:
        log.debug("mcp servers unavailable", exc_info=True)
        return []
    out = []
    for item in servers:
        cached = rows.get(item.id, {}).get("cached_tools") or []
        tools = [
            {key: value for key, value in (("name", str(tool["name"])), ("description", _short(tool.get("description")))) if value}
            for tool in cached
            if isinstance(tool, dict) and tool.get("name")
        ] or [{"name": name} for name in item.tool_names or []]
        recipe = recipes.get(item.recipe_id or "")
        out.append(
            {
                "id": item.id,
                "name": item.name,
                "enabled": item.enabled,
                "status": item.status,
                "recipe": item.recipe_id,
                "purpose": RECIPE_PURPOSE.get(item.recipe_id or ""),
                "needsRootPath": bool(recipe and recipe.needs_root and recipe.root_on_node),
                "tools": tools,
            }
        )
    return out


def mcp_overview_lines(servers: list[dict[str, Any]] | None = None) -> list[str]:
    """One line per MCP server for the system prompt: what it does, whether it can be used, its tools."""
    servers = mcp_servers() if servers is None else servers
    if not servers:
        return ["- none set up. The user can add servers (Excel, Git, GitHub, a browser, databases …) under Settings → MCP servers."]
    lines = []
    for server in servers:
        if not server["enabled"]:
            state = "disabled; the user must enable it under Settings → MCP servers before a network can use it"
        elif server.get("status") in {"error", "runtime_missing"}:
            state = f"enabled, status {server['status']}"
        else:
            state = "enabled"
        parts = [f"- {server['name']} ({state})."]
        if server.get("purpose"):
            parts.append(str(server["purpose"]))
        if server.get("needsRootPath"):
            parts.append("Its mcp node needs data.rootPath (a folder).")
        names = ", ".join(tool["name"] for tool in server["tools"][:20])
        parts.append(f"Tools: {names}." if names else "Tools: not listed yet.")
        lines.append(" ".join(parts))
    return lines


# What credentials of each kind are for: (heading, kinds, how a draft uses them, line when there is none).
_CREDENTIAL_GROUPS: tuple[tuple[str, tuple[str, ...], str, str | None], ...] = (
    (
        "Cloud language models",
        ("xai", "openai", "anthropic", "gemini", "openai_compat"),
        "data.credential of an llm node whose provider is that kind; openai, gemini and openai_compat also serve "
        "cloud embeddings (knowledge: data.embeddingCredential)",
        "none. Only local Ollama models can run; for a cloud model the user first adds a credential under Settings → Credentials",
    ),
    (
        "Web search",
        ("brave", "tavily", "exa", "searxng"),
        "data.credential of a web_search tool whose data.searchProvider is that kind",
        "none. web_search runs only with SearXNG until the user adds a Brave, Tavily or Exa credential under Settings → Credentials",
    ),
    ("Generic tokens", ("token",), "fit any model or embedding provider and HTTP tools", None),
    (
        "Other services",
        ("github", "azure", "gitlab", "slack", "notion", "atlassian", "linear", "postgres", "custom"),
        "for HTTP tools, sent only to the origin of their URL; MCP servers keep their own",
        None,
    ),
)
SEARCH_SERVICES = (
    "Web search services: brave, tavily and exa need a credential of their kind; searxng needs data.searchBaseUrl "
    "and a credential only if the instance asks for one."
)


_TAGS_SHOWN = 60


def tags_in_use() -> list[tuple[str, int]]:
    """The tags of the user's networks with how many carry each, most used first."""
    try:
        from app.db.networks import list_networks

        rows = list_networks()
    except Exception:
        log.debug("networks unavailable", exc_info=True)
        return []
    counts: dict[str, int] = {}
    spelled: dict[str, str] = {}
    for row in rows:
        for tag in {str(item).strip() for item in row.tags or [] if str(item).strip()}:
            key = tag.lower()
            spelled.setdefault(key, tag)
            counts[key] = counts.get(key, 0) + 1
    ranked = sorted(counts, key=lambda key: (-counts[key], spelled[key].lower()))
    return [(spelled[key], counts[key]) for key in ranked]


def tag_overview_lines(tags: list[tuple[str, int]] | None = None) -> list[str]:
    """The tags in use for the system prompt, so a new network gets the same words."""
    tags = tags_in_use() if tags is None else tags
    if not tags:
        return ["- None yet: choose short tags of your own in the user's language."]
    shown = ", ".join(f"{tag} ({count})" for tag, count in tags[:_TAGS_SHOWN])
    more = f" and {len(tags) - _TAGS_SHOWN} more" if len(tags) > _TAGS_SHOWN else ""
    return [f"- {shown}{more}"]


def credentials() -> list[dict[str, str]]:
    """Credentials set up in the app: id, name and kind, never a secret."""
    try:
        from app.db.credentials import list_credentials

        return [
            {"id": str(row["id"]), "name": str(row["name"]), "kind": str(row["kind"])} for row in list_credentials()
        ]
    except Exception:
        log.debug("credentials unavailable", exc_info=True)
        return []


def credential_overview_lines(rows: list[dict[str, str]] | None = None) -> list[str]:
    """One line per purpose for the system prompt: which credentials exist, how a draft uses them, what is missing."""
    rows = credentials() if rows is None else rows
    # Names need not be unique ('Test' for xAI, Brave and OpenAI): those get their id.
    counts: dict[str, int] = {}
    for row in rows:
        key = str(row["name"]).strip().lower()
        counts[key] = counts.get(key, 0) + 1

    def label(row: dict[str, str]) -> str:
        repeated = counts[str(row["name"]).strip().lower()] > 1 and row.get("id")
        return f"'{row['name']}' ({row['kind']}" + (f", id {row['id']})" if repeated else ")")

    lines = []
    for heading, kinds, use, missing in _CREDENTIAL_GROUPS:
        names = ", ".join(label(row) for row in rows if row["kind"] in kinds)
        if names:
            lines.append(f"- {heading}: {names}. Use: {use}.")
        elif missing:
            lines.append(f"- {heading}: {missing}.")
    lines.append(f"- {SEARCH_SERVICES}")
    if any(count > 1 for count in counts.values()):
        lines.append(
            "- Some credentials share a name. The draft picks the one whose kind fits the node; "
            "when that is still unclear, write the id instead of the name."
        )
    return lines


def live_catalog() -> dict[str, Any]:
    """The whole catalog for the module page: fixed part, fingerprint, MCP servers."""
    data = dict(load_components())
    data["hash"] = catalog_hash()
    data["mcpServers"] = mcp_servers()
    return data


def overview_lines() -> list[str]:
    """One line per node type and tool kind, for the system prompt."""
    lines = [f"- {spec['type']}: {spec['purpose']}" for spec in node_types()]
    kinds = ", ".join(f"{item['kind']} ({item['purpose']})" for item in tool_kinds())
    lines.append(f"- tool kinds: {kinds}")
    return lines


def _tool_kind_fields(kind: str) -> list[dict[str, Any]]:
    spec = node_spec("tool") or {"fields": []}
    fields = []
    for item in spec["fields"]:
        kinds = item.get("kinds")
        if kinds and kind not in kinds:
            continue
        fields.append({key: value for key, value in item.items() if key != "kinds"})
    return fields


def describe(name: str) -> dict[str, Any] | None:
    """A node type, a tool kind or an MCP server (by id or name), in detail."""
    key = (name or "").strip()
    spec = node_spec(key)
    if spec is not None:
        return {
            "nodeType": spec["type"],
            "purpose": spec["purpose"],
            "use": spec.get("use", ""),
            "fields": [item for item in spec["fields"] if not item.get("advanced")],
            "advancedFields": [item["key"] for item in spec["fields"] if item.get("advanced")],
            "ports": spec.get("ports", []),
            "dynamicOut": spec.get("dynamicOut"),
            "rules": spec.get("rules", []),
            "tips": spec.get("tips", []),
        }
    kind = next((item for item in tool_kinds() if item["kind"] == key), None)
    if kind is not None:
        return {
            "toolKind": kind["kind"],
            "purpose": kind["purpose"],
            "risk": kind.get("risk"),
            "fields": _tool_kind_fields(kind["kind"]),
            "note": "A tool node with this kind; set data.kind to it.",
        }
    lowered = key.lower()
    server = next(
        (item for item in mcp_servers() if item["id"] == key or str(item["name"]).lower() == lowered),
        None,
    )
    if server is not None:
        note = "An mcp node with data.mcpServer set to this name and data.mcpToolNames set to the tools the agent needs."
        if server.get("needsRootPath"):
            note += " It needs data.rootPath, an existing folder."
        if not server.get("enabled"):
            note += " The server is disabled: the user must enable it under Settings → MCP servers first."
        return {"mcpServer": server, "note": note}
    return None


def guide(pattern: str) -> str | None:
    """A building guide (resources/catalog/guides/<pattern>.md)."""
    name = (pattern or "").strip().lower()
    if name not in GUIDES:
        return None
    folder = catalog_dir()
    if folder is None:
        return None
    path = Path(folder) / "guides" / f"{name}.md"
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None
