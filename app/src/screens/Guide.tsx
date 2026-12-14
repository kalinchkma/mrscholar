import { useState } from "react";
import { ALL_GUIDES } from "../lib/guides";
import { PageShell, PageHeader } from "./parts";
import { GuideLayout } from "./guide/GuideArticle";

/** Guide (no AI): rule-based, works offline. Default export so it loads lazily. */
export default function GuideScreen() {
  const [id, setId] = useState(ALL_GUIDES[0]?.id ?? "");
  return (
    <PageShell className="max-w-7xl">
      <PageHeader
        eyebrow="APPLICATION GUIDE"
        title={<span className="font-serif font-semibold">Guide</span>}
        subtitle="Step-by-step help that works without AI and without internet. The same answer every time."
      />
      {ALL_GUIDES.length === 0 ? (
        <p role="status" className="text-muted">No guides are available yet.</p>
      ) : (
        <GuideLayout guides={ALL_GUIDES} id={id} onPick={setId} />
      )}
    </PageShell>
  );
}
