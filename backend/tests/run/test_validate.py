from __future__ import annotations

from app.run.graph_models import AgentNetworkDocument
from app.run.validate import validate_document
from tests.run.conftest import mini_doc


def test_two_chat_inputs() -> None:
    raw = mini_doc()
    raw["nodes"].append(
        {"id": "in2", "type": "chat_input", "position": {"x": 0, "y": 0}, "data": {}}
    )
    errors = validate_document(AgentNetworkDocument.model_validate(raw), data_dir="C:/data")
    assert any(e.message_key == "graph.chatInput.duplicate" for e in errors)


def _orchestrator_doc() -> dict:
    raw = mini_doc(requireInput=True)
    raw["nodes"] = [
        node for node in raw["nodes"] if node["id"] != "ag"
    ] + [
        {"id": "orch", "type": "orchestrator", "position": {"x": 0, "y": 0}, "data": {"systemPrompt": "leite"}},
        {"id": "ag", "type": "agent", "position": {"x": 0, "y": 0}, "data": {"displayName": "Schreiber", "systemPrompt": "sys"}},
    ]
    raw["edges"] = [
        {"id": "e1", "source": "in", "sourceHandle": "message", "target": "orch", "targetHandle": "message"},
        {"id": "e2", "source": "llm", "sourceHandle": "llm", "target": "orch", "targetHandle": "llm"},
        {"id": "e3", "source": "llm", "sourceHandle": "llm", "target": "ag", "targetHandle": "llm"},
        {"id": "e4", "source": "orch", "sourceHandle": "channel:ag", "target": "ag", "targetHandle": "channel"},
        {"id": "e5", "source": "orch", "sourceHandle": "message", "target": "end", "targetHandle": "message"},
    ]
    return raw


def test_orchestrator_requires_chat_llm_and_end() -> None:
    raw = _orchestrator_doc()
    raw["edges"] = [edge for edge in raw["edges"] if edge["id"] != "e5"]
    errors = validate_document(AgentNetworkDocument.model_validate(raw), data_dir="C:/data")
    assert any(e.message_key == "graph.orchestrator.noEnd" for e in errors)


def test_orchestrator_graph_is_valid() -> None:
    errors = validate_document(AgentNetworkDocument.model_validate(_orchestrator_doc()), data_dir="C:/data")
    assert errors == []


def test_orchestrator_accepts_a_tool_edge() -> None:
    from app.run.compile import compile_document

    raw = _orchestrator_doc()
    raw["nodes"].append(
        {
            "id": "files",
            "type": "tool",
            "position": {"x": 0, "y": 0},
            "data": {"kind": "file_access", "rootPath": "C:/stories"},
        }
    )
    raw["edges"].append(
        {
            "id": "et",
            "source": "files",
            "sourceHandle": "tool",
            "target": "orch",
            "targetHandle": "tool",
        }
    )
    doc = AgentNetworkDocument.model_validate(raw)
    assert validate_document(doc, data_dir="C:/data") == []
    compiled = compile_document(doc, network_id="n", network_name="mini")
    assert compiled.orchestrator is not None
    assert compiled.orchestrator.tool_kinds == ["file_access"]


def test_legacy_orchestrator_message_edge_is_a_channel() -> None:
    from app.run.compile import compile_document

    raw = _orchestrator_doc()
    for edge in raw["edges"]:
        if edge["id"] == "e4":
            edge["sourceHandle"] = "message"
            edge["targetHandle"] = "message"
    doc = AgentNetworkDocument.model_validate(raw)
    assert validate_document(doc, data_dir="C:/data") == []
    compiled = compile_document(doc, network_id="n", network_name="mini")
    assert compiled.orchestrator is not None
    assert compiled.orchestrator.agents == ["ag"]
    assert compiled.orchestrator.finals == ["end"]


def test_orchestrator_agent_is_not_also_a_chain() -> None:
    raw = _orchestrator_doc()
    raw["edges"].append(
        {
            "id": "e6",
            "source": "ag",
            "sourceHandle": "message",
            "target": "end",
            "targetHandle": "message",
        }
    )
    errors = validate_document(AgentNetworkDocument.model_validate(raw), data_dir="C:/data")
    assert any(e.message_key == "graph.agent.mode" for e in errors)


