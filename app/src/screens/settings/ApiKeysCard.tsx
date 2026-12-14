import { useEffect, useState } from "react";
import { KeyRound } from "lucide-react";
import { Badge as ShBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { deleteSecret, isSecretSet, setSecret, type SecretName } from "../../lib/secrets";
import { inTauri } from "../../lib/tauri";

export const KEY_FIELDS: { name: SecretName; title: string; recommended?: boolean; help: string }[] = [
  {
    name: "openalex_api_key",
    title: "OpenAlex",
    recommended: true,
    help: "Recommended. A free key from openalex.org raises your daily budget for professor, research and trend lookups.",
  },
  { name: "core_api_key", title: "CORE", help: "Optional. A free key from core.ac.uk lets MrScholar find more open-access papers." },
  { name: "grants_api_key", title: "Grants.gov", help: "Optional. Used when looking up US federal funding opportunities." },
];

function KeyRow({ name, title, recommended, help, desktop, onChanged }: (typeof KEY_FIELDS)[number] & { desktop: boolean; onChanged: () => void }) {
  const [isSet, setIsSet] = useState<boolean | null>(null);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const id = `key-${name}`;

  useEffect(() => {
    if (!desktop) return;
    let gone = false;
    isSecretSet(name)
      .then((v) => !gone && setIsSet(v))
      .catch(() => !gone && setError("Could not check the saved key."));
    return () => {
      gone = true;
    };
  }, [desktop, name]);

  async function run(action: () => Promise<void>, after: boolean) {
    setBusy(true);
    setError("");
    setDone("");
    try {
      await action();
      setIsSet(after);
      setDone(after ? "Saved." : "Removed.");
      onChanged();
    } catch {
      // Error text from the keychain may be long or technical, and never needs to carry the value.
      setError(after ? "Could not save the key." : "Could not remove the key.");
    } finally {
      setValue("");
      setBusy(false);
    }
  }

  return (
    <form
      className="space-y-2"
      aria-label={`${title} API key`}
      onSubmit={(e) => {
        e.preventDefault();
        const v = value.trim();
        if (v) void run(() => setSecret(name, v), true);
      }}
    >
      <div className="flex flex-wrap items-center gap-2">
        <Label htmlFor={id} className="text-base font-medium">{title}</Label>
        {recommended && <ShBadge variant="goldSoft">Recommended</ShBadge>}
        {desktop && <ShBadge variant={isSet ? "success" : "secondary"} className={isSet ? undefined : "border-line text-muted"} role="status">{isSet === null ? "Checking" : isSet ? "Saved" : "Not set"}</ShBadge>}
      </div>
      <p className="text-sm text-muted">{help}</p>
      {desktop && (
        <>
          <div className="flex flex-wrap gap-2">
            <Input
              id={id}
              type="password"
              autoComplete="off"
              spellCheck={false}
              maxLength={4096}
              placeholder={isSet ? "Saved - enter a new key to replace it" : "Paste your key"}
              className="min-h-9 max-w-sm flex-1 basis-56"
              value={value}
              onChange={(e) => setValue(e.target.value)}
            />
            <Button type="submit" disabled={busy || !value.trim()}>Save</Button>
            <ConfirmDialog
              trigger={<Button type="button" variant="destructive" disabled={busy || !isSet}>Remove</Button>}
              title="Remove this key?"
              description="The saved key is deleted from this computer. Features that need it stop working until you add one again."
              confirmLabel="Remove key"
              onConfirm={() => void run(() => deleteSecret(name), false)}
            />
          </div>
          <div aria-live="polite">
            {done && <p role="status" className="text-sm">{done}</p>}
            {error && <p role="alert" className="text-sm text-danger">{error}</p>}
          </div>
        </>
      )}
    </form>
  );
}

export function ApiKeysCard() {
  const desktop = inTauri();
  const [changed, setChanged] = useState(false);
  return (
    <Card className="max-w-2xl gap-4 border-line py-4" aria-label="API keys">
      <CardHeader className="px-4">
        <CardTitle className="flex items-center gap-2 text-lg"><KeyRound className="size-4" aria-hidden="true" />API keys</CardTitle>
        <CardDescription className="text-muted">
          Keys are stored in your computer's keychain. They are never shown again after saving and never leave this device except in requests to the service they belong to.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 px-4">
        {!desktop && <p className="text-sm text-muted">Keys can only be stored in the desktop app.</p>}
        {KEY_FIELDS.map((f, i) => (
          <div key={f.name} className="space-y-4">
            {i > 0 && <Separator />}
            <KeyRow {...f} desktop={desktop} onChanged={() => setChanged(true)} />
          </div>
        ))}
        {changed && <p role="status" className="text-sm font-medium">Restart MrScholar to apply.</p>}
      </CardContent>
    </Card>
  );
}
