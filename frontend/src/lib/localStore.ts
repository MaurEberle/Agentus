/**
 * Layouts and filters kept in localStorage. Every module read and wrote them the same way
 * (key, JSON, normalize, fall back on any error); analysis 2026-12-07.
 */

/** The stored value through ``normalize``; ``normalize(null)`` when there is none or it is broken. */
export function loadStored<T>(key: string, normalize: (raw: unknown) => T): T {
  if (typeof window === 'undefined') return normalize(null);
  try {
    const raw = window.localStorage.getItem(key);
    return normalize(raw ? (JSON.parse(raw) as unknown) : null);
  } catch {
    return normalize(null);
  }
}

/** Store ``value`` as JSON; a full or blocked storage is ignored. */
export function saveStored(key: string, value: unknown): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* quota */
  }
}
