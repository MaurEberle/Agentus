export const SETTINGS_SECTIONS = [
  'appearance',
  'credentials',
  'runtime',
  'help-chat',
  'architect',
  'mcp',
  'data',
  'about',
] as const;

export type SettingsSectionId = (typeof SETTINGS_SECTIONS)[number];

export const CREDENTIAL_KINDS = [
  'xai',
  'openai',
  'anthropic',
  'gemini',
  'openai_compat',
  'brave',
  'tavily',
  'exa',
  'searxng',
  'github',
  'azure',
  'gitlab',
  'slack',
  'notion',
  'atlassian',
  'linear',
  'postgres',
  'token',
  'custom',
] as const;

export type CredentialKind = (typeof CREDENTIAL_KINDS)[number];

export const CREDENTIAL_GROUPS = ['llm', 'search', 'mcp', 'custom'] as const;
export type CredentialGroup = (typeof CREDENTIAL_GROUPS)[number];

export const CREDENTIAL_KINDS_BY_GROUP: Record<CredentialGroup, readonly CredentialKind[]> = {
  llm: ['xai', 'openai', 'anthropic', 'gemini', 'openai_compat'],
  search: ['brave', 'tavily', 'exa', 'searxng'],
  mcp: ['github', 'azure', 'gitlab', 'slack', 'notion', 'atlassian', 'linear', 'postgres', 'token'],
  custom: ['custom'],
};

/** Kinds whose MCP recipe can be enabled. Git and Excel need no credential. */
export const SELECTABLE_MCP_CREDENTIAL_KINDS: readonly CredentialKind[] = ['github'];

export function credentialGroup(kind: string): CredentialGroup | null {
  for (const group of CREDENTIAL_GROUPS) {
    if ((CREDENTIAL_KINDS_BY_GROUP[group] as readonly string[]).includes(kind)) return group;
  }
  return null;
}

export const LLM_PROVIDERS = ['ollama', 'xai', 'openai', 'anthropic', 'gemini'] as const;

export type LlmProvider = (typeof LLM_PROVIDERS)[number] | 'openai_compat';
export const CLOUD_CATALOG_PROVIDERS = ['xai', 'openai', 'anthropic', 'gemini'] as const;
export type CloudCatalogProvider = (typeof CLOUD_CATALOG_PROVIDERS)[number];
export type HelpProvider = LlmProvider | '';
export const EMBEDDING_PROVIDERS = ['ollama', 'openai', 'gemini'] as const;
export type EmbeddingProvider = (typeof EMBEDDING_PROVIDERS)[number] | 'openai_compat' | '';

export function embeddingNeedsCredential(provider: string): boolean {
  return provider === 'openai' || provider === 'gemini' || provider === 'openai_compat';
}

export function isCloudCatalogProvider(provider: string): provider is CloudCatalogProvider {
  return (CLOUD_CATALOG_PROVIDERS as readonly string[]).includes(provider);
}

export function providerNeedsCredential(provider: string): boolean {
  return Boolean(provider) && provider !== 'ollama';
}

export function credentialMatchesProvider(kind: string, provider: string): boolean {
  return kind === provider || kind === 'token';
}

export const SEARCH_PROVIDERS = ['brave', 'tavily', 'exa', 'searxng'] as const;
export type SearchProvider = (typeof SEARCH_PROVIDERS)[number];

export function credentialMatchesSearchProvider(credentialKind: string, provider: string): boolean {
  return credentialKind === (provider || 'brave');
}

export type CredentialListItem = {
  id: string;
  name: string;
  kind: CredentialKind;
  mask: string;
  inUse?: boolean;
  usedBy?: string[];
};

export type HelpChatSettings = {
  provider: HelpProvider;
  model: string;
  credentialId?: string;
  embeddingProvider?: EmbeddingProvider;
  embeddingModel?: string;
  embeddingCredentialId?: string;
  webSearchEnabled: boolean;
  webSearchProvider?: SearchProvider | string;
  webSearchBaseUrl?: string;
  webSearchCredentialId?: string;
  fallbackModel?: string;
};

export type HistoryRetentionDays = 30 | 90 | 365 | null;

export type OllamaRuntimeMode = 'own' | 'external';

export type OllamaRuntimeState =
  | 'disabled'
  | 'preparing'
  | 'starting'
  | 'running'
  | 'failed'
  | 'unavailable'
  | 'stopped';

