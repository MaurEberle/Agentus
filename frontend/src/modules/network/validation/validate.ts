import { knowledgeRangeIssues, llmRangeIssues } from '@/modules/network/model/ranges';
import {
  credentialMatchesProvider,
  credentialMatchesSearchProvider,
  embeddingNeedsCredential,
  isForbiddenDataRoot,
  SEARCH_PROVIDERS,
} from '@/modules/settings/model';
import type { CredentialListItem, McpRecipe, McpServerListItem } from '@/modules/settings/model';
import { connectionAllowed, portKind, type PortContext } from '@/modules/network/schema/ports';
import {
  isMcpNode,
  migrateMcpNodes,
  routerMatchOf,
  routerPatternOf,
  ROUTER_MATCHES,
  type AgentNetworkDocument,
  type GraphNode,
  type KnowledgeState,
  type ValidationIssue,
} from '@/modules/network/model/document';



function asString(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

function isHttpUrl(value: string): boolean {
  try {
    const url = new URL(value);
    return (url.protocol === 'http:' || url.protocol === 'https:') && Boolean(url.hostname);
  } catch {
    return false;
  }
}

type ValidateOptions = {
  mcpServers?: McpServerListItem[];
  mcpRecipes?: McpRecipe[];
  mcpReady?: boolean;
  dataDir?: string;
  helpCorpusHint?: string;
  knowledge?: Array<{ nodeId: string; state: KnowledgeState }>;
  /** Stored credentials; with them a credential of the wrong kind is found (graph.credential.kind). */
  credentials?: CredentialListItem[];
};

/** Mirrors graph.credential.kind: a stored credential of another kind than the service it is used for. */
function wrongCredentialKind(
  credentialId: string,
  credentials: CredentialListItem[] | undefined,
  fits: (kind: string) => boolean,
): boolean {
  const found = credentialId ? credentials?.find((item) => item.id === credentialId) : undefined;
  return Boolean(found && !fits(found.kind));
}

/** Mirrors graph.webSearch.*: a known service, its credential, for SearXNG its address. */
function webSearchIssues(node: GraphNode, credentials: CredentialListItem[] | undefined): ValidationIssue[] {
  const provider = asString(node.data.searchProvider).toLowerCase() || 'brave';
  if (!(SEARCH_PROVIDERS as readonly string[]).includes(provider)) {
    return [{ nodeId: node.id, messageKey: 'network.validation.webSearchProvider' }];
  }
  const issues: ValidationIssue[] = [];
  if (provider === 'searxng' && !isHttpUrl(asString(node.data.searchBaseUrl))) {
    issues.push({ nodeId: node.id, messageKey: 'network.validation.webSearchBaseUrl' });
  }
  const credentialId = asString(node.data.credentialId);
  if (provider !== 'searxng' && !credentialId) {
    issues.push({ nodeId: node.id, messageKey: 'network.validation.webSearchCredential' });
  } else if (wrongCredentialKind(credentialId, credentials, (kind) => credentialMatchesSearchProvider(kind, provider))) {
    issues.push({ nodeId: node.id, messageKey: 'network.validation.credentialKind' });
  }
  return issues;
}

/** Mirrors graph.*.rootRelative: a full path (C:\…, \\server\share or /…), not travel/plans. */
function isAbsolutePath(path: string): boolean {
  const value = path.trim();
  return /^[A-Za-z]:[\\/]/.test(value) || /^[\\/]{2}/.test(value) || value.startsWith('/');
}

/** The root of file access, terminal or zip: missing or a drive root, relative, or fine. */
function rootIssue(node: GraphNode, prefix: 'fileAccess' | 'terminal' | 'zip'): ValidationIssue | null {
  const root = asString(node.data.rootPath);
  if (!root || isForbiddenDataRoot(root)) return { nodeId: node.id, messageKey: `network.validation.${prefix}Root` };
  if (!isAbsolutePath(root)) return { nodeId: node.id, messageKey: `network.validation.${prefix}RootRelative` };
  return null;
}

function hasCycle(doc: AgentNetworkDocument): boolean {
  const outgoing = new Map<string, string[]>();
  for (const node of doc.nodes) outgoing.set(node.id, []);
  for (const edge of doc.edges) {
    outgoing.get(edge.source)?.push(edge.target);
  }
  const visiting = new Set<string>();
  const seen = new Set<string>();
  const visit = (id: string): boolean => {
    if (visiting.has(id)) return true;
    if (seen.has(id)) return false;
    visiting.add(id);
    for (const next of outgoing.get(id) ?? []) {
      if (visit(next)) return true;
    }
    visiting.delete(id);
    seen.add(id);
    return false;
  };
  return doc.nodes.some((node) => visit(node.id));
}

export function validateDocument(doc: AgentNetworkDocument, options: ValidateOptions = {}): ValidationIssue[] {
  doc = migrateMcpNodes(doc);
  const issues: ValidationIssue[] = [];
  const byId = new Map(doc.nodes.map((node) => [node.id, node]));
  const portContext: PortContext = { nodes: doc.nodes, edges: doc.edges };

  if (!doc.name.trim()) {
    issues.push({ messageKey: 'network.validation.nameRequired' });
  }

  const chatInputs = doc.nodes.filter((node) => node.type === 'chat_input');
  if (chatInputs.length > 1) {
    for (const node of chatInputs) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.tooManyChatInputs' });
    }
  }
  const orchestrators = doc.nodes.filter((node) => node.type === 'orchestrator');
  if (orchestrators.length > 1) {
    for (const node of orchestrators) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.orchestratorDuplicate' });
    }
  }
  if (orchestrators.length === 1) {
    const orch = orchestrators[0];
    if (incoming(doc, orch.id, 'llm', 'llm').length !== 1) {
      issues.push({ nodeId: orch.id, messageKey: 'network.validation.orchestratorLlm' });
    }
    const chat = chatInputs[0];
    const fromChat = chat ? doc.edges.filter((edge) => edge.source === chat.id) : [];
    if (!chat || !fromChat.some((edge) => edge.target === orch.id && edge.targetHandle === 'message')) {
      issues.push({ nodeId: orch.id, messageKey: 'network.validation.orchestratorChat' });
    }
    if (fromChat.some((edge) => edge.target !== orch.id)) {
      issues.push({ nodeId: chat?.id, messageKey: 'network.validation.orchestratorFanout' });
    }
    const toEnd = doc.edges.some((edge) => {
      if (edge.source !== orch.id || edge.sourceHandle !== 'message') return false;
      const target = byId.get(edge.target);
      if (target?.type === 'end') return true;
      return target?.type === 'router' && routerGoesOnlyToEnds(doc, target.id);
    });
    if (!toEnd) {
      issues.push({ nodeId: orch.id, messageKey: 'network.validation.orchestratorEnd' });
    }
    const hasAgent = doc.edges.some(
      (edge) => edge.source === orch.id && edge.targetHandle === 'channel' && byId.get(edge.target)?.type === 'agent',
    );
    if (!hasAgent) {
      issues.push({ nodeId: orch.id, messageKey: 'network.validation.orchestratorAgents' });
    }
  }
  if (!doc.nodes.some((node) => node.type === 'end')) {
    issues.push({ messageKey: 'network.validation.endRequired' });
  } else if (orchestrators.length === 0 && chainStarts(doc).length > 0 && !chainReachesEnd(doc)) {
    issues.push({ nodeId: chatInputs[0]?.id, messageKey: 'network.validation.chainEnd' });
  }

  for (const edge of doc.edges) {
    const source = byId.get(edge.source);
    const target = byId.get(edge.target);
    if (!source || !target) {
      issues.push({ edgeId: edge.id, messageKey: 'network.validation.danglingEdge' });
      continue;
    }
    if (
      !connectionAllowed({
        source,
        target,
        sourceHandle: edge.sourceHandle,
        targetHandle: edge.targetHandle,
        context: portContext,
        ignore: edge,
      })
    ) {
      issues.push({ edgeId: edge.id, nodeId: source.id, messageKey: 'network.validation.edgeType' });
    }
  }

  for (const node of doc.nodes) {
    issues.push(...validateNode(node, doc, options));
  }

  if (hasCycle(doc)) {
    issues.push({ messageKey: 'network.validation.cycle' });
  }

  return issues;
}

