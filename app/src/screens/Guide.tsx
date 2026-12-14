import { useState } from "react";
import { ALL_GUIDES } from "../lib/guides";
import { Markdown } from "../components/Markdown";
import { SafeLink } from "../components/SafeLink";
import { BookOpen, ExternalLink } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { Card } from "../components/ui";
import { PageShell, PageHeader } from "./parts";

const GROUPS: { kind: "guide" | "document" | "research"; title: string }[] = [
  { kind: "guide", title: "Application process, stages A to K" },
  { kind: "document", title: "Document guides" },
  { kind: "research", title: "Research and supervisors" },
];

/** Guide (no AI): rule-based, works offline. Default export so it loads lazily. */
export default function GuideScreen() {
  const [id, setId] = useState(ALL_GUIDES[0]?.id ?? "");
  const guide = ALL_GUIDES.find((g) => g.id === id);
  return (
    <PageShell>
      <PageHeader title="Guide" subtitle="Step-by-step help that works without AI and without internet. The same answer every time." />
      <div className="grid items-start gap-4 md:grid-cols-[18rem_1fr]">
        <Card className="md:sticky md:top-4">
          <nav aria-label="Guide topics" className="flex flex-col gap-3">
            {GROUPS.map((g, gi) => (
              <div key={g.kind}>
                {gi > 0 && <Separator className="mb-3" />}
                <h2 className="mb-1 px-2 text-xs font-semibold tracking-wide text-muted uppercase">{g.title}</h2>
                <ul className="flex flex-col gap-0.5">
                  {ALL_GUIDES.filter((x) => x.kind === g.kind).map((x) => (
                    <li key={x.id}>
                      <Button
                        type="button"
                        variant={x.id === id ? "default" : "ghost"}
                        size="sm"
                        aria-current={x.id === id ? "page" : undefined}
                        onClick={() => setId(x.id)}
                        className="h-auto min-h-9 w-full justify-start py-1.5 text-left font-normal whitespace-normal"
                      >
                        {x.title}
                      </Button>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </nav>
        </Card>
        <Card className="p-6">
          {guide ? (
            <article>
              <p className="mb-3 flex items-start gap-2 text-sm text-muted"><BookOpen className="mt-0.5 size-4 shrink-0" aria-hidden="true" />{guide.summary}</p>
              <Markdown source={guide.body} headingOffset={1} />
              {guide.links.length > 0 && (
                <>
                  <Separator className="my-4" />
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
          ) : (
            <p className="text-muted">Pick a topic.</p>
          )}
        </Card>
      </div>
    </PageShell>
  );
}