def test_orchestrator_requires_a_channel_on_every_agent() -> None:
    raw = _orchestrator_doc()
    raw["nodes"].append(
        {"id": "loose", "type": "agent", "position": {"x": 0, "y": 0}, "data": {"systemPrompt": "sys"}}
    )
    raw["edges"].append(
        {"id": "e6", "source": "llm", "sourceHandle": "llm", "target": "loose", "targetHandle": "llm"}
    )
    errors = validate_document(AgentNetworkDocument.model_validate(raw), data_dir="C:/data")
    assert any(e.message_key == "graph.orchestrator.looseAgent" for e in errors)


def test_cycle() -> None:
    raw = mini_doc()
    raw["edges"].append(
        {
            "id": "cycle",
            "source": "ag",
            "sourceHandle": "message",
            "target": "in",
            "targetHandle": "message",
        }
    )
    errors = validate_document(AgentNetworkDocument.model_validate(raw), data_dir="C:/data")
    assert any(e.message_key == "graph.cycle" for e in errors)


def test_knowledge_drive_root() -> None:
    raw = mini_doc()
    raw["nodes"].append(
        {
            "id": "kn",
            "type": "knowledge",
            "position": {"x": 0, "y": 0},
            "data": {"sourcePath": r"C:\\"},
        }
    )
    errors = validate_document(AgentNetworkDocument.model_validate(raw), data_dir="C:/data")
    assert any(e.message_key == "graph.knowledge.path" for e in errors)


def test_agent_without_message_is_not_a_missing_llm() -> None:
    raw = mini_doc()
    raw["edges"] = [edge for edge in raw["edges"] if edge["id"] != "e1"]
    errors = validate_document(AgentNetworkDocument.model_validate(raw), data_dir="C:/data")
    keys = [error.message_key for error in errors]
    assert "graph.agent.noMessage" in keys
    assert "graph.agent.noLlm" not in keys


def test_knowledge_inside_data_dir(tmp_path) -> None:
    data = tmp_path / "data"
    nested = data / "notes"
    nested.mkdir(parents=True)
    raw = mini_doc()
    raw["nodes"].append(
        {
            "id": "kn",
            "type": "knowledge",
            "position": {"x": 0, "y": 0},
            "data": {"sourcePath": str(nested)},
        }
    )
    errors = validate_document(
        AgentNetworkDocument.model_validate(raw),
        data_dir=str(data),
    )
    assert any(error.message_key == "graph.knowledge.dataDir" for error in errors)
    assert not any(error.message_key == "graph.knowledge.path" for error in errors)


def test_knowledge_help_corpus_folder(tmp_path) -> None:
    corpus = tmp_path / "agentus_network_rag_documents"
    corpus.mkdir()
    raw = mini_doc()
    raw["nodes"].append(
        {
            "id": "kn",
            "type": "knowledge",
            "position": {"x": 0, "y": 0},
            "data": {"sourcePath": str(corpus)},
        }
    )
    errors = validate_document(
        AgentNetworkDocument.model_validate(raw),
        data_dir=str(tmp_path / "data"),
    )
    assert any(error.message_key == "graph.knowledge.helpCorpus" for error in errors)


def test_knowledge_outside_data_dir_ok(tmp_path) -> None:
    folder = tmp_path / "stories"
    folder.mkdir()
    raw = mini_doc()
    raw["nodes"].append(
        {
            "id": "kn",
            "type": "knowledge",
            "position": {"x": 0, "y": 0},
            "data": {"sourcePath": str(folder)},
        }
    )
    errors = validate_document(
        AgentNetworkDocument.model_validate(raw),
        data_dir=str(tmp_path / "data"),
    )
    assert not any(e.message_key == "graph.knowledge.path" for e in errors)


def _with_mcp(raw: dict, *, node_type: str = "mcp", kind: str | None = None, server_id: str = "srv-1") -> dict:
    data: dict = {"mcpServerId": server_id}
    if kind:
        data["kind"] = kind
    raw["nodes"].append(
        {"id": "mcp1", "type": node_type, "position": {"x": 0, "y": 0}, "data": data}
    )
    raw["edges"].append(
        {
            "id": "em",
            "source": "mcp1",
            "sourceHandle": "tool",
            "target": "ag",
            "targetHandle": "tool",
        }
    )
    return raw


def test_mcp_node_needs_an_enabled_server() -> None:
    raw = _with_mcp(mini_doc(), server_id="")
    errors = validate_document(AgentNetworkDocument.model_validate(raw), data_dir="C:/data")
    assert any(e.message_key == "graph.mcp.server" for e in errors)


