import { invoke } from "@tauri-apps/api/core";

export interface Health {
  status: string;
  version: string;
  db: string;
}

type BackendInfoReply =
  | { state: "starting" }
  | { state: "ready"; port: number; token: string }
  | { state: "error"; message: string };

export class BackendNotReadyError extends Error {
  constructor(message = "Backend is still starting") {
    super(message);
    this.name = "BackendNotReadyError";
  }
}

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

interface Connection {
  base: string;
  token: string;
}

let cached: Connection | null = null;

/** Forget the cached port and token (for tests and after a backend restart). */
export function resetConnection(): void {
  cached = null;
}

async function connection(): Promise<Connection> {
  if (cached) return cached;
  const info = await invoke<BackendInfoReply>("backend_info");
  if (info.state === "starting") throw new BackendNotReadyError();
  if (info.state === "error") throw new Error(`Backend failed: ${info.message}`);
  cached = { base: `http://127.0.0.1:${info.port}`, token: info.token };
  return cached;
}

/** Authenticated request to the local backend. Path must start with "/". */
export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const { base, token } = await connection();
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${token}`);
  return fetch(`${base}${path}`, { ...init, headers });
}

export async function apiJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await apiFetch(path, init);
  if (!res.ok) throw new ApiError(res.status, `${path} returned HTTP ${res.status}`);
  return (await res.json()) as T;
}

export const getHealth = (): Promise<Health> => apiJson<Health>("/health");
