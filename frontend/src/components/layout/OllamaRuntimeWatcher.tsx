import { useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { notify } from '@/lib/notifications';
import { OLLAMA_RUNTIME_ACTION, OLLAMA_RUNTIME_PATH, ollamaMessageKey } from '@/lib/ollamaRuntime';
import { OLLAMA_UPGRADE_RUNNING, useOllamaRuntimeQuery } from '@/modules/settings/api';

// Once per app start and version: the hint comes back after a restart until it is taken over.
const announced = new Set<string>();
// A new Ollama release is announced once per version, across restarts.
const RELEASE_SEEN = 'agentus.ollamaRelease.announced';

function releaseSeen(version: string): boolean {
  try {
    if (localStorage.getItem(RELEASE_SEEN) === version) return true;
    localStorage.setItem(RELEASE_SEEN, version);
  } catch {
    // no storage: announce once per app start instead
  }
  return false;
}

/** Tells the user about a newer installed Ollama and about problems with the own copy. */
export function OllamaRuntimeWatcher() {
  const navigate = useNavigate();
  const { data } = useOllamaRuntimeQuery();
  const update = data?.mode === 'own' ? data.updateVersion : null;
  const current = data?.version ?? '';
  const problem = data?.mode === 'own' ? data.messageKey : null;
  const release = data?.upgradeVersion ?? null;
  const job = data?.upgrade ?? null;
  const lastPhase = useRef<string | null>(null);

  useEffect(() => {
    if (!update || announced.has(`update:${update}`)) return;
    announced.add(`update:${update}`);
    notify({
      titleKey: 'notify.ollamaUpdate.title',
      descriptionKey: 'notify.ollamaUpdate.desc',
      values: { version: update, current },
      variant: 'info',
      action: OLLAMA_RUNTIME_ACTION,
      duration: 20_000,
      toastAction: {
        labelKey: 'notify.ollamaUpdate.action',
        onClick: () => navigate(OLLAMA_RUNTIME_PATH),
      },
    });
  }, [current, navigate, update]);

  useEffect(() => {
    if (!release || announced.has(`release:${release}`)) return;
    announced.add(`release:${release}`);
    if (releaseSeen(release)) return;
    notify({
      titleKey: 'notify.ollamaRelease.title',
      descriptionKey: 'notify.ollamaRelease.desc',
      values: { version: release, installed: data?.installedVersion ?? '' },
      variant: 'info',
      action: OLLAMA_RUNTIME_ACTION,
      duration: 20_000,
      toastAction: {
        labelKey: 'notify.ollamaUpdate.action',
        onClick: () => navigate(OLLAMA_RUNTIME_PATH),
      },
    });
  }, [data?.installedVersion, navigate, release]);

  useEffect(() => {
    // The end of a download-and-install, also when the settings are not open.
    const before = lastPhase.current;
    lastPhase.current = job?.phase ?? null;
    if (!job || !before || !OLLAMA_UPGRADE_RUNNING.has(before)) return;
    if (job.phase === 'done') {
      notify({
        titleKey: 'notify.ollamaUpgradeDone.title',
        descriptionKey: job.staged ? 'notify.ollamaUpgradeDone.desc' : undefined,
        values: { version: job.version },
        variant: 'success',
        action: OLLAMA_RUNTIME_ACTION,
      });
    } else if (job.phase === 'failed') {
      notify({
        titleKey: 'notify.ollamaUpgradeFailed.title',
        descriptionKey: ollamaMessageKey(job.errorKey) ?? undefined,
        values: { version: job.version },
        variant: 'error',
        action: OLLAMA_RUNTIME_ACTION,
      });
    }
  }, [job]);

  useEffect(() => {
    // "No installed Ollama" is normal for cloud-only use; only real failures are announced.
    if (!problem || problem === 'runtime.own.noSource' || announced.has(`problem:${problem}`)) return;
    const titleKey = ollamaMessageKey(problem);
    if (!titleKey) return;
    announced.add(`problem:${problem}`);
    notify({
      titleKey,
      values: data?.messageParams ?? {},
      variant: problem === 'runtime.own.rolledBack' ? 'warning' : 'error',
      action: OLLAMA_RUNTIME_ACTION,
    });
  }, [data?.messageParams, problem]);

  return null;
}
