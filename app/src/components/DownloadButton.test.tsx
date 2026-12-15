import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const downloadFromApi = vi.fn();
const revealSaved = vi.fn();
vi.mock("../lib/download", () => ({
  downloadFromApi: (...a: unknown[]) => downloadFromApi(...a),
  revealSaved: (...a: unknown[]) => revealSaved(...a),
}));

import { DownloadButton } from "./DownloadButton";

(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let host: HTMLDivElement;
let root: Root;
const btn = (label: string) => [...host.querySelectorAll("button")].find((b) => b.textContent === label) as HTMLButtonElement | undefined;

beforeEach(() => {
  downloadFromApi.mockReset();
  revealSaved.mockReset();
  revealSaved.mockResolvedValue(undefined);
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  act(() => root.render(<DownloadButton path="/x" fallbackName="x.csv">Export</DownloadButton>));
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

describe("DownloadButton", () => {
  it("shows the saved location and reveals it", async () => {
    downloadFromApi.mockResolvedValue({ name: "x (1).csv", path: "/home/me/Downloads/x (1).csv" });
    await act(async () => btn("Export")!.click());
    expect(host.textContent).toContain("Saved to /home/me/Downloads/x (1).csv");
    await act(async () => btn("Show in folder")!.click());
    expect(revealSaved).toHaveBeenCalledWith("/home/me/Downloads/x (1).csv");
  });

  it("has no reveal action in a browser", async () => {
    downloadFromApi.mockResolvedValue({ name: "x.csv" });
    await act(async () => btn("Export")!.click());
    expect(host.textContent).toContain("Saved as x.csv");
    expect(btn("Show in folder")).toBeUndefined();
  });

  it("shows the error text", async () => {
    downloadFromApi.mockRejectedValue(new Error("disk full"));
    await act(async () => btn("Export")!.click());
    expect(host.querySelector('[role="alert"]')?.textContent).toBe("disk full");
  });
});
