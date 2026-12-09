"""HTTP v1 contract from python_backend_api.md.

Not a domain module. Routers implement these paths; they do not invent extras.
``offen (nach Bau)`` is omitted on purpose.
"""

from __future__ import annotations

from dataclasses import dataclass

# Router module that owns the path once that coding prompt lands.
# All v1 owners are live after python_backend_run.md.

META = "meta"
SESSION = "session"
SETTINGS = "settings"
CREDENTIALS = "credentials"
DATA_LOCATION = "data_location"
RUNTIME = "runtime"
RUN = "run"
NETWORKS = "networks"
PROMPTS = "prompts"
MODELS = "models"
MCP = "mcp"
TOOLS = "tools"
HELP_CHAT = "help_chat"
RUNS = "runs"
ARCHITECT = "architect"


@dataclass(frozen=True)
class ContractRoute:
    method: str
    path: str
    owner: str


ROUTES: tuple[ContractRoute, ...] = (
    ContractRoute("GET", "/api/health", META),
    ContractRoute("GET", "/api/about", META),
    ContractRoute("POST", "/api/app/restart", META),
    ContractRoute("POST", "/api/app/open-logs", META),
    ContractRoute("GET", "/api/session", SESSION),
    ContractRoute("PUT", "/api/session/active-network", SESSION),
    ContractRoute("POST", "/api/run/start", RUN),
    ContractRoute("POST", "/api/run/stop", RUN),
    ContractRoute("GET", "/api/run", RUN),
    ContractRoute("GET", "/api/run/stream", RUN),
    ContractRoute("POST", "/api/run/chat", RUN),
    ContractRoute("GET", "/api/run/previous", RUN),
    ContractRoute("POST", "/api/run/chat/abort", RUN),
    ContractRoute("GET", "/api/networks", NETWORKS),
    ContractRoute("GET", "/api/networks/:id", NETWORKS),
    ContractRoute("POST", "/api/networks", NETWORKS),
    ContractRoute("PUT", "/api/networks/:id", NETWORKS),
    ContractRoute("PATCH", "/api/networks/:id", NETWORKS),
    ContractRoute("POST", "/api/networks/tags", NETWORKS),
    ContractRoute("DELETE", "/api/networks/:id", NETWORKS),
    ContractRoute("DELETE", "/api/networks", NETWORKS),
    ContractRoute("POST", "/api/networks/:id/duplicate", NETWORKS),
    ContractRoute("POST", "/api/networks/validate", NETWORKS),
    ContractRoute("POST", "/api/networks/:id/validate", NETWORKS),
    ContractRoute("GET", "/api/networks/:id/export", NETWORKS),
    ContractRoute("POST", "/api/networks/export", NETWORKS),
    ContractRoute("POST", "/api/networks/import", NETWORKS),
    ContractRoute("POST", "/api/networks/:id/knowledge/:nodeId/reindex", NETWORKS),
    ContractRoute("GET", "/api/prompts", PROMPTS),
    ContractRoute("POST", "/api/prompts", PROMPTS),
    ContractRoute("DELETE", "/api/prompts", PROMPTS),
    ContractRoute("POST", "/api/prompts/import", PROMPTS),
    ContractRoute("POST", "/api/prompts/export", PROMPTS),
    ContractRoute("GET", "/api/prompts/:id", PROMPTS),
    ContractRoute("PATCH", "/api/prompts/:id", PROMPTS),
    ContractRoute("DELETE", "/api/prompts/:id", PROMPTS),
    ContractRoute("POST", "/api/prompts/:id/duplicate", PROMPTS),
    ContractRoute("GET", "/api/prompts/:id/export", PROMPTS),
    ContractRoute("GET", "/api/models", MODELS),
    ContractRoute("PUT", "/api/models/tags", MODELS),
    ContractRoute("POST", "/api/models/delete", MODELS),
    ContractRoute("GET", "/api/models/hub", MODELS),
    ContractRoute("GET", "/api/models/hub/files", MODELS),
    ContractRoute("GET", "/api/models/hub/card", MODELS),
    ContractRoute("GET", "/api/models/tables", MODELS),
    ContractRoute("GET", "/api/models/downloads", MODELS),
    ContractRoute("POST", "/api/models/downloads", MODELS),
    ContractRoute("POST", "/api/models/downloads/pause", MODELS),
    ContractRoute("POST", "/api/models/downloads/resume", MODELS),
    ContractRoute("POST", "/api/models/downloads/remove", MODELS),
    ContractRoute("POST", "/api/models/downloads/:id/pause", MODELS),
    ContractRoute("POST", "/api/models/downloads/:id/resume", MODELS),
    ContractRoute("POST", "/api/models/downloads/:id/stop", MODELS),
    ContractRoute("POST", "/api/models/pull", MODELS),
    ContractRoute("GET", "/api/settings", SETTINGS),
    ContractRoute("PATCH", "/api/settings", SETTINGS),
    ContractRoute("GET", "/api/data-location", DATA_LOCATION),
    ContractRoute("POST", "/api/data-location", DATA_LOCATION),
    ContractRoute("GET", "/api/credentials", CREDENTIALS),
    ContractRoute("POST", "/api/credentials", CREDENTIALS),
    ContractRoute("PATCH", "/api/credentials/:id", CREDENTIALS),
    ContractRoute("DELETE", "/api/credentials/:id", CREDENTIALS),
    ContractRoute("POST", "/api/runtime/ping", RUNTIME),
    ContractRoute("GET", "/api/runtime/models", RUNTIME),
    ContractRoute("GET", "/api/runtime/model-stats", RUNTIME),
    ContractRoute("POST", "/api/runtime/test-llm", RUNTIME),
    ContractRoute("GET", "/api/runtime/resources", RUNTIME),
    ContractRoute("GET", "/api/runtime/ollama", RUNTIME),
    ContractRoute("POST", "/api/runtime/ollama/check", RUNTIME),
    ContractRoute("POST", "/api/runtime/ollama/update", RUNTIME),
    ContractRoute("POST", "/api/runtime/ollama/upgrade", RUNTIME),
    ContractRoute("POST", "/api/runtime/ollama/upgrade/cancel", RUNTIME),
    ContractRoute("GET", "/api/mcp/recipes", MCP),
    ContractRoute("GET", "/api/mcp/servers", MCP),
    ContractRoute("POST", "/api/mcp/servers", MCP),
    ContractRoute("PATCH", "/api/mcp/servers/:id", MCP),
    ContractRoute("POST", "/api/mcp/servers/:id/enabled", MCP),
    ContractRoute("POST", "/api/mcp/servers/:id/ping", MCP),
    ContractRoute("DELETE", "/api/mcp/servers/:id", MCP),
    ContractRoute("GET", "/api/tools/catalog", TOOLS),
    ContractRoute("GET", "/api/help-chat/status", HELP_CHAT),
    ContractRoute("POST", "/api/help-chat/ping", HELP_CHAT),
    ContractRoute("GET", "/api/help-chat/messages", HELP_CHAT),
    ContractRoute("POST", "/api/help-chat/messages", HELP_CHAT),
    ContractRoute("POST", "/api/help-chat/abort", HELP_CHAT),
    ContractRoute("POST", "/api/help-chat/clear", HELP_CHAT),
    ContractRoute("GET", "/api/help-chat/reindex", HELP_CHAT),
    ContractRoute("POST", "/api/help-chat/reindex", HELP_CHAT),
    ContractRoute("GET", "/api/runs", RUNS),
    ContractRoute("GET", "/api/runs/calls", RUNS),
    ContractRoute("GET", "/api/runs/:id", RUNS),
    ContractRoute("GET", "/api/runs/:id/logs", RUNS),
    ContractRoute("DELETE", "/api/runs", RUNS),
    ContractRoute("POST", "/api/runs/purge", RUNS),
    ContractRoute("GET", "/api/networks/:id/versions", NETWORKS),
    ContractRoute("GET", "/api/networks/:id/versions/:v", NETWORKS),
    ContractRoute("PATCH", "/api/networks/:id/versions/:v", NETWORKS),
    ContractRoute("DELETE", "/api/networks/:id/versions/:v", NETWORKS),
    ContractRoute("POST", "/api/networks/:id/versions/:v/restore", NETWORKS),
    ContractRoute("GET", "/api/networks/:id/versions/:v/diff", NETWORKS),
    ContractRoute("POST", "/api/networks/:id/versions/:v/copy", NETWORKS),
    ContractRoute("POST", "/api/networks/:id/restore-run", NETWORKS),
    ContractRoute("GET", "/api/architect/catalog", ARCHITECT),
    ContractRoute("GET", "/api/architect/status", ARCHITECT),
    ContractRoute("GET", "/api/architect/examples", ARCHITECT),
    ContractRoute("POST", "/api/architect/examples/reindex", ARCHITECT),
    ContractRoute("POST", "/api/architect/model-check", ARCHITECT),
    ContractRoute("GET", "/api/architect/sessions", ARCHITECT),
    ContractRoute("POST", "/api/architect/sessions", ARCHITECT),
    ContractRoute("GET", "/api/architect/sessions/:id", ARCHITECT),
    ContractRoute("PATCH", "/api/architect/sessions/:id", ARCHITECT),
    ContractRoute("DELETE", "/api/architect/sessions/:id", ARCHITECT),
    ContractRoute("POST", "/api/architect/sessions/:id/start", ARCHITECT),
    ContractRoute("POST", "/api/architect/sessions/:id/stop", ARCHITECT),
    ContractRoute("POST", "/api/architect/sessions/:id/messages", ARCHITECT),
    ContractRoute("POST", "/api/architect/sessions/:id/abort", ARCHITECT),
    ContractRoute("POST", "/api/architect/sessions/:id/touch", ARCHITECT),
    ContractRoute("GET", "/api/architect/sessions/:id/export", ARCHITECT),
    ContractRoute("POST", "/api/architect/sessions/:id/load", ARCHITECT),
    ContractRoute("POST", "/api/architect/sessions/:id/proposal/dismiss", ARCHITECT),
    ContractRoute("GET", "/api/architect/sessions/:id/closing", ARCHITECT),
    ContractRoute("POST", "/api/architect/sessions/:id/apply", ARCHITECT),
)

