import { useState } from "react";
import { apiJson } from "../lib/api";
import { useApiQuery, jsonInit } from "../lib/hooks";
import { formatDateTime, label } from "../lib/format";
import { ensureNotificationPermission, notificationsEnabled, setNotificationsEnabled } from "../lib/notify";
import { inTauri } from "../lib/tauri";
import { applyTheme, storedTheme, type ThemeChoice } from "../lib/theme";
import type { Page, RunLog, SummaryStats } from "../lib/types";
import { BackupRestore } from "../components/BackupRestore";
import { Card, ErrorBox, Loading, PageTitle, SelectField } from "../components/ui";

export function SettingsScreen() {
  const [theme, setTheme] = useState<ThemeChoice>(storedTheme);
  const [saveError, setSaveError] = useState<Error | null>(null);
  const [notifOn, setNotifOn] = useState(notificationsEnabled);
  const stats = useApiQuery<SummaryStats>("/stats/summary");
  const runs = useApiQuery<Page<RunLog>>("/run-log?limit=5");

  async function change(v: string) {
    const choice = v as ThemeChoice;
    setTheme(choice);
    applyTheme(choice);
    try {
      await apiJson(`/settings/theme`, jsonInit("PUT", { value: choice }));
      setSaveError(null);
    } catch (e) {
      setSaveError(e instanceof Error ? e : new Error(String(e)));
    }
  }

  async function toggleNotifications(on: boolean) {
    if (on && inTauri() && !(await ensureNotificationPermission())) return;
    setNotificationsEnabled(on);
    setNotifOn(on);
  }

  return (
    <div className="space-y-6">
      <PageTitle>Settings</PageTitle>
      <Card className="max-w-sm">
        <SelectField
          label="Theme"
          value={theme}
          onChange={(v) => void change(v)}
          any={null}
          options={[{ value: "system", label: "Follow my system" }, { value: "light", label: "Light" }, { value: "dark", label: "Dark" }]}
        />
        {saveError && <ErrorBox error={saveError} />}
      </Card>
      <Card className="max-w-sm">
        <label className="flex min-h-9 items-center gap-2">
          <input type="checkbox" checked={notifOn} onChange={(e) => void toggleNotifications(e.target.checked)} />
          Desktop notifications
        </label>
        <p className="text-sm text-muted">Tells you when a collection run finds new opportunities.</p>
      </Card>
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
