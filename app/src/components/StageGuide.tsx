import { useState } from "react";
import { STAGE_GUIDES } from "../lib/guides";
import { Markdown } from "./Markdown";
import { SafeLink } from "./SafeLink";

/** Stage A-K process guide picker. Default export so it can be loaded lazily. */
export default function StageGuide() {
  const [stage, setStage] = useState(STAGE_GUIDES[0]?.stage ?? "A");
  const guide = STAGE_GUIDES.find((g) => g.stage === stage);
  if (STAGE_GUIDES.length === 0) return <p className="text-muted">No guide content is bundled.</p>;
  return (
    <div>
      <div role="tablist" aria-label="Guide stages" className="mb-3 flex flex-wrap gap-1">
        {STAGE_GUIDES.map((g) => (
          <button
            key={g.id}
            role="tab"
            type="button"
            aria-selected={g.stage === stage}
            title={g.title}
            onClick={() => setStage(g.stage)}
            className={`min-h-9 min-w-9 rounded-md border px-2 text-sm font-medium ${g.stage === stage ? "border-accent bg-accent text-accent-fg" : "border-line bg-surface-2"}`}
          >
            {g.stage}
          </button>
        ))}
      </div>
      {guide && (
        <div role="tabpanel">
          <p className="text-sm text-muted">{guide.summary}{guide.estTime && ` Time needed: ${guide.estTime}.`}</p>
          <Markdown source={guide.body} headingOffset={2} />
          {guide.links.length > 0 && (
            <p className="mt-2 text-sm">
              Official links:{" "}
              {guide.links.map((l, i) => (
                <span key={l.url}>
                  {i > 0 && ", "}
                  <SafeLink href={l.url}>{l.label}</SafeLink>
                </span>
              ))}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
