import { Search } from "lucide-react";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import type { Guide } from "../../lib/guides";
import type { GuideSection } from "../../lib/guideToc";
import { stepNumber } from "../../lib/guideToc";

export const GROUPS: { kind: Guide["kind"]; title: string }[] = [
  { kind: "guide", title: "Application process, stages A to K" },
  { kind: "document", title: "Document guides" },
  { kind: "research", title: "Research and supervisors" },
];

const link = "block w-full rounded-md px-2 py-1.5 text-left text-sm outline-none transition-colors focus-visible:ring-[3px] focus-visible:ring-ring/50";

/** Sticky table of contents: topics grouped by kind; the open topic lists its sections. */
export function GuideToc({
  guides,
  activeId,
  onPick,
  sections,
  activeSection,
  onSection,
  query,
  onQuery,
  onSubmitSearch,
}: {
  guides: Guide[];
  activeId: string;
  onPick: (id: string) => void;
  sections: GuideSection[];
  activeSection: string | null;
  onSection: (id: string) => void;
  query: string;
  onQuery: (q: string) => void;
  onSubmitSearch: () => void;
}) {
  const shown = guides.length;
  return (
    <nav aria-label="Guide contents" className="flex flex-col gap-5">
      <form role="search" aria-label="Search guides" onSubmit={(e) => { e.preventDefault(); onSubmitSearch(); }}>
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted" aria-hidden="true" />
          <Input type="search" aria-label="Search guides" className="min-h-9 border-border pl-8" placeholder="Search guides" value={query} onChange={(e) => onQuery(e.target.value)} />
        </div>
        {query.trim() && (
          <p role="status" className="mt-1.5 px-1 text-xs text-muted">
            {shown === 0 ? `No guides match "${query.trim()}".` : `${shown} ${shown === 1 ? "guide matches" : "guides match"}`}
          </p>
        )}
      </form>
      {GROUPS.map((g) => {
        const items = guides.filter((x) => x.kind === g.kind);
        if (!items.length) return null;
        return (
          <div key={g.kind}>
            <p className="mb-1.5 px-2 font-mono text-xs font-medium tracking-[0.08em] text-muted uppercase">{g.title}</p>
            <ul className="flex flex-col gap-0.5">
              {items.map((x) => {
                const open = x.id === activeId;
                return (
                  <li key={x.id}>
                    <button
                      type="button"
                      aria-current={open && !activeSection ? "page" : undefined}
                      aria-expanded={open}
                      onClick={() => onPick(x.id)}
                      className={cn(link, open ? "bg-accent-soft font-medium text-fg" : "text-muted hover:bg-surface-2 hover:text-fg")}
                    >
                      {x.title}
                    </button>
                    {open && sections.length > 0 && (
                      <ol className="mt-1 mb-2 ml-3 flex flex-col gap-0.5 border-l border-line pl-2">
                        {sections.map((s, i) => (
                          <li key={s.id}>
                            <button
                              type="button"
                              aria-current={activeSection === s.id ? "location" : undefined}
                              onClick={() => onSection(s.id)}
                              className={cn(link, "flex gap-2 py-1", activeSection === s.id ? "font-medium text-accent" : "text-muted hover:text-fg")}
                            >
                              <span aria-hidden="true" className="font-mono text-xs leading-5">{stepNumber(i)}</span>
                              <span className="min-w-0 break-words">{s.title}</span>
                            </button>
                          </li>
                        ))}
                      </ol>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </nav>
  );
}
