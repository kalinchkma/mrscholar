import { useEffect, useState } from "react";
import { Loader2, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { apiFetch } from "../../lib/api";
import { fetchStatus } from "../../lib/automation";
import { jobPercent, progressLine } from "../../lib/tasks";
import { useJob, useJobDone, useTasks } from "../../lib/TasksProvider";
import {
  BATCH_KEY,
  BATCH_MAX,
  BATCH_MIN,
  SCOPE_KEY,
  SCOPE_OPTIONS,
  isScope,
  progressPercent,
  progressText,
  saveSetting,
  scheduleNote,
  validateBatchSize,
  type DiscoveryProgress,
  type DiscoveryScope,
} from "../../lib/discovery";

/** Map the discovery endpoint's status to a message. Exported for tests. */
export function discoveryMessage(status: number): { ok: boolean; text: string } {
  if (status === 202) return { ok: true, text: "Discovery started. New university pages appear in the list as they are found." };
  if (status === 409) return { ok: false, text: "Discovery is already running. Wait for it to finish." };
  if (status === 404) return { ok: false, text: "No target universities were found. Choose some below first." };
  return { ok: false, text: `Discovery could not be started (HTTP ${status}).` };
}

export function DiscoveryCard({ onStarted }: { onStarted: () => void }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string }>();
  const [progress, setProgress] = useState<DiscoveryProgress>();
  const [batchText, setBatchText] = useState("");
  const [settingMsg, setSettingMsg] = useState<{ ok: boolean; text: string }>();
  const [saving, setSaving] = useState(false);
  const [nonce, setNonce] = useState(0);
  const tasks = useTasks();
  const { active: job, last } = useJob("discovery");
  const running = busy || job !== undefined;
  const jobPct = job ? jobPercent(job) : null;
  useJobDone("discovery", () => {
    setNonce((n) => n + 1);
    onStarted();
  });

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let first = true;
    const tick = async () => {
      try {
        const st = await fetchStatus();
        if (cancelled) return;
        setProgress(st.discovery);
        if (first) setBatchText(String(st.discovery.batch_size));
        first = false;
      } catch {
        /* progress is optional; keep the last value */
      }
      if (!cancelled) timer = setTimeout(() => void tick(), 15_000);
    };
    void tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [nonce]);

  const batchError = batchText === "" && !progress ? null : validateBatchSize(batchText);
  const scope: DiscoveryScope = progress && isScope(progress.scope) ? progress.scope : "all";

  async function save(key: string, value: string, apply: (p: DiscoveryProgress) => DiscoveryProgress) {
    setSaving(true);
    setSettingMsg(undefined);
    try {
      await saveSetting(key, value);
      setProgress((p) => (p ? apply(p) : p));
      setSettingMsg({ ok: true, text: "Saved." });
    } catch (e) {
      setSettingMsg({ ok: false, text: e instanceof Error ? e.message : "The setting could not be saved." });
    } finally {
      setSaving(false);
    }
  }

  async function run() {
    setBusy(true);
    setMsg(undefined);
    try {
      const res = await apiFetch("/discovery/universities/run", { method: "POST" });
      let m = discoveryMessage(res.status);
      if (res.status === 202) {
        const body = (await res.json().catch(() => null)) as { university_ids?: unknown[] } | null;
        if (body && Array.isArray(body.university_ids) && body.university_ids.length === 0) m = { ok: true, text: "No universities need checking right now." };
      }
      setMsg(m);
      if (res.status === 409 || m.ok) await tasks.refresh();
      if (m.ok) onStarted();
    } catch {
      setMsg({ ok: false, text: "Discovery could not be started. Is the app still starting up?" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="mb-4 gap-3 border-line py-4">
      <CardHeader className="px-4">
        <CardTitle className="text-lg">Discover university pages</CardTitle>
        <CardDescription className="text-muted">Looks for scholarship and research pages on your target universities' websites and adds them as sources.</CardDescription>
        <CardAction>
          <Button disabled={running} aria-busy={running} onClick={() => void run()}>
            {running ? <Loader2 className="animate-spin" aria-hidden="true" /> : <Search aria-hidden="true" />}
            {running ? "Discovering in the background..." : "Discover university pages now"}
          </Button>
        </CardAction>
      </CardHeader>
      <div className="space-y-2 px-4">
        {job && (
          <div className="space-y-1" aria-live="polite">
            <Progress value={jobPct ?? 0} aria-label="Discovery run progress" />
            <p className="text-sm">{progressLine(job) || "Starting..."}</p>
          </div>
        )}
        {!job && last?.status === "failed" && <p role="alert" className="text-sm text-danger">Discovery failed{last.error ? `: ${last.error}` : "."}</p>}
        {progress ? (
          <>
            <Progress value={progressPercent(progress.universities_checked, progress.universities_total)} aria-label="University pages progress" />
            <p className="text-sm">{progressText(progress)}</p>
            <p className="text-xs text-muted">{scheduleNote(progress)}</p>
          </>
        ) : (
          <p className="text-sm text-muted">Loading progress...</p>
        )}
      </div>
      <div className="space-y-3 px-4">
        <fieldset className="space-y-1" disabled={saving || !progress}>
          <legend className="mb-1 text-sm font-medium">Which universities to check</legend>
          {SCOPE_OPTIONS.map((o) => (
            <label key={o.value} className="flex min-h-9 items-center gap-2 text-sm">
              <input
                type="radio"
                name="discovery-scope"
                className="size-4 accent-primary"
                value={o.value}
                checked={scope === o.value}
                onChange={() => void save(SCOPE_KEY, o.value, (p) => ({ ...p, scope: o.value }))}
              />
              {o.label}
            </label>
          ))}
        </fieldset>
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (validateBatchSize(batchText) === null) void save(BATCH_KEY, String(Number(batchText.trim())), (p) => ({ ...p, batch_size: Number(batchText.trim()) }));
          }}
        >
          <div className="space-y-1">
            <Label htmlFor="discovery-batch">Universities per run ({BATCH_MIN}-{BATCH_MAX})</Label>
            <Input
              id="discovery-batch"
              className="w-28"
              inputMode="numeric"
              value={batchText}
              onChange={(e) => setBatchText(e.target.value)}
              aria-invalid={batchError ? true : undefined}
              aria-describedby={batchError ? "discovery-batch-error" : undefined}
            />
          </div>
          <Button type="submit" variant="outline" disabled={saving || !progress || batchError !== null}>Save</Button>
        </form>
        {batchError && <p id="discovery-batch-error" className="text-sm text-danger">{batchError}</p>}
        {settingMsg && <p role={settingMsg.ok ? "status" : "alert"} className={settingMsg.ok ? "text-sm" : "text-sm text-danger"}>{settingMsg.text}</p>}
      </div>
      {msg && (
        <p role={msg.ok ? "status" : "alert"} className={msg.ok ? "px-4 text-sm" : "px-4 text-sm text-danger"}>{msg.text}</p>
      )}
    </Card>
  );
}
