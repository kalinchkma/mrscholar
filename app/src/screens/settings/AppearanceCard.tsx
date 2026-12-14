import { useEffect, useState } from "react";
import { Monitor, Moon, Sun, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiJson } from "../../lib/api";
import { jsonInit } from "../../lib/hooks";
import { THEME_EVENT, applyTheme, storedTheme, type ThemeChoice } from "../../lib/theme";

const CHOICES: { value: ThemeChoice; label: string; Icon: LucideIcon }[] = [
  { value: "light", label: "Light", Icon: Sun },
  { value: "dark", label: "Dark", Icon: Moon },
  { value: "system", label: "System", Icon: Monitor },
];

export function AppearanceCard() {
  const [theme, setTheme] = useState<ThemeChoice>(storedTheme);
  const [saveError, setSaveError] = useState(false);

  // Stay in sync when the sidebar toggle changes the theme.
  useEffect(() => {
    const on = (e: Event) => setTheme((e as CustomEvent<ThemeChoice>).detail ?? storedTheme());
    window.addEventListener(THEME_EVENT, on);
    return () => window.removeEventListener(THEME_EVENT, on);
  }, []);

  async function change(choice: ThemeChoice) {
    setTheme(choice);
    applyTheme(choice);
    try {
      await apiJson(`/settings/theme`, jsonInit("PUT", { value: choice }));
      setSaveError(false);
    } catch {
      setSaveError(true);
    }
  }

  return (
    <Card className="max-w-2xl gap-3 border-line py-4" aria-label="Appearance">
      <CardHeader className="px-4">
        <CardTitle className="text-lg">Appearance</CardTitle>
        <CardDescription className="text-muted">System follows your computer's light or dark setting.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-2 px-4">
        <div role="group" aria-label="Theme" className="flex flex-wrap gap-2">
          {CHOICES.map(({ value, label, Icon }) => (
            <Button key={value} variant={theme === value ? "default" : "outline"} aria-pressed={theme === value} onClick={() => void change(value)}>
              <Icon aria-hidden="true" />
              {label}
            </Button>
          ))}
        </div>
        {saveError && <p role="alert" className="text-sm text-danger">The theme is applied, but could not be saved to the backend.</p>}
      </CardContent>
    </Card>
  );
}