const ROUTER_PATTERN_MAX = 200;

function routerRows(node: GraphNode): Array<Record<string, unknown>> {
  if (!Array.isArray(node.data.branches)) return [];
  return node.data.branches.filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === 'object');
}

function routerPatternProblem(match: string, pattern: string): 'routerPattern' | 'routerRegex' | null {
  if (!(ROUTER_MATCHES as readonly string[]).includes(match)) return 'routerPattern';
  if (match === 'regex') {
    if (!pattern.trim() || pattern.length > ROUTER_PATTERN_MAX) return 'routerPattern';
    try {
      RegExp(pattern);
    } catch {
      return 'routerRegex';
    }
    return null;
  }
  const trimmed = pattern.trim();
  if (!trimmed || trimmed.length > ROUTER_PATTERN_MAX) return 'routerPattern';
  return null;
}

/** Where a chain without orchestrator begins: the chat input, else agents nobody feeds. */
function chainStarts(doc: AgentNetworkDocument): string[] {
  const chat = doc.nodes.find((node) => node.type === 'chat_input');
  if (chat) return [chat.id];
  const fed = new Set(doc.edges.filter((edge) => edge.targetHandle === 'message').map((edge) => edge.target));
  return doc.nodes.filter((node) => node.type === 'agent' && !fed.has(node.id)).map((node) => node.id);
}

