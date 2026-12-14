import { useEffect, useState } from "react";
import { Minus, Square, Copy, X } from "lucide-react";
import { Logo } from "./Logo";
import { closeWindow, isWindowMaximized, minimizeWindow, onWindowResized, toggleMaximizeWindow } from "@/lib/windowControls";
import { cn } from "@/lib/utils";

const BTN =
  "inline-flex h-9 w-[46px] items-center justify-center text-muted transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none focus-visible:ring-inset";

/** Custom window bar, identical on every platform (native decorations are off). */
export function TitleBar({ title }: { title?: string }) {
  const [maximized, setMaximized] = useState(false);

  useEffect(() => {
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
  }, []);

  const run = (fn: () => Promise<void>) => () => void fn().catch(() => undefined);

  return (
    <header
      data-tauri-drag-region
      onDoubleClick={run(toggleMaximizeWindow)}
      className="relative flex h-9 shrink-0 items-center justify-between border-b border-line bg-surface select-none"
    >
      <div data-tauri-drag-region className="pointer-events-none flex items-center gap-2 pl-3">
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
      <div className="relative flex" onDoubleClick={(e) => e.stopPropagation()}>
        <button type="button" aria-label="Minimize" title="Minimize" onClick={run(minimizeWindow)} className={cn(BTN, "hover:bg-surface-2 hover:text-fg")}>
          <Minus className="size-4" aria-hidden />
        </button>
        <button
          type="button"
          aria-label={maximized ? "Restore" : "Maximize"}
          title={maximized ? "Restore" : "Maximize"}
          onClick={run(toggleMaximizeWindow)}
          className={cn(BTN, "hover:bg-surface-2 hover:text-fg")}
        >
          {maximized ? <Copy className="size-3.5 -scale-x-100" aria-hidden /> : <Square className="size-3.5" aria-hidden />}
        </button>
        <button type="button" aria-label="Close" title="Close" onClick={run(closeWindow)} className={cn(BTN, "hover:bg-danger hover:text-white")}>
          <X className="size-4" aria-hidden />
        </button>
      </div>
    </header>
  );
}
