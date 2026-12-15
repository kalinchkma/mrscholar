import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { Readiness } from "../../lib/advisor";
import { tabFor, type OnNavigate } from "./common";

const DEST = { profile: "Profile", sources: "Sources" } as const;
const MAX_NOTE = 3;

function ScoreBar({ score }: { score: number }) {
  return (
    <div role="progressbar" aria-label="Profile and data readiness" aria-valuemin={0} aria-valuemax={100} aria-valuenow={score} className="h-2 w-full overflow-hidden rounded-full bg-surface-2">
      <div className={score >= 70 ? "h-full bg-accent" : "h-full bg-warn"} style={{ width: `${score}%` }} />
    </div>
  );
}

/** Collapsible "Improve your results" card: score bar plus one row per gap with a button to fix it. */
export function ReadinessCard({ readiness, onNavigate }: { readiness: Readiness; onNavigate?: OnNavigate }) {
  const [open, setOpen] = useState(true);
  const { score, gaps } = readiness;
  return (
    <section aria-label="Improve your results" className="mb-4 max-w-3xl rounded-lg border border-line bg-surface p-3">
      <button type="button" aria-expanded={open} className="flex w-full items-center gap-2 text-left" onClick={() => setOpen((o) => !o)}>
        {open ? <ChevronDown className="size-4" aria-hidden /> : <ChevronRight className="size-4" aria-hidden />}
        <span className="font-medium">Improve your results</span>
        <span className="ml-auto text-sm text-muted">{score}/100</span>
      </button>
      <div className="mt-2"><ScoreBar score={score} /></div>
      {open && (
        gaps.length === 0 ? (
          <p className="mt-2 text-sm text-muted">Your profile and data look complete. Nothing to add.</p>
        ) : (
          <ul className="mt-3 space-y-2">
            {gaps.map((g) => {
              const dest = DEST[tabFor(g.where)];
              return (
                <li key={g.key} className="flex flex-wrap items-center gap-2 text-sm">
                  <div className="min-w-0 flex-1 basis-60">
                    <p className="font-medium">{g.label}</p>
                    <p className="text-muted">{g.why}</p>
                  </div>
                  {onNavigate && <Button type="button" variant="outline" size="sm" aria-label={`${g.label}: open ${dest}`} onClick={() => onNavigate(tabFor(g.where))}>Open {dest}</Button>}
                </li>
              );
            })}
          </ul>
        )
      )}
    </section>
  );
}

/** Compact note under an answer: what was missing when it was written. */
export function ReadinessNote({ readiness, onNavigate }: { readiness?: Readiness; onNavigate?: OnNavigate }) {
  if (!readiness || readiness.gaps.length === 0) return null;
  const shown = readiness.gaps.slice(0, MAX_NOTE);
  const more = readiness.gaps.length - shown.length;
  const dests = [...new Set(shown.map((g) => tabFor(g.where)))];
  return (
    <div className="mt-2 rounded-md bg-surface-2 p-2 text-xs text-muted" data-testid="readiness-note">
      <span className="font-medium text-warn">Limited by missing info: </span>
      {shown.map((g) => g.label).join(", ")}{more > 0 ? ` and ${more} more` : ""}.
      {onNavigate && dests.map((d) => (
        <Button key={d} type="button" variant="link" size="sm" className="h-auto px-2 py-0 text-xs" onClick={() => onNavigate(d)}>Open {DEST[d]}</Button>
      ))}
    </div>
  );
}
