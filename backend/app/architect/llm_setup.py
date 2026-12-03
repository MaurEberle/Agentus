"""LLM nodes of a draft set up the way the editor sets them (fix/netz-architekt).

The architect names a model; for Ollama the draft then carries the exact installed tag, its kind
(dense or mixture of experts), the context length the inspector chooses (the model's maximum)
and, for MoE models, the inspector's automatic split of expert layers between GPU and RAM. A
model that changes drops the old model's sizing first. The architect reads what was set in the
tool result; a name that matches nothing installed, or several models, stays an error of the check.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from app.runtime.ollama import tag_key

log = logging.getLogger("agentus.architect")

# What belongs to one model and goes when the model changes (the inspector clears the same).
_SIZING = ("numCtx", "numGpu", "numGpuPercent", "numGpuLayers", "numCpuMoe", "gpuPlacement", "modelKind")


def _core(name: str) -> tuple[str, str]:
    """'hf.co/owner/Some-Model-GGUF:Q4_K_M' -> ('some-model', 'q4_k_m') for loose matching."""
    text = name.strip().lower()
    for prefix in ("hf.co/", "huggingface.co/"):
        if text.startswith(prefix):
            text = text[len(prefix) :]
    path, _, tag = text.partition(":")
    repo = path.split("/")[-1]
    repo = re.sub(r"[-_.]gguf$", "", repo)
    return repo, ("" if tag == "latest" else tag)


def resolve_installed(model: str, installed: dict[str, dict[str, Any]]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """The installed model meant by ``model``: the exact tag, else the one clear near match.

    Returns ``(info, [])`` when it is clear, ``(None, candidates)`` when several fit and
    ``(None, [])`` when nothing does.
    """
    exact = installed.get(tag_key(model))
    if exact is not None:
        return exact, []
    wanted, wanted_tag = _core(model)
    if not wanted:
        return None, []
    # Closest first: the same name, then the asked name inside an installed one, then an installed
    # name inside the asked one (only when it is most of it: "qwen3" must not match every Qwen).
    tiers: list[list[dict[str, Any]]] = [[], [], []]
    for info in installed.values():
        if info.get("embedding"):
            continue
        repo, tag = _core(str(info.get("name") or ""))
        if not repo or (wanted_tag and tag and wanted_tag != tag):
            continue
        if repo == wanted:
            tiers[0].append(info)
        elif wanted in repo:
            tiers[1].append(info)
        elif repo in wanted and len(repo) >= 0.6 * len(wanted):
            tiers[2].append(info)
    candidates = next((tier for tier in tiers if tier), [])
    if len(candidates) == 1:
        return candidates[0], []
    return None, candidates


def _pool_bytes() -> int:
    """VRAM of the GPUs that run models, as the inspector adds it up."""
    try:
        from app.run.resources import latest

        return sum(max(0, gpu.vram_total_bytes) for gpu in latest().gpus or [] if gpu.inference)
    except Exception:
        log.debug("gpu pool unavailable", exc_info=True)
        return 0


def _moe_split(tag: str, num_ctx: int, kv_cache: str | None) -> dict[str, Any] | None:
    """The inspector's automatic MoE placement (vram.ts fitMoe and moeAutoOffload)."""
    from app.runtime.vram_est import fit_moe, vram_profile, with_kv_cache

    pool = _pool_bytes()
    if pool <= 0:
        return None
    try:
        profile = with_kv_cache(vram_profile(tag), kv_cache)
    except Exception:
        log.debug("vram profile failed for %s", tag, exc_info=True)
        return None
    if profile is None:
        return None
    fit = fit_moe(profile, num_ctx=num_ctx, pool_bytes=pool)
    if fit is None:
        return None
    leading = max(0, profile.leading_dense_blocks or 0)
    cpu_experts = max(0, fit.expert_layers - fit.experts_on_gpu)
    return {
        "numGpuLayers": fit.attention_layers_on_gpu,
        "numCpuMoe": leading + cpu_experts if cpu_experts else 0,
        "expertsOnGpu": fit.experts_on_gpu,
        "expertLayers": fit.expert_layers,
        "ramGB": round(fit.ram_bytes / 1e9, 1),
    }


def setup_llm_nodes(
    draft: dict[str, Any],
    installed: dict[str, dict[str, Any]] | None,
    previous: dict[str, Any] | None = None,
    *,
    read_in: bool = False,
) -> list[str]:
    """Complete the Ollama LLM nodes of ``draft`` in place; return one note per change.

    Only new nodes and nodes whose model changed are set up, so a network read in to be changed
    keeps the sizing the user chose. Without a read-in network, a node never set up (no
    ``modelKind``) is completed too.
    """
    from app.runtime.model_stats import local_context_min

    if installed is None:
        return []
    before = {
        str(node.get("ref")): str((node.get("data") or {}).get("model") or "")
        for node in (previous or {}).get("nodes") or []
        if node.get("type") == "llm"
    }
    notes: list[str] = []
    for node in draft.get("nodes") or []:
        if node.get("type") != "llm":
            continue
        data = node.get("data") if isinstance(node.get("data"), dict) else {}
        node["data"] = data
        if str(data.get("provider") or "ollama") != "ollama":
            continue
        model = str(data.get("model") or "").strip()
        if not model:
            continue
        ref = str(node.get("ref"))
        changed = ref not in before or tag_key(before[ref]) != tag_key(model)
        if not changed and (read_in or data.get("modelKind")):
            continue
        info, _ = resolve_installed(model, installed)
        if info is None:
            continue  # the check names the problem
        tag = str(info["name"])
        if tag_key(before.get(ref, tag)) != tag_key(tag):
            # Another model: the old one's context and GPU split mean nothing for it.
            for key in _SIZING:
                data.pop(key, None)
        if tag != model:
            data["model"] = tag
            notes.append(f"'{ref}': '{model}' is installed as '{tag}'; the node uses that tag.")
        if info.get("pending"):
            # Kind and context unknown yet; without modelKind the next draft change sets them up.
            data.pop("modelKind", None)
            notes.append(f"'{ref}': Ollama has not reported {tag} yet; its kind and context follow with the next draft change.")
            continue
        moe = bool(info.get("moe"))
        if data.get("modelKind") != ("moe" if moe else "dense"):
            data["modelKind"] = "moe" if moe else "dense"
            notes.append(f"'{ref}': {tag} is a {'mixture-of-experts (MoE)' if moe else 'dense'} model.")
        context = info.get("context")
        if isinstance(context, int) and context > 0:
            current = data.get("numCtx")
            low = local_context_min(context)
            if isinstance(current, bool) or not isinstance(current, int) or not low <= current <= context:
                data["numCtx"] = context
                notes.append(f"'{ref}': context length {context}, the model's maximum (as the editor sets it).")
        if moe and not data.get("gpuPlacement") and not data.get("numGpuLayers") and not data.get("numGpuPercent"):
            split = _moe_split(tag, int(data.get("numCtx") or context or 4096), data.get("kvCacheType"))
            if split:
                data["gpuPlacement"] = "auto"
                data["numGpuLayers"] = split["numGpuLayers"]
                data["numCpuMoe"] = split["numCpuMoe"]
                notes.append(
                    f"'{ref}': MoE placement auto: {split['expertsOnGpu']} of {split['expertLayers']} expert layers on the GPU"
                    + (f", about {split['ramGB']} GB of experts in RAM." if split["numCpuMoe"] else ", nothing in RAM.")
                )
    return notes
