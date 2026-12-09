/**
 * What a terminal node can do beyond its folder. Mirrors app.tools.terminal_tool.terminal_risk:
 * the restricted mode limits which program starts, not what it does (analysis 2026-12-07).
 */
const SHELL_PROGRAMS = new Set(['powershell', 'pwsh', 'cmd', 'bash', 'sh', 'zsh', 'wsl', 'busybox']);
/** git runs without hooks, aliases and git config; every other program can run code. */
const CONTAINED_PROGRAMS = new Set(['git']);

export type TerminalRisk = { kind: 'shell' | 'code' | null; programs: string[] };

/** A program list entry as the backend compares it: file name without .exe, lower case. */
function programName(raw: string): string {
  const name = raw.trim().replace(/^["']|["']$/g, '');
  const base = name.split(/[\\/]/).pop() ?? '';
  return (base.toLowerCase().endsWith('.exe') ? base.slice(0, -4) : base).toLowerCase();
}

export function terminalRisk(unrestricted: boolean, programs: readonly string[]): TerminalRisk {
  if (unrestricted) return { kind: 'shell', programs: [] };
  const names = [...new Set(programs.map(programName).filter(Boolean))].sort();
  const shells = names.filter((name) => SHELL_PROGRAMS.has(name));
  if (shells.length) return { kind: 'shell', programs: shells };
  const code = names.filter((name) => !CONTAINED_PROGRAMS.has(name));
  return code.length ? { kind: 'code', programs: code } : { kind: null, programs: [] };
}
