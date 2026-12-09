import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ApiError } from '@/api/client';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group';
import { Spinner } from '@/components/ui/spinner';
import { formatBytes } from '@/lib/format';
import { notify } from '@/lib/notifications';
import { ollamaMessageKey } from '@/lib/ollamaRuntime';
import {
  OLLAMA_UPGRADE_RUNNING,
  applyOllamaUpdate,
  cancelOllamaUpgrade,
  checkOllamaRuntime,
  patchSettings,
  restartApp,
  startOllamaUpgrade,
  useOllamaRuntimeQuery,
  useSettingsQuery,
} from '@/modules/settings/api';
import type { OllamaRuntimeMode, OllamaRuntimeState } from '@/modules/settings/model';

const STATE_VARIANT: Record<OllamaRuntimeState, 'default' | 'secondary' | 'destructive'> = {
  running: 'default',
  preparing: 'secondary',
  starting: 'secondary',
  disabled: 'secondary',
  stopped: 'secondary',
  unavailable: 'secondary',
  failed: 'destructive',
};

function errorKey(error: unknown): string {
  const key = error instanceof ApiError ? error.messageKey : undefined;
  return ollamaMessageKey(key) ?? 'settings.notify.saveError';
}

/** Own Ollama copy: mode, status, update hint and restart. */
export function OllamaRuntimeCard() {
  const { t, i18n } = useTranslation();
  const { data: settings } = useSettingsQuery();
  const { data: status, refetch } = useOllamaRuntimeQuery();
  const [savingMode, setSavingMode] = useState(false);
  const [checking, setChecking] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [updating, setUpdating] = useState(false);
  const [restarting, setRestarting] = useState(false);
  const [upgradeOpen, setUpgradeOpen] = useState(false);
  const [upgradeStarting, setUpgradeStarting] = useState(false);

  const configured: OllamaRuntimeMode = settings?.ollamaRuntime ?? status?.configuredMode ?? 'own';
  const own = status?.mode === 'own';
  const update = own ? status?.updateVersion : null;
  const blocked = Boolean(status?.runBusy || status?.downloadRunning);
  const messageKey = own ? ollamaMessageKey(status?.messageKey) : null;
  // The newest release (GitHub, hourly) when it is newer than the installed Ollama.
  const offer = status?.upgradeVersion ?? null;
  const job = status?.upgrade ?? null;
  const jobRunning = Boolean(job && OLLAMA_UPGRADE_RUNNING.has(job.phase));
  const setupSize = status?.latestSizeBytes ? formatBytes(status.latestSizeBytes, i18n.language) : '?';
  const percent = job?.total ? Math.min(100, Math.round(((job.completed ?? 0) / job.total) * 100)) : null;

  async function changeMode(next: string) {
    if (next !== 'own' && next !== 'external') return;
    setSavingMode(true);
    try {
      await patchSettings({ ollamaRuntime: next });
      await refetch();
    } catch {
      notify({ titleKey: 'settings.notify.saveError', variant: 'error' });
    } finally {
      setSavingMode(false);
    }
  }

  async function check() {
    setChecking(true);
    try {
      const next = await checkOllamaRuntime();
      if (!next.updateVersion && !next.upgradeVersion) {
        notify({
          titleKey: next.latestVersion ? 'settings.runtime.own.checkNoneLatest' : 'settings.runtime.own.checkNone',
          values: { version: next.latestVersion ?? '' },
          variant: 'success',
          persist: false,
        });
      }
    } catch (error) {
      notify({ titleKey: errorKey(error), variant: 'error' });
    } finally {
      setChecking(false);
    }
  }

  async function takeOver() {
    setUpdating(true);
    try {
      const result = await applyOllamaUpdate();
      setConfirmOpen(false);
      if (result.restart) {
        setRestarting(true);
      } else {
        notify({
          titleKey: 'settings.runtime.own.staged',
          values: { version: result.version },
          variant: 'success',
        });
      }
    } catch (error) {
      setConfirmOpen(false);
      notify({ titleKey: errorKey(error), values: { version: update ?? '' }, variant: 'error' });
      void refetch();
    } finally {
      setUpdating(false);
    }
  }

  async function upgrade() {
    setUpgradeStarting(true);
    try {
      await startOllamaUpgrade();
      setUpgradeOpen(false);
    } catch (error) {
      setUpgradeOpen(false);
      notify({ titleKey: errorKey(error), variant: 'error' });
      void refetch();
    } finally {
      setUpgradeStarting(false);
    }
  }

  async function stopDownload() {
    try {
      await cancelOllamaUpgrade();
    } catch (error) {
      notify({ titleKey: errorKey(error), variant: 'error' });
    }
  }

  async function restart() {
    try {
      const result = await restartApp();
      if (result.restart) setRestarting(true);
      else notify({ titleKey: 'settings.runtime.own.restartManual', variant: 'info' });
    } catch (error) {
      notify({ titleKey: errorKey(error), variant: 'error' });
    }
  }

  const checkedAt = status?.checkedAt ? new Date(status.checkedAt) : null;

  return (
    <section className="space-y-4 rounded-lg border p-4">
      <div className="space-y-1">
        <h3 className="text-sm font-medium">{t('settings.runtime.own.title')}</h3>
        <p className="text-sm text-muted-foreground">{t('settings.runtime.own.lead')}</p>
      </div>

      <RadioGroup
        value={configured}
        onValueChange={(value) => void changeMode(value)}
        className="grid gap-3"
        disabled={savingMode || restarting}
        aria-label={t('settings.runtime.own.modeLabel')}
      >
        {(
          [
            ['own', 'settings.runtime.own.modeOwn', 'settings.runtime.own.modeOwnHint'],
            ['external', 'settings.runtime.own.modeExternal', 'settings.runtime.own.modeExternalHint'],
          ] as const
        ).map(([value, label, hint]) => (
          <label key={value} className="flex items-start gap-2 text-sm">
            <RadioGroupItem value={value} id={`ollama-mode-${value}`} className="mt-0.5" />
            <span>
              <span className="font-medium">{t(label)}</span>
              <span className="block text-xs text-muted-foreground">{t(hint)}</span>
            </span>
          </label>
        ))}
      </RadioGroup>

      {status ? (
        <dl className="grid gap-1 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <dt className="sr-only">{t('settings.runtime.own.stateLabel')}</dt>
            <dd>
              <Badge variant={STATE_VARIANT[status.state]}>{t(`settings.runtime.own.state.${status.state}`)}</Badge>
            </dd>
            {own && status.version ? (
              <dd className="text-muted-foreground">
                {t('settings.runtime.own.version', { version: status.version })}
                {status.port ? ` · ${t('settings.runtime.own.port', { port: String(status.port) })}` : ''}
              </dd>
            ) : null}
          </div>
          {own || status.installedVersion ? (
            <div className="text-muted-foreground">
              <dt className="sr-only">{t('settings.runtime.own.installedLabel')}</dt>
              <dd>
                {status.installedVersion
                  ? t('settings.runtime.own.installed', { version: status.installedVersion })
                  : t('settings.runtime.own.installedNone')}
                {checkedAt
                  ? ` · ${t('settings.runtime.own.checkedAt', {
                      time: checkedAt.toLocaleString(i18n.language),
                    })}`
                  : ''}
              </dd>
            </div>
          ) : null}
          {status.latestVersion ? (
            <div className="text-muted-foreground">
              <dt className="sr-only">{t('settings.runtime.own.latestLabel')}</dt>
              <dd>
                {t('settings.runtime.own.latest', { version: status.latestVersion })}
                {!offer && status.installedVersion ? ` · ${t('settings.runtime.own.latestCurrent')}` : ''}
                {status.latestCheckedAt
                  ? ` · ${t('settings.runtime.own.checkedAt', {
                      time: new Date(status.latestCheckedAt).toLocaleString(i18n.language),
                    })}`
                  : ''}
              </dd>
            </div>
          ) : null}
        </dl>
      ) : null}

      {restarting ? (
        <Alert>
          <AlertTitle>{t('settings.runtime.own.restarting')}</AlertTitle>
        </Alert>
      ) : null}

      {!restarting && job && jobRunning ? (
        <Alert>
          <AlertTitle>{t(`settings.runtime.upgrade.phase.${job.phase}`, { version: job.version })}</AlertTitle>
          <AlertDescription className="space-y-2">
            {job.phase === 'download' && percent != null ? (
              <>
                <div className="h-1.5 overflow-hidden rounded-full bg-muted" role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}>
                  <div className="h-full bg-primary transition-[width]" style={{ width: `${percent}%` }} />
                </div>
                <p className="text-xs">
                  {formatBytes(job.completed ?? 0, i18n.language)} / {formatBytes(job.total ?? 0, i18n.language)}
                </p>
                <Button type="button" size="sm" variant="outline" onClick={() => void stopDownload()}>
                  {t('settings.runtime.upgrade.cancel')}
                </Button>
              </>
            ) : (
              <p className="flex items-center gap-2">
                <Spinner size="sm" />
                {t('settings.runtime.upgrade.wait')}
              </p>
            )}
          </AlertDescription>
        </Alert>
      ) : null}

      {!restarting && job?.phase === 'failed' ? (
        <Alert variant="destructive">
          <AlertTitle>{t('settings.runtime.upgrade.failedTitle')}</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>
              {t(ollamaMessageKey(job.errorKey) ?? 'settings.runtime.own.messages.upgradeInstall')}
              {job.detail ? ` (${job.detail})` : ''}
            </p>
            {job.logPath ? <p className="break-all text-xs">{t('settings.runtime.upgrade.log', { path: job.logPath })}</p> : null}
          </AlertDescription>
        </Alert>
      ) : null}

      {!restarting && job?.phase === 'done' && !job.staged ? (
        <Alert>
          <AlertTitle>{t('settings.runtime.upgrade.doneExternal', { version: job.version })}</AlertTitle>
        </Alert>
      ) : null}

      {!restarting && offer && !jobRunning ? (
        <Alert>
          <AlertTitle>{t('settings.runtime.upgrade.title', { version: offer })}</AlertTitle>
          <AlertDescription className="space-y-3">
            <p>{t('settings.runtime.upgrade.desc', { installed: status?.installedVersion ?? '', size: setupSize })}</p>
            {job?.phase === 'cancelled' ? <p>{t('settings.runtime.upgrade.cancelled')}</p> : null}
            {status?.runBusy ? <p>{t('settings.runtime.own.messages.busy')}</p> : null}
            {status?.downloadRunning ? <p>{t('settings.runtime.own.messages.downloadRunning')}</p> : null}
            <Button type="button" size="sm" disabled={blocked} onClick={() => setUpgradeOpen(true)}>
              {job?.phase === 'cancelled'
                ? t('settings.runtime.upgrade.resume')
                : job?.phase === 'failed'
                  ? t('settings.runtime.upgrade.retry')
                  : t('settings.runtime.upgrade.button')}
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}

      {!restarting && update ? (
        <Alert>
          <AlertTitle>{t('settings.runtime.own.updateTitle', { version: update })}</AlertTitle>
          <AlertDescription className="space-y-3">
            <p>{t('settings.runtime.own.updateDesc', { current: status?.version ?? '' })}</p>
            {status?.runBusy ? <p>{t('settings.runtime.own.messages.busy')}</p> : null}
            {status?.downloadRunning ? <p>{t('settings.runtime.own.messages.downloadRunning')}</p> : null}
            <Button type="button" size="sm" disabled={blocked} onClick={() => setConfirmOpen(true)}>
              {t('settings.runtime.own.updateButton')}
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}

      {!restarting && status?.restartRequired ? (
        <Alert>
          <AlertTitle>{t('settings.runtime.own.restartTitle')}</AlertTitle>
          <AlertDescription className="space-y-3">
            <p>
              {status.stagedVersion
                ? t('settings.runtime.own.staged', { version: status.stagedVersion })
                : t('settings.runtime.own.restartModeDesc')}
            </p>
            <Button type="button" size="sm" variant="outline" disabled={status.runBusy} onClick={() => void restart()}>
              {t('settings.runtime.own.restartButton')}
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}

      {messageKey ? (
        <Alert variant={status?.state === 'failed' ? 'destructive' : 'default'}>
          <AlertDescription>{t(messageKey, status?.messageParams ?? {})}</AlertDescription>
        </Alert>
      ) : null}

      {status ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="outline" size="sm" onClick={() => void check()} loading={checking} disabled={checking || restarting || jobRunning}>
            {t('settings.runtime.own.check')}
          </Button>
          {status?.logPath ? (
            <span className="break-all text-xs text-muted-foreground">
              {t('settings.runtime.own.logPath', { path: status.logPath })}
            </span>
          ) : null}
        </div>
      ) : null}

      <AlertDialog open={upgradeOpen} onOpenChange={(open) => !upgradeStarting && setUpgradeOpen(open)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('settings.runtime.upgrade.confirmTitle', { version: offer ?? '' })}</AlertDialogTitle>
            <AlertDialogDescription>{t('settings.runtime.upgrade.confirmDesc', { size: setupSize })}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <Button type="button" variant="outline" disabled={upgradeStarting} onClick={() => setUpgradeOpen(false)}>
              {t('settings.common.cancel')}
            </Button>
            <Button type="button" loading={upgradeStarting} disabled={upgradeStarting} onClick={() => void upgrade()}>
              {t('settings.runtime.upgrade.confirmOk')}
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <AlertDialog open={confirmOpen} onOpenChange={(open) => !updating && setConfirmOpen(open)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('settings.runtime.own.confirmTitle', { version: update ?? '' })}</AlertDialogTitle>
            <AlertDialogDescription>
              {t('settings.runtime.own.confirmDesc', { current: status?.version ?? '' })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <Button type="button" variant="outline" disabled={updating} onClick={() => setConfirmOpen(false)}>
              {t('settings.common.cancel')}
            </Button>
            <Button type="button" loading={updating} disabled={updating} onClick={() => void takeOver()}>
              {t('settings.runtime.own.confirmOk')}
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}
