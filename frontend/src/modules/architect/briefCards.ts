import {
  Calculator,
  Clock,
  Cloud,
  Cpu,
  Database,
  FileArchive,
  FolderOpen,
  Globe,
  Plug,
  Search,
  SquareTerminal,
  Wrench,
  type LucideIcon,
} from 'lucide-react';
import type { TFunction } from 'i18next';
import type { Draft } from '@/modules/architect/api';
import type { AgentNetworkDocument, GraphNode } from '@/modules/network/model/document';

/** One tool or model of the draft as a small card: icon, name, what is set, who uses it. */
export type BriefCard = { key: string; icon: LucideIcon; title: string; detail: string; tooltip: string };

const TOOL_ICONS: Record<string, LucideIcon> = {
  web_search: Search,
  http: Globe,
  datetime: Clock,
  calculator: Calculator,
  file_access: FolderOpen,
  terminal: SquareTerminal,
  zip: FileArchive,
  mcp: Plug,
};

function text(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

/** 'hf.co/owner/Some-Model-GGUF:Q4_K_M' -> 'Some-Model:Q4_K_M'; the card's tooltip keeps the full name. */
export function shortModel(name: string): string {
  const plain = name.trim().replace(/^(hf\.co|huggingface\.co)\//i, '');
  const colon = plain.indexOf(':');
  const path = colon < 0 ? plain : plain.slice(0, colon);
  const tag = colon < 0 ? '' : plain.slice(colon + 1);
  const repo = (path.split('/').pop() ?? path).replace(/[-_.]gguf$/i, '');
  return tag && tag !== 'latest' ? `${repo}:${tag}` : repo;
}

function folderName(path: string): string {
  const parts = path.replace(/[\\/]+$/, '').split(/[\\/]/);
  return parts[parts.length - 1] || path;
}

function host(url: string): string {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}

/**
 * Reads the compiled document (it carries the catalog's values the draft leaves out) and takes
 * names the user knows (credentials, MCP servers) from the draft.
 */
function context(document: AgentNetworkDocument, draft: Draft | null, ids: Record<string, string>) {
  const refOf = new Map(Object.entries(ids).map(([ref, id]) => [id, ref]));
  const draftNodes = new Map((draft?.nodes ?? []).map((node) => [node.ref, node]));
  const byId = new Map(document.nodes.map((node) => [node.id, node]));
  // Names the user knows (credentials, MCP servers) are in the draft, by the node's ref.
  const draftDataOf = (node: GraphNode) => draftNodes.get(refOf.get(node.id) ?? node.id)?.data ?? {};
  const usedBy = (node: GraphNode) =>
    document.edges
      .filter((edge) => edge.source === node.id)
      .map((edge) => byId.get(edge.target))
      .filter((target): target is GraphNode => Boolean(target))
      .map((target) => text(target.data.displayName) || refOf.get(target.id) || target.id);
  return { draftDataOf, usedBy };
}

function tooltipOf(lines: string[]): string {
  return lines.filter(Boolean).join('\n');
}

export function toolCards(
  document: AgentNetworkDocument | null,
  draft: Draft | null,
  ids: Record<string, string>,
  t: TFunction,
): BriefCard[] {
  if (!document) return [];
  const { draftDataOf, usedBy } = context(document, draft, ids);
  const cards: BriefCard[] = [];
  for (const node of document.nodes) {
    const kind = node.type === 'mcp' ? 'mcp' : node.type === 'tool' ? text(node.data.kind) : '';
    if (!kind) continue;
    const draftData = draftDataOf(node);
    const users = usedBy(node);
    let title = text(node.data.displayName) || t(`network.inspector.tool.kindName.${kind}`, { defaultValue: kind });
    let detail = '';
    if (kind === 'mcp') {
      title = text(draftData.mcpServer) || title;
      const names = Array.isArray(node.data.mcpToolNames) ? node.data.mcpToolNames.map(String) : [];
      detail = names.length ? t('architect.brief.cards.mcpTools', { count: names.length, names: names.join(', ') }) : t('architect.brief.cards.allTools');
    } else if (kind === 'web_search') {
      const provider = text(node.data.searchProvider) || 'brave';
      const credential = text(draftData.credential);
      detail = [t(`network.inspector.tool.searchProviderName.${provider}`, { defaultValue: provider }), credential].filter(Boolean).join(' · ');
    } else if (kind === 'http') {
      detail = [text(node.data.method) || 'GET', host(text(node.data.url))].filter(Boolean).join(' ');
    } else if (kind === 'file_access' || kind === 'zip') {
      const rights =
        kind === 'file_access'
          ? [
              t('architect.brief.cards.read'),
              node.data.allowWrite ? t('architect.brief.cards.write') : '',
              node.data.allowDelete ? t('architect.brief.cards.delete') : '',
            ]
              .filter(Boolean)
              .join(', ')
          : '';
      const root = text(node.data.rootPath);
      detail = [root ? folderName(root) : '', rights].filter(Boolean).join(' · ');
    } else if (kind === 'terminal') {
      const restricted = (text(node.data.terminalMode) || 'restricted') !== 'unrestricted';
      const programs = Array.isArray(node.data.terminalPrograms) ? node.data.terminalPrograms.map(String) : [];
      detail = restricted
        ? [t('architect.brief.cards.restricted'), programs.join(', ')].filter(Boolean).join(': ')
        : t('architect.brief.cards.unrestricted');
    }
    cards.push({
      key: node.id,
      icon: TOOL_ICONS[kind] ?? Wrench,
      title,
      detail,
      tooltip: tooltipOf([title, detail, text(node.data.rootPath), users.length ? t('architect.brief.cards.usedBy', { names: users.join(', ') }) : '']),
    });
  }
  return cards;
}

export function modelCards(
  document: AgentNetworkDocument | null,
  draft: Draft | null,
  ids: Record<string, string>,
  t: TFunction,
): BriefCard[] {
  if (!document) return [];
  const { draftDataOf, usedBy } = context(document, draft, ids);
  const cards: BriefCard[] = [];
  for (const node of document.nodes) {
    const draftData = draftDataOf(node);
    const users = usedBy(node);
    const usedLine = users.length ? t('architect.brief.cards.usedBy', { names: users.join(', ') }) : '';
    if (node.type === 'llm') {
      const provider = text(node.data.provider) || 'ollama';
      const model = text(node.data.model);
      const local = provider === 'ollama';
      const numCtx = typeof node.data.numCtx === 'number' ? node.data.numCtx : 0;
      const detail = local
        ? [
            t('architect.brief.cards.local'),
            node.data.modelKind === 'moe' ? t('architect.brief.cards.moe') : '',
            numCtx ? t('architect.brief.cards.context', { size: `${Math.round(numCtx / 1024)}k` }) : '',
          ]
        : [t(`providers.${provider}`, { defaultValue: provider }), text(draftData.credential)];
      const line = detail.filter(Boolean).join(' · ');
      cards.push({
        key: node.id,
        icon: local ? Cpu : Cloud,
        title: model ? shortModel(model) : t('architect.brief.cards.noModel'),
        detail: line,
        tooltip: tooltipOf([model, line, usedLine]),
      });
    } else if (node.type === 'knowledge') {
      const provider = text(node.data.embeddingProvider) || 'ollama';
      const model = text(node.data.embeddingModel);
      const line = [t('architect.brief.cards.embeddings'), t(`providers.${provider}`, { defaultValue: provider }), text(draftData.embeddingCredential)]
        .filter(Boolean)
        .join(' · ');
      cards.push({
        key: node.id,
        icon: Database,
        title: model ? shortModel(model) : t('architect.brief.cards.embeddings'),
        detail: line,
        tooltip: tooltipOf([model, line, usedLine]),
      });
    }
  }
  return cards;
}
