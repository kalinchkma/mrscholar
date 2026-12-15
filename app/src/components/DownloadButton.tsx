import { useState, type ReactNode } from "react";
import { downloadFromApi, revealSaved } from "../lib/download";
import { Button } from "./ui";

/** Button that downloads a backend file (sent with the token, saved to Downloads in the app, through an anchor in a browser). */
export function DownloadButton({ path, fallbackName, children, init, variant = "secondary" }: {
  path: string;
  fallbackName: string;
  children: ReactNode;
  init?: RequestInit;
  variant?: "primary" | "secondary";
}) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string; path?: string } | null>(null);
  async function run() {
    setBusy(true);
    setMsg(null);
    try {
      const saved = await downloadFromApi(path, fallbackName, init);
      setMsg(saved.path
        ? { ok: true, text: `Saved to ${saved.path ?? `Downloads/${saved.name}`}`, path: saved.path }
        : { ok: true, text: `Saved as ${saved.name}` });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button variant={variant} disabled={busy} onClick={() => void run()}>{busy ? "Preparing..." : children}</Button>
      {msg && <span role={msg.ok ? "status" : "alert"} className={`text-sm break-all ${msg.ok ? "text-muted" : "text-danger"}`}>{msg.text}</span>}
      {msg?.path && (
        <Button
          variant="secondary"
          onClick={() => void revealSaved(msg.path as string).catch((e) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) }))}
        >
          Show in folder
        </Button>
      )}
    </span>
  );
}
