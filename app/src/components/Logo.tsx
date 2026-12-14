import { useId } from "react";

/** Mortarboard mark with an "M" and a gold tassel. Colours come from theme tokens. */
export function LogoMark({ size = 32, className }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" fill="none" aria-hidden="true" focusable="false" className={className}>
      {/* board */}
      <path d="M24 6 45 16 24 26 3 16Z" fill="var(--c-accent)" />
      {/* cap base */}
      <path d="M12 21v9c0 3 5.4 6 12 6s12-3 12-6v-9l-12 5.7Z" fill="var(--c-accent)" opacity="0.8" />
      {/* M */}
      <path d="M17.5 32.5v-9l6.5 6 6.5-6v9" stroke="var(--c-accent-fg)" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
      {/* tassel */}
      <path d="M42 17.5V30" stroke="var(--c-gold-fill)" strokeWidth="2" strokeLinecap="round" />
      <path d="M42 29.5 40 38h4Z" fill="var(--c-gold-fill)" />
    </svg>
  );
}

/** Full logo (mark + wordmark) or icon-only. */
export function Logo({ variant = "full", size = 32, className = "" }: { variant?: "full" | "icon"; size?: number; className?: string }) {
  const id = useId();
  if (variant === "icon") {
    return (
      <span role="img" aria-label="MrScholar" className={className}>
        <LogoMark size={size} />
      </span>
    );
  }
  return (
    <span className={`inline-flex items-center gap-2 ${className}`} aria-labelledby={id}>
      <LogoMark size={size} />
      <span id={id} className="text-lg font-semibold tracking-tight text-fg">
        Mr<span className="text-accent">Scholar</span>
      </span>
    </span>
  );
}
