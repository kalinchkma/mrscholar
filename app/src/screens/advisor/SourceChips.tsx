import { Briefcase, FileText, GraduationCap, type LucideIcon } from "lucide-react";
import { SafeLink } from "../../components/SafeLink";
import type { Source, SourceKind } from "../../lib/advisor";
import { safeHttpUrl } from "../../lib/safeLink";
import type { OpenSource } from "./common";

const KIND: Record<SourceKind, { Icon: LucideIcon; label: string }> = {
  opportunity: { Icon: Briefcase, label: "Opportunity" },
  professor: { Icon: GraduationCap, label: "Professor" },
  paper: { Icon: FileText, label: "Paper" },
};

const CHIP = "inline-flex max-w-full min-w-0 items-center gap-1.5 rounded-full border border-line bg-surface-2 px-2.5 py-1 text-xs text-fg";
const INTERACTIVE = "hover:bg-accent-soft focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none";

function Body({ s }: { s: Source }) {
  const { Icon, label } = KIND[s.kind];
  return (
    <>
      <Icon className="size-3.5 shrink-0 text-muted" aria-hidden />
      <span className="sr-only">{label}: </span>
      <span className="truncate font-medium">{s.title}</span>
      {s.subtitle && <span className="truncate text-muted">{s.subtitle}</span>}
    </>
  );
}

/** "Sources" row under an answer. Chips open the item in the app when the screen can, else its official page. */
export function SourceChips({ sources, onOpenSource }: { sources: Source[]; onOpenSource?: OpenSource }) {
  if (sources.length === 0) return null;
  return (
    <div className="mt-3 border-t border-line pt-2">
      <p className="mb-1.5 text-xs font-medium text-muted">Sources</p>
      <ul aria-label="Sources" className="flex flex-wrap gap-1.5">
        {sources.map((s) => (
          <li key={`${s.kind}-${s.id}`} className="min-w-0 max-w-full">
            {onOpenSource ? (
              <button type="button" onClick={() => onOpenSource(s)} className={`${CHIP} ${INTERACTIVE} cursor-pointer`}>
                <Body s={s} />
              </button>
            ) : safeHttpUrl(s.url) ? (
              <SafeLink href={s.url} className={`${CHIP} ${INTERACTIVE} no-underline`}>
                <Body s={s} />
              </SafeLink>
            ) : (
              <span className={CHIP}>
                <Body s={s} />
              </span>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
