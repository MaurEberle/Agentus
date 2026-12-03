from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.common.components import port_handles
from app.common.types import (
    EMBEDDING_NEEDS_CREDENTIAL,
    NEEDS_CREDENTIAL,
    PROVIDERS,
    SEARCH_PROVIDERS,
    credential_fits_provider,
    credential_fits_search,
)
from app.run.channels import agent_id_from_channel, normalize_channel_edges
from app.run.graph_models import (
    AgentNetworkDocument,
    GraphEdge,
    GraphNode,
    is_mcp_node,
    normalize_mcp_nodes,
)
from app.run.models import ValidationError
from app.run.node_values import knowledge_issues, llm_issues
from app.run.router_rules import branch_match, branch_pattern, branch_rows, pattern_error
from app.tools.file_access_tool import is_forbidden_root
from app.tools.kinds import FIRST_PARTY_KINDS

# Allowed handles per node type, from the component catalog (resources/catalog). Orchestrator
# and router outputs depend on the graph (channels, branches) and are checked further down.
# N13: types without inputs get an empty set, so an edge into a chat input fails.
_OUT_HANDLES = port_handles("out", static_only=True)
_IN_HANDLES = port_handles("in")


def _orchestrator_edge_ok(edge: GraphEdge, dst: GraphNode) -> bool:
    if edge.source_handle == "message":
        return dst.type in {"end", "router"} and edge.target_handle == "message"
    agent_id = agent_id_from_channel(edge.source_handle)
    return (
        agent_id == dst.id
        and dst.type == "agent"
        and edge.target_handle == "channel"
    )


def _max_calls_ok(data: dict) -> bool:
    """``maxCalls`` per run: absent/None is unlimited, otherwise a whole number >= 1."""
    raw = data.get("maxCalls")
    if raw is None:
        return True
    if isinstance(raw, bool) or not isinstance(raw, int):
        return False
    return raw >= 1


def _err(key: str, node_id: str | None = None) -> ValidationError:
    return ValidationError(node_id=node_id, message_key=key)


def _fed_by_orchestrator(doc: AgentNetworkDocument, router_id: str) -> bool:
    by_id = {node.id: node for node in doc.nodes}
    return any(
        edge.target == router_id
        and edge.target_handle == "message"
        and edge.source_handle == "message"
        and (src := by_id.get(edge.source)) is not None
        and src.type == "orchestrator"
        for edge in doc.edges
    )


def _router_target_types(doc: AgentNetworkDocument, router_id: str) -> set[str]:
    if _fed_by_orchestrator(doc, router_id):
        return {"end"}
    return {"agent", "router", "end"}


def _orchestrator_reaches_end(doc: AgentNetworkDocument, orch_id: str, by_id: dict[str, GraphNode]) -> bool:
    for edge in doc.edges:
        if edge.source != orch_id or edge.source_handle != "message":
            continue
        target = by_id.get(edge.target)
        if target is None:
            continue
        if target.type == "end":
            return True
        if target.type != "router":
            continue
        outs = [item for item in doc.edges if item.source == target.id]
        if outs and all(
            (dst := by_id.get(item.target)) is not None and dst.type == "end" for item in outs
        ):
            return True
    return False


def _chain_starts(doc: AgentNetworkDocument) -> list[str]:
    """Where a chain without orchestrator begins: the chat input, else agents nobody feeds."""
    chat = next((node for node in doc.nodes if node.type == "chat_input"), None)
    if chat is not None:
        return [chat.id]
    fed = {edge.target for edge in doc.edges if edge.target_handle == "message"}
    return [node.id for node in doc.nodes if node.type == "agent" and node.id not in fed]


def _chain_reaches_end(doc: AgentNetworkDocument, by_id: dict[str, GraphNode]) -> bool:
    """N13: a chain that never reaches an end node runs and then fails without a reason."""
    queue = list(_chain_starts(doc))
    seen: set[str] = set()
    while queue:
        node_id = queue.pop()
        if node_id in seen:
            continue
        seen.add(node_id)
        node = by_id.get(node_id)
        if node is not None and node.type == "end":
            return True
        queue.extend(edge.target for edge in doc.edges if edge.source == node_id and edge.target_handle == "message")
    return False


def _router_node_errors(doc: AgentNetworkDocument, node: GraphNode) -> list[ValidationError]:
    errors: list[ValidationError] = []
    names: list[str] = []
    handles: list[str] = []
    for row in branch_rows(node.data):
        handle = str(row.get("id") or "").strip()
        name = str(row.get("name") or "").strip()
        if not handle or handle == "default" or not name:
            errors.append(_err("graph.router.name", node.id))
            continue
        handles.append(handle)
        names.append(name.casefold())
        problem = pattern_error(branch_match(row), branch_pattern(row))
        if problem:
            errors.append(_err(problem, node.id))
    if len(names) != len(set(names)):
        errors.append(_err("graph.router.name", node.id))
    outs: dict[str, int] = {}
    for edge in doc.edges:
        if edge.source != node.id:
            continue
        outs[edge.source_handle] = outs.get(edge.source_handle, 0) + 1
    required = ["default", *handles]
    if any(outs.get(handle, 0) != 1 for handle in required) or any(handle not in required for handle in outs):
        errors.append(_err("graph.router.edge", node.id))
    return errors


