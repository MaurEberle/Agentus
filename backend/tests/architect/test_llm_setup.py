"""The architect sets up LLM nodes like the editor and sees the MCP servers of the app."""

from __future__ import annotations

from app.architect import catalog_view, llm_setup
from app.architect.llm_setup import resolve_installed, setup_llm_nodes
from app.architect.prompt import system_prompt

MOE = "hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-Claude-4.7-Opus-abliterated-i1-GGUF:Q4_K_M"
INSTALLED = {
    "qwen3:14b": {"name": "qwen3:14b", "tools": True, "moe": False, "context": 40960, "embedding": False},
    "qwen3:8b": {"name": "qwen3:8b", "tools": True, "moe": False, "context": 40960, "embedding": False},
    MOE.lower(): {"name": MOE, "tools": True, "moe": True, "context": 262144, "embedding": False},
    "nomic-embed-text": {"name": "nomic-embed-text:latest", "tools": False, "moe": False, "context": 2048, "embedding": True},
}


def _llm(ref: str, model: str, **data) -> dict:
    return {"ref": ref, "type": "llm", "data": {"provider": "ollama", "model": model, **data}}


def test_a_model_name_resolves_to_the_installed_tag() -> None:
    assert resolve_installed("Qwen3:14B", INSTALLED)[0]["name"] == "qwen3:14b"
    # The name the user saw in the screenshot: no hf.co, no owner, no quantization.
    found, _ = resolve_installed("Qwen3.6-35B-A3B-Claude-4.7-Opus-abliterated-i1", INSTALLED)
    assert found and found["name"] == MOE
    # Two tags of one model: unclear, so no guess.
    found, candidates = resolve_installed("qwen3", INSTALLED)
    assert found is None and {item["name"] for item in candidates} == {"qwen3:14b", "qwen3:8b"}
    assert resolve_installed("llama9:70b", INSTALLED) == (None, [])
    # Embedding models are never a near match for a chat model.
    assert resolve_installed("nomic-embed", INSTALLED) == (None, [])


def test_nodes_get_the_tag_kind_context_and_moe_placement(monkeypatch) -> None:
    monkeypatch.setattr(
        llm_setup,
        "_moe_split",
        lambda tag, ctx, kv: {"numGpuLayers": 41, "numCpuMoe": 12, "expertsOnGpu": 28, "expertLayers": 40, "ramGB": 7.5},
    )
    draft = {
        "nodes": [
            _llm("big", "Qwen3.6-35B-A3B-Claude-4.7-Opus-abliterated-i1"),
            _llm("small", "qwen3:14b", numCtx=8192),
            _llm("huge", "qwen3:8b", numCtx=10**7),
            {"ref": "cloud", "type": "llm", "data": {"provider": "anthropic", "model": "claude-opus-5-5"}},
        ]
    }
    notes = setup_llm_nodes(draft, INSTALLED)
    big, small, huge, cloud = (node["data"] for node in draft["nodes"])
    assert big["model"] == MOE and big["modelKind"] == "moe" and big["numCtx"] == 262144
    assert (big["gpuPlacement"], big["numGpuLayers"], big["numCpuMoe"]) == ("auto", 41, 12)
    # A chosen context inside the model's range stays; one beyond it is clamped to the maximum.
    assert small["modelKind"] == "dense" and small["numCtx"] == 8192 and "gpuPlacement" not in small
    assert huge["numCtx"] == 40960
    assert cloud == {"provider": "anthropic", "model": "claude-opus-5-5"}
    joined = " ".join(notes)
    assert MOE in joined and "MoE" in joined and "28 of 40 expert layers" in joined


def test_a_changed_model_drops_the_old_sizing_and_a_read_in_network_keeps_its_own(monkeypatch) -> None:
    monkeypatch.setattr(llm_setup, "_moe_split", lambda tag, ctx, kv: None)
    previous = {"nodes": [_llm("m", MOE, modelKind="moe", numCtx=65536, gpuPlacement="auto", numGpuLayers=41, numCpuMoe=12)]}
    draft = {"nodes": [_llm("m", "qwen3:14b", modelKind="moe", numCtx=65536, gpuPlacement="auto", numGpuLayers=41, numCpuMoe=12)]}
    setup_llm_nodes(draft, INSTALLED, previous)
    data = draft["nodes"][0]["data"]
    assert data["modelKind"] == "dense" and data["numCtx"] == 40960
    assert not {"gpuPlacement", "numGpuLayers", "numCpuMoe"} & set(data)
    # Read in to be changed: an untouched node keeps exactly what the user set.
    kept = {"nodes": [_llm("m", "qwen3:14b", numCtx=4096)]}
    assert setup_llm_nodes(kept, INSTALLED, {"nodes": [_llm("m", "qwen3:14b", numCtx=4096)]}, read_in=True) == []
    assert kept["nodes"][0]["data"] == {"provider": "ollama", "model": "qwen3:14b", "numCtx": 4096}


SERVERS = [
    {
        "id": "excel-1",
        "name": "Excel",
        "enabled": True,
        "status": "ok",
        "recipe": "excel",
        "purpose": catalog_view.RECIPE_PURPOSE["excel"],
        "needsRootPath": True,
        "tools": [{"name": "excel_write_to_sheet", "description": "Write values to a sheet"}, {"name": "excel_read_sheet"}],
    },
    {"id": "git-1", "name": "Git", "enabled": False, "status": "unknown", "recipe": "git", "purpose": None, "needsRootPath": False, "tools": []},
]


def test_the_system_prompt_lists_the_mcp_servers_and_asks_when_ways_compete(monkeypatch) -> None:
    lines = catalog_view.mcp_overview_lines(SERVERS)
    assert lines[0].startswith("- Excel (enabled).") and ".xlsx" in lines[0] and "data.rootPath" in lines[0]
    assert "excel_write_to_sheet, excel_read_sheet" in lines[0]
    assert "disabled" in lines[1] and "Settings → MCP servers" in lines[1] and "not listed yet" in lines[1]
    assert "none set up" in catalog_view.mcp_overview_lines([])[0]

    monkeypatch.setattr(catalog_view, "mcp_servers", lambda: SERVERS)
    prompt = system_prompt(locale="de", tool_names={"propose_create"}, brief={}, draft=None, check=None)
    assert "## MCP servers set up in this app" in prompt and "- Excel (enabled)." in prompt
    assert "ask the user which way to go" in prompt and "file_access only writes plain text" in prompt
    assert "modelKind (dense or MoE)" in prompt