def test_mcp_node_rejects_a_disabled_server() -> None:
    raw = _with_mcp(mini_doc())
    errors = validate_document(
        AgentNetworkDocument.model_validate(raw),
        data_dir="C:/data",
        mcp_enabled=lambda _sid: False,
    )
    assert any(e.message_key == "graph.mcp.disabled" for e in errors)


def test_legacy_tool_kind_mcp_validates_as_mcp() -> None:
    raw = _with_mcp(mini_doc(), node_type="tool", kind="mcp")
    errors = validate_document(
        AgentNetworkDocument.model_validate(raw),
        data_dir="C:/data",
        mcp_enabled=lambda _sid: True,
    )
    assert not any(e.message_key.startswith("graph.mcp.") for e in errors)


def _with_http(raw: dict, data: dict) -> dict:
    raw["nodes"].append(
        {"id": "web", "type": "tool", "position": {"x": 0, "y": 0}, "data": {"kind": "http", **data}}
    )
    raw["edges"].append(
        {"id": "eh", "source": "web", "sourceHandle": "tool", "target": "ag", "targetHandle": "tool"}
    )
    return raw


def test_http_credential_needs_a_url() -> None:
    # H2: the credential is sent to the origin of the node URL and nowhere else.
    for data in ({"credentialId": "c-1"}, {"credentialId": "c-1", "url": "api.example.com"}):
        errors = validate_document(
            AgentNetworkDocument.model_validate(_with_http(mini_doc(), data)), data_dir="C:/data"
        )
        assert [e.message_key for e in errors] == ["graph.http.credentialUrl"]
        assert errors[0].node_id == "web"


def test_http_without_credential_or_with_url_is_valid() -> None:
    for data in ({}, {"url": ""}, {"credentialId": "c-1", "url": "https://api.example.com/v1"}):
        errors = validate_document(
            AgentNetworkDocument.model_validate(_with_http(mini_doc(), data)), data_dir="C:/data"
        )
        assert errors == []


def _keys(raw: dict) -> set[str]:
    errors = validate_document(AgentNetworkDocument.model_validate(raw), data_dir="C:/data")
    return {e.message_key for e in errors}


def test_chain_must_reach_an_end() -> None:
    """N13: a chain whose path never reaches the end node used to pass and then fail silently."""
    raw = mini_doc()
    assert "graph.chain.noEnd" not in _keys(raw)
    raw["edges"] = [edge for edge in raw["edges"] if edge["id"] != "e3"]
    assert "graph.chain.noEnd" in _keys(raw)


def test_chain_without_chat_input_starts_at_the_roots() -> None:
    raw = mini_doc()
    raw["nodes"] = [node for node in raw["nodes"] if node["id"] != "in"]
    raw["edges"] = [edge for edge in raw["edges"] if edge["id"] != "e1"]
    assert "graph.chain.noEnd" not in _keys(raw)
    raw["edges"] = [edge for edge in raw["edges"] if edge["id"] != "e3"]
    assert "graph.chain.noEnd" in _keys(raw)


def test_orchestrator_needs_an_agent() -> None:
    raw = _orchestrator_doc()
    raw["nodes"] = [node for node in raw["nodes"] if node["id"] != "ag"]
    raw["edges"] = [edge for edge in raw["edges"] if edge["id"] not in {"e3", "e4"}]
    assert "graph.orchestrator.noAgents" in _keys(raw)


def test_edge_into_a_chat_input_is_invalid() -> None:
    raw = mini_doc()
    raw["edges"].append(
        {"id": "back", "source": "ag", "sourceHandle": "message", "target": "in", "targetHandle": "message"}
    )
    assert "graph.edge.invalid" in _keys(raw)


# Stored credentials by id -> kind, for the kind check.
_STORED = {"brave-1": "brave", "tavily-1": "tavily", "searx-1": "searxng", "openai-1": "openai", "tok-1": "token"}


def _stored_credentials(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.db.credentials.get_credential",
        lambda cid: {"id": cid, "name": cid, "kind": _STORED[cid]} if cid in _STORED else None,
    )


def _with_search(raw: dict, data: dict) -> dict:
    raw["nodes"].append(
        {"id": "search", "type": "tool", "position": {"x": 0, "y": 0}, "data": {"kind": "web_search", **data}}
    )
    raw["edges"].append(
        {"id": "es", "source": "search", "sourceHandle": "tool", "target": "ag", "targetHandle": "tool"}
    )
    return raw


