import { apiFetch } from "./api";
import { downloadFromApi, type SavedDownload } from "./download";
import { jsonInit } from "./hooks";

export const MAX_QUESTION = 4000;
export const MAX_TURN = 4000;
export const MAX_HISTORY = 20;
export const MAX_SOP = 20000;
export const SECRET_NAME = "ai_api_key";

export interface AdvisorProvider { id: string; label: string; default_model: string; base_url: string; needs_key: boolean }
export interface AdvisorSettings { provider: string | null; model: string; base_url: string; has_key: boolean }
export interface AdvisorTurn { role: "user" | "assistant"; content: string }

/** 400 from /advisor/ask etc.: no provider set up yet. */
export class NotConfiguredError extends Error {
  constructor() {
    super("The AI Advisor is not set up yet.");
    this.name = "NotConfiguredError";
  }
}

/** Error with a message that is safe to show to the user. */
export class AdvisorError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "AdvisorError";
    this.status = status;
  }
}

async function detailOf(res: Response): Promise<string | null> {
  try {
    const body = (await res.json()) as { detail?: unknown };
    return typeof body.detail === "string" ? body.detail.slice(0, 500) : null;
  } catch {
    return null;
  }
}

async function call<T>(path: string, init: RequestInit = {}, configGate = true): Promise<T> {
  const res = await apiFetch(path, init);
  if (res.ok) return (await res.json()) as T;
  if (res.status === 400 && configGate) throw new NotConfiguredError();
  const detail = await detailOf(res);
  if (res.status === 502) throw new AdvisorError(502, detail ?? "The AI provider did not answer. Try again in a moment.");
  throw new AdvisorError(res.status, detail ?? `Request failed (HTTP ${res.status}).`);
}

export const getProviders = () => call<AdvisorProvider[]>("/advisor/providers");
export const getSettings = () => call<AdvisorSettings>("/advisor/settings");

export function saveSettings(s: { provider: string; model?: string; base_url?: string }): Promise<AdvisorSettings> {
  const body: Record<string, string> = { provider: s.provider };
  if (s.model?.trim()) body.model = s.model.trim();
  if (s.base_url?.trim()) body.base_url = s.base_url.trim();
  return call<AdvisorSettings>("/advisor/settings", jsonInit("PUT", body), false);
}

export interface LocalModels { models: string[]; reachable: boolean }
export const getLocalModels = (provider: "ollama" | "custom") =>
  call<LocalModels>(`/advisor/local-models?provider=${provider}`, {}, false);

export const testConnection = () => call<{ ok: boolean; message: string }>("/advisor/test", { method: "POST" }, false);

/** Last 20 turns, each cut to the server limit. */
export function trimHistory(turns: AdvisorTurn[]): AdvisorTurn[] {
  return turns.slice(-MAX_HISTORY).map((t) => ({ role: t.role, content: t.content.slice(0, MAX_TURN) }));
}

export type GapWhere = "profile" | "sources" | "research";
export interface ReadinessGap { key: string; label: string; why: string; where: GapWhere }
export interface Readiness { score: number; gaps: ReadinessGap[] }

const WHERES: string[] = ["profile", "sources", "research"];

/** Defensive parse: the server field is optional and older responses do not have it. */
export function parseReadiness(x: unknown): Readiness | undefined {
  const r = x as Readiness | null | undefined;
  if (!r || typeof r !== "object" || typeof r.score !== "number" || !Array.isArray(r.gaps)) return undefined;
  const gaps = r.gaps.filter((g) => !!g && typeof g.key === "string" && typeof g.label === "string" && typeof g.why === "string" && WHERES.includes(g.where));
  return { score: Math.max(0, Math.min(100, Math.round(r.score))), gaps };
}

export const getReadiness = () => call<Readiness>("/advisor/readiness", {}, false);

export type SourceKind = "opportunity" | "professor" | "paper";
export interface Source { kind: SourceKind; id: number; title: string; subtitle: string | null; url: string | null }
export type DocumentKind = "strategy" | "sop";
export interface AdvisorDocument {
  id: number;
  kind: DocumentKind;
  title: string;
  body_md: string;
  sources: Source[];
  readiness?: Readiness | null;
  opportunity_id: number | null;
  created_at: string;
  updated_at: string;
}
export type ExportFormat = "pdf" | "md" | "html";
export type SopTone = "formal" | "warm" | "concise";
export const MAX_NOTES = 2000;
export const MAX_DOC_BODY = 60000;
export const SOP_WORDS_MIN = 250;
export const SOP_WORDS_MAX = 1500;
export const SOP_WORDS_DEFAULT = 800;

export interface AskResult { answer: string; sources: Source[]; readiness?: Readiness }

export async function ask(question: string, history: AdvisorTurn[]): Promise<AskResult> {
  const body = { question: question.slice(0, MAX_QUESTION), history: trimHistory(history) };
  const out = await call<Partial<AskResult>>("/advisor/ask", jsonInit("POST", body));
  const readiness = parseReadiness((out as { readiness?: unknown }).readiness);
  return { answer: out.answer ?? "", sources: Array.isArray(out.sources) ? out.sources : [], ...(readiness ? { readiness } : {}) };
}

export function strategy(notes = ""): Promise<AdvisorDocument> {
  const n = notes.trim().slice(0, MAX_NOTES);
  return call<AdvisorDocument>("/advisor/strategy", jsonInit("POST", n ? { notes: n } : {}));
}

export interface SopDraftInput {
  opportunity_id?: number;
  professor_id?: number;
  university_id?: number;
  words?: number;
  tone?: SopTone;
  notes?: string;
}

export function sopDraft(input: SopDraftInput): Promise<AdvisorDocument> {
  const body: Record<string, unknown> = {
    words: Math.min(SOP_WORDS_MAX, Math.max(SOP_WORDS_MIN, Math.round(input.words ?? SOP_WORDS_DEFAULT))),
    tone: input.tone ?? "formal",
  };
  for (const k of ["opportunity_id", "professor_id", "university_id"] as const) if (input[k] !== undefined) body[k] = input[k];
  const notes = input.notes?.trim().slice(0, MAX_NOTES);
  if (notes) body.notes = notes;
  return call<AdvisorDocument>("/advisor/sop-draft", jsonInit("POST", body));
}

export async function sopReview(text: string): Promise<string> {
  return (await call<{ feedback: string }>("/advisor/sop-review", jsonInit("POST", { text: text.slice(0, MAX_SOP) }))).feedback;
}

export const listDocuments = (kind: DocumentKind) => call<AdvisorDocument[]>(`/advisor/documents?kind=${kind}`, {}, false);
export const getDocument = (id: number) => call<AdvisorDocument>(`/advisor/documents/${id}`, {}, false);
export const updateDocument = (id: number, patch: { title?: string; body_md?: string }) =>
  call<AdvisorDocument>(`/advisor/documents/${id}`, jsonInit("PATCH", { ...patch, ...(patch.body_md !== undefined ? { body_md: patch.body_md.slice(0, MAX_DOC_BODY) } : {}) }), false);

export async function deleteDocument(id: number): Promise<void> {
  const res = await apiFetch(`/advisor/documents/${id}`, { method: "DELETE" });
  if (!res.ok && res.status !== 404) throw new AdvisorError(res.status, (await detailOf(res)) ?? `Request failed (HTTP ${res.status}).`);
}

/** Download a saved document as pdf, md or html. Returns the saved file name. */
export function exportDocument(id: number, format: ExportFormat): Promise<SavedDownload> {
  return downloadFromApi(`/advisor/documents/${id}/export?format=${format}`, `document-${id}.${format}`);
}
