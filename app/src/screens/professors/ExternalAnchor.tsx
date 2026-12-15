import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { openExternal, safeOpenableUrl } from "../../lib/safeLink";
import { inTauri } from "../../lib/tauri";

/**
 * Link to an http, https or mailto address. Any other scheme (javascript:, data:, ...) renders as plain text, so
 * data from the network can never become a script link. Inside the desktop app it opens through the opener plugin.
 */
export function ExternalAnchor({ href, children, className, ariaLabel }: { href: string | null | undefined; children: ReactNode; className?: string; ariaLabel?: string }) {
  const url = safeOpenableUrl(href);
  if (!url) return <span className={className}>{children}</span>;
  const mail = url.startsWith("mailto:");
  return (
    <a
      href={url}
      aria-label={ariaLabel}
      {...(mail ? {} : { target: "_blank", rel: "noopener noreferrer" })}
      onClick={(e) => {
        if (!inTauri()) return;
        e.preventDefault();
        void openExternal(url).catch(() => undefined);
      }}
      className={cn("rounded-sm text-accent underline underline-offset-2 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50", className)}
    >
      {children}
    </a>
  );
}
