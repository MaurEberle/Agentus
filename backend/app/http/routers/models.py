"""Installed models, local tags, delete, Hugging Face search, and Ollama pull."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import Field

from app.common.http import client
from app.db.model_tags import save_model_tags
from app.http.app import ApiModel
from app.llm.catalog import InstalledResponse, list_installed
from app.llm.hub import HubCardResponse, HubFilesResponse, HubSearchResponse, repo_card, repo_files, search_hub
from app.llm.downloads import (
    DownloadCreate,
    DownloadIds,
    DownloadList,
    enqueue,
    list_downloads,
    pause_all,
    pause_one,
    remove_downloads,
    resume_all,
    resume_one,
    stop_one,
)
from app.llm.ple import TableCheck, table_check
from app.llm.pull import pull_lines
from app.llm.usage import model_usages
from app.runtime.errors import raise_for_status
from app.runtime.ollama import resident_index, tag_key, unload
from app.runtime.urls import settings_roots
from app.run.controller import get_controller

router = APIRouter(tags=["models"])


class TagWrite(ApiModel):
    name: str
    tags: list[str] = Field(default_factory=list)


class TagWriteResult(ApiModel):
    name: str
    tags: list[str]


class DeleteBody(ApiModel):
    name: str
    unload: bool = False


class PullBody(ApiModel):
    model: str


def _blocks_for_run(name: str) -> bool:
    status = get_controller().service_status
    if status not in {"starting", "running", "stopping"}:
        return False
    return tag_key(name) in resident_index()


def _delete_upstream(name: str) -> None:
    url = f"{settings_roots()[0]}/api/delete"
    with client(timeout_sec=120.0) as http:
        response = http.request("DELETE", url, json={"model": name})
    if response.status_code == 404:
        return
    raise_for_status(response)


@router.get("/models", response_model=InstalledResponse, response_model_exclude_none=True)
def get_models() -> InstalledResponse:
    return list_installed()


@router.put("/models/tags", response_model=TagWriteResult)
def put_model_tags(body: TagWrite) -> TagWriteResult:
    name = body.name.strip()
    if not name:
        return TagWriteResult(name="", tags=[])
    return TagWriteResult(name=name, tags=save_model_tags(name, body.tags))


@router.post("/models/delete")
def post_delete(body: DeleteBody) -> JSONResponse:
    name = body.name.strip()
    usages = model_usages(name)
    if _blocks_for_run(name):
        usages.append({"kind": "run"})
    loaded = tag_key(name) in resident_index()
    if usages:
        return JSONResponse(
            status_code=409,
            content={"messageKey": "models.inUse", "usages": usages, "loaded": loaded},
        )
    if loaded and not body.unload:
        return JSONResponse(
            status_code=409,
            content={"messageKey": "models.loaded", "usages": [], "loaded": True},
        )
    if loaded:
        unload(name)
    _delete_upstream(name)
    return Response(status_code=204)


@router.get("/models/hub", response_model=HubSearchResponse, response_model_exclude_none=True)
def get_hub(
    search: str = "",
    pipeline: str = "text",
    size: str = "any",
    sort: str = "downloads",
    limit: int = 30,
    cursor: str = "",
    caps: str = "",
    without: str = "",
    context: int = 0,
    hide_installed: Annotated[bool, Query(alias="hideInstalled")] = False,
) -> HubSearchResponse:
    return search_hub(
        search=search,
        pipeline=pipeline,
        size=size,
        sort=sort,
        limit=limit,
        cursor=cursor or None,
        capabilities=caps,
        without=without,
        min_context=context,
        hide_installed=hide_installed,
    )


@router.get("/models/hub/files", response_model=HubFilesResponse, response_model_exclude_none=True)
def get_hub_files(repo_id: Annotated[str, Query(alias="id")]) -> HubFilesResponse:
    return repo_files(repo_id)


@router.get("/models/hub/card", response_model=HubCardResponse, response_model_exclude_none=True)
def get_hub_card(repo_id: Annotated[str, Query(alias="id")]) -> HubCardResponse:
    return repo_card(repo_id)


@router.get("/models/tables", response_model=TableCheck, response_model_exclude_none=True)
def get_tables(model: str, installed: bool = False) -> TableCheck:
    """Does the model need a Qwen4 n-gram table, and which files on the Hub fit it."""
    return table_check(model, installed=installed)


@router.get("/models/downloads", response_model=DownloadList, response_model_exclude_none=True)
def get_downloads() -> DownloadList:
    return list_downloads()


@router.post("/models/downloads", response_model=DownloadList, response_model_exclude_none=True)
def post_download(body: DownloadCreate) -> DownloadList:
    return enqueue(body)


@router.post("/models/downloads/pause", response_model=DownloadList, response_model_exclude_none=True)
def post_downloads_pause() -> DownloadList:
    return pause_all()


@router.post("/models/downloads/resume", response_model=DownloadList, response_model_exclude_none=True)
def post_downloads_resume() -> DownloadList:
    return resume_all()


@router.post("/models/downloads/remove", response_model=DownloadList, response_model_exclude_none=True)
def post_downloads_remove(body: DownloadIds) -> DownloadList:
    return remove_downloads(body.ids)


@router.post("/models/downloads/{download_id}/pause", response_model=DownloadList, response_model_exclude_none=True)
def post_download_pause(download_id: str) -> DownloadList:
    return pause_one(download_id)


@router.post("/models/downloads/{download_id}/resume", response_model=DownloadList, response_model_exclude_none=True)
def post_download_resume(download_id: str) -> DownloadList:
    return resume_one(download_id)


@router.post("/models/downloads/{download_id}/stop", response_model=DownloadList, response_model_exclude_none=True)
def post_download_stop(download_id: str) -> DownloadList:
    return stop_one(download_id)


@router.post("/models/pull")
def post_pull(body: PullBody) -> StreamingResponse:
    return StreamingResponse(pull_lines(body.model), media_type="application/x-ndjson")
