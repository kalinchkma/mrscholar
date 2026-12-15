import { useState } from "react";
import { apiFetch, apiJson } from "../lib/api";
import { useApiQuery, jsonInit } from "../lib/hooks";
import type { Application, Change, Opportunity, Page } from "../lib/types";
import { Button, ErrorBox } from "../components/ui";
import { DetailSkeleton } from "./opportunity/DetailSkeleton";
import { buildFacts, knownFunding, amountText } from "./opportunity/facts";
import { Hero } from "./opportunity/Hero";
import { KeyFacts } from "./opportunity/KeyFacts";
import { DocChecklist, Eligibility, FeeCard, GuideSection, HowToApply, Overview, RecentChanges, StepPlan, Timeline } from "./opportunity/MainSections";
import { NotStated } from "./opportunity/Section";
import { SideColumn } from "./opportunity/SideColumn";
import { SafeLink } from "../components/SafeLink";
import { ArrowLeft } from "lucide-react";

export function OpportunityDetail({ id, onBack, onTracker, onOpenOpportunity }: { id: number; onBack: () => void; onTracker: () => void; onOpenOpportunity?: (id: number) => void }) {
  const opp = useApiQuery<Opportunity>(`/opportunities/${id}`);
  const changes = useApiQuery<Page<Change>>(`/opportunities/${id}/changes?limit=10`);
  const apps = useApiQuery<Page<Application>>(`/applications?opportunity_id=${id}&limit=1`);
  const [tracking, setTracking] = useState<Error | null>(null);

  async function track() {
    setTracking(null);
    try {
      await apiJson<Application>("/applications", jsonInit("POST", { opportunity_id: id, stage: "interested" }));
      apps.reload();
    } catch (e) {
      setTracking(e instanceof Error ? e : new Error(String(e)));
    }
  }
  async function untrack(appId: number) {
    const res = await apiFetch(`/applications/${appId}`, { method: "DELETE" });
    if (res.ok) apps.reload();
    else setTracking(new Error(`HTTP ${res.status}`));
  }

  if (opp.loading) return <DetailSkeleton />;
  if (opp.error) {
    return (
      <div className="mx-auto w-full max-w-6xl">
        <div className="mb-4"><Button onClick={onBack}><ArrowLeft aria-hidden="true" />Back</Button></div>
        <ErrorBox error={opp.error} onRetry={opp.reload} />
      </div>
    );
  }
  const o = opp.data;
  if (!o) return null;
  const app = apps.data?.items[0];
  const facts = buildFacts(o);
  const fundingUnknown = !amountText(o) && !knownFunding(o);

  return (
    <article className="mx-auto w-full max-w-6xl">
      <Hero o={o} app={app} trackLoading={apps.loading} onBack={onBack} onTracker={onTracker} onTrack={() => void track()} onUntrack={(appId) => void untrack(appId)} />
      {tracking && <div className="mb-4"><ErrorBox error={tracking} /></div>}

      <KeyFacts facts={facts} />
      {fundingUnknown && (
        <div className="-mt-2 mb-5">
          <NotStated>Funding not stated.{o.official_url && <> Check the <SafeLink href={o.official_url}>official page</SafeLink>.</>}</NotStated>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="flex min-w-0 flex-col gap-4">
          <Overview o={o} />
          <Eligibility o={o} />
          <HowToApply o={o} />
          <Timeline o={o} />
          <FeeCard o={o} />
          <StepPlan o={o} app={app} />
          <DocChecklist app={app} />
          <RecentChanges changes={changes} />
          <GuideSection />
        </div>
        <SideColumn o={o} onOpen={onOpenOpportunity} />
      </div>
    </article>
  );
}
