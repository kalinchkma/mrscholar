import { useEffect, useState } from "react";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageHeader } from "../components/PageHeader";
import { Card } from "../components/ui";
import { getReadiness, getSettings, parseReadiness, type Readiness, type Source } from "../lib/advisor";
import type { OnNavigate } from "./advisor/common";
import { ReadinessCard } from "./advisor/Readiness";
import { AskTab } from "./advisor/AskTab";
import { SopTab } from "./advisor/SopTab";
import { StrategyTab } from "./advisor/StrategyTab";

function NotConfigured({ onOpenSettings }: { onOpenSettings: () => void }) {
  return (
    <Card className="max-w-2xl">
      <h2 className="mb-1 text-lg font-semibold">Set up the AI Advisor</h2>
      <p className="mb-3 text-sm text-muted">Choose a local or cloud AI model in Settings. Everything else in MrScholar works without it.</p>
      <div><Button type="button" onClick={onOpenSettings}>Open Settings</Button></div>
    </Card>
  );
}

/** onOpenSource opens a cited item inside the app (App can route opportunities to their detail page). */
export function Advisor({ onOpenSettings, onOpenSource, onNavigate }: { onOpenSettings: () => void; onOpenSource?: (s: Source) => void; onNavigate?: OnNavigate }) {
  const [notConfigured, setNotConfigured] = useState(false);
  const [readiness, setReadiness] = useState<Readiness | null>(null);
  useEffect(() => {
    let gone = false;
    getSettings()
      .then((s) => !gone && !s.provider && setNotConfigured(true))
      .catch(() => undefined);
    getReadiness()
      .then((r) => !gone && setReadiness(parseReadiness(r) ?? null))
      .catch(() => undefined);
    return () => {
      gone = true;
    };
  }, []);
  const nc = () => setNotConfigured(true);
  return (
    <div>
      <PageHeader eyebrow="Optional" title={<span className="inline-flex items-center gap-2"><Sparkles className="size-5" aria-hidden="true" />AI Advisor</span>}
        subtitle="Answers are AI-generated. Verify deadlines and requirements on the official page." />
      {notConfigured ? (
        <NotConfigured onOpenSettings={onOpenSettings} />
      ) : (
        <>
        {readiness && <ReadinessCard readiness={readiness} onNavigate={onNavigate} />}
        <Tabs defaultValue="ask">
          <TabsList>
            <TabsTrigger value="ask">Ask</TabsTrigger>
            <TabsTrigger value="strategy">Strategy</TabsTrigger>
            <TabsTrigger value="sop">SOP</TabsTrigger>
          </TabsList>
          <div className="mt-4">
            <TabsContent value="ask"><AskTab onNotConfigured={nc} onOpenSource={onOpenSource} onNavigate={onNavigate} onReadiness={setReadiness} /></TabsContent>
            <TabsContent value="strategy"><StrategyTab onNotConfigured={nc} onOpenSource={onOpenSource} onNavigate={onNavigate} onReadiness={setReadiness} /></TabsContent>
            <TabsContent value="sop"><SopTab onNotConfigured={nc} onOpenSource={onOpenSource} onNavigate={onNavigate} onReadiness={setReadiness} /></TabsContent>
          </div>
        </Tabs>
        </>
      )}
    </div>
  );
}
