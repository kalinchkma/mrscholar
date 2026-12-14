export type ThemeChoice = "system" | "light" | "dark";
const KEY = "mrscholar.theme";
/** Fired on window after every applyTheme call, so any theme control can stay in sync. */
export const THEME_EVENT = "mrscholar:theme";

export function storedTheme(): ThemeChoice {
  try {
    const v = localStorage.getItem(KEY);
    if (v === "light" || v === "dark" || v === "system") return v;
  } catch {
    /* storage unavailable */
  }
  return "system";
}

export function applyTheme(choice: ThemeChoice): void {
  try {
    localStorage.setItem(KEY, choice);
  } catch {
    /* storage unavailable */
  }
  const dark = choice === "dark" || (choice === "system" && window.matchMedia?.("(prefers-color-scheme: dark)").matches);
  document.documentElement.classList.toggle("dark", dark);
  window.dispatchEvent(new CustomEvent(THEME_EVENT, { detail: choice }));
}

const ORDER: ThemeChoice[] = ["system", "light", "dark"];

/** The choice that follows `c` when the sidebar toggle is pressed. */
export function nextTheme(c: ThemeChoice): ThemeChoice {
  return ORDER[(ORDER.indexOf(c) + 1) % ORDER.length];
}

/** Re-apply the "system" choice when the OS preference changes. Returns a cleanup function. */
export function watchSystemTheme(): () => void {
  const mq = window.matchMedia?.("(prefers-color-scheme: dark)");
  if (!mq) return () => undefined;
  const on = () => {
    if (storedTheme() === "system") applyTheme("system");
  };
  mq.addEventListener("change", on);
  return () => mq.removeEventListener("change", on);
}
