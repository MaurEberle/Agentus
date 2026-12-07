import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { ChevronRight, ChevronsDownUp, ChevronsUpDown, Pencil, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { MarkdownView } from '@/components/MarkdownView';
import { TagCloud } from '@/components/tags/TagCloud';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { ApiError } from '@/api/client';
import { useNetworkOptions } from '@/api/session';
import { notify } from '@/lib/notifications';
import { mergeTags } from '@/lib/tags';
import { cn } from '@/lib/utils';
import type { Brief, BriefField, Draft } from '@/modules/architect/api';
import { modelCards, toolCards, type BriefCard } from '@/modules/architect/briefCards';
import { useArchitectUi } from '@/modules/architect/store';
import type { AgentNetworkDocument } from '@/modules/network/model/document';

/** How a field shows when open: prose as Markdown, short values as plain text. */
type FieldView = 'markdown' | 'text';
const VIEW: Record<BriefField, FieldView> = {
  goal: 'markdown',
  input: 'markdown',
  output: 'markdown',
  sources: 'markdown',
  deployment: 'text',
  tools: 'markdown',
  constraints: 'markdown',
};

/**
 * The brief's entries. Input, result and limits belong to the goal (what goes in, what comes
 * out, within which frame); the architect still records them apart, the brief shows them as parts
 * of one entry. Models and tools show what the draft uses as cards; only the architect changes
 * them, its brief text stays as a note.
 */
const ENTRIES: { id: string; fields: BriefField[]; cards?: 'models' | 'tools' }[] = [
  { id: 'goal', fields: ['goal', 'input', 'output', 'constraints'] },
  { id: 'sources', fields: ['sources'] },
  { id: 'models', fields: ['deployment'], cards: 'models' },
  { id: 'tools', fields: ['tools'], cards: 'tools' },
];

/** The backend keeps 1000 characters per field. */
const MAX_FIELD = 1000;
const SECTION_TITLE = 'text-[11px] font-medium uppercase tracking-wide text-muted-foreground';

/** One line for the closed entry: the text without Markdown marks. */
function previewOf(value: string): string {
  return value
    .replace(/\*\*|`/g, '')
    .replace(/^\s*(#{1,6}|>|[-*+]|\d+[.)])\s+/gm, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function failed(caught: unknown, fallback: string) {
  const key = caught instanceof ApiError ? caught.messageKey : undefined;
  notify({ titleKey: key === 'architect.busy' ? 'architect.busy' : fallback, variant: 'error' });
}

function Entry({
  id,
  label,
  labelClassName,
  preview,
  meta,
  action,
  open,
  onToggle,
  children,
}: {
  id: string;
  label: ReactNode;
  labelClassName?: string;
  preview: ReactNode;
  meta?: ReactNode;
  /** A button beside the header (a button cannot sit inside the header's own). */
  action?: ReactNode;
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  const headerId = `brief-${id}-header`;
  const panelId = `brief-${id}-panel`;
  return (
    <li className="border-b last:border-b-0">
      <h3 className="flex min-w-0 items-center hover:bg-muted/50">
        <button
          id={headerId}
          type="button"
          aria-expanded={open}
          aria-controls={panelId}
          onClick={onToggle}
          className={cn(
            'flex min-w-0 flex-1 items-center gap-2 py-1.5 ps-3 text-left text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring',
            action ? 'pe-1' : 'pe-3',
          )}
        >
          <ChevronRight className={cn('size-3.5 shrink-0 text-muted-foreground transition-transform', open && 'rotate-90')} aria-hidden />
          <span className={cn('shrink-0 truncate text-muted-foreground', labelClassName ?? 'w-24')}>{label}</span>
          <span className={cn('min-w-0 flex-1 truncate', open && 'invisible')}>{preview}</span>
          {meta ? <span className="shrink-0 text-xs text-muted-foreground">{meta}</span> : null}
        </button>
        {action ? <div className="flex shrink-0 items-center pe-2">{action}</div> : null}
      </h3>
      {open ? (
        <div id={panelId} role="region" aria-labelledby={headerId} className="pb-3 pe-3 ps-[2.125rem]">
          {children}
        </div>
      ) : null}
    </li>
  );
}

function FieldText({ field, value }: { field: BriefField; value: string }) {
  return VIEW[field] === 'markdown' ? (
    <MarkdownView text={value} bare small />
  ) : (
    <p className="whitespace-pre-wrap break-words text-sm leading-6">{value}</p>
  );
}

/** An entry's text, and its editor: one field, or the goal with input and result. */
function EntryBody({
  fields,
  brief,
  editable,
  onSave,
}: {
  fields: BriefField[];
  brief: Brief;
  editable: boolean;
  onSave: (values: Partial<Record<BriefField, string>>) => Promise<void>;
}) {
  const { t } = useTranslation();
  const parts = fields.length > 1;
  const label = t(`architect.brief.${fields[0]}`);
  const [editing, setEditing] = useState(false);
  const [texts, setTexts] = useState<Partial<Record<BriefField, string>>>({});
  const [saving, setSaving] = useState(false);

  function startEditing() {
    setTexts(Object.fromEntries(fields.map((field) => [field, brief[field] ?? ''])));
    setEditing(true);
  }

  async function save() {
    const changed = Object.fromEntries(
      fields
        .map((field) => [field, (texts[field] ?? '').trim()] as const)
        .filter(([field, value]) => value !== (brief[field] ?? '').trim()),
    );
    if (Object.keys(changed).length === 0) {
      setEditing(false);
      return;
    }
    setSaving(true);
    try {
      await onSave(changed);
      setEditing(false);
    } catch (caught) {
      failed(caught, 'architect.brief.saveFailed');
    } finally {
      setSaving(false);
    }
  }

  if (editing) {
    return (
      <div className="grid gap-2">
        {fields.map((field, index) => {
          const text = texts[field] ?? '';
          return (
            <label key={field} className="grid gap-1">
              {parts ? <span className={SECTION_TITLE}>{t(`architect.brief.${field}`)}</span> : null}
              <Textarea
                autoFocus={index === 0}
                value={text}
                maxLength={MAX_FIELD}
                rows={Math.min(10, Math.max(parts ? 2 : 3, text.split('\n').length + 1))}
                className="min-h-0"
                aria-label={t(`architect.brief.${field}`)}
                onChange={(event) => setTexts((current) => ({ ...current, [field]: event.target.value }))}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
                    event.preventDefault();
                    void save();
                  } else if (event.key === 'Escape') {
                    event.preventDefault();
                    event.stopPropagation();
                    setEditing(false);
                  }
                }}
              />
            </label>
          );
        })}
        <div className="flex flex-wrap items-center gap-2">
          <span className="min-w-0 flex-1 text-xs text-muted-foreground">{t('architect.brief.editHint')}</span>
          <Button type="button" size="sm" variant="ghost" onClick={() => setEditing(false)}>
            {t('architect.brief.cancel')}
          </Button>
          <Button type="button" size="sm" loading={saving} disabled={!editable} onClick={() => void save()}>
            {t('architect.brief.save')}
          </Button>
        </div>
      </div>
    );
  }
  return (
    <div className="relative grid gap-2 pe-8">
      {fields.map((field, index) => {
        const value = brief[field] ?? '';
        return (
          <div key={field} className="grid gap-0.5">
            {parts && index > 0 ? <p className={SECTION_TITLE}>{t(`architect.brief.${field}`)}</p> : null}
            {value ? (
              <FieldText field={field} value={value} />
            ) : (
              <p className="text-sm text-muted-foreground">{index === 0 ? t('architect.brief.none') : '—'}</p>
            )}
          </div>
        );
      })}
      <Button
        type="button"
        size="icon"
        variant="ghost"
        className="absolute end-0 top-0 size-7"
        disabled={!editable}
        aria-label={t('architect.brief.edit', { field: label })}
        title={t('architect.brief.edit', { field: label })}
        onClick={startEditing}
      >
        <Pencil className="size-3.5" aria-hidden />
      </Button>
    </div>
  );
}

/** An agent's or the orchestrator's prompt: read as Markdown, edited like the goal. */
function PromptEntry({
  id,
  name,
  kind,
  text,
  open,
  editable,
  onToggle,
  onSave,
}: {
  id: string;
  name: string;
  kind: string;
  text: string;
  open: boolean;
  editable: boolean;
  onToggle: () => void;
  onSave: (text: string) => Promise<void>;
}) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const label = t('architect.brief.edit', { field: name });
  return (
    <Entry
      id={id}
      label={name}
      labelClassName="max-w-[45%] font-medium text-foreground"
      preview={<span className="text-muted-foreground">{kind}</span>}
      meta={t('architect.brief.chars', { count: text.length })}
      action={
        <Button
          type="button"
          size="icon"
          variant="ghost"
          className={cn('size-7', editing && 'invisible')}
          disabled={!editable}
          aria-label={label}
          title={label}
          onClick={() => {
            // The pencil also opens a closed entry.
            if (!open) onToggle();
            setEditing(true);
          }}
        >
          <Pencil className="size-3.5" aria-hidden />
        </Button>
      }
      open={open}
      onToggle={() => {
        if (open) setEditing(false);
        onToggle();
      }}
    >
      {editing ? (
        <PromptEditor label={label} text={text} editable={editable} onSave={onSave} onClose={() => setEditing(false)} />
      ) : (
        <div className="grid gap-1">
          <div className="max-h-80 overflow-y-auto rounded-md border bg-muted/30 px-3 py-2">
            <MarkdownView text={text} bare small />
          </div>
          <p className="text-xs text-muted-foreground">{t('architect.brief.promptHint')}</p>
        </div>
      )}
    </Entry>
  );
}

/** The prompt as plain text; it starts from the prompt as it is when the editor opens. */
function PromptEditor({
  label,
  text,
  editable,
  onSave,
  onClose,
}: {
  label: string;
  text: string;
  editable: boolean;
  onSave: (text: string) => Promise<void>;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [value, setValue] = useState(text);
  const [saving, setSaving] = useState(false);

  async function save() {
    const next = value.trim();
    if (!next) return;
    if (next === text) {
      onClose();
      return;
    }
    setSaving(true);
    try {
      await onSave(next);
      onClose();
    } catch (caught) {
      failed(caught, 'architect.brief.promptSaveFailed');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="grid gap-2">
      <Textarea
        autoFocus
        value={value}
        rows={Math.min(16, Math.max(4, value.split('\n').length + 1))}
        className="min-h-0 font-mono text-xs leading-5"
        aria-label={label}
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
            event.preventDefault();
            void save();
          } else if (event.key === 'Escape') {
            event.preventDefault();
            event.stopPropagation();
            onClose();
          }
        }}
      />
      <div className="flex flex-wrap items-center gap-2">
        <span className="min-w-0 flex-1 text-xs text-muted-foreground">{t('architect.brief.editHint')}</span>
        <Button type="button" size="sm" variant="ghost" onClick={onClose}>
          {t('architect.brief.cancel')}
        </Button>
        <Button type="button" size="sm" loading={saving} disabled={!editable || !value.trim()} onClick={() => void save()}>
          {t('architect.brief.save')}
        </Button>
      </div>
    </div>
  );
}

/** Small cards: icon, name, what is set; the tooltip adds who uses it. */
function CardList({ cards, label }: { cards: BriefCard[]; label: string }) {
  return (
    <ul className="grid grid-cols-[repeat(auto-fill,minmax(11rem,1fr))] gap-1.5" aria-label={label}>
      {cards.map((card) => {
        const Icon = card.icon;
        return (
          <li key={card.key} className="flex min-w-0 items-center gap-2 rounded-md border bg-card px-2 py-1.5" title={card.tooltip}>
            <span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
              <Icon className="size-4" aria-hidden />
            </span>
            <span className="grid min-w-0">
              <span className="truncate text-sm font-medium leading-5">{card.title}</span>
              {card.detail ? <span className="truncate text-xs text-muted-foreground">{card.detail}</span> : null}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

/** Models or tools of the draft as cards, read only; the architect's brief text follows as a note. */
function CardsBody({ cards, note, label }: { cards: BriefCard[]; note: string; label: string }) {
  const { t } = useTranslation();
  return (
    <div className="grid gap-2">
      {cards.length ? <CardList cards={cards} label={label} /> : null}
      {note ? (
        <p className={cn('whitespace-pre-wrap break-words', cards.length ? 'text-xs text-muted-foreground' : 'text-sm leading-6')}>{note}</p>
      ) : null}
      {!cards.length && !note ? <p className="text-sm text-muted-foreground">{t('architect.brief.none')}</p> : null}
      <p className="text-xs text-muted-foreground">{t('architect.brief.cards.hint')}</p>
    </div>
  );
}

type NetworkHeadChange = { name?: string; description?: string; tags?: string[] };

/**
 * The network's tags: chips, and the app's tag cloud to pick from the tags of all networks or
 * add one. The architect sets them when the network is done; the user can change them any time.
 */
function NetworkTags({
  tags,
  editable,
  onSave,
}: {
  tags: string[];
  editable: boolean;
  onSave: (head: NetworkHeadChange) => Promise<void>;
}) {
  const { t } = useTranslation();
  const networks = useNetworkOptions();
  const [current, setCurrent] = useState(tags);
  const saved = useRef(tags);
  saved.current = tags;
  // One save at a time: quick clicks in the cloud would otherwise race and an older list could win.
  const saving = useRef(false);
  const wanted = useRef<string[] | null>(null);
  const key = tags.join('\n');
  // The architect may set them; take that over, but not while the user's own change is on its way.
  useEffect(() => {
    if (!saving.current) setCurrent(tags);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  const items = networks.data?.items;
  const tagSets = useMemo(() => (items ?? []).map((item) => item.tags ?? []), [items]);
  const cloud = useMemo(
    () => [...new Set([...tagSets.flat(), ...current])].sort((a, b) => a.localeCompare(b)),
    [tagSets, current],
  );

  function change(next: string[]) {
    setCurrent(next);
    wanted.current = next;
    if (!saving.current) void flush();
  }

  async function flush() {
    saving.current = true;
    try {
      while (wanted.current) {
        const next = wanted.current;
        wanted.current = null;
        await onSave({ tags: next });
      }
      setCurrent(saved.current);
    } catch (caught) {
      wanted.current = null;
      setCurrent(saved.current);
      failed(caught, 'architect.network.tagsSaveFailed');
    } finally {
      saving.current = false;
    }
  }

  return (
    <div className="grid gap-1.5 pt-0.5">
      <div className="flex items-center gap-2">
        <h3 className={SECTION_TITLE}>{t('architect.network.tags')}</h3>
        <div className="ms-auto">
          <TagCloud
            tags={cloud}
            tagSets={tagSets}
            selected={current}
            onToggle={(tag) => void change(current.includes(tag) ? current.filter((item) => item !== tag) : [...current, tag])}
            onCreate={(tag) => void change(mergeTags(current, [tag]))}
            label={t('architect.network.tagsPick')}
            disabled={!editable}
            align="end"
          />
        </div>
      </div>
      {current.length ? (
        <ul className="flex flex-wrap gap-1" aria-label={t('architect.network.tags')}>
          {current.map((tag) => (
            <li key={tag}>
              <Badge variant="secondary" className="h-6 max-w-full gap-0.5 rounded-full pr-0.5">
                <span className="max-w-[12rem] truncate">{tag}</span>
                <button
                  type="button"
                  disabled={!editable}
                  className="rounded-full p-0.5 hover:bg-background/70 hover:text-destructive disabled:pointer-events-none disabled:opacity-50"
                  aria-label={t('architect.network.tagRemove', { tag })}
                  title={t('architect.network.tagRemove', { tag })}
                  onClick={() => void change(current.filter((item) => item !== tag))}
                >
                  <X className="size-3" aria-hidden />
                </button>
              </Badge>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs text-muted-foreground">{t('architect.network.tagsNone')}</p>
      )}
    </div>
  );
}

/** Name, description and tags of the network the draft becomes; the closing dialog saves them. */
function NetworkHead({
  name,
  description,
  tags,
  editable,
  onSave,
}: {
  name: string;
  description: string;
  tags: string[];
  editable: boolean;
  onSave: (head: NetworkHeadChange) => Promise<void>;
}) {
  const { t } = useTranslation();
  const [nameText, setNameText] = useState(name);
  const [descriptionText, setDescriptionText] = useState(description);
  const [focused, setFocused] = useState<'name' | 'description' | null>(null);
  // Esc reverts; the blur right after it must not save what was typed.
  const cancelled = useRef(false);

  // The architect may rename the draft; take that over unless the user is typing.
  useEffect(() => {
    if (focused !== 'name') setNameText(name);
  }, [name, focused]);
  useEffect(() => {
    if (focused !== 'description') setDescriptionText(description);
  }, [description, focused]);

  async function commit(field: 'name' | 'description') {
    setFocused(null);
    if (cancelled.current) {
      cancelled.current = false;
      return;
    }
    const value = (field === 'name' ? nameText : descriptionText).trim();
    if (value === (field === 'name' ? name : description).trim()) return;
    try {
      await onSave({ [field]: value });
    } catch (caught) {
      failed(caught, 'architect.network.saveFailed');
      if (field === 'name') setNameText(name);
      else setDescriptionText(description);
    }
  }

  return (
    <section className="grid gap-1.5 px-3 pb-2 pt-2" aria-label={t('architect.network.title')}>
      <h2 className={SECTION_TITLE}>{t('architect.network.title')}</h2>
      <Input
        value={nameText}
        maxLength={120}
        disabled={!editable}
        placeholder={t('architect.network.namePlaceholder')}
        aria-label={t('architect.network.name')}
        className="h-8 font-medium"
        onFocus={() => setFocused('name')}
        onChange={(event) => setNameText(event.target.value)}
        onBlur={() => void commit('name')}
        onKeyDown={(event) => {
          if (event.key === 'Enter') (event.target as HTMLInputElement).blur();
          if (event.key === 'Escape') {
            cancelled.current = true;
            setNameText(name);
            (event.target as HTMLInputElement).blur();
          }
        }}
      />
      <Textarea
        value={descriptionText}
        maxLength={2000}
        disabled={!editable}
        rows={Math.min(6, Math.max(2, descriptionText.split('\n').length))}
        placeholder={t('architect.network.descriptionPlaceholder')}
        aria-label={t('architect.network.description')}
        className="min-h-0 text-sm"
        onFocus={() => setFocused('description')}
        onChange={(event) => setDescriptionText(event.target.value)}
        onBlur={() => void commit('description')}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) (event.target as HTMLTextAreaElement).blur();
          if (event.key === 'Escape') {
            event.stopPropagation();
            cancelled.current = true;
            setDescriptionText(description);
            (event.target as HTMLTextAreaElement).blur();
          }
        }}
      />
      <NetworkTags tags={tags} editable={editable} onSave={onSave} />
    </section>
  );
}

/**
 * E-9: the network's name and description, then the brief the architect fills in conversation,
 * one accordion entry per topic; everything can be edited directly. Below it the prompts the
 * draft gives its agents, read as Markdown and edited like the goal.
 */
export function BriefPanel({
  brief,
  draft,
  document,
  ids,
  editable,
  onSave,
  onSaveNetwork,
  onSavePrompt,
}: {
  brief: Brief;
  draft: Draft | null;
  /** The compiled draft: the cards read the values the draft leaves at the catalog's. */
  document: AgentNetworkDocument | null;
  ids: Record<string, string>;
  /** False while the architect answers: its turn would overwrite the edit. */
  editable: boolean;
  /** Saves brief fields; an empty chat gets its session first. */
  onSave: (values: Partial<Record<BriefField, string>>) => Promise<void>;
  onSaveNetwork: (head: NetworkHeadChange) => Promise<void>;
  /** Saves the system prompt of the draft node ``ref``. */
  onSavePrompt: (ref: string, text: string) => Promise<void>;
}) {
  const { t } = useTranslation();
  const openIds = useArchitectUi((state) => state.briefOpen);
  const setOpenIds = useArchitectUi((state) => state.setBriefOpen);

  const prompts = (draft?.nodes ?? [])
    .map((node) => ({ node, text: typeof node.data?.systemPrompt === 'string' ? node.data.systemPrompt.trim() : '' }))
    .filter((item) => item.text);
  const entryIds = [...ENTRIES.map((entry) => entry.id), ...prompts.map((item) => `prompt:${item.node.ref}`)];
  const allOpen = entryIds.every((id) => openIds.includes(id));
  const cards = { models: modelCards(document, draft, ids, t), tools: toolCards(document, draft, ids, t) };
  const filled = ENTRIES.filter(
    (entry) => (entry.cards && cards[entry.cards].length > 0) || entry.fields.some((field) => (brief[field] ?? '').trim()),
  ).length;

  function toggle(id: string) {
    setOpenIds(openIds.includes(id) ? openIds.filter((item) => item !== id) : [...openIds, id]);
  }

  return (
    <section className="flex min-h-0 flex-1 flex-col" aria-label={t('architect.brief.title')}>
      <div className="min-h-0 overflow-y-auto">
        <NetworkHead
          name={draft?.name ?? ''}
          description={draft?.description ?? ''}
          tags={draft?.tags ?? []}
          editable={editable}
          onSave={onSaveNetwork}
        />
        <div className="flex items-center gap-2 border-t px-3 pb-1 pt-2">
          <h2 className={SECTION_TITLE}>{t('architect.brief.title')}</h2>
          <span className="text-[11px] text-muted-foreground">{t('architect.brief.filled', { count: filled, total: ENTRIES.length })}</span>
          <Button
            type="button"
            size="icon"
            variant="ghost"
            className="ms-auto size-6"
            aria-label={allOpen ? t('architect.brief.collapseAll') : t('architect.brief.expandAll')}
            title={allOpen ? t('architect.brief.collapseAll') : t('architect.brief.expandAll')}
            onClick={() => setOpenIds(allOpen ? [] : entryIds)}
          >
            {allOpen ? <ChevronsDownUp className="size-3.5" aria-hidden /> : <ChevronsUpDown className="size-3.5" aria-hidden />}
          </Button>
        </div>
        {filled === 0 ? <p className="px-3 pb-2 text-xs text-muted-foreground">{t('architect.brief.empty')}</p> : null}
        <ul className="border-t">
          {ENTRIES.map((entry) => {
            const first = entry.fields.map((field) => brief[field] ?? '').find((value) => value.trim()) ?? '';
            const label = t(`architect.brief.${entry.id}`);
            const entryCards = entry.cards ? cards[entry.cards] : [];
            const preview = entryCards.length
              ? entryCards.map((card) => card.title).join(' · ')
              : first
                ? previewOf(first)
                : <span className="text-muted-foreground">—</span>;
            return (
              <Entry
                key={entry.id}
                id={entry.id}
                label={label}
                preview={preview}
                open={openIds.includes(entry.id)}
                onToggle={() => toggle(entry.id)}
              >
                {entry.cards ? (
                  <CardsBody cards={entryCards} note={first.trim()} label={label} />
                ) : (
                  <EntryBody fields={entry.fields} brief={brief} editable={editable} onSave={onSave} />
                )}
              </Entry>
            );
          })}
        </ul>
        {prompts.length > 0 ? (
          <>
            <h2 className={cn(SECTION_TITLE, 'border-t px-3 pb-1 pt-2')}>{t('architect.brief.prompts')}</h2>
            <ul className="border-t">
              {prompts.map(({ node, text }) => {
                const id = `prompt:${node.ref}`;
                const name = String(node.data.displayName || node.ref);
                return (
                  <PromptEntry
                    key={id}
                    id={id.replace(/[^\w-]/g, '-')}
                    name={name}
                    kind={t(`network.palette.${node.type}`, { defaultValue: node.type })}
                    text={text}
                    open={openIds.includes(id)}
                    editable={editable}
                    onToggle={() => toggle(id)}
                    onSave={(next) => onSavePrompt(String(node.ref), next)}
                  />
                );
              })}
            </ul>
          </>
        ) : null}
      </div>
    </section>
  );
}
