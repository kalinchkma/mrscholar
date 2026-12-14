import { useEffect, useRef, useState } from "react";
import { apiFetch, apiJson, ApiError } from "../../lib/api";
import { formatBytes, pdfErrorMessage } from "../../lib/researchExtras";
import type { PdfInfo } from "../../lib/types-research";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { Badge, Button } from "../../components/ui";
import { InlineError } from "../parts";

/** Get, view and delete the stored PDF of a library paper. The view is fetched with the token and shown from an object URL. */
export function PdfControl({ paperId, hasPdf, size, onChanged }: { paperId: number; hasPdf: boolean; size?: number | null; onChanged: () => void }) {
  const [busy, setBusy] = useState<"" | "get" | "view" | "delete">("");
  const [error, setError] = useState("");
  const [url, setUrl] = useState<string | null>(null);
  const urlRef = useRef<string | null>(null);
  const base = `/library/papers/${paperId}/pdf`;

  const close = () => {
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    urlRef.current = null;
    setUrl(null);
  };
  useEffect(() => () => {
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
  }, []);

  async function get() {
    setBusy("get");
    setError("");
    try {
      await apiJson<PdfInfo>(`${base}/download`, { method: "POST" });
      onChanged();
    } catch (e) {
      setError(pdfErrorMessage(e));
    } finally {
      setBusy("");
    }
  }
  async function view() {
    setBusy("view");
    setError("");
    try {
      const res = await apiFetch(base);
      if (!res.ok) throw new ApiError(res.status, `HTTP ${res.status}`);
      const next = URL.createObjectURL(await res.blob());
      if (urlRef.current) URL.revokeObjectURL(urlRef.current);
      urlRef.current = next;
      setUrl(next);
    } catch (e) {
      setError(pdfErrorMessage(e));
    } finally {
      setBusy("");
    }
  }
  async function remove() {
    setBusy("delete");
    setError("");
    try {
      const res = await apiFetch(base, { method: "DELETE" });
      if (!res.ok) throw new ApiError(res.status, `HTTP ${res.status}`);
      close();
      onChanged();
    } catch (e) {
      setError(pdfErrorMessage(e));
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="mt-3 flex flex-col gap-2" role="group" aria-label="PDF">
      <div className="flex flex-wrap items-center gap-2">
        {hasPdf ? (
          <>
            <Badge tone="good">PDF saved{size ? ` (${formatBytes(size)})` : ""}</Badge>
            <Button disabled={busy !== ""} onClick={() => void view()}>{busy === "view" ? "Opening..." : url ? "Reload" : "View PDF"}</Button>
            {url && <Button onClick={close}>Close viewer</Button>}
            <ConfirmDialog
              trigger={<Button variant="danger" disabled={busy !== ""}>{busy === "delete" ? "Deleting..." : "Delete PDF"}</Button>}
              title="Delete the saved PDF?"
              description="The PDF file is removed from this computer. The paper stays in your library."
              confirmLabel="Delete PDF"
              onConfirm={() => void remove()}
            />
          </>
        ) : (
          <Button disabled={busy !== ""} aria-busy={busy === "get"} onClick={() => void get()}>{busy === "get" ? "Downloading PDF..." : "Get PDF"}</Button>
        )}
      </div>
      {error && <InlineError>{error}</InlineError>}
      {url && <iframe title="PDF viewer" src={url} className="h-[70vh] w-full rounded-lg border border-line bg-surface-2" />}
    </div>
  );
}
