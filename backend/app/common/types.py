"""Single source for provider and store literals. Import; do not redefine."""

from typing import Literal, get_args

Provider = Literal["ollama", "xai", "openai", "anthropic", "gemini", "openai_compat"]
PROVIDERS: tuple[Provider, ...] = get_args(Provider)
CLOUD_CATALOG_PROVIDERS: tuple[Provider, ...] = ("xai", "openai", "anthropic", "gemini")
NEEDS_CREDENTIAL: frozenset[Provider] = frozenset((*CLOUD_CATALOG_PROVIDERS, "openai_compat"))

HelpProvider = Literal["ollama", "xai", "openai", "anthropic", "gemini", "openai_compat", ""]
EmbeddingProvider = Literal["ollama", "openai", "gemini", "openai_compat", ""]
EMBEDDING_NEEDS_CREDENTIAL: frozenset[str] = frozenset(("openai", "gemini", "openai_compat"))

# Web search services; all but SearXNG (an address, a credential only if the instance wants one) need a key.
SearchProvider = Literal["brave", "tavily", "exa", "searxng"]
SEARCH_PROVIDERS: tuple[SearchProvider, ...] = get_args(SearchProvider)

CredentialKind = Literal[
    "xai",
    "openai",
    "anthropic",
    "gemini",
    "openai_compat",
    "brave",
    "tavily",
    "exa",
    "searxng",
    "github",
    "azure",
    "gitlab",
    "slack",
    "notion",
    "atlassian",
    "linear",
    "postgres",
    "token",
    "custom",
]
CREDENTIAL_KINDS: tuple[CredentialKind, ...] = get_args(CredentialKind)


def credential_fits_provider(kind: str, provider: str) -> bool:
    """A credential of ``kind`` for a model or embedding ``provider``; a generic token fits any (settings/model.ts)."""
    return kind == provider or kind == "token"


def credential_fits_search(kind: str, provider: str) -> bool:
    """A credential of ``kind`` for the web search ``provider`` (unset: brave)."""
    return kind == (provider or "brave")

ServiceStatus = Literal[
    "disconnected",
    "stopped",
    "starting",
    "running",
    "stopping",
    "error",
]

StoreId = Literal["settings", "help", "workspace", "history"]
STORE_IDS: tuple[StoreId, ...] = get_args(StoreId)

DataDirSource = Literal["config", "env", "portable", "default"]
RetentionDays = Literal[30, 90, 365]
