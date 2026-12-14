import { useState, type ReactNode } from "react";
import { downloadFromApi } from "../lib/download";
import { Button } from "./ui";

/** Button that downloads a backend file (sent with the token, saved through an anchor). */
export function DownloadButton({ path, fallbackName, children, init, variant = "secondary" }: {
  path: string;
  fallbackName: string;
  children: ReactNode;
  init?: RequestInit;
  variant?: "primary" | "secondary";
}) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  async function run() {
    setBusy(true);
    setMsg(null);
    try {
      const name = await downloadFromApi(path, fallbackName, init);
      setMsg({ ok: true, text: `Saved as ${name}` });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button variant={variant} disabled={busy} onClick={() => void run()}>{busy ? "Preparing..." : children}</Button>
      {msg && <span role={msg.ok ? "status" : "alert"} className={`text-sm ${msg.ok ? "text-muted" : "text-danger"}`}>{msg.text}</span>}
    </span>
  );
}