# include_all module → owner tag
OWNER_BY_MODULE = {
    "app.http.routers.meta": META,
    "app.http.routers.settings": SETTINGS,
    "app.http.routers.credentials": CREDENTIALS,
    "app.http.routers.data_location": DATA_LOCATION,
    "app.http.routers.session": SESSION,
    "app.http.routers.runtime": RUNTIME,
    "app.http.routers.tools": TOOLS,
    "app.http.routers.mcp": MCP,
    "app.http.routers.networks": NETWORKS,
    "app.http.routers.prompts": PROMPTS,
    "app.http.routers.models": MODELS,
    "app.http.routers.run": RUN,
    "app.http.routers.runs": RUNS,
    "app.http.routers.help_chat": HELP_CHAT,
    "app.http.routers.architect": ARCHITECT,
}

STORE_IDS = frozenset({"settings", "help", "workspace", "history"})
SERVICE_STATUSES = frozenset(
    {"disconnected", "stopped", "starting", "running", "stopping", "error"}
)
PROVIDERS = frozenset({"ollama", "xai", "openai", "anthropic", "gemini", "openai_compat"})
ERROR_KEYS_400 = frozenset({"http.validation"})
NOT_FOUND_KEY = "http.notFound"


def normalize_path(path: str) -> str:
    """``/api/credentials/{credential_id}`` and ``/api/credentials/:id`` → same shape."""
    out: list[str] = []
    for part in path.strip("/").split("/"):
        if part.startswith("{") and part.endswith("}"):
            out.append(":p")
        elif part.startswith(":"):
            out.append(":p")
        else:
            out.append(part)
    return "/" + "/".join(out)


def route_key(method: str, path: str) -> tuple[str, str]:
    return method.upper(), normalize_path(path)
