import { useEffect, useState } from "react";
import { Copy, Minus, Square, X } from "lucide-react";
import { Logo } from "./Logo";
import { closeWindow, hasWindowControls, isWindowMaximized, minimizeWindow, onWindowResized, toggleMaximizeWindow } from "@/lib/windowControls";
import { detectPlatform } from "@/lib/platform";
import { cn } from "@/lib/utils";

const FOCUS = "focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none";
const WIN_BTN = cn("inline-flex h-full w-[46px] items-center justify-center text-fg transition-colors hover:bg-surface-2 focus-visible:ring-inset", FOCUS);
const GNOME_BTN = cn("inline-flex size-6 items-center justify-center rounded-full text-fg transition-colors hover:bg-surface-2", FOCUS);

/**
 * Custom window bar in theme colours. macOS keeps its real traffic lights (overlay title bar),
 * so only padding is reserved there; Windows and Linux draw their own controls on the right.
 */
export function TitleBar({ title }: { title?: string }) {
  const platform = detectPlatform();
  const native = hasWindowControls();
  const [maximized, setMaximized] = useState(false);

  useEffect(() => {
    if (!native) return;
    let alive = true;
    const sync = () => {
      isWindowMaximized()
        .then((m) => alive && setMaximized(m))
        .catch(() => undefined);
    };
    sync();
    const off = onWindowResized(sync);
    return () => {
      alive = false;
      off();
    };
  }, [native]);

  const run = (fn: () => Promise<void>) => () => void fn().catch(() => undefined);
  const maxLabel = maximized ? "Restore" : "Maximise";
  const win = platform === "windows";
  const glyph = win ? "size-[15px]" : "size-3.5";
  const icons = {
    min: <Minus className={glyph} strokeWidth={1.25} aria-hidden />,
    max: maximized ? <Copy className={cn(glyph, "-scale-x-100")} strokeWidth={1.25} aria-hidden /> : <Square className={cn(win ? "size-3" : "size-3")} strokeWidth={1.25} aria-hidden />,
    close: <X className={glyph} strokeWidth={1.25} aria-hidden />,
  };

  return (
    <header
      data-tauri-drag-region
      onDoubleClick={native ? run(toggleMaximizeWindow) : undefined}
      className={cn(
        "relative flex h-10 shrink-0 items-center justify-between border-b border-line bg-surface select-none",
        platform === "mac" && native && "pl-[78px]",
      )}
    >
      <div data-tauri-drag-region className={cn("pointer-events-none flex items-center gap-2", platform === "mac" ? "pl-3" : "pl-3")}>
        <Logo variant="mark" size={20} />
        <span className="text-[13px] font-semibold tracking-tight text-fg">MrScholar</span>
      </div>
      {title && (
        <div data-tauri-drag-region className="pointer-events-none absolute inset-x-0 flex justify-center">
          <span data-tauri-drag-region className="max-w-[40%] truncate text-xs text-muted">
            {title}
          </span>
        </div>
      )}
      {native && platform === "windows" && (
        <div className="relative flex h-full" onDoubleClick={(e) => e.stopPropagation()}>
          <button type="button" aria-label="Minimise" title="Minimise" onClick={run(minimizeWindow)} className={WIN_BTN}>
            {icons.min}
          </button>
          <button type="button" aria-label={maxLabel} title={maxLabel} onClick={run(toggleMaximizeWindow)} className={WIN_BTN}>
            {icons.max}
          </button>
          <button type="button" aria-label="Close" title="Close" onClick={run(closeWindow)} className={cn(WIN_BTN, "hover:bg-[#e81123] hover:text-white")}>
            {icons.close}
          </button>
        </div>
      )}
      {native && platform === "linux" && (
        <div className="relative flex items-center gap-1.5 pr-3" onDoubleClick={(e) => e.stopPropagation()}>
          <button type="button" aria-label="Minimise" title="Minimise" onClick={run(minimizeWindow)} className={GNOME_BTN}>
            {icons.min}
          </button>
          <button type="button" aria-label={maxLabel} title={maxLabel} onClick={run(toggleMaximizeWindow)} className={GNOME_BTN}>
            {icons.max}
          </button>
          <button type="button" aria-label="Close" title="Close" onClick={run(closeWindow)} className={GNOME_BTN}>
            {icons.close}
          </button>
        </div>
      )}
    </header>
  );
}
