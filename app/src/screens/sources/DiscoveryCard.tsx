import { useState } from "react";
import { Loader2, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiFetch } from "../../lib/api";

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

  async function run() {
    setBusy(true);
    setMsg(undefined);
    try {
      const res = await apiFetch("/discovery/universities/run", { method: "POST" });
      const m = discoveryMessage(res.status);
      setMsg(m);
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
          <Button variant="gold" disabled={busy} onClick={() => void run()}>
            {busy ? <Loader2 className="animate-spin" aria-hidden="true" /> : <Search aria-hidden="true" />}
            Discover university pages now
          </Button>
        </CardAction>
      </CardHeader>
      {msg && (
        <p role={msg.ok ? "status" : "alert"} className={msg.ok ? "px-4 text-sm" : "px-4 text-sm text-danger"}>{msg.text}</p>
      )}
    </Card>
  );
}
