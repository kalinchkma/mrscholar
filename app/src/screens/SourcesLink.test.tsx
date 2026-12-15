import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", async (orig) => ({ ...(await orig<typeof import("../lib/api")>()), apiJson: () => new Promise(() => undefined) }));

import { SettingsScreen } from "./Settings";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root;
let host: HTMLElement;
beforeEach(() => {
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

describe("Sources hint", () => {
  it("is a button that opens the Sources tab", () => {
    const onOpenSources = vi.fn();
    act(() => root.render(<SettingsScreen onOpenSources={onOpenSources} />));
    const btn = [...host.querySelectorAll("button")].find((b) => b.textContent === "Sources screen")!;
    act(() => btn.click());
    expect(onOpenSources).toHaveBeenCalledTimes(1);
  });
});
