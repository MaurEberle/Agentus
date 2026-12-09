import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowDownAZ, ArrowUpAZ, Tags, Trash2 } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { ApiError, apiFetch, queryClient } from '@/api/client';
import { BrandMark } from '@/components/BrandMark';
import { HuggingFaceIcon } from '@/components/icons/HuggingFaceIcon';
import { ModelName } from '@/components/ModelName';
import { TagCloud } from '@/components/tags/TagCloud';
import { TagInput, type TagInputHandle } from '@/components/TagInput';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { WidthGrip } from '@/modules/monitoring/PaneGrips';
import { formatBytes, formatDateTime } from '@/lib/format';
import { formatParameters, modelLabel, parameterCountLabel } from '@/lib/modelName';
import { applyTagEdit, matchesTags, parseTagTokens, sharedTagList, type TagMatch } from '@/lib/tags';
import { cn } from '@/lib/utils';
import { installedModelsQuery, saveModelTags } from '@/modules/models/api';
import { ModelCards } from '@/modules/models/HubCardSection';
import { HubPane } from '@/modules/models/HubPane';
import { DetailHero, DetailSection, ExternalLink, FeatureBadge, KeyFacts } from '@/modules/models/ModelDetailParts';
import type { InstalledModel, ModelKind } from '@/modules/models/model';
import { invalidateHubFiles, useModelsUi } from '@/modules/models/store';
import { TableRepair } from '@/modules/models/TableChoice';

const KINDS: ModelKind[] = ['embedding', 'image', 'moe', 'normal'];

function usageText(t: (key: string, options?: Record<string, string>) => string, usage: { kind: string; network?: string; node?: string }) {
  if (usage.kind === 'network') return t('models.delete.network', { network: usage.network ?? '', node: usage.node ?? '' });
  if (usage.kind === 'help.llm') return t('models.delete.helpLlm');
  if (usage.kind === 'help.embed') return t('models.delete.helpEmbed');
  if (usage.kind === 'help.fallback') return t('models.delete.helpFallback');
  if (usage.kind === 'run') return t('models.delete.run');
  return usage.kind;
}

function clampShare(value: number): number {
  if (!Number.isFinite(value)) return 0.62;
  return Math.min(0.75, Math.max(0.4, value));
}

export function ModelsModule() {
  const { t } = useTranslation();
  const tab = useModelsUi((state) => state.tab);
  const setTab = useModelsUi((state) => state.setTab);
  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden">
      <div role="tablist" className="flex gap-1 border-b px-3">
        {(['installed', 'hub'] as const).map((key) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            className={cn(
              '-mb-px inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-sm',
              tab === key ? 'border-primary font-semibold' : 'border-transparent font-medium text-muted-foreground',
            )}
            onClick={() => setTab(key)}
          >
            {key === 'hub' ? <HuggingFaceIcon /> : null}
            {t(`models.tabs.${key}`)}
          </button>
        ))}
      </div>
      {tab === 'installed' ? <InstalledPane /> : <HubPane />}
    </div>
  );
}

