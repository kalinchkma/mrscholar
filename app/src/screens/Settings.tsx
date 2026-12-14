import { useEffect, useState } from "react";
import { apiJson } from "../lib/api";
import { useApiQuery, jsonInit } from "../lib/hooks";
import { formatDateTime, label } from "../lib/format";
import { checkDeadlineAlerts } from "../lib/deadlineAlerts";
import { ensureNotificationPermission, notificationsEnabled, setNotificationsEnabled } from "../lib/notify";
import { deleteSecret, isSecretSet, setSecret } from "../lib/secrets";
import { inTauri } from "../lib/tauri";
import { applyTheme, storedTheme, type ThemeChoice } from "../lib/theme";
import type { Page, RunLog, SummaryStats } from "../lib/types";
import { BackupRestore } from "../components/BackupRestore";
import { Button, Card, ErrorBox, Loading, PageTitle, SelectField } from "../components/ui";

function OpenAlexKey() {
  const desktop = inTauri();
  const [isSet, setIsSet] = useState<boolean | null>(null);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [changed, setChanged] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  useEffect(() => {
    if (!desktop) return;
    let gone = false;
    isSecretSet("openalex_api_key")
      .then((v) => !gone && setIsSet(v))
      .catch((e: unknown) => !gone && setError(e instanceof Error ? e : new Error(String(e))));
    return () => {
      gone = true;
    };
  }, [desktop]);

  async function run(action: () => Promise<void>, after: boolean) {
    setBusy(true);
    try {
      await action();
      setIsSet(after);
      setValue("");
      setChanged(true);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e : new Error(String(e)));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="max-w-sm">
      <h2 className="mb-2 text-lg font-semibold">OpenAlex API key (optional)</h2>
      <p className="mb-2 text-sm text-muted">A free key from openalex.org improves rate limits for professor and research lookups.</p>
      {!desktop ? (
        <p className="text-sm text-muted">Keys can only be stored in the desktop app.</p>
      ) : (
        <form
          className="space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (value.trim()) void run(() => setSecret("openalex_api_key", value.trim()), true);
          }}
        >
          <p className="text-sm" role="status">Status: {isSet === null ? "Checking" : isSet ? "Saved" : "Not set"}</p>
          <label className="block text-sm" htmlFor="openalex-key">API key</label>
          <input
            id="openalex-key"
            type="password"
            autoComplete="off"
            spellCheck={false}
            className="min-h-9 w-full rounded-md border border-line bg-surface px-2"
            value={value}
            onChange={(e) => setValue(e.target.value)}
          />
          <div className="flex gap-2">
            <Button type="submit" variant="primary" disabled={busy || !value.trim()}>Save</Button>
            <Button type="button" variant="secondary" disabled={busy || !isSet} onClick={() => void run(() => deleteSecret("openalex_api_key"), false)}>
              Remove
            </Button>
          </div>
          {changed && <p className="text-sm" role="status">Restart MrScholar to apply.</p>}
          {error && <ErrorBox error={error} />}
        </form>
      )}
    </Card>
  );
}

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
    if (on && inTauri()) void checkDeadlineAlerts().catch(() => undefined);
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
        <p className="text-sm text-muted">Tells you when a collection run finds new opportunities, and when a tracked application is due within 7 days.</p>
      </Card>
      <OpenAlexKey />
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
