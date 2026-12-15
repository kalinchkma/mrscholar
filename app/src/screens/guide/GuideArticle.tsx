import { useEffect, useMemo, useState } from "react";
import { ChevronDown, Clock, ExternalLink, Layers, Lightbulb } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Separator } from "@/components/ui/separator";
import { SafeLink } from "../../components/SafeLink";
import type { Guide } from "../../lib/guides";
import { parseMarkdown } from "../../lib/markdown";
import { scrollIntoPane } from "../../lib/scrollPane";
import { pickActive, splitSections, stepNumber } from "../../lib/guideToc";
import { Button } from "../../components/ui";
import { cn } from "@/lib/utils";
import { MetaItem } from "../parts";
import { GuideBlocks } from "./GuideBlocks";
import { GuideToc } from "./GuideToc";
import { countTickable, searchGuides, sectionSummary, startsOpen } from "./guideView";

/** Header summary for the current guide: checklist progress. */
function ProgressSummary({ done, total }: { done: number; total: number }) {
  if (total === 0) return null;
  const pct = Math.round((done / total) * 100);
  return (
    <div className="flex max-w-sm items-center gap-3" role="group" aria-label="Checklist progress">
      <Progress value={pct} aria-label="Checklist progress" className="h-1.5" />
      <span className="font-mono text-xs whitespace-nowrap text-muted">{done} / {total} done</span>
    </div>
  );
}

