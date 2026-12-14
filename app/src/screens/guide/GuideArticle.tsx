import { useEffect, useMemo, useState } from "react";
import { Clock, ExternalLink, Layers } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Separator } from "@/components/ui/separator";
import { SafeLink } from "../../components/SafeLink";
import type { Guide } from "../../lib/guides";
import { parseMarkdown } from "../../lib/markdown";
import { scrollIntoPane } from "../../lib/scrollPane";
import { countChecklist, pickActive, splitSections, stepNumber } from "../../lib/guideToc";
import { MetaItem } from "../parts";
import { GuideBlocks } from "./GuideBlocks";
import { GuideToc } from "./GuideToc";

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

  const total = parsed.sections.reduce((n, s) => n + countChecklist(s.blocks), 0) + countChecklist(parsed.intro);
  const isChecked = (key: string, initial: boolean) => checks[key] ?? initial;
  const onToggle = (key: string, v: boolean) => setChecks((c) => ({ ...c, [key]: v }));
  let done = 0;
  const countDone = (scope: string, blocks: typeof parsed.intro) =>
    blocks.forEach((b, i) => {
      if (b.t === "ul") b.items.forEach((it, j) => { if (it.checked !== null && isChecked(`${scope}:${i}:${j}`, it.checked)) done += 1; });
    });
  countDone(`${guide.id}:intro`, parsed.intro);
  parsed.sections.forEach((s) => countDone(`${guide.id}:${s.id}`, s.blocks));

  const jump = (sid: string) => {
    setActive(`${id}/${sid}`);
    // Scroll only the content pane: scrollIntoView would also move the app shell and sidebar.
    const el = document.getElementById(`${id}-${sid}`);
    if (el) scrollIntoPane(el, { offset: 16 });
  };

  return (
    <div className="grid items-start gap-6 min-[1100px]:grid-cols-[17rem_minmax(0,1fr)] min-[1100px]:gap-10">
      <aside className="min-[1100px]:sticky min-[1100px]:top-4 min-[1100px]:max-h-[calc(100vh-6rem)] min-[1100px]:overflow-y-auto min-[1100px]:overscroll-contain min-[1100px]:pr-2">
        <GuideToc guides={guides} activeId={id} onPick={onPick} sections={parsed.sections} activeSection={active?.startsWith(`${id}/`) ? active.slice(id.length + 1) : null} onSection={jump} />
      </aside>
      <article className="flex max-w-[760px] min-w-0 flex-col gap-5" aria-labelledby={`${id}-title`}>
        <header className="flex flex-col gap-3">
          <h2 id={`${id}-title`} className="font-serif text-3xl leading-tight font-semibold break-words">{guide.title}</h2>
          {guide.summary && <p className="text-base leading-7 text-muted">{guide.summary}</p>}
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            {guide.estTime && <MetaItem icon={Clock}>{guide.estTime}</MetaItem>}
            <MetaItem icon={Layers}>{sections.length} {sections.length === 1 ? "section" : "sections"}</MetaItem>
          </div>
          <ProgressSummary done={done} total={total} />
        </header>
        {parsed.intro.length > 0 && <GuideBlocks blocks={parsed.intro} scope={`${guide.id}:intro`} isChecked={isChecked} onToggle={onToggle} />}
        {parsed.sections.map((s, i) => (
          <Card key={s.id} className="scroll-mt-4 p-0">
            <CardContent className="p-5">
              <section id={`${id}-${s.id}`} aria-labelledby={`${id}-${s.id}-h`} className="scroll-mt-4">
                <div className="mb-3 flex items-baseline gap-3">
                  <span aria-hidden="true" className="font-mono text-sm font-medium text-accent">{stepNumber(i)}</span>
                  <h3 id={`${id}-${s.id}-h`} className="font-serif text-xl font-semibold break-words">{s.title}</h3>
                </div>
                <GuideBlocks blocks={s.blocks} scope={`${guide.id}:${s.id}`} isChecked={isChecked} onToggle={onToggle} />
              </section>
            </CardContent>
          </Card>
        ))}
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
