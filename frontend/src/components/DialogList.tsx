import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';

/**
 * The items a dialog acts on (networks to delete, where a credential is used): framed,
 * and scrolling from a fixed height on, so the dialog's title and buttons stay on screen
 * with many items. The dialog itself does not scroll: dropdowns in dialogs (tag input)
 * are not in a portal and would be cut off.
 */
export function DialogList({
  children,
  label,
  bullets = true,
  className,
}: {
  children: ReactNode;
  label?: string;
  bullets?: boolean;
  className?: string;
}) {
  return (
    <ul
      aria-label={label}
      className={cn(
        'max-h-64 min-h-0 space-y-1 overflow-y-auto rounded-md border bg-muted/30 py-2 pe-3 text-sm [&>li]:break-words',
        bullets ? 'list-disc ps-8' : 'ps-3',
        className,
      )}
    >
      {children}
    </ul>
  );
}
