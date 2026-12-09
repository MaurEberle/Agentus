export type ModelKind = 'embedding' | 'image' | 'moe' | 'normal';

export type InstalledModel = {
  name: string;
  sizeBytes?: number;
  digest?: string;
  modifiedAt?: string;
  family?: string;
  parameterSize?: string;
  quantization?: string;
  format?: string;
  architecture?: string;
  contextLength?: number;
  embeddingLength?: number;
  blockCount?: number;
  expertCount?: number;
  capabilities: string[];
  kind: ModelKind | string;
  vision: boolean;
  tools: boolean;
  thinking: boolean;
  hasTemplate: boolean;
  license?: string;
  licenseClipped?: boolean;
  hfUrl?: string;
  /** Hugging Face repo whose card describes the model; absent for most Ollama library models. */
  cardRepo?: string;
  loaded: boolean;
  vramBytes?: number;
  tags: string[];
  /** Ollama has not reported the model yet: capabilities, kind and sizes are unknown, not absent. */
  infoMissing?: boolean;
  /** Qwen4 n-gram table: the file lacks it, so the model does not start. */
  needsTable?: boolean;
  /** Weights of the n-gram table joined into the file; parameterSize counts without them. */
  tableParameters?: number;
};

export type HubHit = {
  id: string;
  pipeline?: string;
  downloads: number;
  likes: number;
  url: string;
  tools: boolean;
  thinking: boolean;
  vision: boolean;
  moe: boolean;
  /** "27B"; the raw weight count; the context window. From the GGUF header, when known. */
  parameters?: string;
  parameterCount?: number;
  contextLength?: number;
};

export type QuantFile = {
  quant: string;
  filename: string;
  sizeBytes?: number;
  tag: string;
  installed: boolean;
  /** A model split into numbered parts; Ollama cannot pull it. */
  parts?: number;
  /** False: no quant scheme in the name and the name too long for an Ollama tag, so it cannot be pulled. */
  reachable?: boolean;
};

/** A file a model needs besides its GGUF (Qwen4 n-gram table, *.gguf_file). */
export type CompanionFile = {
  path: string;
  filename: string;
  sizeBytes?: number;
};

/** A file holding Qwen4's n-gram table, in the model's repo or another one. */
export type TableFile = {
  repo: string;
  path: string;
  filename: string;
  sizeBytes?: number;
  /** repo: the model's own; card: named in its model card; base: a GGUF repo of its base model. */
  source: string;
};

/** Does a Qwen4 file need its n-gram table, and which files fit it. */
export type TableCheck = {
  needsTable?: boolean;
  /** The file cannot be pulled or never loads (models.pull.*). */
  problem?: string;
  tables: TableFile[];
  messageKey?: string;
};

export type HubFiles = {
  id: string;
  url: string;
  author?: string;
  pipeline?: string;
  downloads: number;
  likes: number;
  updatedAt?: string;
  repoBytes?: number;
  architecture?: string;
  parameters?: string;
  contextLength?: number;
  license?: string;
  licenseUrl?: string;
  baseModel?: string;
  baseUrl?: string;
  languages: string[];
  hasTemplate: boolean;
  tools: boolean;
  thinking: boolean;
  vision: boolean;
  moe: boolean;
  installable: boolean;
  reason?: string;
  quants: QuantFile[];
  /** Downloaded with the model and joined into one file; empty for most repos. */
  companions?: CompanionFile[];
  messageKey?: string;
};

/** A repo's model card as cleaned Markdown, or why there is none (models.hub.card.*). */
export type HubCard = {
  id: string;
  url: string;
  markdown: string;
  /** Longer than the backend keeps; the rest is on the Hub. */
  truncated: boolean;
  /** From the card's header, when it names another repo. */
  baseModel?: string;
  messageKey?: string;
  retryAfter?: number;
};

export type DownloadStatus = 'queued' | 'running' | 'paused' | 'stopped' | 'done' | 'error';

export type DownloadJob = {
  id: string;
  model: string;
  label: string;
  publisher?: string;
  sizeBytes?: number;
  status: DownloadStatus;
  errorKey?: string;
  completed?: number;
  total?: number;
  rateBps?: number;
  /** model (Ollama pull), companion (second file), merge (joining), create (registering). */
  phase?: 'model' | 'companion' | 'merge' | 'create';
  /** File name of the second file this download brings along. */
  companion?: string;
  /** Only the n-gram table for an installed model: nothing is pulled. */
  repair?: boolean;
};

export type DownloadList = {
  paused: boolean;
  items: DownloadJob[];
};