def _has_cycle(doc: AgentNetworkDocument) -> bool:
    outgoing: dict[str, list[str]] = {node.id: [] for node in doc.nodes}
    for edge in doc.edges:
        if edge.source in outgoing:
            outgoing[edge.source].append(edge.target)
    visiting: set[str] = set()
    seen: set[str] = set()

    def visit(node_id: str) -> bool:
        if node_id in visiting:
            return True
        if node_id in seen:
            return False
        visiting.add(node_id)
        for nxt in outgoing.get(node_id, []):
            if visit(nxt):
                return True
        visiting.discard(node_id)
        seen.add(node_id)
        return False

    return any(visit(node.id) for node in doc.nodes)


def _knowledge_reason(source_path: str, data_dir: str) -> str | None:
    from app.run.knowledge import source_block_reason

    return source_block_reason(source_path, data_dir)


def folder_exists(path: str) -> bool:
    """A tool folder must exist before a run; a missing one failed every call (Dev Team run, 2026-11-17)."""
    try:
        return Path(path).expanduser().is_dir()
    except (OSError, ValueError):
        return False


def _check_tool_root(node, kind_key: str, errors: list) -> None:
    root = str(node.data.get("rootPath") or "").strip()
    if not root:
        errors.append(_err(f"graph.{kind_key}.root", node.id))
        return
    try:
        root_path = Path(root).expanduser()
        # "C:" alone is relative to Windows but meant as the drive (settings/model.ts says so too).
        bare_drive = len(root) == 2 and root[0].isalpha() and root[1] == ":"
        if bare_drive or is_forbidden_root(root_path):
            errors.append(_err(f"graph.{kind_key}.root", node.id))
            return
        if not root_path.is_absolute():
            # Its own message: "not a drive root" for travel/plans sent the architect in circles (2026-11-30).
            errors.append(_err(f"graph.{kind_key}.rootRelative", node.id))
            return
    except (ValueError, OSError):
        errors.append(_err(f"graph.{kind_key}.root", node.id))
        return
    if not folder_exists(root):
        errors.append(_err(f"graph.{kind_key}.rootMissing", node.id))


def _credential_kind(credential_id: str) -> str | None:
    """Kind of a stored credential; None when it is unknown or the store cannot answer."""
    from app.db.credentials import get_credential
    from app.db.errors import StoreUnavailable

    try:
        row = get_credential(credential_id)
    except StoreUnavailable:
        return None
    return str(row["kind"]) if row else None


def _credential_issues(credential_id: str, needed: bool, fits: Callable[[str], bool], missing_key: str) -> list[str]:
    """A credential a node needs is set and of a kind that works where it is used."""
    if not credential_id:
        return [missing_key] if needed else []
    kind = _credential_kind(credential_id)
    return ["graph.credential.kind"] if kind is not None and not fits(kind) else []


def _web_search_issues(data: dict[str, Any]) -> list[str]:
    """What a web search node needs to run: a known service, its key, for SearXNG its address."""
    from app.tools.web_search_tool import search_base_url

    provider = str(data.get("searchProvider") or "").strip().lower() or "brave"
    if provider not in SEARCH_PROVIDERS:
        return ["graph.webSearch.provider"]
    issues = ["graph.webSearch.baseUrl"] if provider == "searxng" and not search_base_url(data) else []
    credential_id = str(data.get("credentialId") or "").strip()
    issues += _credential_issues(
        credential_id,
        provider != "searxng",
        lambda kind: credential_fits_search(kind, provider),
        "graph.webSearch.credential",
    )
    return issues


