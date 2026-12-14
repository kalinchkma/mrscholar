import { useState } from "react";
import { ALL_GUIDES } from "../lib/guides";
import { Markdown } from "../components/Markdown";
import { SafeLink } from "../components/SafeLink";
import { Card, PageTitle } from "../components/ui";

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
    <div>
      <PageTitle>Guide</PageTitle>
      <p className="mb-4 text-muted">Step-by-step help that works without AI and without internet. The same answer every time.</p>
      <div className="grid gap-4 md:grid-cols-[18rem_1fr]">
        <nav aria-label="Guide topics" className="space-y-4">
          {GROUPS.map((g) => (
            <div key={g.kind}>
              <h2 className="mb-1 text-sm font-semibold text-muted">{g.title}</h2>
              <ul>
                {ALL_GUIDES.filter((x) => x.kind === g.kind).map((x) => (
                  <li key={x.id}>
                    <button
                      type="button"
                      aria-current={x.id === id ? "page" : undefined}
                      onClick={() => setId(x.id)}
                      className={`w-full rounded-md px-2 py-1.5 text-left text-sm ${x.id === id ? "bg-accent text-accent-fg" : "hover:bg-surface-2"}`}
                    >
                      {x.title}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>
        <Card>
          {guide ? (
            <article>
              <p className="text-sm text-muted">{guide.summary}</p>
              <Markdown source={guide.body} headingOffset={1} />
              {guide.links.length > 0 && (
                <p className="mt-3 text-sm">
                  Official links:{" "}
                  {guide.links.map((l, i) => (
                    <span key={l.url}>{i > 0 && ", "}<SafeLink href={l.url}>{l.label}</SafeLink></span>
                  ))}
                </p>
              )}
            </article>
          ) : (
            <p className="text-muted">Pick a topic.</p>
          )}
        </Card>
      </div>
    </div>
  );
}
