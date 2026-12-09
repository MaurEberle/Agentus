import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { ApiError, queryClient } from '@/api/client';
import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Spinner } from '@/components/ui/spinner';
import { formatBytes } from '@/lib/format';
import { modelLabel } from '@/lib/modelName';
import { notify } from '@/lib/notifications';
import { enqueueDownload, listDownloads, useTableCheckQuery } from '@/modules/models/api';
import type { InstalledModel, TableCheck, TableFile } from '@/modules/models/model';
import { pickTable, tableKey } from '@/modules/models/tables';

/**
 * Qwen4's n-gram table (per_layer_token_embd): many repos ship the model without it and the
 * table as a file of its own, sometimes in another repo. Agentus fetches the chosen file and
 * joins both, as Ollama takes one file (2026-12-08).
 */
export function TableChoice({
  check,
  loading,
  value,
  onChange,
  modelBytes,
  heading = true,
}: {
  check: TableCheck | undefined;
  loading: boolean;
  value: TableFile | null;
  onChange: (key: string) => void;
  /** Size of the model file, for the space the join needs. */
  modelBytes?: number;
  heading?: boolean;
}) {
  const { t, i18n } = useTranslation();
  const size = (bytes?: number) => (bytes ? formatBytes(bytes, i18n.language) : '?');
  if (loading) {
    return (
      <p className="flex items-center gap-2 text-xs text-muted-foreground" role="status">
        <Spinner size="sm" />
        {t('models.table.checking')}
      </p>
    );
  }
  if (!check) return null;
  if (check.problem) return <p className="text-xs text-destructive" role="note">{t(check.problem)}</p>;
  if (!check.needsTable) return null;
  if (!value) {
    return (
      <p className="text-xs text-destructive" role="note">
        {t(check.messageKey ?? 'models.table.none')}
      </p>
    );
  }
  return (
    <div className="min-w-0 space-y-1.5 rounded-md border border-warning/60 bg-warning/10 p-2.5 text-xs" role="note">
      {heading ? <p className="font-medium text-foreground">{t('models.table.title')}</p> : null}
      <p className="text-muted-foreground">
        {t('models.table.body', { file: value.filename, size: size(value.sizeBytes), repo: value.repo })}{' '}
        {t(`models.table.source.${value.source}`, { defaultValue: '' })}
      </p>
      {check.tables.length > 1 ? (
        <Select value={tableKey(value)} onValueChange={onChange}>
          <SelectTrigger className="h-8 w-full min-w-0 text-xs [&>span]:truncate" aria-label={t('models.table.choose')}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {check.tables.map((table) => (
              <SelectItem key={tableKey(table)} value={tableKey(table)} title={`${table.repo}/${table.path}`}>
                {table.filename} · {size(table.sizeBytes)} · {table.repo}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      ) : null}
      {modelBytes && value.sizeBytes ? (
        <p className="text-muted-foreground">
          {t('models.table.space', {
            size: size(2 * (modelBytes + value.sizeBytes)),
            final: size(modelBytes + value.sizeBytes),
            ram: size(value.sizeBytes),
          })}
        </p>
      ) : null}
    </div>
  );
}

const BUSY = new Set(['queued', 'running', 'paused']);

/** An installed Qwen4 model without its table: pick a table and join it, without pulling the model again. */
export function TableRepair({ item }: { item: InstalledModel }) {
  const { t } = useTranslation();
  const check = useTableCheckQuery(item.name, true, true);
  const [picked, setPicked] = useState<string | null>(null);
  const [queuing, setQueuing] = useState(false);
  const downloads = useQuery({ queryKey: ['models', 'downloads'], queryFn: listDownloads });
  const job = downloads.data?.items.find((entry) => entry.repair && entry.model === item.name && BUSY.has(entry.status));
  const table = pickTable(check.data, picked);

  async function repair() {
    if (!table) return;
    const label = modelLabel(item.name);
    setQueuing(true);
    try {
      await enqueueDownload({
        model: item.name,
        label: label.name,
        publisher: label.publisher,
        repair: true,
        companion: table.path,
        companionRepo: table.repo,
        companionBytes: table.sizeBytes,
      });
      await queryClient.invalidateQueries({ queryKey: ['models', 'downloads'] });
    } catch (caught) {
      const key = caught instanceof ApiError && caught.messageKey ? caught.messageKey : 'models.pull.failed';
      notify({ titleKey: key, variant: 'error' });
    } finally {
      setQueuing(false);
    }
  }

  return (
    <section className="min-w-0 space-y-2 rounded-md border border-destructive/50 bg-destructive/5 p-3 text-sm" aria-label={t('models.table.repair.title')}>
      <p className="font-medium text-foreground">{t('models.table.repair.title')}</p>
      <p className="text-xs text-muted-foreground">{t('models.table.repair.body')}</p>
      <TableChoice
        check={check.data}
        loading={check.isFetching && !check.data}
        value={table}
        onChange={setPicked}
        modelBytes={item.sizeBytes}
        heading={false}
      />
      <Button type="button" size="sm" disabled={!table || Boolean(job) || queuing} loading={queuing} onClick={() => void repair()}>
        {job ? t('models.table.repair.busy') : t('models.table.repair.action')}
      </Button>
      {job ? (
        <p className="text-xs text-muted-foreground">
          {t('models.table.repair.queued')}{' '}
          <Link to="/downloads" className="text-primary underline">
            {t('models.downloads.title')}
          </Link>
        </p>
      ) : null}
    </section>
  );
}
