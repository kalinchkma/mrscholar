import { apiFetch } from "./api";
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

export async function ask(question: string, history: AdvisorTurn[]): Promise<string> {
  const body = { question: question.slice(0, MAX_QUESTION), history: trimHistory(history) };
  return (await call<{ answer: string }>("/advisor/ask", jsonInit("POST", body))).answer;
}

export async function strategy(): Promise<string> {
  return (await call<{ answer: string }>("/advisor/strategy", { method: "POST" })).answer;
}

export async function sopReview(text: string): Promise<string> {
  return (await call<{ feedback: string }>("/advisor/sop-review", jsonInit("POST", { text: text.slice(0, MAX_SOP) }))).feedback;
}