/** N13: a chain that never reaches an end node runs and then fails. */
function chainReachesEnd(doc: AgentNetworkDocument): boolean {
  const types = new Map(doc.nodes.map((node) => [node.id, node.type]));
  const queue = chainStarts(doc);
  const seen = new Set<string>();
  while (queue.length > 0) {
    const id = queue.pop() as string;
    if (seen.has(id)) continue;
    seen.add(id);
    if (types.get(id) === 'end') return true;
    for (const edge of doc.edges) {
      if (edge.source === id && edge.targetHandle === 'message') queue.push(edge.target);
    }
  }
  return false;
}

function routerGoesOnlyToEnds(doc: AgentNetworkDocument, routerId: string): boolean {
  const outs = doc.edges.filter((edge) => edge.source === routerId);
  if (outs.length === 0) return false;
  return outs.every((edge) => doc.nodes.find((node) => node.id === edge.target)?.type === 'end');
}

function routerFedByOrchestrator(doc: AgentNetworkDocument, routerId: string): boolean {
  return doc.edges.some(
    (edge) =>
      edge.target === routerId &&
      edge.targetHandle === 'message' &&
      edge.sourceHandle === 'message' &&
      doc.nodes.some((node) => node.id === edge.source && node.type === 'orchestrator'),
  );
}

