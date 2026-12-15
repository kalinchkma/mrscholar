import type { ReactNode } from "react";

/** Sticky bar shown while rows are selected. Stays at the bottom of the scrolling pane. */
export function SelectionBar({ count, children }: { count: number; children: ReactNode }) {
  if (count === 0) return null;
  return (
    <div
      role="region"
      aria-label="Selection actions"
      className="sticky bottom-3 z-20 mt-4 flex flex-wrap items-center gap-2 rounded-lg border border-line bg-surface p-3 shadow-lg"
    >
      <span className="mr-auto text-sm font-medium" aria-live="polite">{count} selected</span>
      {children}
    </div>
  );
}