def validate_document(
    doc: AgentNetworkDocument,
    *,
    data_dir: str,
    mcp_enabled: Callable[[str], bool] | None = None,
    mcp_root: Callable[[str], str | None] | None = None,
    mcp_available: bool = True,
) -> list[ValidationError]:
    doc = normalize_mcp_nodes(normalize_channel_edges(doc))
    errors: list[ValidationError] = []
    if not doc.nodes:
        errors.append(_err("graph.end.missing"))
        return errors
    if doc.schema_version != 1:
        errors.append(_err("graph.cycle") if False else _err("run.invalidNetwork"))
    ids = [n.id for n in doc.nodes]
    if len(ids) != len(set(ids)):
        errors.append(_err("run.invalidNetwork"))
    by_id = {n.id: n for n in doc.nodes}
    for edge in doc.edges:
        if edge.source not in by_id or edge.target not in by_id:
            errors.append(_err("graph.edge.invalid"))

    chats = [n for n in doc.nodes if n.type == "chat_input"]
    if len(chats) > 1:
        errors.append(_err("graph.chatInput.duplicate", chats[1].id))
    orchestrators = [n for n in doc.nodes if n.type == "orchestrator"]
    if len(orchestrators) > 1:
        errors.append(_err("graph.orchestrator.duplicate", orchestrators[1].id))
    if orchestrators:
        orch = orchestrators[0]
        chat_edges = [e for e in doc.edges if chats and e.source == chats[0].id]
        if not chats or not any(
            e.target == orch.id and e.target_handle == "message" for e in chat_edges
        ):
            errors.append(_err("graph.orchestrator.noChat", orch.id))
        if any(e.target != orch.id for e in chat_edges):
            errors.append(_err("graph.orchestrator.fanout", chats[0].id if chats else orch.id))
        if not _orchestrator_reaches_end(doc, orch.id, by_id):
            errors.append(_err("graph.orchestrator.noEnd", orch.id))
        llm_in = [e for e in doc.edges if e.target == orch.id and e.target_handle == "llm"]
        if len(llm_in) != 1:
            errors.append(_err("graph.orchestrator.noLlm", orch.id))
        has_agent = any(
            e.source == orch.id
            and e.target_handle == "channel"
            and (dst := by_id.get(e.target)) is not None
            and dst.type == "agent"
            for e in doc.edges
        )
        if not has_agent:
            errors.append(_err("graph.orchestrator.noAgents", orch.id))
    if not any(n.type == "end" for n in doc.nodes):
        errors.append(_err("graph.end.missing"))
    elif not orchestrators and _chain_starts(doc) and not _chain_reaches_end(doc, by_id):
        errors.append(_err("graph.chain.noEnd", chats[0].id if chats else None))
    if _has_cycle(doc):
        errors.append(_err("graph.cycle"))

    for edge in doc.edges:
        src = by_id.get(edge.source)
        dst = by_id.get(edge.target)
        if not src or not dst:
            continue
        if src.type == "router":
            allowed = _router_target_types(doc, src.id)
            if edge.target_handle != "message" or dst.type not in allowed:
                key = "graph.router.orchestrator" if _fed_by_orchestrator(doc, src.id) else "graph.router.target"
                errors.append(_err(key, src.id))
        elif src.type == "orchestrator":
            if not _orchestrator_edge_ok(edge, dst):
                errors.append(_err("graph.edge.invalid", src.id))
        elif src.type in _OUT_HANDLES and edge.source_handle not in _OUT_HANDLES[src.type]:
            errors.append(_err("graph.edge.invalid", src.id))
        if dst.type in _IN_HANDLES and edge.target_handle not in _IN_HANDLES[dst.type]:
            errors.append(_err("graph.edge.invalid", dst.id))
        if src.type == "knowledge" and not (dst.type == "agent" and edge.target_handle == "knowledge"):
            errors.append(_err("graph.edge.invalid", src.id))
        if src.type in {"tool", "mcp"} and not (
            dst.type in {"agent", "orchestrator"} and edge.target_handle == "tool"
        ):
            errors.append(_err("graph.edge.invalid", src.id))
        if src.type == "llm" and not (
            dst.type in {"agent", "orchestrator"} and edge.target_handle == "llm"
        ):
            errors.append(_err("graph.edge.invalid", src.id))

    has_chat = bool(chats)
    for node in doc.nodes:
        if node.type == "agent":
            llm_in = [
                e
                for e in doc.edges
                if e.target == node.id and e.target_handle == "llm"
            ]
            if len(llm_in) != 1:
                errors.append(_err("graph.agent.noLlm", node.id))
            channel_in = [
                e
                for e in doc.edges
                if e.target == node.id and e.target_handle == "channel"
            ]
            msg_in = [
                e
                for e in doc.edges
                if e.target == node.id and e.target_handle == "message"
            ]
            pipeline_out = [
                e
                for e in doc.edges
                if e.source == node.id and e.source_handle in {"message", "handoff"}
            ]
            if len(channel_in) > 1:
                errors.append(_err("graph.agent.channel", node.id))
            if channel_in and (msg_in or pipeline_out):
                errors.append(_err("graph.agent.mode", node.id))
            if orchestrators and not channel_in:
                errors.append(_err("graph.orchestrator.looseAgent", node.id))
            elif has_chat and not channel_in and not msg_in:
                errors.append(_err("graph.agent.noMessage", node.id))
        if node.type == "router":
            errors.extend(_router_node_errors(doc, node))
        if node.type == "llm":
            provider = str(node.data.get("provider") or "ollama")
            model = str(node.data.get("model") or "").strip()
            if provider not in PROVIDERS:
                errors.append(_err("graph.llm.credential", node.id))
            if not model:
                errors.append(_err("graph.llm.credential", node.id))
            if provider in NEEDS_CREDENTIAL:
                errors.extend(
                    _err(key, node.id)
                    for key in _credential_issues(
                        str(node.data.get("credentialId") or "").strip(),
                        True,
                        lambda kind, provider=provider: credential_fits_provider(kind, provider),
                        "graph.llm.credential",
                    )
                )
            errors.extend(_err(key, node.id) for key in llm_issues(node.data))
        if (node.type in {"tool", "mcp"} or is_mcp_node(node)) and not _max_calls_ok(node.data):
            errors.append(_err("graph.tool.maxCalls", node.id))
        if node.type == "mcp" or is_mcp_node(node):
            if not mcp_available:
                errors.append(_err("graph.mcp.unavailable", node.id))
            server_id = str(node.data.get("mcpServerId") or "").strip()
            if not server_id:
                errors.append(_err("graph.mcp.server", node.id))
            elif mcp_enabled is not None and not mcp_enabled(server_id):
                errors.append(_err("graph.mcp.disabled", node.id))
            else:
                from app.db.errors import StoreUnavailable
                from app.db.paths import local_app_data
                from app.db.settings import get_mcp_server
                from app.http.errors import AppError
                from app.mcp.recipe_loader import get_recipe
                from app.mcp.sandbox import validate_root_path

                try:
                    row = get_mcp_server(server_id) or {}
                except StoreUnavailable:
                    row = {}
                recipe_id = str(row.get("recipe_id") or "")
                recipe = get_recipe(recipe_id) if recipe_id else None
                if recipe and recipe.needs_root:
                    if recipe.root_on_node:
                        node_root = str(node.data.get("rootPath") or "").strip()
                        if not node_root:
                            errors.append(_err("graph.mcp.root", node.id))
                        else:
                            try:
                                validate_root_path(
                                    node_root,
                                    data_dir=Path(data_dir),
                                    app_home=local_app_data(),
                                )
                            except AppError:
                                errors.append(_err("graph.mcp.root", node.id))
                    elif mcp_root is not None and mcp_root(server_id) is None:
                        errors.append(_err("graph.mcp.root", node.id))
        if node.type == "tool":
            kind = str(node.data.get("kind") or "")
            if kind == "mcp":
                pass
            elif kind and kind not in FIRST_PARTY_KINDS:
                errors.append(_err("graph.mcp.server", node.id))
            if kind == "http" and str(node.data.get("credentialId") or "").strip():
                # H2: the credential is sent to the origin of this URL and nowhere else.
                from app.tools.http_tool import credential_origin

                if credential_origin(node.data) is None:
                    errors.append(_err("graph.http.credentialUrl", node.id))
            if kind == "web_search":
                errors.extend(_err(key, node.id) for key in _web_search_issues(node.data))
            if kind == "file_access":
                _check_tool_root(node, "fileAccess", errors)
            if kind == "terminal":
                _check_tool_root(node, "terminal", errors)
                mode = str(node.data.get("terminalMode") or "restricted").strip().lower()
                programs = node.data.get("terminalPrograms")
                if mode != "unrestricted" and isinstance(programs, list) and not programs:
                    errors.append(_err("graph.terminal.programs", node.id))
            if kind == "zip":
                _check_tool_root(node, "zip", errors)
        if node.type == "knowledge":
            path = str(node.data.get("sourcePath") or "")
            reason = _knowledge_reason(path, data_dir)
            if reason == "corpus":
                errors.append(_err("graph.knowledge.helpCorpus", node.id))
            elif reason == "data":
                errors.append(_err("graph.knowledge.dataDir", node.id))
            elif reason:
                errors.append(_err("graph.knowledge.path", node.id))
            errors.extend(_err(key, node.id) for key in knowledge_issues(node.data))
            embed = str(node.data.get("embeddingProvider") or "ollama")
            if embed in EMBEDDING_NEEDS_CREDENTIAL:
                errors.extend(
                    _err(key, node.id)
                    for key in _credential_issues(
                        str(node.data.get("embeddingCredentialId") or "").strip(),
                        True,
                        lambda kind, embed=embed: credential_fits_provider(kind, embed),
                        "graph.knowledge.credential",
                    )
                )
    return errors


def validate_stored(network_id: str, *, data_dir: str, **kwargs: Any) -> list[ValidationError]:
    from app.db.networks import get_network

    row = get_network(network_id)
    if row is None:
        return [_err("networks.notFound")]
    doc = AgentNetworkDocument.model_validate(row.document)
    return validate_document(doc, data_dir=data_dir, **kwargs)
