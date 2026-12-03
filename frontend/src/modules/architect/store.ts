import { create } from 'zustand';
import type { LlmProvider } from '@/modules/settings/model';

export type ModelPick = { provider: LlmProvider | ''; model: string; credentialId: string | null };

type Range = { min: number; max: number; initial: number };

/** Width of the session list in px, kept in this browser. */
export const SESSIONS_WIDTH = { min: 180, max: 520, initial: 240 } as const;
const SESSIONS_WIDTH_KEY = 'agentus.architect.sessionsWidth';
/** Share of the right column the network head and brief take above the draft, kept in this browser. */
export const BRIEF_SHARE = { min: 0.12, max: 0.85, initial: 0.45 } as const;
const BRIEF_SHARE_KEY = 'agentus.architect.briefShare';

function clampTo(value: number, range: Range): number {
  return Math.min(range.max, Math.max(range.min, value));
}

function loadStored(key: string, range: Range): number {
  try {
    const stored = Number(window.localStorage.getItem(key));
    return Number.isFinite(stored) && stored > 0 ? clampTo(stored, range) : range.initial;
  } catch {
    return range.initial;
  }
}

function keep(key: string, value: number) {
  try {
    window.localStorage.setItem(key, String(value));
  } catch {
    // Private window or blocked storage: the value just holds for this visit.
  }
}

type ArchitectUi = {
  selectedId: string | null;
  /** "Neu": an empty chat on purpose, not "nothing picked yet"; the page must not pick one for it. */
  fresh: boolean;
  /** Chat share of the width next to the brief and draft. */
  share: number;
  sessionsWidth: number;
  briefShare: number;
  pick: ModelPick | null;
  /** Open entries of the brief accordion; they stay open across sessions. */
  briefOpen: string[];
  /** Typed, unsent chat text per session ('new' without one): it outlives a switch to another module. */
  chatDrafts: Record<string, string>;
  select: (id: string | null) => void;
  startNew: () => void;
  setShare: (share: number) => void;
  setSessionsWidth: (width: number) => void;
  setBriefShare: (share: number) => void;
  setPick: (pick: ModelPick) => void;
  setBriefOpen: (open: string[]) => void;
  setChatDraft: (key: string, text: string) => void;
};

export const useArchitectUi = create<ArchitectUi>((set) => ({
  selectedId: null,
  fresh: false,
  share: 0.55,
  sessionsWidth: Math.round(loadStored(SESSIONS_WIDTH_KEY, SESSIONS_WIDTH)),
  briefShare: loadStored(BRIEF_SHARE_KEY, BRIEF_SHARE),
  pick: null,
  briefOpen: ['goal'],
  chatDrafts: {},
  select: (selectedId) => set({ selectedId, fresh: false }),
  startNew: () => set({ selectedId: null, fresh: true }),
  setShare: (share) => set({ share: Math.min(0.7, Math.max(0.35, share)) }),
  setSessionsWidth: (width) => {
    const next = Math.round(clampTo(width, SESSIONS_WIDTH));
    keep(SESSIONS_WIDTH_KEY, next);
    set({ sessionsWidth: next });
  },
  setBriefShare: (share) => {
    const next = Math.round(clampTo(share, BRIEF_SHARE) * 1000) / 1000;
    keep(BRIEF_SHARE_KEY, next);
    set({ briefShare: next });
  },
  setPick: (pick) => set({ pick }),
  setBriefOpen: (briefOpen) => set({ briefOpen }),
  setChatDraft: (key, text) =>
    set((state) => {
      const chatDrafts = { ...state.chatDrafts };
      if (text) chatDrafts[key] = text;
      else delete chatDrafts[key];
      return { chatDrafts };
    }),
}));