/** Two-column editorial body: sticky TOC plus numbered step cards. */
export function GuideLayout({ guides, id, onPick }: { guides: Guide[]; id: string; onPick: (id: string) => void }) {
  const guide = guides.find((g) => g.id === id);
  const parsed = useMemo(() => (guide ? splitSections(parseMarkdown(guide.body)) : null), [guide]);
  const [checks, setChecks] = useState<Record<string, boolean>>({});
  const [active, setActive] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [folded, setFolded] = useState<Record<string, boolean>>({});
  const found = useMemo(() => searchGuides(guides, query), [guides, query]);

  const sections = parsed?.sections ?? [];
  const sectionIds = sections.map((s) => s.id).join("|");

  // Highlight the section nearest the top while scrolling.
  useEffect(() => {
    if (!sectionIds || typeof IntersectionObserver === "undefined") return;
    const ids = sectionIds.split("|");
    const update = () => {
      const tops = ids.flatMap((sid) => {
        const el = document.getElementById(`${id}-${sid}`);
        return el ? [{ id: sid, top: el.getBoundingClientRect().top }] : [];
      });
      const a = pickActive(tops, 120);
      setActive(a ? `${id}/${a}` : null);
    };
    const io = new IntersectionObserver(update, { rootMargin: "0px 0px -60% 0px", threshold: [0, 1] });
    ids.forEach((sid) => {
      const el = document.getElementById(`${id}-${sid}`);
      if (el) io.observe(el);
    });
    return () => io.disconnect();
  }, [id, sectionIds]);

  if (!guide || !parsed) return <p className="text-muted">Pick a topic from the contents.</p>;

  const total = parsed.sections.reduce((n, s) => n + countTickable(s.blocks), 0) + countTickable(parsed.intro);
  const isChecked = (key: string, initial: boolean) => checks[key] ?? initial;
  const onToggle = (key: string, v: boolean) => setChecks((c) => ({ ...c, [key]: v }));
  let done = 0;
  const countDone = (scope: string, blocks: typeof parsed.intro) =>
    blocks.forEach((b, i) => {
      if (b.t === "ul") b.items.forEach((it, j) => { if (it.checked !== null && isChecked(`${scope}:${i}:${j}`, it.checked)) done += 1; });
      else if (b.t === "ol") b.items.forEach((_, j) => { if (isChecked(`${scope}:${i}:${j}`, false)) done += 1; });
    });
  countDone(`${guide.id}:intro`, parsed.intro);
  parsed.sections.forEach((s) => countDone(`${guide.id}:${s.id}`, s.blocks));

  const isOpen = (sid: string, blocks: typeof parsed.intro) => !(folded[`${id}/${sid}`] ?? !startsOpen(blocks));
  const setOpen = (sid: string, open: boolean) => setFolded((f) => ({ ...f, [`${id}/${sid}`]: !open }));
  const allOpen = parsed.sections.every((s) => isOpen(s.id, s.blocks));
  const setAll = (open: boolean) => setFolded((f) => ({ ...f, ...Object.fromEntries(parsed.sections.map((s) => [`${id}/${s.id}`, !open])) }));

  const jump = (sid: string) => {
    const target = parsed.sections.find((s) => s.id === sid);
    if (target) setOpen(sid, true);
    setActive(`${id}/${sid}`);
    // Scroll only the content pane: scrollIntoView would also move the app shell and sidebar.
    const el = document.getElementById(`${id}-${sid}`);
    if (el) scrollIntoPane(el, { offset: 16 });
  };

  return (
    <div className="grid items-start gap-6 min-[1100px]:grid-cols-[17rem_minmax(0,1fr)] min-[1100px]:gap-10">
      <aside className="min-[1100px]:sticky min-[1100px]:top-4 min-[1100px]:max-h-[calc(100vh-6rem)] min-[1100px]:overflow-y-auto min-[1100px]:overscroll-contain min-[1100px]:pr-2">
        <GuideToc guides={found} query={query} onQuery={setQuery} onSubmitSearch={() => found[0] && onPick(found[0].id)} activeId={id} onPick={onPick} sections={parsed.sections} activeSection={active?.startsWith(`${id}/`) ? active.slice(id.length + 1) : null} onSection={jump} />
      </aside>
      <article className="flex max-w-[70ch] min-w-0 flex-col gap-5" aria-labelledby={`${id}-title`}>
        <header className="flex flex-col gap-3">
          <h2 id={`${id}-title`} className="font-serif text-3xl leading-tight font-semibold break-words">{guide.title}</h2>
          {guide.summary && (
            <aside aria-label="In short" className="rounded-lg border border-line border-l-4 border-l-accent bg-accent-soft p-4">
              <p className="mb-1 flex items-center gap-2 font-mono text-xs font-medium tracking-[0.08em] text-accent uppercase">
                <Lightbulb className="size-4" aria-hidden="true" />In short
              </p>
              <p className="text-base leading-7 text-fg">{guide.summary}</p>
            </aside>
          )}
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            {guide.estTime && <MetaItem icon={Clock}>{guide.estTime}</MetaItem>}
            <MetaItem icon={Layers}>{sections.length} {sections.length === 1 ? "section" : "sections"}</MetaItem>
          </div>
          <ProgressSummary done={done} total={total} />
          {sections.length > 1 && (
            <div>
              <Button className="min-h-8 text-xs" onClick={() => setAll(!allOpen)}>{allOpen ? "Collapse all sections" : "Expand all sections"}</Button>
            </div>
          )}
        </header>
        {parsed.intro.length > 0 && <GuideBlocks blocks={parsed.intro} scope={`${guide.id}:intro`} isChecked={isChecked} onToggle={onToggle} />}
        {parsed.sections.map((s, i) => {
          const open = isOpen(s.id, s.blocks);
          const hint = sectionSummary(s.blocks);
          return (
            <Card key={s.id} className="scroll-mt-4 p-0">
              <CardContent className="p-0">
                <section id={`${id}-${s.id}`} aria-labelledby={`${id}-${s.id}-h`} className="scroll-mt-4">
                  <h3 id={`${id}-${s.id}-h`} className="font-serif text-xl font-semibold">
                    <button
                      type="button"
                      aria-expanded={open}
                      aria-controls={`${id}-${s.id}-body`}
                      onClick={() => setOpen(s.id, !open)}
                      className="flex w-full items-baseline gap-3 rounded-lg p-5 text-left outline-none hover:bg-surface-2 focus-visible:ring-[3px] focus-visible:ring-ring/50"
                    >
                      <span aria-hidden="true" className="font-mono text-sm font-medium text-accent">{stepNumber(i)}</span>
                      <span className="min-w-0 flex-1 break-words">{s.title}</span>
                      {hint && <span className="font-sans text-xs font-normal text-muted">{hint}</span>}
                      <ChevronDown className={cn("size-4 shrink-0 self-center text-muted transition-transform", open && "rotate-180")} aria-hidden="true" />
                    </button>
                  </h3>
                  {open && (
                    <div id={`${id}-${s.id}-body`} className="px-5 pb-5">
                      <GuideBlocks blocks={s.blocks} scope={`${guide.id}:${s.id}`} isChecked={isChecked} onToggle={onToggle} />
                    </div>
                  )}
                </section>
              </CardContent>
            </Card>
          );
        })}
        {guide.links.length > 0 && (
          <>
            <Separator />
            <p className="flex flex-wrap items-center gap-x-2 text-sm">
              <ExternalLink className="size-4 text-muted" aria-hidden="true" />
              Official links:{" "}
              {guide.links.map((l, i) => (
                <span key={l.url}>{i > 0 && ", "}<SafeLink href={l.url}>{l.label}</SafeLink></span>
              ))}
            </p>
          </>
        )}
      </article>
    </div>
  );
}
