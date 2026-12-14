import { inTauri } from "../lib/tauri";
import type { ReactNode } from "react";
import { openExternal, safeHttpUrl } from "../lib/safeLink";

/**
 * External link. Only http(s) URLs become links (opened in a new tab without opener access);
 * anything else (for example javascript:) is rendered as plain text.
 */
export function SafeLink({ href, children, className = "" }: { href: string | null | undefined; children: ReactNode; className?: string }) {
  const url = safeHttpUrl(href);
  if (!url) return <span>{children}</span>;
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      onClick={(e) => {
        if (!inTauri()) return;
        e.preventDefault();
        void openExternal(url).catch(() => undefined);
      }}
      className={`text-accent underline underline-offset-2 ${className}`}
    >
      {children}
      <span className="sr-only"> (opens in your browser)</span>
    </a>
  );
}
