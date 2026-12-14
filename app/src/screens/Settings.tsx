import { useState } from "react";
import { useApiQuery } from "../lib/hooks";
import { formatDateTime, label } from "../lib/format";
import { checkDeadlineAlerts } from "../lib/deadlineAlerts";
import { ensureNotificationPermission, notificationsEnabled, setNotificationsEnabled } from "../lib/notify";
import { inTauri } from "../lib/tauri";
import type { Page, RunLog, SummaryStats } from "../lib/types";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { AppearanceCard } from "./settings/AppearanceCard";
import { ApiKeysCard } from "./settings/ApiKeysCard";
import { BackupRestore } from "../components/BackupRestore";
import { Card, ErrorBox, Loading } from "../components/ui";
import { PageHeader } from "../components/PageHeader";

export function SettingsScreen() {
  const [notifOn, setNotifOn] = useState(notificationsEnabled);
  const stats = useApiQuery<SummaryStats>("/stats/summary");
  const runs = useApiQuery<Page<RunLog>>("/run-log?limit=5");

  async function toggleNotifications(on: boolean) {
    if (on && inTauri() && !(await ensureNotificationPermission())) return;
    setNotificationsEnabled(on);
    setNotifOn(on);
    if (on && inTauri()) void checkDeadlineAlerts().catch(() => undefined);
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Preferences" title="Settings" />
      <AppearanceCard />
      <Card className="max-w-2xl">
        <div className="flex min-h-9 items-center gap-3">
          <Switch id="notif" checked={notifOn} onCheckedChange={(on) => void toggleNotifications(on)} />
          <Label htmlFor="notif">Desktop notifications</Label>
        </div>
        <p className="text-sm text-muted">Tells you when a collection run finds new opportunities, and when a tracked application is due within 7 days.</p>
      </Card>
      <p className="max-w-2xl text-sm text-muted">University page discovery (which universities, and how many per run) is set on the Sources screen.</p>
      <ApiKeysCard />
      <Card>
        <h2 className="mb-2 text-lg font-semibold">AI</h2>
        <p className="text-muted">AI is optional and off. Everything here works without it. AI provider settings come later.</p>
      </Card>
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