def test_web_search_needs_its_service_credential_or_a_searxng_address(monkeypatch) -> None:
    _stored_credentials(monkeypatch)
    cases = [
        ({}, ["graph.webSearch.credential"]),  # brave when unset
        ({"searchProvider": "exa"}, ["graph.webSearch.credential"]),
        ({"searchProvider": "bing", "credentialId": "brave-1"}, ["graph.webSearch.provider"]),
        ({"searchProvider": "searxng"}, ["graph.webSearch.baseUrl"]),
        ({"searchProvider": "searxng", "searchBaseUrl": "search.local"}, ["graph.webSearch.baseUrl"]),
        ({"searchProvider": "tavily", "credentialId": "brave-1"}, ["graph.credential.kind"]),
        ({"credentialId": "brave-1"}, []),
        ({"searchProvider": "Tavily", "credentialId": "tavily-1"}, []),
        ({"searchProvider": "searxng", "searchBaseUrl": "http://localhost:8888"}, []),
        ({"searchProvider": "searxng", "searchBaseUrl": "https://searx.example", "credentialId": "searx-1"}, []),
        # Unknown to the store (deleted): the kind check cannot judge it.
        ({"credentialId": "gone"}, []),
    ]
    for data, expected in cases:
        errors = validate_document(AgentNetworkDocument.model_validate(_with_search(mini_doc(), data)), data_dir="C:/data")
        assert [e.message_key for e in errors] == expected, data
        assert all(e.node_id == "search" for e in errors)


def test_cloud_models_and_embeddings_need_a_credential_of_their_kind(monkeypatch, tmp_path) -> None:
    _stored_credentials(monkeypatch)

    def llm_keys(data: dict) -> list[str]:
        raw = mini_doc()
        raw["nodes"][1]["data"] = {"model": "gpt-x", **data}
        return [e.message_key for e in validate_document(AgentNetworkDocument.model_validate(raw), data_dir="C:/data")]

    assert llm_keys({"provider": "openai"}) == ["graph.llm.credential"]
    assert llm_keys({"provider": "anthropic", "credentialId": "openai-1"}) == ["graph.credential.kind"]
    assert llm_keys({"provider": "openai", "credentialId": "openai-1"}) == []
    assert llm_keys({"provider": "anthropic", "credentialId": "tok-1"}) == []  # a generic token fits any provider
    assert llm_keys({"provider": "ollama", "credentialId": "brave-1"}) == []  # local models ignore credentials

    folder = tmp_path / "docs"
    folder.mkdir()

    def knowledge_keys(data: dict) -> list[str]:
        raw = mini_doc()
        raw["nodes"].append(
            {"id": "kn", "type": "knowledge", "position": {"x": 0, "y": 0}, "data": {"sourcePath": str(folder), **data}}
        )
        raw["edges"].append({"id": "ek", "source": "kn", "sourceHandle": "knowledge", "target": "ag", "targetHandle": "knowledge"})
        doc = AgentNetworkDocument.model_validate(raw)
        return [e.message_key for e in validate_document(doc, data_dir=str(tmp_path / "data"))]

    assert knowledge_keys({}) == []  # ollama embeddings
    assert knowledge_keys({"embeddingProvider": "gemini"}) == ["graph.knowledge.credential"]
    assert knowledge_keys({"embeddingProvider": "gemini", "embeddingCredentialId": "openai-1"}) == ["graph.credential.kind"]
    assert knowledge_keys({"embeddingProvider": "openai", "embeddingCredentialId": "openai-1"}) == []


def test_a_relative_root_gets_its_own_message() -> None:
    """Architect session 2026-11-30: travel/plans was reported as a drive root."""
    keys = {}
    for root in ("travel/plans", "./travel", "C:", "C:/", "", "C:/stories"):
        raw = mini_doc()
        raw["nodes"].append(
            {"id": "f", "type": "tool", "position": {"x": 0, "y": 0}, "data": {"kind": "zip", "rootPath": root}}
        )
        raw["edges"].append({"id": "ef", "source": "f", "sourceHandle": "tool", "target": "ag", "targetHandle": "tool"})
        errors = validate_document(AgentNetworkDocument.model_validate(raw), data_dir="C:/data")
        keys[root] = [e.message_key for e in errors]
    assert keys["travel/plans"] == ["graph.zip.rootRelative"]
    assert keys["./travel"] == ["graph.zip.rootRelative"]
    assert keys["C:"] == keys["C:/"] == keys[""] == ["graph.zip.root"]
    assert "graph.zip.rootRelative" not in keys["C:/stories"]