function InstalledPane() {
  const { t, i18n } = useTranslation();
  const query = useQuery(installedModelsQuery);
  const items = query.data?.items ?? [];
  const installed = useModelsUi((state) => state.installed);
  const patchInstalled = useModelsUi((state) => state.patchInstalled);
  const { search, sortKey, sortDir, kind, tagFilter, tagMode, selectedNames, share } = installed;
  const setSearch = (value: string) => patchInstalled({ search: value });
  const setSortKey = (value: 'name' | 'size' | 'modified') => patchInstalled({ sortKey: value });
  const setSortDir = (value: 'asc' | 'desc' | ((current: 'asc' | 'desc') => 'asc' | 'desc')) =>
    patchInstalled((current) => ({ sortDir: typeof value === 'function' ? value(current.sortDir) : value }));
  const setKind = (value: 'all' | ModelKind) => patchInstalled({ kind: value });
  const setTagFilter = (value: string[] | ((current: string[]) => string[])) =>
    patchInstalled((current) => ({ tagFilter: typeof value === 'function' ? value(current.tagFilter) : value }));
  const setTagMode = (value: TagMatch) => patchInstalled({ tagMode: value });
  const setSelectedNames = (value: string[] | ((current: string[]) => string[])) =>
    patchInstalled((current) => ({ selectedNames: typeof value === 'function' ? value(current.selectedNames) : value }));
  const setShare = (value: number) => patchInstalled({ share: value });
  const [tagsOpen, setTagsOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);

  const suggestions = useMemo(() => parseTagTokens(items.flatMap((item) => item.tags).join(',')), [items]);
  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    const next = items.filter((item) => {
      if (kind !== 'all' && item.kind !== kind) return false;
      if (!matchesTags(item.tags, tagFilter, tagMode)) return false;
      if (!needle) return true;
      const hay = `${item.name} ${item.family ?? ''} ${item.quantization ?? ''} ${item.architecture ?? ''}`.toLowerCase();
      return hay.includes(needle);
    });
    const dir = sortDir === 'asc' ? 1 : -1;
    next.sort((a, b) => {
      if (sortKey === 'size') return ((a.sizeBytes ?? 0) - (b.sizeBytes ?? 0)) * dir;
      if (sortKey === 'modified') return (a.modifiedAt ?? '').localeCompare(b.modifiedAt ?? '') * dir;
      const aLabel = modelLabel(a.name);
      const bLabel = modelLabel(b.name);
      const byName = aLabel.name.localeCompare(bLabel.name, undefined, { sensitivity: 'base' });
      return (byName || a.name.localeCompare(b.name, undefined, { sensitivity: 'base' })) * dir;
    });
    return next;
  }, [items, kind, search, sortDir, sortKey, tagFilter, tagMode]);
  const selectedItems = items.filter((item) => selectedNames.includes(item.name));
  const detailItem = selectedItems.length === 1 ? selectedItems[0] : null;
  const visibleNames = filtered.map((item) => item.name);
  const tagSelectionKey = `${tagMode}\n${tagFilter.join('\n')}`;
  useEffect(() => {
    if (query.isLoading) return;
    const visible = new Set(visibleNames);
    setSelectedNames((current) => {
      const next = current.filter((name) => visible.has(name));
      return next.length === current.length ? current : next;
    });
  }, [tagSelectionKey]);
  const allVisibleSelected = visibleNames.length > 0 && visibleNames.every((name) => selectedNames.includes(name));

  function toggle(name: string) {
    setSelectedNames((current) => (current.includes(name) ? current.filter((item) => item !== name) : [...current, name]));
  }

  function toggleAll() {
    if (allVisibleSelected) {
      const visible = new Set(visibleNames);
      setSelectedNames((current) => current.filter((name) => !visible.has(name)));
      return;
    }
    setSelectedNames((current) => [...new Set([...current, ...visibleNames])]);
  }

  function chooseSort(key: 'name' | 'size' | 'modified') {
    if (sortKey === key) setSortDir((dir) => (dir === 'asc' ? 'desc' : 'asc'));
    else {
      setSortKey(key);
      setSortDir(key === 'name' ? 'asc' : 'desc');
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2">
        <Button type="button" size="sm" variant="outline" disabled={selectedItems.length === 0} onClick={() => setTagsOpen(true)}>
          <Tags />
          {t('models.ribbon.tags')}
        </Button>
        <Button
          type="button"
          size="sm"
          variant="destructive"
          disabled={selectedItems.length === 0}
          onClick={() => setDeleteOpen(true)}
        >
          <Trash2 />
          {t('models.ribbon.delete')}
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2">
        <Input
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder={t('models.search')}
          aria-label={t('models.search')}
          className="h-8 max-w-xs"
        />
        <div className="flex items-center gap-1">
          {(['name', 'size', 'modified'] as const).map((key) => (
            <Button key={key} type="button" size="sm" variant={sortKey === key ? 'secondary' : 'outline'} onClick={() => chooseSort(key)}>
              {t(`models.sort.${key}`)}
            </Button>
          ))}
          <Button
            type="button"
            size="icon"
            variant="outline"
            className="size-8"
            aria-label={t('networks.filter.direction')}
            onClick={() => setSortDir((dir) => (dir === 'asc' ? 'desc' : 'asc'))}
          >
            {sortDir === 'asc' ? <ArrowUpAZ className="size-4" /> : <ArrowDownAZ className="size-4" />}
          </Button>
        </div>
        <span className="mx-1 h-6 w-px shrink-0 bg-border" aria-hidden />
        <Select value={kind} onValueChange={(value) => setKind(value as typeof kind)}>
          <SelectTrigger className="w-36 shrink-0" aria-label={t('models.kind.label')}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{t('models.kind.all')}</SelectItem>
            {KINDS.map((key) => (
              <SelectItem key={key} value={key}>{t(`models.kind.${key}`)}</SelectItem>
            ))}
          </SelectContent>
        </Select>
        <span className="mx-1 h-6 w-px shrink-0 bg-border" aria-hidden />
        <TagCloud
          tags={suggestions}
          tagSets={items.map((item) => item.tags)}
          selected={tagFilter}
          mode={tagMode}
          onToggle={(tag) => setTagFilter((current) => (current.includes(tag) ? current.filter((item) => item !== tag) : [...current, tag]))}
          onClear={() => setTagFilter([])}
          onModeChange={setTagMode}
          label={t('models.filter.tags')}
        />
      </div>
      <div data-split-row className="flex min-h-0 flex-1">
        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          {!query.isLoading && !query.data?.messageKey && filtered.length > 0 ? (
            <div className="flex items-center border-b py-2">
              <div className="px-3">
                <Checkbox
                  checked={allVisibleSelected ? true : visibleNames.some((name) => selectedNames.includes(name)) ? 'indeterminate' : false}
                  onCheckedChange={toggleAll}
                  aria-label={t('models.list.selectAll')}
                />
              </div>
              <span className="px-3 text-sm text-muted-foreground">{t('models.list.selectAll')}</span>
            </div>
          ) : null}
        <div className="relative min-h-0 min-w-0 flex-1">
          <div className="h-full overflow-auto">
          {query.isLoading ? null : query.data?.messageKey ? (
            <p className="p-4 text-sm text-muted-foreground">{t('models.unreachable')}</p>
          ) : filtered.length === 0 ? (
            <p className="p-4 text-sm text-muted-foreground">{t('models.empty')}</p>
          ) : (
            <>
            {KINDS.map((group) => {
              const rows = filtered.filter((item) => item.kind === group);
              if (rows.length === 0) return null;
              return (
                <section key={group}>
                  <h2 className="sticky top-0 border-b bg-background px-3 py-2 text-sm font-medium">{t(`models.kind.${group}`)}</h2>
                  <ul>
                    {rows.map((item) => (
                      <li key={item.name} className={cn('flex items-center border-b', selectedNames.includes(item.name) && 'bg-accent/60')}>
                        <div className="px-3" onClick={(event) => event.stopPropagation()}>
                          <Checkbox checked={selectedNames.includes(item.name)} onCheckedChange={() => toggle(item.name)} aria-label={modelLabel(item.name).name} />
                        </div>
                        <button
                          type="button"
                          onClick={() => setSelectedNames([item.name])}
                          className="flex min-w-0 flex-1 flex-col gap-0.5 px-3 py-2 text-left"
                        >
                          <ModelName value={item.name} variant="tag" className="font-mono text-xs" />
                          <span className="truncate text-xs text-muted-foreground">
                            {[
                              item.sizeBytes ? formatBytes(item.sizeBytes, i18n.language) : '',
                              item.parameterSize,
                              item.tableParameters ? t('models.table.plus', { size: parameterCountLabel(item.tableParameters) }) : '',
                              item.quantization,
                              item.vision ? t('models.badges.vision') : '',
                              item.tools ? t('models.badges.tools') : '',
                              item.thinking ? t('models.badges.thinking') : '',
                            ].filter(Boolean).join(' · ')}
                          </span>
                          {item.needsTable ? <span className="text-xs text-destructive">{t('models.table.missingShort')}</span> : null}
                        </button>
                      </li>
                    ))}
                  </ul>
                </section>
              );
            })}
            </>
          )}
          </div>
          {query.isLoading || (query.isFetching && !query.data) ? (
            <div className="pointer-events-none absolute inset-0 z-10 flex flex-col items-center justify-center gap-4" role="status" aria-label={t('app.loading')}>
              <BrandMark spinning className="size-24" alt="" />
              {query.isLoading ? <p className="text-sm text-muted-foreground">{t('app.loading')}</p> : null}
            </div>
          ) : null}
        </div>
        </div>
        <WidthGrip label={t('models.split')} share={share} min={40} max={75} onChange={(next) => setShare(clampShare(next))} />
        <div className="min-h-0 min-w-0 overflow-auto border-l" style={{ width: `${(1 - share) * 100}%` }}>
          {selectedItems.length > 1 ? (
            <p className="p-4 text-sm text-muted-foreground">{t('models.detail.many', { count: selectedItems.length })}</p>
          ) : (
            <DetailPane item={detailItem} />
          )}
        </div>
      </div>
      <TagsEditor
        open={tagsOpen}
        items={selectedItems}
        suggestions={suggestions}
        onClose={() => setTagsOpen(false)}
      />
      <DeleteModelDialog
        open={deleteOpen}
        items={selectedItems}
        onClose={() => setDeleteOpen(false)}
        onDeleted={(removed) => setSelectedNames((current) => current.filter((name) => !removed.includes(name)))}
      />
    </div>
  );
}

