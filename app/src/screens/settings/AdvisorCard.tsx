import { useEffect, useState } from "react";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { getLocalModels, getProviders, getSettings, saveSettings, SECRET_NAME, testConnection, type AdvisorProvider, type AdvisorSettings, type LocalModels } from "../../lib/advisor";
import { setSecret } from "../../lib/secrets";
import { inTauri } from "../../lib/tauri";

const SELECT_CLASS = "min-h-9 w-full max-w-sm rounded-md border border-line bg-surface px-2 text-sm focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none";

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]", "::1"]);

/** Host of a typed base URL, or null when it is empty or not a valid URL. */
function hostOf(raw: string): string | null {
  try {
    return new URL(raw.trim()).hostname.toLowerCase() || null;
  } catch {
    return null;
  }
}

export function AdvisorCard() {
  const desktop = inTauri();
  const [providers, setProviders] = useState<AdvisorProvider[] | null>(null);
  const [saved, setSaved] = useState<AdvisorSettings | null>(null);
  const [provider, setProvider] = useState("");
  const [model, setModel] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [keyChanged, setKeyChanged] = useState(false);
  const [trustedHost, setTrustedHost] = useState<string | null>(null);

  useEffect(() => {
    let gone = false;
    Promise.all([getProviders(), getSettings()])
      .then(([p, s]) => {
        if (gone) return;
        setProviders(p);
        setSaved(s);
        setProvider(s.provider ?? "");
        setModel(s.model ?? "");
        setBaseUrl(s.base_url ?? "");
      })
      .catch(() => !gone && setStatus({ ok: false, text: "Could not load the AI settings." }));
    return () => {
      gone = true;
    };
  }, []);

  const current = providers?.find((p) => p.id === provider);

  const endpointHost = provider === "custom" ? hostOf(baseUrl) : null;
  const remoteHost = endpointHost && !LOCAL_HOSTS.has(endpointHost) ? endpointHost : null;
  const localKind: "ollama" | "custom" | null =
    provider === "ollama" ? "ollama" : provider === "custom" && endpointHost && LOCAL_HOSTS.has(endpointHost) ? "custom" : null;
  const trusted = remoteHost !== null && trustedHost === remoteHost;

  const [fetched, setLocal] = useState<LocalModels | null>(null);
  const local = localKind ? fetched : null;
  const [localTick, setLocalTick] = useState(0);
  useEffect(() => {
    if (!localKind) return;
    let gone = false;
    getLocalModels(localKind)
      .then((r) => !gone && setLocal(r))
      .catch(() => !gone && setLocal({ models: [], reachable: false }));
    return () => {
      gone = true;
    };
  }, [localKind, localTick]);

  const shownBase = baseUrl.trim() || current?.base_url || "http://localhost:11434";
  const modelName = model.trim();
  const missing = local?.reachable && local.models.length > 0 && modelName !== "" && !local.models.includes(modelName);

  function pick(id: string) {
    setProvider(id);
    setModel("");
    setBaseUrl("");
    setTrustedHost(null);
    setStatus(null);
  }

  async function save() {
    if (!provider) return;
    setBusy(true);
    setStatus(null);
    try {
      let keyOk = true;
      const k = key.trim();
      if (k && current?.needs_key) {
        try {
          await setSecret(SECRET_NAME, k);
          setKeyChanged(true);
        } catch {
          keyOk = false;
        }
      }
      setKey("");
      const s = await saveSettings({ provider, model, base_url: baseUrl });
      setSaved(s);
      setModel(s.model ?? "");
      setBaseUrl(s.base_url ?? "");
      setStatus(keyOk ? { ok: true, text: "Saved." } : { ok: false, text: "Settings saved, but the key could not be stored." });
    } catch (e) {
      setStatus({ ok: false, text: e instanceof Error ? e.message : "Could not save." });
    } finally {
      setBusy(false);
    }
  }

  async function test() {
    setBusy(true);
    setStatus(null);
    try {
      const r = await testConnection();
      setStatus({ ok: r.ok, text: r.message });
    } catch (e) {
      setStatus({ ok: false, text: e instanceof Error ? e.message : "Test failed." });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="max-w-2xl gap-4 border-line py-4" aria-label="AI Advisor settings">
      <CardHeader className="px-4">
        <CardTitle className="flex items-center gap-2 text-lg"><Sparkles className="size-4" aria-hidden="true" />AI Advisor</CardTitle>
        <CardDescription className="text-muted">Optional. Pick a local or cloud model for the AI Advisor. Everything else in MrScholar works without it.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 px-4">
        <div className="space-y-1">
          <Label htmlFor="ai-provider">Provider</Label>
          <select id="ai-provider" className={SELECT_CLASS} value={provider} disabled={!providers} onChange={(e) => pick(e.target.value)}>
            <option value="">Off (no provider)</option>
            {providers?.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
        </div>
        {current && (
          <>
            {current.id === "ollama" && <p className="text-sm text-muted">Runs locally; install Ollama and pull a model.</p>}
            <div className="space-y-1">
              <Label htmlFor="ai-model">Model</Label>
              <Input id="ai-model" className="max-w-sm" maxLength={200} value={model} placeholder={current.default_model || "Model name"} list={local?.models.length ? "ai-local-models" : undefined} onChange={(e) => setModel(e.target.value)} />
              {local?.models.length ? <datalist id="ai-local-models">{local.models.map((m) => <option key={m} value={m} />)}</datalist> : null}
              {localKind && (
                <div className="flex flex-wrap items-center gap-2">
                  <Button type="button" variant="outline" size="sm" onClick={() => setLocalTick((t) => t + 1)}>Refresh</Button>
                  {local && !local.reachable && <p className="break-words text-sm text-muted">Ollama is not running at {shownBase}. Start it with `ollama serve`.</p>}
                  {local?.reachable && local.models.length === 0 && <p className="break-words text-sm text-muted">No models installed. Run `ollama pull {current.default_model || "<name>"}`.</p>}
                </div>
              )}
              {missing && <p className="break-words text-sm text-warn">'{modelName}' is not installed. Installed: {local.models.join(", ")}</p>}
            </div>
            <div className="space-y-1">
              <Label htmlFor="ai-base-url">Base URL{current.id === "custom" ? "" : " (optional)"}</Label>
              <Input id="ai-base-url" className="max-w-sm" maxLength={500} inputMode="url" value={baseUrl} placeholder={current.base_url || "https://..."} onChange={(e) => setBaseUrl(e.target.value)} />
            </div>
            {current.needs_key && (
              <div className="space-y-1">
                <Label htmlFor="ai-key">API key</Label>
                {desktop ? (
                  <Input id="ai-key" type="password" autoComplete="off" spellCheck={false} maxLength={4096} className="max-w-sm" value={key}
                    placeholder={saved?.has_key ? "Key saved - enter a new key to replace it" : "Paste your key"} onChange={(e) => setKey(e.target.value)} />
                ) : (
                  <p className="text-sm text-muted">Keys can only be stored in the desktop app.</p>
                )}
                {saved?.has_key && <p className="text-sm text-muted">Key saved</p>}
              </div>
            )}
            {remoteHost && (
              <div className="space-y-2">
                <p role="alert" className="break-words text-sm text-warn">Your API key will be sent to {remoteHost}. Only use endpoints you trust.</p>
                <div className="flex items-center gap-2">
                  <input id="ai-trust" type="checkbox" className="size-4 accent-current focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                    checked={trusted} onChange={(e) => setTrustedHost(e.target.checked ? remoteHost : null)} />
                  <Label htmlFor="ai-trust">I trust this endpoint</Label>
                </div>
              </div>
            )}
          </>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" disabled={busy || !provider || (remoteHost !== null && !trusted)} onClick={() => void save()}>Save</Button>
          <Button type="button" variant="outline" disabled={busy || !saved?.provider} onClick={() => void test()}>Test connection</Button>
        </div>
        <div aria-live="polite">
          {status && <p role={status.ok ? "status" : "alert"} className={status.ok ? "text-sm" : "text-sm text-danger"}>{status.text}</p>}
          {keyChanged && <p role="status" className="text-sm font-medium">Restart MrScholar to apply.</p>}
        </div>
      </CardContent>
    </Card>
  );
}
