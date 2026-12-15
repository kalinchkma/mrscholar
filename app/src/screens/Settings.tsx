import { useState } from "react";
import { useApiQuery } from "../lib/hooks";
import { formatDateTime, label } from "../lib/format";
import { checkNotifications, sendTestNotification } from "../lib/notifications";
import { ensureNotificationPermission, notificationsEnabled, setNotificationsEnabled } from "../lib/notify";
import { inTauri } from "../lib/tauri";
import type { Page, RunLog, SummaryStats } from "../lib/types";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { AppearanceCard } from "./settings/AppearanceCard";
import { AdvisorCard } from "./settings/AdvisorCard";
import { ApiKeysCard } from "./settings/ApiKeysCard";
import { BackupRestore } from "../components/BackupRestore";
import { Card, ErrorBox, Loading } from "../components/ui";
import { PageHeader } from "../components/PageHeader";

export function SettingsScreen({ onOpenSources }: { onOpenSources?: () => void } = {}) {
  const [notifOn, setNotifOn] = useState(notificationsEnabled);
  const [testMsg, setTestMsg] = useState<string | null>(null);
  const stats = useApiQuery<SummaryStats>("/stats/summary");
  const runs = useApiQuery<Page<RunLog>>("/run-log?limit=5");

  async function toggleNotifications(on: boolean) {
    if (on && inTauri() && !(await ensureNotificationPermission())) return;
    setNotificationsEnabled(on);
    setNotifOn(on);
    if (on && inTauri()) void checkNotifications();
  }

  async function sendTest() {
    const ok = await sendTestNotification();
    setTestMsg(ok ? "Test notification sent." : inTauri() ? "Could not send. Check your system notification settings." : "Notifications work only in the desktop app.");
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Preferences" title="Settings" />
      <AppearanceCard />
      <Card className="max-w-2xl">
        <h2 className="mb-2 text-lg font-semibold">Notifications</h2>
        <div className="flex min-h-9 items-center gap-3">
          <Switch id="notif" checked={notifOn} onCheckedChange={(on) => void toggleNotifications(on)} />
          <Label htmlFor="notif">Desktop notifications</Label>
        </div>
        <p className="text-sm text-muted">Tells you when a collection run finds new opportunities, and when a tracked application is due in 7, 3 and 1 days, and when new strong matches appear.</p>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <Button type="button" variant="outline" size="sm" disabled={!notifOn} onClick={() => void sendTest()}>Send test notification</Button>
          <p role="status" className="text-sm text-muted">{testMsg}</p>
        </div>
      </Card>
      <p className="max-w-2xl text-sm text-muted">University page discovery (which universities, and how many per run) is set on the{" "}
        {onOpenSources ? <button type="button" onClick={onOpenSources} className="rounded-sm text-accent underline underline-offset-2 hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">Sources screen</button> : "Sources screen"}.</p>
      <ApiKeysCard />
      <AdvisorCard />
      <BackupRestore onRestored={() => { stats.reload(); runs.reload(); }} />
      <section aria-label="Collected data">
        <h2 className="mb-2 text-lg font-semibold">Collected data</h2>
        {stats.loading && <Loading />}
        {stats.error && <ErrorBox error={stats.error} onRetry={stats.reload} />}
        {stats.data && (
          <Card>
            <p>{stats.data.total_active} active opportunities.</p>
            <ul className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-sm text-muted">
              {stats.data.free_vs_paid.map((c) => (<li key={c.key}>{label(c.key)}: {c.count}</li>))}
              {stats.data.by_funding_type.map((c) => (<li key={c.key}>{label(c.key)}: {c.count}</li>))}
            </ul>
          </Card>
        )}
      </section>
      <section aria-label="Recent collection runs">
        <h2 className="mb-2 text-lg font-semibold">Recent collection runs</h2>
        {runs.loading && <Loading />}
        {runs.error && <ErrorBox error={runs.error} onRetry={runs.reload} />}
        {runs.data && (runs.data.items.length === 0 ? (
          <p className="text-muted">No collection run yet.</p>
        ) : (
          <ul className="space-y-1 text-sm">
            {runs.data.items.map((r) => (
              <li key={r.id}>{formatDateTime(r.started)}: {r.sources_checked} sources, {r.new_count} new, {r.changed_count} changed, {r.failed_count} failed</li>
            ))}
          </ul>
        ))}
      </section>
    </div>
  );
}
