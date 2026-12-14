import { invoke } from "@tauri-apps/api/core";

/** Names the Rust side accepts. Mirrors the allow-list in src-tauri/src/secrets.rs. */
export const SECRET_NAMES = ["openalex_api_key", "ai_api_key", "core_api_key", "grants_api_key"] as const;
export type SecretName = (typeof SECRET_NAMES)[number];
export const MAX_SECRET_BYTES = 4096;

function checkName(name: string): asserts name is SecretName {
  if (!(SECRET_NAMES as readonly string[]).includes(name)) throw new Error("Unknown secret name");
}

function checkValue(value: string): void {
  if (value.length === 0) throw new Error("Secret value is empty");
  if (value.includes("\0")) throw new Error("Secret value contains a NUL byte");
  if (new TextEncoder().encode(value).length > MAX_SECRET_BYTES) throw new Error("Secret value is too large");
}

/** Store a secret in the OS keychain. Values are never logged. */
export async function setSecret(name: string, value: string): Promise<void> {
  checkName(name);
  checkValue(value);
  await invoke("secret_set", { name, value });
}

/** Whether a secret is stored. The UI never receives the value itself. */
export async function isSecretSet(name: string): Promise<boolean> {
  checkName(name);
  return await invoke<boolean>("secret_is_set", { name });
}

export async function deleteSecret(name: string): Promise<void> {
  checkName(name);
  await invoke("secret_delete", { name });
}
