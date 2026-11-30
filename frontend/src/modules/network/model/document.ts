import type { LlmProvider } from '@/modules/settings/model';

export const SCHEMA_VERSION = 1;
export const SNAP_SIZE = 16;

export const NODE_TYPES = [
  'chat_input',
  'orchestrator',
  'llm',
  'agent',
  'tool',
  'mcp',
  'knowledge',
  'router',
  'end',
] as const;

export type NodeType = (typeof NODE_TYPES)[number];

export type PortKind = 'message' | 'llm' | 'tool' | 'knowledge' | 'handoff' | 'channel';

export type PortDef = {
  id: string;
  kind: PortKind;
  direction: 'in' | 'out';
  /** Must have ≥1 compatible edge before the graph is valid. */
  required?: boolean;
  /** Overrides the kind label, used for one orchestrator channel per agent. */
  label?: string;
};

export const ROUTER_MATCHES = ['contains', 'startsWith', 'firstLine', 'regex'] as const;

export type RouterMatch = (typeof ROUTER_MATCHES)[number];

export type RouterBranch = {
  id: string;
  name: string;
  match?: RouterMatch;
  pattern?: string;
  /** Older graphs stored the pattern in condition. */
  condition?: string;
};

export function routerMatchOf(value: unknown): RouterMatch {
  return ROUTER_MATCHES.includes(value as RouterMatch) ? (value as RouterMatch) : 'contains';
}

export function routerPatternOf(branch: { pattern?: unknown; condition?: unknown }): string {
  if (typeof branch.pattern === 'string') return branch.pattern;
  if (typeof branch.condition === 'string') return branch.condition;
  return '';
}

export type ChatInputData = {
  displayName?: string;
  placeholder?: string;
  startMessage?: string;
  requireInput?: boolean;
};

export type LlmNodeData = {
  displayName?: string;
  provider: LlmProvider;
  model: string;
  /** Ollama: dense model or mixture of experts; the inspector sets it from the installed model. */
  modelKind?: 'dense' | 'moe';
  baseUrl?: string;
  credentialId?: string;
  temperature?: number;
  maxTokens?: number;
  numCtx?: number;
  numThread?: number;
  /** Ollama KV cache. Unset means f16. q8_0 halves the token cache. */
  kvCacheType?: 'f16' | 'q8_0';
  numGpuPercent?: number;
  numGpuLayers?: number;
  /** MoE auto fit: expert layers whose tensors stay in RAM. 0 means all experts on the GPU. */
  numCpuMoe?: number;
  /** MoE. "auto" stores the calculated fit. "layers" sends a whole-layer offload. */
  gpuPlacement?: 'auto' | 'layers';
};

export type AgentNodeData = {
  displayName?: string;
  systemPrompt?: string;
  /** Tool calls per task (1–1000). Unset: 100. */
  maxToolCalls?: number;
  /** Steps whose reasoning goes back to the model within a task (2–50). Unset: 10. */
  reasoningSteps?: number;
};

export type OrchestratorNodeData = {
  displayName?: string;
  systemPrompt?: string;
  /** Failed calls in a row, or file attempts without a change, before the orchestrator takes the task (1–8). Unset: 2. */
  agentMissLimit?: number;
  /** Own tool calls per decision (1–1000). Unset: 50. */
  maxToolCalls?: number;
  /** Reads per decision while the orchestrator may only read, before a failed agent call (1–1000). Unset: 15. */
  maxReadCalls?: number;
  /** Model calls per run, orchestrator and agents together (10–10000). Unset: 1000. */
  maxLlmCalls?: number;
  /** Agent calls per run (1–500). At the limit the orchestrator writes a summary, then the run ends. Unset: 50. */
  maxAgentCalls?: number;
};

export type ToolKind = 'http' | 'web_search' | 'datetime' | 'calculator' | 'file_access' | 'terminal' | 'zip';

export type ToolNodeData = {
  displayName?: string;
  kind: ToolKind;
  credentialId?: string;
  searchProvider?: 'brave' | 'tavily' | 'exa' | 'searxng';
  searchBaseUrl?: string;
  maxResults?: number;
  method?: string;
  url?: string;
  rootPath?: string;
  allowWrite?: boolean;
  allowDelete?: boolean;
  /** Unset means every file action. A list is the subset the agent may call. */
  fileActions?: string[];
  /** restricted (default) runs only terminalPrograms. unrestricted is PowerShell as the app user. */
  terminalMode?: 'restricted' | 'unrestricted';
  /** Unset in restricted mode means git (backend DEFAULT_PROGRAMS). */
  terminalPrograms?: string[];
  /** Seconds before a call gives up: HTTP 1–60 (unset 15), terminal 5–600 (unset 30). */
  timeoutSec?: number;
  /** Tool and MCP nodes: calls allowed per run (>= 1). Absent or null = unlimited. */
  maxCalls?: number | null;
};