export type OllamaUpgradePhase = 'download' | 'verify' | 'install' | 'adopt' | 'done' | 'failed' | 'cancelled';

/** Download and install of the newest Ollama release, run by the backend. */
export type OllamaUpgrade = {
  phase: OllamaUpgradePhase;
  version: string;
  completed?: number | null;
  total?: number | null;
  errorKey?: string | null;
  detail?: string | null;
  logPath?: string | null;
  /** The new version waits in Agentus' copy for the next start. */
  staged: boolean;
};

/** Agentus' own Ollama copy (``GET /api/runtime/ollama``). */
export type OllamaRuntimeStatus = {
  mode: OllamaRuntimeMode;
  configuredMode: OllamaRuntimeMode;
  restartRequired: boolean;
  state: OllamaRuntimeState;
  version?: string | null;
  port?: number | null;
  baseUrl?: string | null;
  installedVersion?: string | null;
  updateVersion?: string | null;
  stagedVersion?: string | null;
  checkedAt?: string | null;
  messageKey?: string | null;
  messageParams?: Record<string, string>;
  canRestart: boolean;
  runBusy: boolean;
  downloadRunning: boolean;
  logPath?: string | null;
  /** Newest Ollama release on GitHub, checked at start and every hour. */
  latestVersion?: string | null;
  latestSizeBytes?: number | null;
  latestCheckedAt?: string | null;
  /** Newer than the installed Ollama: Agentus can download and install it. */
  upgradeVersion?: string | null;
  upgrade?: OllamaUpgrade | null;
};

export type AppSettings = {
  ollamaBaseUrl: string;
  ollamaRuntime?: OllamaRuntimeMode;
  openaiCompatBaseUrl?: string;
  helpChatFabVisible: boolean;
  helpChat: HelpChatSettings;
  activeNetworkId?: string | null;
  historyRetentionDays: HistoryRetentionDays;
  chatOnboardingSeen?: boolean;
  architect?: ArchitectSettings;
  /** Versions kept per network, 5 to 500 (fix/netz-versionen, V-2). */
  networkVersionsKeep?: number;
};

export const NETWORK_VERSIONS_MIN = 5;
export const NETWORK_VERSIONS_MAX = 500;
export const NETWORK_VERSIONS_DEFAULT = 50;

/** The architect module: last model choice, own web search, examples, cloud rules, limits. */
export type ArchitectSettings = {
  provider: HelpProvider;
  model: string;
  credentialId?: string | null;
  webSearchEnabled?: boolean;
  webSearchProvider: string;
  webSearchBaseUrl?: string | null;
  webSearchCredentialId?: string | null;
  embeddingProvider: EmbeddingProvider | '';
  embeddingModel: string;
  embeddingCredentialId?: string | null;
  ownNetworksAsExamples: boolean;
  sendPathsToCloud: boolean;
  toolCallsPerAnswer: number;
  webSearchesPerSession: number;
  hubCallsPerSession: number;
};

export type StoreId = 'settings' | 'help' | 'workspace' | 'history';

export type StoreStatus = {
  id: StoreId;
  fileName: string;
  ok: boolean;
  state: 'ok' | 'missing' | 'error';
  messageKey?: string;
};

export type DataLocation = {
  dataDir: string;
  source: 'config' | 'env' | 'portable' | 'default';
  readOnly?: boolean;
  stores: StoreStatus[];
};

export type McpTransport = 'stdio' | 'http';
export type McpServerStatus = 'unknown' | 'ok' | 'error' | 'runtime_missing';

export type McpRecipe = {
  id: string;
  titleKey: string;
  transport: McpTransport;
  credentialKinds: CredentialKind[];
  needsRoot?: boolean;
  rootOnNode?: boolean;
  runtime?: string;
  notes?: string;
  available?: boolean;
};

export type McpServerListItem = {
  id: string;
  recipeId?: string;
  name: string;
  transport: McpTransport;
  enabled: boolean;
  status: McpServerStatus;
  credentialIds?: string[];
  rootPath?: string;
  command?: string;
  args?: string[];
  url?: string;
  toolNames?: string[];
};

export type RuntimePing = { ok: boolean; messageKey?: string };
export type RuntimeModel = {
  name: string;
  sizeBytes?: number;
  moe?: boolean;
  /** Ollama details: "32.8B", "Q4_K_M". */
  parameterSize?: string;
  quantization?: string;
};

export type KvLayer = {
  bytesPerToken?: number;
  window?: number | null;
  fixedBytes?: number;
};

