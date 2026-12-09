import { queryOptions, useQuery } from '@tanstack/react-query';
import { apiFetch, queryClient } from '@/api/client';
import type { DownloadList, HubCard, HubFiles, HubHit, InstalledModel, TableCheck } from '@/modules/models/model';

export async function listInstalled(): Promise<{ items: InstalledModel[]; messageKey?: string }> {
  return apiFetch('/models');
}

/**
 * The installed models. From a cold disk Ollama takes a while to report a model; until it
 * has, the model comes with `infoMissing` and the list asks again every few seconds.
 */
export const installedModelsQuery = queryOptions({
  queryKey: ['models'],
  queryFn: listInstalled,
  gcTime: Number.POSITIVE_INFINITY,
  refetchInterval: (query) => (query.state.data?.items.some((item) => item.infoMissing) ? 3000 : false),
});

export async function saveModelTags(edits: { name: string; tags: string[] }[]): Promise<void> {
  for (const edit of edits) {
    await apiFetch('/models/tags', { method: 'PUT', body: JSON.stringify(edit) });
  }
  await queryClient.invalidateQueries({ queryKey: ['models'], exact: true });
}

export async function searchHub(params: {
  search: string;
  pipeline: string;
  size: string;
  sort: string;
  limit: number;
  cursor?: string;
  /** Capabilities a model must have, and must not have (comma-separated). */
  caps?: string;
  without?: string;
  /** Minimum context window in tokens. */
  context?: number;
  hideInstalled?: boolean;
}, signal?: AbortSignal): Promise<{
  items: HubHit[];
  messageKey?: string;
  /** Seconds until Hugging Face takes requests again (with models.hub.rateLimited). */
  retryAfter?: number;
  hasNext: boolean;
  nextCursor?: string;
  pageSize: number;
}> {
  const query = new URLSearchParams({
    search: params.search,
    pipeline: params.pipeline,
    size: params.size,
    sort: params.sort,
    limit: String(params.limit),
  });
  if (params.cursor) query.set('cursor', params.cursor);
  if (params.caps) query.set('caps', params.caps);
  if (params.without) query.set('without', params.without);
  if (params.context) query.set('context', String(params.context));
  if (params.hideInstalled) query.set('hideInstalled', 'true');
  return apiFetch(`/models/hub?${query.toString()}`, { signal });
}

export async function hubFiles(id: string): Promise<HubFiles> {
  const query = new URLSearchParams({ id });
  return apiFetch(`/models/hub/files?${query.toString()}`);
}

export async function hubCard(id: string): Promise<HubCard> {
  const query = new URLSearchParams({ id });
  return apiFetch(`/models/hub/card?${query.toString()}`);
}

/** Worth asking again: the Hub was busy or slow, not "there is no card". */
export const PASSING_CARD_KEYS = new Set(['models.hub.rateLimited', 'models.hub.timeout', 'models.hub.unreachable', 'models.hub.failed']);

/** A repo's model card; shared by the hub and the installed tab, so each repo is asked once. */
export function useHubCardQuery(repo: string | null | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ['models', 'hub', 'card', (repo ?? '').toLowerCase()],
    queryFn: () => hubCard(repo as string),
    enabled: enabled && Boolean(repo),
    retry: false,
    // A busy Hub is asked again on the next opening; a card or "no card" holds for an hour.
    staleTime: (state) => (PASSING_CARD_KEYS.has(state.state.data?.messageKey ?? '') ? 0 : 60 * 60 * 1000),
  });
}

export async function tableCheck(model: string, installed: boolean): Promise<TableCheck> {
  const query = new URLSearchParams({ model, installed: installed ? 'true' : 'false' });
  return apiFetch(`/models/tables?${query.toString()}`);
}

/** Whether a Qwen4 file needs its n-gram table and which Hub files fit; reads file headers, takes seconds. */
export function useTableCheckQuery(model: string | null | undefined, installed: boolean, enabled: boolean) {
  return useQuery({
    queryKey: ['models', 'tables', installed ? 'installed' : 'hub', (model ?? '').toLowerCase()],
    queryFn: () => tableCheck(model as string, installed),
    enabled: enabled && Boolean(model),
    retry: false,
    staleTime: 30 * 60 * 1000,
  });
}

function rememberDownloads(data: DownloadList): DownloadList {
  queryClient.setQueryData(['models', 'downloads'], data);
  return data;
}

export async function listDownloads(): Promise<DownloadList> {
  return apiFetch('/models/downloads');
}

export async function enqueueDownload(body: {
  model: string;
  label: string;
  publisher?: string | null;
  sizeBytes?: number;
  /** Repo path of a second file to download and join (Qwen4 n-gram table). */
  companion?: string;
  companionBytes?: number;
  /** The repo that file lies in, when not the model's own. */
  companionRepo?: string;
  /** The model is installed: fetch and join only the table. */
  repair?: boolean;
}): Promise<DownloadList> {
  const data = await apiFetch<DownloadList>('/models/downloads', { method: 'POST', body: JSON.stringify(body) });
  return rememberDownloads(data);
}

export async function pauseDownloads(): Promise<DownloadList> {
  return rememberDownloads(await apiFetch('/models/downloads/pause', { method: 'POST' }));
}

export async function resumeDownloads(): Promise<DownloadList> {
  return rememberDownloads(await apiFetch('/models/downloads/resume', { method: 'POST' }));
}

export async function pauseDownload(id: string): Promise<DownloadList> {
  return rememberDownloads(await apiFetch(`/models/downloads/${id}/pause`, { method: 'POST' }));
}

export async function resumeDownload(id: string): Promise<DownloadList> {
  return rememberDownloads(await apiFetch(`/models/downloads/${id}/resume`, { method: 'POST' }));
}

export async function stopDownload(id: string): Promise<DownloadList> {
  return rememberDownloads(await apiFetch(`/models/downloads/${id}/stop`, { method: 'POST' }));
}

export async function removeDownloads(ids: string[]): Promise<DownloadList> {
  return rememberDownloads(await apiFetch('/models/downloads/remove', { method: 'POST', body: JSON.stringify({ ids }) }));
}