function validateRouter(node: GraphNode, doc: AgentNetworkDocument): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  const names: string[] = [];
  const handles: string[] = [];
  for (const row of routerRows(node)) {
    const handle = typeof row.id === 'string' ? row.id.trim() : '';
    const name = typeof row.name === 'string' ? row.name.trim() : '';
    if (!handle || handle === 'default' || !name) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.routerName' });
      continue;
    }
    handles.push(handle);
    names.push(name.toLocaleLowerCase());
    const match = typeof row.match === 'string' ? row.match : routerMatchOf(row.match);
    const pattern = routerPatternOf(row);
    const problem = routerPatternProblem(row.match === undefined ? 'contains' : match, pattern);
    if (problem) issues.push({ nodeId: node.id, messageKey: `network.validation.${problem}` });
  }
  if (names.length !== new Set(names).size) {
    issues.push({ nodeId: node.id, messageKey: 'network.validation.routerName' });
  }
  const outs = new Map<string, number>();
  for (const edge of doc.edges) {
    if (edge.source !== node.id) continue;
    outs.set(edge.sourceHandle, (outs.get(edge.sourceHandle) ?? 0) + 1);
  }
  const required = ['default', ...handles];
  const missing = required.some((handle) => outs.get(handle) !== 1);
  const extra = [...outs.keys()].some((handle) => !required.includes(handle));
  if (missing || extra) {
    issues.push({ nodeId: node.id, messageKey: 'network.validation.routerEdge' });
  }
  const allowed = routerFedByOrchestrator(doc, node.id) ? ['end'] : ['agent', 'router', 'end'];
  const wrong = doc.edges.some((edge) => {
    if (edge.source !== node.id) return false;
    const target = doc.nodes.find((item) => item.id === edge.target);
    return edge.targetHandle !== 'message' || !target || !allowed.includes(target.type);
  });
  if (wrong) {
    issues.push({
      nodeId: node.id,
      messageKey: routerFedByOrchestrator(doc, node.id)
        ? 'network.validation.routerOrchestrator'
        : 'network.validation.routerTarget',
    });
  }
  return issues;
}

function incoming(doc: AgentNetworkDocument, nodeId: string, handle: string, kind?: string) {
  return doc.edges.filter((edge) => {
    if (edge.target !== nodeId || edge.targetHandle !== handle) return false;
    if (!kind) return true;
    const source = doc.nodes.find((node) => node.id === edge.source);
    if (!source) return false;
    return portKind(source, edge.sourceHandle, 'out') === kind;
  });
}

