import { useState } from 'react';
import { notify } from '@/lib/notifications';

export type PingStatus = 'unknown' | 'ok' | 'error';

/** The connection test of a settings section: busy flag, last result and a toast. */
export function usePing(ping: () => Promise<{ ok: boolean; messageKey?: string }>, okKey: string, failKey: string) {
  const [pingStatus, setPingStatus] = useState<PingStatus>('unknown');
  const [pinging, setPinging] = useState(false);

  async function runPing() {
    setPinging(true);
    try {
      const result = await ping();
      setPingStatus(result.ok ? 'ok' : 'error');
      notify({ titleKey: result.messageKey ?? (result.ok ? okKey : failKey), variant: result.ok ? 'success' : 'error' });
    } catch {
      setPingStatus('error');
      notify({ titleKey: failKey, variant: 'error' });
    } finally {
      setPinging(false);
    }
  }

  return { pingStatus, pinging, runPing };
}
