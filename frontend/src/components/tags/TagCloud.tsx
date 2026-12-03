import { useState } from 'react';
import { Plus, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { Switch } from '@/components/ui/switch';
import { useCloudMotion } from '@/components/tags/useCloudMotion';
import { compatibleTags, normalizeTag, type TagMatch } from '@/lib/tags';
import { cn } from '@/lib/utils';

/** Inner width that wraps the chips into a roughly square cloud, including the mode row. */
function squareCloudWidth(tags: string[]): number {
  const chip = (tag: string) => Math.ceil(tag.length * 6.6 + 22);
  const widths = tags.map(chip);
  const longest = Math.max(0, ...widths);
  const total = widths.reduce((sum, width) => sum + width, 0) + 6 * Math.max(0, tags.length - 1);
  const modeRow = 32;
  const row = 28;
  const side = (modeRow + Math.sqrt(modeRow * modeRow + 4 * total * row)) / 2;
  return Math.ceil(Math.max(side, longest, 280));
}

export function TagCloudPanel({
  tags,
  tagSets,
  selected,
  mode = 'or',
  onToggle,
  onModeChange,
  onCreate,
  label,
  className,
}: {
  tags: string[];
  tagSets: readonly (readonly string[])[];
  selected: string[];
  /** Filters match with AND or OR; without ``onModeChange`` there is no switch (picking tags for one item). */
  mode?: TagMatch;
  onToggle: (tag: string) => void;
  onModeChange?: (mode: TagMatch) => void;
  /** Offers the searched text as a new tag when no tag is spelled like it. */
  onCreate?: (tag: string) => void;
  label: string;
  className?: string;
}) {
  const { t } = useTranslation();
  const [query, setQuery] = useState('');
  const needle = query.trim().toLowerCase();
  const allowed = compatibleTags(tagSets, selected, mode);
  // AND narrows the cloud: a tag no item with the current selection carries leaves it.
  const shown = tags.filter(
    (tag) => (!needle || tag.toLowerCase().includes(needle)) && (allowed === null || allowed.has(tag)),
  );
  const typed = normalizeTag(query);
  const exact = typed ? [...tags, ...selected].find((tag) => tag.toLowerCase() === typed.toLowerCase()) : undefined;
  const creatable = Boolean(onCreate && typed && !exact);
  const { hostRef, capture } = useCloudMotion<HTMLDivElement>(`${creatable ? `+${typed}|` : ''}${shown.join('|')}`);

  function create() {
    if (!onCreate || !creatable) return;
    capture();
    onCreate(typed);
    setQuery('');
  }

  return (
    <div className={cn('flex min-h-0 min-w-0 flex-1 flex-col', className)}>
      <div className="flex items-center gap-3">
        <Input
          type="search"
          value={query}
          onChange={(event) => {
            capture();
            setQuery(event.target.value);
          }}
          onKeyDown={(event) => {
            if (event.key !== 'Enter' || !onCreate) return;
            event.preventDefault();
            // Enter picks the tag spelled like the text, or makes it.
            if (exact) {
              if (!selected.includes(exact)) {
                capture();
                onToggle(exact);
              }
              setQuery('');
            } else {
              create();
            }
          }}
          placeholder={t(onCreate ? 'tagCloud.searchOrCreate' : 'tagCloud.search')}
          aria-label={t(onCreate ? 'tagCloud.searchOrCreate' : 'tagCloud.search')}
          className="h-8 min-w-0 flex-1 px-2.5 text-xs"
        />
        {onModeChange ? (
          <div className="flex shrink-0 items-center gap-2">
            <span className={cn('text-xs', mode === 'and' ? 'font-medium text-foreground' : 'text-muted-foreground')}>
              {t('tagCloud.and')}
            </span>
            <Switch
              checked={mode === 'or'}
              onCheckedChange={(value) => {
                capture();
                onModeChange(value ? 'or' : 'and');
              }}
              aria-label={t('tagCloud.mode')}
              className="h-6 w-11 border-border bg-background p-0.5 data-[state=checked]:bg-background data-[state=unchecked]:bg-background [&>span]:bg-primary [&>span]:data-[state=checked]:translate-x-5"
            />
            <span className={cn('text-xs', mode === 'or' ? 'font-medium text-foreground' : 'text-muted-foreground')}>
              {t('tagCloud.or')}
            </span>
          </div>
        ) : null}
      </div>
      {tags.length === 0 && !creatable ? (
        <p className="mt-2 text-sm text-muted-foreground">{t(onCreate ? 'tagCloud.emptyCreate' : 'tagCloud.empty')}</p>
      ) : (
        // Stays mounted while the search finds nothing, so chips can fly out and back in.
        <div
          ref={hostRef}
          className="relative isolate mt-2 flex min-h-0 min-w-0 flex-1 flex-wrap content-start justify-start gap-1.5 overflow-auto"
          role="group"
          aria-label={label}
        >
          {creatable ? (
            <button
              key={`+${typed}`}
              type="button"
              data-tag={`+${typed}`}
              onClick={create}
              className="inline-flex items-center gap-1 rounded-full border border-dashed border-primary/60 px-2.5 py-0.5 text-xs font-medium text-primary hover:bg-primary/10"
            >
              <Plus className="size-3" aria-hidden />
              {t('tagCloud.create', { tag: typed })}
            </button>
          ) : null}
          {shown.length === 0 && !creatable ? <p className="w-full text-sm text-muted-foreground">{t('tagCloud.noMatch')}</p> : null}
          {shown.map((tag) => {
            const on = selected.includes(tag);
            return (
              <button
                key={tag}
                type="button"
                data-tag={tag}
                aria-pressed={on}
                onClick={() => {
                  capture();
                  onToggle(tag);
                }}
                className={cn(
                  'rounded-full border px-2.5 py-0.5 text-xs font-medium',
                  on
                    ? 'border-transparent bg-primary text-primary-foreground'
                    : 'border-border text-muted-foreground hover:bg-accent hover:text-accent-foreground',
                )}
              >
                {tag}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function TagCloud({
  tags,
  tagSets,
  selected,
  mode,
  onToggle,
  onClear,
  onModeChange,
  onCreate,
  label,
  disabled,
  align = 'start',
}: {
  tags: string[];
  tagSets: readonly (readonly string[])[];
  selected: string[];
  mode?: TagMatch;
  onToggle: (tag: string) => void;
  /** Without it there is no button that drops the whole selection. */
  onClear?: () => void;
  onModeChange?: (mode: TagMatch) => void;
  onCreate?: (tag: string) => void;
  label: string;
  disabled?: boolean;
  /** Where the cloud opens: under the button's start, or its end for a button at the right edge. */
  align?: 'start' | 'end';
}) {
  const { t } = useTranslation();
  const clearable = Boolean(onClear) && selected.length > 0;
  return (
    <Popover>
      <div className="inline-flex">
        <PopoverTrigger asChild>
          <Button type="button" size="sm" variant="outline" disabled={disabled} className={clearable ? 'rounded-r-none' : undefined}>
            {label}
            {selected.length ? ` (${selected.length})` : ''}
          </Button>
        </PopoverTrigger>
        {clearable ? (
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="rounded-l-none border-l-0 px-1.5"
            aria-label={t('tagCloud.clear')}
            onClick={onClear}
          >
            <X className="size-3.5" />
          </Button>
        ) : null}
      </div>
      <PopoverContent
        align={align}
        style={tags.length ? { width: `min(50vw, ${squareCloudWidth(tags) + 24}px)` } : undefined}
        className="flex max-h-[50vh] max-w-[50vw] flex-col overflow-hidden p-3"
      >
        <TagCloudPanel
          tags={tags}
          tagSets={tagSets}
          selected={selected}
          mode={mode}
          onToggle={onToggle}
          onModeChange={onModeChange}
          onCreate={onCreate}
          label={label}
        />
      </PopoverContent>
    </Popover>
  );
}