const MODEL_KINDS = ['embedding', 'image', 'moe', 'normal'] as const;

/** "repo:Q4_K_M" without the quantization when the figures show it anyway; "llama3.2:1b" stays. */
function titleOf(name: string, quantization?: string): string {
  const colon = name.lastIndexOf(':');
  if (colon < 0 || !quantization) return name;
  return name.slice(colon + 1).toLowerCase() === quantization.toLowerCase() ? name.slice(0, colon) : name;
}

function shortDigest(digest: string): string {
  const text = digest.replace(/^sha256:/, '');
  return text.length > 20 ? `${text.slice(0, 10)}…${text.slice(-8)}` : text;
}

/** The model's page on ollama.com, for names from the Ollama library ("qwen3:14b", "user/model:tag"). */
function ollamaLibraryUrl(name: string): string | null {
  const full = name.trim();
  if (/^(hf\.co|huggingface\.co)\//i.test(full)) return null;
  const path = full.split(':')[0].replace(/^registry\.ollama\.ai\//i, '').replace(/^library\//i, '');
  if (!path || path.split('/').length > 2 || !/^[\w./-]+$/.test(path)) return null;
  return path.includes('/') ? `https://ollama.com/${path}` : `https://ollama.com/library/${path}`;
}

/** Installed model: name, publisher, type and abilities first; then figures; then groups. */
function DetailPane({ item }: { item: InstalledModel | null }) {
  const { t, i18n } = useTranslation();
  const cardOpen = useModelsUi((state) => state.installed.cardOpen);
  const patchInstalled = useModelsUi((state) => state.patchInstalled);
  if (!item) return <p className="p-4 text-sm text-muted-foreground">{t('models.detail.empty')}</p>;
  const label = modelLabel(item.name);
  const number = new Intl.NumberFormat(i18n.language);
  const kind = (MODEL_KINDS as readonly string[]).includes(item.kind) ? (item.kind as (typeof MODEL_KINDS)[number]) : 'normal';
  const yes = (value: boolean) => (value ? t('models.detail.loadedYes') : t('models.detail.loadedNo'));
  return (
    <div className="flex min-h-full flex-col">
      <DetailHero
        title={titleOf(label.name, item.quantization)}
        publisher={label.publisher}
        badges={
          <>
            <FeatureBadge
              kind={kind === 'moe' ? 'moe' : kind === 'embedding' ? 'embedding' : undefined}
              label={t(`models.kind.${kind}`)}
              strong
            />
            {item.loaded ? (
              <FeatureBadge
                live
                label={
                  item.vramBytes
                    ? t('models.detail.loadedVram', { size: formatBytes(item.vramBytes, i18n.language) })
                    : t('models.detail.loaded')
                }
              />
            ) : null}
            {item.tools ? <FeatureBadge kind="tools" label={t('models.badges.tools')} /> : null}
            {item.thinking ? <FeatureBadge kind="thinking" label={t('models.badges.thinking')} /> : null}
            {item.vision ? <FeatureBadge kind="vision" label={t('models.badges.vision')} /> : null}
            {item.tags.map((tag) => (
              <FeatureBadge key={tag} kind="tag" label={tag} />
            ))}
          </>
        }
      >
        <KeyFacts
          items={[
            {
              label: t('models.detail.parameters'),
              // As Hugging Face counts the model, plus the n-gram table joined into the file.
              value:
                [formatParameters(item.parameterSize), item.tableParameters ? parameterCountLabel(item.tableParameters) : null]
                  .filter(Boolean)
                  .join(' + ') || null,
            },
            { label: t('models.detail.size'), value: item.sizeBytes ? formatBytes(item.sizeBytes, i18n.language) : null },
            { label: t('models.detail.context'), value: item.contextLength ? number.format(item.contextLength) : null },
            { label: t('models.detail.quant'), value: item.quantization },
          ]}
        />
      </DetailHero>
      <div className="grid gap-4 p-4">
        {item.needsTable ? <TableRepair item={item} /> : null}
        <DetailSection
          title={t('models.detail.groupArchitecture')}
          rows={[
            [t('models.detail.architecture'), item.architecture],
            [t('models.detail.family'), item.family],
            [t('models.detail.layers'), item.blockCount ? number.format(item.blockCount) : null],
            [t('models.detail.experts'), item.expertCount ? number.format(item.expertCount) : null],
            [t('models.detail.embedding'), item.embeddingLength ? number.format(item.embeddingLength) : null],
            [
              t('models.table.row'),
              item.needsTable
                ? t('models.table.missing')
                : item.tableParameters
                  ? t('models.table.inRam', { size: parameterCountLabel(item.tableParameters) })
                  : null,
            ],
            [t('models.detail.format'), item.format],
          ]}
        />
        <DetailSection
          title={t('models.detail.groupFile')}
          rows={[
            [t('models.detail.modified'), item.modifiedAt ? formatDateTime(item.modifiedAt, i18n.language) : null],
            [t('models.hub.detail.template'), yes(item.hasTemplate)],
            [t('models.detail.hf'), item.hfUrl ? <ExternalLink href={item.hfUrl} /> : null],
            [
              t('models.detail.digest'),
              item.digest ? (
                <span className="font-mono text-xs" title={item.digest}>
                  {shortDigest(item.digest)}
                </span>
              ) : null,
            ],
          ]}
        />
        {item.license ? (
          <DetailSection title={t('models.detail.license')} rows={[]}>
            <details className="rounded-md border px-3 py-2 text-sm">
              <summary className="cursor-pointer text-muted-foreground">{t('models.detail.licenseShow')}</summary>
              <p className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap text-xs">
                {item.license}
                {item.licenseClipped ? '…' : ''}
              </p>
            </details>
          </DetailSection>
        ) : null}
        <ModelCards
          repo={item.cardRepo}
          libraryUrl={item.cardRepo ? null : ollamaLibraryUrl(item.name)}
          open={cardOpen}
          onToggle={(which) => patchInstalled((current) => ({ cardOpen: { ...current.cardOpen, [which]: !current.cardOpen[which] } }))}
        />
      </div>
    </div>
  );
}

function TagsEditor({
  open,
  items,
  suggestions,
  onClose,
}: {
  open: boolean;
  items: InstalledModel[];
  suggestions: string[];
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const inputRef = useRef<TagInputHandle>(null);
  const [tags, setTags] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const selection = items.map((item) => item.name).join('\n');
  useEffect(() => {
    if (open) setTags(sharedTagList(items));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- keyed by selection, not the new array each render
  }, [open, selection]);

  async function save() {
    if (items.length === 0) return;
    const next = inputRef.current?.commitDraft() ?? tags;
    const seed = sharedTagList(items);
    setBusy(true);
    try {
      await saveModelTags(items.map((item) => ({ name: item.name, tags: applyTagEdit(item.tags, seed, next) })));
      onClose();
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent closeLabel={t('models.dialog.close')}>
        <DialogHeader>
          <DialogTitle>{t('models.ribbon.tags')}</DialogTitle>
          <DialogDescription>
            {items.length === 1 ? items[0]?.name : t('models.detail.many', { count: items.length })}
          </DialogDescription>
        </DialogHeader>
        <TagInput
          ref={inputRef}
          value={tags}
          onChange={setTags}
          suggestions={suggestions}
          placeholder={t('networks.tags.placeholder')}
          addLabel={t('networks.tags.add')}
          removeLabel={(tag) => t('networks.tags.remove', { tag })}
        />
        <DialogFooter>
          <Button type="button" variant="outline" onClick={onClose}>{t('models.dialog.cancel')}</Button>
          <Button type="button" disabled={busy} loading={busy} onClick={() => void save()}>{t('models.dialog.save')}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function DeleteModelDialog({
  open,
  items,
  onClose,
  onDeleted,
}: {
  open: boolean;
  items: InstalledModel[];
  onClose: () => void;
  onDeleted: (removed: string[]) => void;
}) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [blocks, setBlocks] = useState<{ name: string; usages: { kind: string; network?: string; node?: string }[] }[]>([]);
  const anyLoaded = items.some((item) => item.loaded);
  const blocked = blocks.length > 0;

  useEffect(() => {
    if (open) setBlocks([]);
  }, [open]);

  async function confirm() {
    if (items.length === 0) return;
    setBusy(true);
    const removed: string[] = [];
    const failed: { name: string; usages: { kind: string; network?: string; node?: string }[] }[] = [];
    try {
      for (const item of items) {
        try {
          await apiFetch('/models/delete', {
            method: 'POST',
            body: JSON.stringify({ name: item.name, unload: item.loaded }),
          });
          removed.push(item.name);
        } catch (caught) {
          if (caught instanceof ApiError && caught.messageKey === 'models.loaded') {
            try {
              await apiFetch('/models/delete', { method: 'POST', body: JSON.stringify({ name: item.name, unload: true }) });
              removed.push(item.name);
            } catch (again) {
              if (again instanceof ApiError && again.usages?.length) failed.push({ name: item.name, usages: again.usages });
              else throw again;
            }
            continue;
          }
          if (caught instanceof ApiError && caught.usages?.length) {
            failed.push({ name: item.name, usages: caught.usages });
            continue;
          }
          throw caught;
        }
      }
      await queryClient.invalidateQueries({ queryKey: ['models'], exact: true });
      invalidateHubFiles();
      onDeleted(removed);
      if (failed.length) setBlocks(failed);
      else onClose();
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => !next && !busy && onClose()}>
      <DialogContent closeLabel={t('models.dialog.close')}>
        <DialogHeader>
          <DialogTitle>{blocked ? t('models.delete.inUseTitle') : t('models.delete.title')}</DialogTitle>
          <DialogDescription>
            {blocked
              ? t('models.delete.inUseBodyMany', { count: blocks.length })
              : items.length === 1
                ? t('models.delete.body', { name: modelLabel(items[0]?.name ?? '').name })
                : t('models.delete.bodyMany', { count: items.length })}
          </DialogDescription>
        </DialogHeader>
        {blocked ? (
          <ul className="grid max-h-60 gap-3 overflow-auto text-sm">
            {blocks.map((block) => (
              <li key={block.name}>
                <ModelName value={block.name} variant="tag" className="font-mono text-xs" />
                <ul className="mt-1 grid gap-1">
                  {block.usages.map((usage, index) => (
                    <li key={`${usage.kind}-${index}`}>{usageText(t, usage)}</li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        ) : null}
        {!blocked && anyLoaded ? <p className="text-sm">{t('models.delete.loaded')}</p> : null}
        <DialogFooter>
          <Button type="button" variant="outline" onClick={onClose} disabled={busy}>
            {blocked ? t('models.dialog.close') : t('models.dialog.cancel')}
          </Button>
          {blocked ? null : (
            <Button type="button" variant="destructive" disabled={busy || items.length === 0} loading={busy} onClick={() => void confirm()}>
              {t('models.ribbon.delete')}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
