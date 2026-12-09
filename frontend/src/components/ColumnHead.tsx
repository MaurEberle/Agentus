import type { DragEvent, PointerEvent as ReactPointerEvent } from 'react';
import { cn } from '@/lib/utils';

/**
 * A column head of the run and network lists: drag to reorder, the edge to resize
 * (pointer or arrow keys). Both lists had their own copy of it.
 */
export function ColumnHead({
  id,
  label,
  width,
  minWidth,
  maxWidth,
  dragging,
  dropSide,
  resizeLabel,
  moveLabel,
  onDragStart,
  onDragOver,
  onDrop,
  onDragEnd,
  onResizeStart,
  onResizeKey,
}: {
  id: string;
  label: string;
  width: number;
  minWidth: number;
  maxWidth: number;
  dragging: boolean;
  dropSide: 'before' | 'after' | null;
  resizeLabel: string;
  moveLabel: string;
  onDragStart: () => void;
  onDragOver: (side: 'before' | 'after') => void;
  onDrop: () => void;
  onDragEnd: () => void;
  onResizeStart: (event: ReactPointerEvent<HTMLElement>) => void;
  onResizeKey: (width: number) => void;
}) {
  function sideFrom(event: DragEvent<HTMLElement>): 'before' | 'after' {
    const rect = event.currentTarget.getBoundingClientRect();
    const rtl = document.documentElement.dir === 'rtl';
    const towardStart = rtl ? event.clientX > rect.left + rect.width / 2 : event.clientX < rect.left + rect.width / 2;
    return towardStart ? 'before' : 'after';
  }

  return (
    <div
      role="columnheader"
      draggable
      title={label}
      aria-label={moveLabel}
      onDragStart={(event) => {
        if ((event.target as HTMLElement).closest('[data-col-resize]')) {
          event.preventDefault();
          return;
        }
        event.dataTransfer.effectAllowed = 'move';
        event.dataTransfer.setData('text/plain', id);
        onDragStart();
      }}
      onDragOver={(event) => {
        event.preventDefault();
        event.dataTransfer.dropEffect = 'move';
        onDragOver(sideFrom(event));
      }}
      onDrop={(event) => {
        event.preventDefault();
        onDrop();
      }}
      onDragEnd={onDragEnd}
      className={cn(
        'relative flex h-10 min-w-0 cursor-grab select-none items-center px-3 text-xs font-medium text-muted-foreground active:cursor-grabbing',
        dragging && 'opacity-50',
        dropSide === 'before' && "before:absolute before:inset-y-1 before:start-0 before:w-0.5 before:bg-primary before:content-['']",
        dropSide === 'after' && "after:absolute after:inset-y-1 after:end-0 after:w-0.5 after:bg-primary after:content-['']",
      )}
    >
      <span className="min-w-0 flex-1 truncate">{label}</span>
      <span
        data-col-resize
        role="separator"
        aria-orientation="vertical"
        aria-label={resizeLabel}
        aria-valuemin={minWidth}
        aria-valuemax={maxWidth}
        aria-valuenow={width}
        tabIndex={0}
        draggable={false}
        className="absolute inset-y-0 end-0 z-10 flex w-3 cursor-col-resize touch-none items-center justify-center"
        onPointerDown={onResizeStart}
        onMouseDown={(event) => {
          event.preventDefault();
          event.stopPropagation();
        }}
        onClick={(event) => event.stopPropagation()}
        onDragStart={(event) => event.preventDefault()}
        onKeyDown={(event) => {
          if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
          event.preventDefault();
          event.stopPropagation();
          const step = event.shiftKey ? 48 : 16;
          const rtl = document.documentElement.dir === 'rtl';
          const sign = (event.key === 'ArrowRight' ? 1 : -1) * (rtl ? -1 : 1);
          onResizeKey(width + sign * step);
        }}
      >
        <span className="h-4 w-0.5 rounded-full bg-border" />
      </span>
    </div>
  );
}
