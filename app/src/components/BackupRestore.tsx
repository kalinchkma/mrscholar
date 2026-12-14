import { useEffect, useRef, useState } from "react";
import { ApiError, apiFetch } from "../lib/api";
import { restoreErrorMessage, type RestoreResult } from "../lib/research";
import { Button, Card } from "./ui";
import { DownloadButton } from "./DownloadButton";

const RELOAD_DELAY_MS = 2000;

/** Backup (download zip) and Restore (file, explicit confirm, raw zip body). */
export function BackupRestore({ onRestored }: { onRestored: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<RestoreResult | null>(null);

  // After a successful restore, show the result briefly, then reload the webview so no screen keeps stale data.
  // The token and port live in the Rust shell (backend_info), so the reloaded page fetches them again.
  useEffect(() => {
    if (!result) return;
    const t = setTimeout(() => window.location.reload(), RELOAD_DELAY_MS);
    return () => clearTimeout(t);
  }, [result]);

  function choose(f: File | null) {
    setFile(f);
    setError("");
    setResult(null);
  }

  async function restore() {
    if (!file) return;
    setBusy(true);
    setError("");
    try {
      const res = await apiFetch("/restore", { method: "POST", headers: { "Content-Type": "application/zip" }, body: file });
      if (!res.ok) throw new ApiError(res.status, `/restore returned HTTP ${res.status}`);
      setResult((await res.json()) as RestoreResult);
      setFile(null);
      if (input.current) input.current.value = "";
      onRestored();
    } catch (e) {
      setError(restoreErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Backup and restore" className="space-y-3">
      <h2 className="text-lg font-semibold">Backup and restore</h2>
      <Card>
        <h3 className="font-semibold">Backup</h3>
        <p className="mb-2 text-sm text-muted">Download all your data (profile, tracker, library, professors) as one zip file. Keep it somewhere safe.</p>
        <DownloadButton path="/backup" fallbackName="mrscholar-backup.zip" init={{ method: "POST" }}>Download backup</DownloadButton>
      </Card>
      <Card>
        <h3 className="font-semibold">Restore</h3>
        <p className="mb-2 text-sm text-muted">Restore from a backup zip made by MrScholar.</p>
        <label htmlFor="restore-file" className="text-sm font-medium">Backup file (.zip)</label>
        <input
          id="restore-file"
          ref={input}
          type="file"
          accept=".zip,application/zip"
          disabled={busy}
          className="mt-1 block w-full text-sm"
          onChange={(e) => choose(e.target.files?.[0] ?? null)}
        />
        {file && (
          <div role="alertdialog" aria-labelledby="restore-title" aria-describedby="restore-desc" className="mt-3 rounded-md border border-danger p-3">
            <p id="restore-title" className="font-semibold text-danger">Replace all current data?</p>
            <p id="restore-desc" className="mt-1 text-sm">
              Restoring <strong className="break-all">{file.name}</strong> replaces everything MrScholar has now with the contents of that file. A safety copy of the current data is kept next to the database, but this cannot be undone from the app.
            </p>
            <div className="mt-2 flex gap-2">
              <Button variant="danger" disabled={busy} onClick={() => void restore()}>{busy ? "Restoring..." : "Yes, replace my data"}</Button>
              <Button disabled={busy} onClick={() => { choose(null); if (input.current) input.current.value = ""; }}>Cancel</Button>
            </div>
          </div>
        )}
        {error && <p role="alert" className="mt-2 text-danger">{error}</p>}
        {result && <p role="status" className="mt-2 text-sm text-success">Backup restored (database version {result.schema_version}). Reloading the app...</p>}
      </Card>
    </section>
  );
}