export type RuntimeModelStats = {
  contextMin?: number;
  contextMax?: number;
  steps?: number[];
  gpuLayers?: number;
  weightBytes?: number;
  kvBytesPerToken?: number;
  kvSwaBytesPerToken?: number;
  swaWindow?: number;
  overheadBytes?: number;
  kvLayers?: KvLayer[];
  expertCount?: number;
  expertUsedCount?: number;
  routedExpertBytes?: number;
  nonExpertBytes?: number;
  leadingDenseBlocks?: number;
  projectorBytes?: number;
  messageKey?: string;
};
export type HelpPing = { ok: boolean; messageKey?: string };
export type AboutInfo = { apiVersion: string; runtime?: { ok: boolean } };

export type UpsertMcpServerInput = {
  id?: string;
  recipeId?: string;
  name: string;
  transport: McpTransport;
  credentialIds?: string[];
  rootPath?: string;
  command?: string;
  args?: string[];
  url?: string;
  enabled?: boolean;
};

export function parseSettingsSection(hash: string): SettingsSectionId {
  const raw = hash.replace(/^#/, '');
  const normalized = raw === 'chatbot' ? 'help-chat' : raw;
  return (SETTINGS_SECTIONS as readonly string[]).includes(normalized)
    ? (normalized as SettingsSectionId)
    : 'appearance';
}

export function isForbiddenDataRoot(path: string): boolean {
  const normalized = path.trim().replace(/\\/g, '/').replace(/\/+$/, '');
  if (!normalized) return true;
  if (normalized === '/' || normalized === 'C:' || /^[A-Za-z]:$/.test(normalized)) return true;
  return false;
}

export function helpChatConfigured(help: HelpChatSettings): boolean {
  const model = (help.model || '').trim() || (help.fallbackModel || '').trim();
  if (!help.provider || !model) return false;
  if (providerNeedsCredential(help.provider) && !help.credentialId) {
    return false;
  }
  return true;
}

function optionalText(value: string | null | undefined): string {
  return value?.trim() ? value : '';
}

export function helpChatSnapshot(help: HelpChatSettings): string {
  return JSON.stringify({
    provider: help.provider || '',
    model: help.model || '',
    credentialId: providerNeedsCredential(help.provider) ? optionalText(help.credentialId) : '',
    embeddingProvider: help.embeddingProvider || '',
    embeddingModel: optionalText(help.embeddingModel),
    embeddingCredentialId: embeddingNeedsCredential(help.embeddingProvider || '')
      ? optionalText(help.embeddingCredentialId)
      : '',
    webSearchEnabled: Boolean(help.webSearchEnabled),
    webSearchProvider: help.webSearchProvider || 'brave',
    webSearchBaseUrl: optionalText(help.webSearchBaseUrl),
    webSearchCredentialId: optionalText(help.webSearchCredentialId),
    fallbackModel: optionalText(help.fallbackModel),
  });
}

export function helpChatWritePayload(help: HelpChatSettings) {
  const credentialId = providerNeedsCredential(help.provider) ? optionalText(help.credentialId) : '';
  const embeddingCredentialId = embeddingNeedsCredential(help.embeddingProvider || '')
    ? optionalText(help.embeddingCredentialId)
    : '';
  const webSearchCredentialId = optionalText(help.webSearchCredentialId);
  return {
    provider: help.provider,
    model: help.model,
    credentialId: credentialId || null,
    embeddingProvider: help.embeddingProvider || '',
    embeddingModel: optionalText(help.embeddingModel),
    embeddingCredentialId: embeddingCredentialId || null,
    webSearchEnabled: Boolean(help.webSearchEnabled),
    webSearchProvider: help.webSearchProvider || 'brave',
    webSearchBaseUrl: optionalText(help.webSearchBaseUrl) || null,
    webSearchCredentialId: webSearchCredentialId || null,
    fallbackModel: optionalText(help.fallbackModel) || null,
  };
}

export function isEmbeddingModelName(name: string): boolean {
  return name.toLowerCase().includes('embed');
}

export function defaultHelpChat(): HelpChatSettings {
  return {
    provider: 'ollama',
    model: 'llama3.2:1b',
    embeddingProvider: 'ollama',
    embeddingModel: 'nomic-embed-text',
    webSearchEnabled: false,
    webSearchProvider: 'brave',
    fallbackModel: 'llama3.2:1b',
  };
}
