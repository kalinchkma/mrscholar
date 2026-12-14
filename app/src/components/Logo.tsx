import { useId } from "react";

/** MrScholar mark: mortarboard with a coral spark. Same artwork as icons/logo.svg, coloured from theme tokens. */
export function LogoMark({ size = 32, className }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 1024 1024" fill="none" aria-hidden="true" focusable="false" className={className}>
      <rect width="1024" height="1024" rx="228" fill="var(--c-fg)" />
      <path d="M512 262 828 418 512 574 196 418Z" fill="var(--c-bg)" stroke="var(--c-bg)" strokeWidth="28" strokeLinejoin="round" />
      <path
        d="M322 548v118c0 38 84 80 190 80s190-42 190-80V548L512 626Z"
        fill="var(--c-bg)"
        fillOpacity="0.82"
        stroke="var(--c-bg)"
        strokeOpacity="0.82"
        strokeWidth="20"
        strokeLinejoin="round"
      />
      <path d="M512 340c8 56 22 70 78 78-56 8-70 22-78 78-8-56-22-70-78-78 56-8 70-22 78-78Z" fill="var(--c-accent)" />
      <path d="M828 432v228" stroke="var(--c-accent)" strokeWidth="30" strokeLinecap="round" />
      <circle cx="828" cy="700" r="38" fill="var(--c-accent)" />
    </svg>
  );
}

/** Full logo (mark + wordmark) or icon-only. */
export function Logo({ variant = "full", size = 32, className = "" }: { variant?: "full" | "icon" | "mark"; size?: number; className?: string }) {
  const id = useId();
  if (variant === "mark") return <LogoMark size={size} className={className} />;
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
