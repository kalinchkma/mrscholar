//! OS keychain access behind narrow Tauri commands. Values are never logged.

const SERVICE: &str = "mrscholar";
/// Secrets the UI may store. Anything else is rejected.
const ALLOWED_NAMES: [&str; 4] = [
    "openalex_api_key",
    "ai_api_key",
    "core_api_key",
    "grants_api_key",
];
/// Largest accepted secret value in bytes.
const MAX_VALUE_BYTES: usize = 4096;

fn validate_name(name: &str) -> Result<(), String> {
    if ALLOWED_NAMES.contains(&name) {
        Ok(())
    } else {
        Err("unknown secret name".into())
    }
}

fn validate_value(value: &str) -> Result<(), String> {
    if value.is_empty() {
        Err("secret value is empty".into())
    } else if value.len() > MAX_VALUE_BYTES {
        Err("secret value is too large".into())
    } else if value.contains('\0') {
        Err("secret value contains a NUL byte".into())
    } else {
        Ok(())
    }
}

fn entry(name: &str) -> Result<keyring::Entry, String> {
    validate_name(name)?;
    keyring::Entry::new(SERVICE, name).map_err(|e| format!("keychain unavailable: {e}"))
}

#[tauri::command]
pub fn secret_set(name: String, value: String) -> Result<(), String> {
    validate_value(&value)?;
    entry(&name)?
        .set_password(&value)
        .map_err(|e| format!("could not save secret: {e}"))
}

/// Read a secret for Rust-side use only. Deliberately not a Tauri command: the webview never receives values.
pub fn read_secret(name: &str) -> Result<Option<String>, String> {
    match entry(name)?.get_password() {
        Ok(v) => Ok(Some(v)),
        Err(keyring::Error::NoEntry) => Ok(None),
        Err(e) => Err(format!("could not read secret: {e}")),
    }
}

/// Whether a secret is stored. The value itself is never returned to the UI.
#[tauri::command]
pub fn secret_is_set(name: String) -> Result<bool, String> {
    Ok(read_secret(&name)?.is_some())
}

#[tauri::command]
pub fn secret_delete(name: String) -> Result<(), String> {
    match entry(&name)?.delete_credential() {
        Ok(()) | Err(keyring::Error::NoEntry) => Ok(()),
        Err(e) => Err(format!("could not delete secret: {e}")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_known_names() {
        assert!(validate_name("openalex_api_key").is_ok());
        assert!(validate_name("ai_api_key").is_ok());
        assert!(validate_name("core_api_key").is_ok());
        assert!(validate_name("grants_api_key").is_ok());
        assert_eq!(ALLOWED_NAMES.len(), 4);
    }

    #[test]
    fn rejects_unknown_empty_and_nul_names() {
        for n in [
            "",
            "other",
            "AI_API_KEY",
            "ai_api_key ",
            "ai_api_key\0",
            "\0",
            "../ai_api_key",
        ] {
            assert!(validate_name(n).is_err(), "{n:?}");
        }
    }

    #[test]
    fn value_limits() {
        assert!(validate_value("sk-abc").is_ok());
        assert!(validate_value(&"a".repeat(MAX_VALUE_BYTES)).is_ok());
        assert!(validate_value(&"a".repeat(MAX_VALUE_BYTES + 1)).is_err());
        assert!(validate_value("").is_err());
        assert!(validate_value("a\0b").is_err());
    }

    #[test]
    fn value_cap_counts_bytes_not_chars() {
        assert!(validate_value(&"é".repeat(MAX_VALUE_BYTES / 2 + 1)).is_err());
    }

    #[test]
    fn commands_reject_bad_names_before_touching_keychain() {
        assert!(secret_set("nope".into(), "v".into()).is_err());
        assert!(secret_is_set("".into()).is_err());
        assert!(secret_delete("a\0".into()).is_err());
    }
}
