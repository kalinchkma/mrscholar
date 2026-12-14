import type { ReactNode } from "react";

/** Shared top-level screen header: eyebrow label, title, optional subtitle, actions at the right. */
export function PageHeader({ title, subtitle, actions, eyebrow }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; eyebrow?: string }) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        {eyebrow && (
          <p className="mb-1.5 font-mono text-xs font-medium tracking-[0.08em] text-muted uppercase">{`// ${eyebrow}`}</p>
        )}
        <h1 className="text-2xl font-bold break-words">{title}</h1>
        {subtitle && <p className="mt-1 max-w-3xl text-sm text-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