export type McpNodeData = {
  displayName?: string;
  mcpServerId?: string;
  mcpToolNames?: string[];
  credentialId?: string;
  rootPath?: string;
};

export type KnowledgeNodeData = {
  displayName?: string;
  sourcePath: string;
  topK?: number;
  scoreThreshold?: number;
  embeddingProvider?: string;
  embeddingModel?: string;
  embeddingCredentialId?: string;
};

export type RouterNodeData = {
  displayName?: string;
  branches: RouterBranch[];
};

export type EndNodeData = {
  displayName?: string;
};

export type NodeDataMap = {
  chat_input: ChatInputData;
  orchestrator: OrchestratorNodeData;
  llm: LlmNodeData;
  agent: AgentNodeData;
  tool: ToolNodeData;
  mcp: McpNodeData;
  knowledge: KnowledgeNodeData;
  router: RouterNodeData;
  end: EndNodeData;
};

export type GraphNode = {
  id: string;
  type: NodeType;
  position: { x: number; y: number };
  data: Record<string, unknown>;
};

export function asGraphNode(node: {
  id: string;
  type: string;
  position: { x: number; y: number };
  data?: Record<string, unknown>;
}): GraphNode | undefined {
  const migrated = migrateMcpNode({
    id: node.id,
    type: node.type as NodeType,
    position: node.position,
    data: node.data ?? {},
  });
  if (!(NODE_TYPES as readonly string[]).includes(migrated.type)) return undefined;
  return migrated;
}

export function isMcpNode(node: { type: string; data?: Record<string, unknown> }): boolean {
  return node.type === 'mcp' || (node.type === 'tool' && node.data?.kind === 'mcp');
}

export function migrateMcpNode(node: GraphNode): GraphNode {
  if (node.type !== 'tool' || node.data.kind !== 'mcp') return node;
  const data = { ...node.data };
  delete data.kind;
  return { ...node, type: 'mcp', data };
}

export function migrateMcpNodes(doc: AgentNetworkDocument): AgentNetworkDocument {
  let changed = false;
  const nodes = doc.nodes.map((node) => {
    const next = migrateMcpNode(node);
    if (next !== node) changed = true;
    return next;
  });
  return changed ? { ...doc, nodes } : doc;
}

export type GraphEdge = {
  id: string;
  source: string;
  sourceHandle: string;
  target: string;
  targetHandle: string;
};

export type AgentNetworkDocument = {
  schemaVersion: 1;
  id?: string;
  name: string;
  description?: string;
  tags?: string[];
  updatedAt?: string;
  isActive?: boolean;
  viewport?: { x: number; y: number; zoom: number };
  nodes: GraphNode[];
  edges: GraphEdge[];
  /** Set by the server: the current version and the write counter (fix/netz-versionen). */
  version?: number;
  revision?: number;
};

export type ValidationIssue = {
  nodeId?: string;
  edgeId?: string;
  messageKey: string;
  values?: Record<string, string>;
};

export type KnowledgeState = 'ready' | 'missing' | 'stale' | 'indexing' | 'error';

export type CatalogTool = {
  name: string;
  kind?: string;
  description?: string;
  credentialKind?: string;
  serverId?: string;
  mcpToolName?: string;
};

export type ToolCatalogGroup = {
  id: string;
  titleKey?: string;
  tools: CatalogTool[];
};

export function emptyDocument(): AgentNetworkDocument {
  return {
    schemaVersion: SCHEMA_VERSION,
    name: '',
    tags: [],
    viewport: { x: 0, y: 0, zoom: 1 },
    nodes: [],
    edges: [],
  };
}

export function cloneDocument(doc: AgentNetworkDocument): AgentNetworkDocument {
  return structuredClone(doc);
}

export function displayNameOf(node: GraphNode): string {
  const name = node.data.displayName;
  return typeof name === 'string' && name.trim() ? name.trim() : node.type;
}

export function snapPosition(position: { x: number; y: number }, snap: boolean) {
  if (!snap) return position;
  return {
    x: Math.round(position.x / SNAP_SIZE) * SNAP_SIZE,
    y: Math.round(position.y / SNAP_SIZE) * SNAP_SIZE,
  };
}

export function newId(prefix: string): string {
  return `${prefix}-${crypto.randomUUID().slice(0, 8)}`;
}
