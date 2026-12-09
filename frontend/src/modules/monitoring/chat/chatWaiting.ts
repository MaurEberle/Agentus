import { useMonitoringStore } from '@/modules/monitoring/store';
import type { RunSnapshot } from '@/modules/monitoring/model/types';
import type { ServiceStatus } from '@/store/session';

/** input: the run waits for its first message; reply: a node asked the user something. */
export type ChatWaiting = 'input' | 'reply' | null;

/** Whether the run waits for the user, for the chat and the card around it. */
export function useChatWaiting(run: RunSnapshot | null, serviceStatus: ServiceStatus): ChatWaiting {
  const count = useMonitoringStore((state) => state.chatMessages.length);
  if (!run || serviceStatus !== 'running') return null;
  const human = Object.values(run.nodesRuntime).some((node) => node.waitReason === 'human');
  if (!human) return null;
  return count === 0 ? 'input' : 'reply';
}

/**
 * Border and a pulsing shadow on the chat card while the run waits for the user
 * (2026-12-08: at the start of a run it was not clear that the chat expects a message).
 * The pulse pauses while the user types in the card and stops for reduced motion.
 */
export function chatAttentionClass(waiting: ChatWaiting): string {
  if (!waiting) return '';
  const color = waiting === 'reply' ? 'border-warning [--attention:var(--warning)]' : 'border-primary [--attention:var(--primary)]';
  return `${color} animate-chat-attention motion-reduce:animate-none [&:has(textarea:focus)]:animate-none`;
}