function validateNode(node: GraphNode, doc: AgentNetworkDocument, options: ValidateOptions): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  if (node.type === 'agent') {
    if (incoming(doc, node.id, 'llm', 'llm').length !== 1) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.agentLlm' });
    }
    const channels = doc.edges.filter((edge) => edge.target === node.id && edge.targetHandle === 'channel');
    const pipelineIn =
      incoming(doc, node.id, 'message', 'message').length + incoming(doc, node.id, 'message', 'handoff').length;
    const pipelineOut = doc.edges.some(
      (edge) => edge.source === node.id && (edge.sourceHandle === 'message' || edge.sourceHandle === 'handoff'),
    );
    if (channels.length > 1) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.agentChannel' });
    }
    if (channels.length > 0 && (pipelineIn > 0 || pipelineOut)) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.agentMode' });
    }
    const orchestrated = doc.nodes.some((item) => item.type === 'orchestrator');
    if (orchestrated && channels.length === 0) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.orchestratorLooseAgent' });
    } else if (channels.length === 0 && pipelineIn < 1) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.agentMessage' });
    }
  }
  if (node.type === 'llm') {
    const provider = asString(node.data.provider) || 'ollama';
    if (!asString(node.data.model)) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.modelRequired' });
    }
    const credentialId = asString(node.data.credentialId);
    if (provider !== 'ollama' && !credentialId) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.credentialRequired' });
    } else if (
      provider !== 'ollama' &&
      wrongCredentialKind(credentialId, options.credentials, (kind) => credentialMatchesProvider(kind, provider))
    ) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.credentialKind' });
    }
    // Mirrors graph.llm.temperature, graph.llm.maxTokens and graph.llm.maxTokensContext.
    for (const messageKey of llmRangeIssues(node.data)) issues.push({ nodeId: node.id, messageKey });
  }
  if (node.type === 'knowledge') {
    // Mirrors graph.knowledge.topK and graph.knowledge.score.
    for (const messageKey of knowledgeRangeIssues(node.data)) issues.push({ nodeId: node.id, messageKey });
  }
  if (node.type === 'mcp' || isMcpNode(node)) {
    const serverId = asString(node.data.mcpServerId);
    if (!serverId) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.mcpServer' });
    } else if (options.mcpReady !== false) {
      const server = options.mcpServers?.find((item) => item.id === serverId);
      if (!server || !server.enabled) {
        issues.push({ nodeId: node.id, messageKey: 'network.validation.mcpServer' });
      } else {
        const recipe = options.mcpRecipes?.find((item) => item.id === server.recipeId);
        if (recipe?.needsRoot) {
          const root = recipe.rootOnNode ? asString(node.data.rootPath) : asString(server.rootPath);
          if (!root || isForbiddenDataRoot(root)) {
            issues.push({ nodeId: node.id, messageKey: 'network.validation.mcpRoot' });
          }
        }
      }
    }
  }
  if (node.type === 'tool' || node.type === 'mcp') {
    // Mirrors graph.tool.maxCalls: absent/null = unlimited, otherwise a whole number >= 1.
    const maxCalls = node.data.maxCalls;
    if (maxCalls !== undefined && maxCalls !== null && !(Number.isInteger(maxCalls) && (maxCalls as number) >= 1)) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.toolMaxCalls' });
    }
  }
  if (node.type === 'tool') {
    const kind = asString(node.data.kind);
    if (!kind) issues.push({ nodeId: node.id, messageKey: 'network.validation.toolKind' });
    // Mirrors graph.http.credentialUrl: a credential is only sent to the origin of the node URL.
    if (kind === 'http' && asString(node.data.credentialId) && !isHttpUrl(asString(node.data.url))) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.httpCredentialUrl' });
    }
    if (kind === 'web_search') issues.push(...webSearchIssues(node, options.credentials));
    const rootKind = kind === 'file_access' ? 'fileAccess' : kind === 'terminal' || kind === 'zip' ? kind : null;
    const rootProblem = rootKind ? rootIssue(node, rootKind) : null;
    if (rootProblem) issues.push(rootProblem);
    if (kind === 'terminal') {
      const mode = asString(node.data.terminalMode) || 'restricted';
      if (mode !== 'unrestricted' && Array.isArray(node.data.terminalPrograms) && node.data.terminalPrograms.length === 0) {
        issues.push({ nodeId: node.id, messageKey: 'network.validation.terminalPrograms' });
      }
    }
  }
  if (node.type === 'router') {
    issues.push(...validateRouter(node, doc));
  }
  if (node.type === 'knowledge') {
    const embedProvider = asString(node.data.embeddingProvider) || 'ollama';
    // Mirrors graph.knowledge.credential and graph.credential.kind.
    const embeddingCredentialId = asString(node.data.embeddingCredentialId);
    if (embeddingNeedsCredential(embedProvider) && !embeddingCredentialId) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.credentialRequired' });
    } else if (
      embeddingNeedsCredential(embedProvider) &&
      wrongCredentialKind(embeddingCredentialId, options.credentials, (kind) => credentialMatchesProvider(kind, embedProvider))
    ) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.credentialKind' });
    }
    const path = asString(node.data.sourcePath);
    if (!path) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.knowledgePath' });
    } else if (isForbiddenDataRoot(path)) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.knowledgeRoot' });
    } else if (options.helpCorpusHint && path.toLowerCase().includes(options.helpCorpusHint.toLowerCase())) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.knowledgeHelpCorpus' });
    }
    const outgoing = doc.edges.filter((edge) => edge.source === node.id);
    if (outgoing.some((edge) => edge.targetHandle !== 'knowledge')) {
      issues.push({ nodeId: node.id, messageKey: 'network.validation.knowledgeTarget' });
    }
    const state = options.knowledge?.find((item) => item.nodeId === node.id)?.state;
    if (state === 'missing' || state === 'stale' || state === 'error') {
      issues.push({ nodeId: node.id, messageKey: `network.validation.knowledge.${state}` });
    }
  }
  return issues;
}

export function issuesForNode(issues: ValidationIssue[], nodeId: string) {
  return issues.filter((issue) => issue.nodeId === nodeId);
}
