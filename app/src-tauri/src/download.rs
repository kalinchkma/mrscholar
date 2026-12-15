//! Saves files the UI downloads into the user's Downloads folder.
//!
//! The webview cannot do this itself (WKWebView and WebView2 ignore `<a download>` on blob URLs),
//! so the UI hands the bytes to `save_download`. The file name is untrusted and is sanitised here.

use std::{
    fs::OpenOptions,
    io::Write,
    path::{Path, PathBuf},
};
use tauri::Manager;

/// Largest accepted file in bytes.
const MAX_BYTES: usize = 50 * 1024 * 1024;
const MAX_NAME_CHARS: usize = 120;
/// Highest " (n)" suffix tried before giving up.
const MAX_COPIES: u32 = 999;
/// Only the file types the app exports, so a hijacked webview cannot drop a script or installer.
const ALLOWED_EXT: [&str; 10] = [
    "csv", "ics", "zip", "bib", "ris", "pdf", "md", "html", "json", "txt",
];
const RESERVED: [&str; 22] = [
    "CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8",
    "COM9", "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
];

/// Reduce an untrusted name to a harmless base name: no path, only `[A-Za-z0-9._ ()-]`,
/// no leading dot, at most 120 chars, never empty, no Windows reserved device name.
pub fn sanitize_filename(name: &str) -> String {
    let base = name.rsplit(['/', '\\']).next().unwrap_or("");
    let cleaned: String = base
        .chars()
        .map(|c| {
            if c.is_ascii_alphanumeric() || matches!(c, '.' | '_' | ' ' | '(' | ')' | '-') {
                c
            } else {
                '_'
            }
        })
        .collect();
    // Windows drops trailing dots and spaces, so remove them up front.
    let trimmed = cleaned
        .trim_start_matches('.')
        .trim_end_matches(['.', ' '])
        .trim_start();
    let mut out: String = trimmed.chars().take(MAX_NAME_CHARS).collect();
    out = out.trim_end_matches(['.', ' ']).to_string();
    if out.is_empty() {
        return "download".into();
    }
    let (stem, rest) = match out.find('.') {
        Some(i) => out.split_at(i),
        None => (out.as_str(), ""),
    };
    if RESERVED.contains(&stem.trim_end().to_ascii_uppercase().as_str()) {
        out = format!("{stem}_{rest}");
    }
    out
}

/// `name` with " (n)" inserted before the extension.
fn numbered(name: &str, n: u32) -> String {
    match name.rfind('.') {
        Some(i) if i > 0 => format!("{} ({n}){}", &name[..i], &name[i..]),
        _ => format!("{name} ({n})"),
    }
}

/// First of `name`, `name (1)` ... `name (999)` for which `taken` is false.
pub fn unique_name(name: &str, taken: impl Fn(&str) -> bool) -> Option<String> {
    if !taken(name) {
        return Some(name.to_string());
    }
    (1..=MAX_COPIES)
        .map(|n| numbered(name, n))
        .find(|candidate| !taken(candidate))
}

/// Reject names whose extension is not one the app exports.
fn check_extension(name: &str) -> Result<(), String> {
    let ext = name.rsplit_once('.').map(|(_, e)| e.to_ascii_lowercase());
    match ext {
        Some(e) if ALLOWED_EXT.contains(&e.as_str()) => Ok(()),
        _ => Err("this file type cannot be saved".into()),
    }
}

fn check_size(len: usize) -> Result<(), String> {
    if len > MAX_BYTES {
        Err("file is larger than 50 MB".into())
    } else {
        Ok(())
    }
}

/// Write `bytes` to a new file in `dir`, never overwriting an existing one. Returns its path.
fn write_unique(dir: &Path, filename: &str, bytes: &[u8]) -> Result<PathBuf, String> {
    check_size(bytes.len())?;
    let name = sanitize_filename(filename);
    check_extension(&name)?;
    let mut candidate = unique_name(&name, |n| dir.join(n).exists())
        .ok_or_else(|| "too many files with this name".to_string())?;
    // create_new closes the gap between the existence check and the write; retry on a race.
    for _ in 0..5 {
        let path = dir.join(&candidate);
        match OpenOptions::new().write(true).create_new(true).open(&path) {
            Ok(mut file) => {
                if let Err(e) = file.write_all(bytes) {
                    drop(file);
                    // Do not leave a partial file behind.
                    let _ = std::fs::remove_file(&path);
                    return Err(format!("cannot write file: {e}"));
                }
                return Ok(path);
            }
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {
                candidate = unique_name(&name, |n| dir.join(n).exists())
                    .ok_or_else(|| "too many files with this name".to_string())?;
            }
            Err(e) => return Err(format!("cannot create file: {e}")),
        }
    }
    Err("cannot create a unique file".into())
}

/// Save a downloaded file into Downloads (else Documents, else home). Returns the full path.
#[tauri::command]
pub fn save_download(
    app: tauri::AppHandle,
    filename: String,
    bytes: Vec<u8>,
) -> Result<String, String> {
    check_size(bytes.len())?;
    let paths = app.path();
    let dir = paths
        .download_dir()
        .or_else(|_| paths.document_dir())
        .or_else(|_| paths.home_dir())
        .map_err(|_| "no folder to save into".to_string())?;
    std::fs::create_dir_all(&dir).map_err(|e| format!("cannot open the folder: {e}"))?;
    write_unique(&dir, &filename, &bytes).map(|p| p.to_string_lossy().into_owned())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keeps_a_normal_name() {
        assert_eq!(sanitize_filename("My file (2).csv"), "My file (2).csv");
    }

    #[test]
    fn strips_path_traversal_and_absolute_paths() {
        assert_eq!(sanitize_filename("../../etc/passwd"), "passwd");
        assert_eq!(sanitize_filename("/etc/passwd"), "passwd");
        assert_eq!(sanitize_filename("C:\\Windows\\evil.exe"), "evil.exe");
        assert_eq!(sanitize_filename(".."), "download");
        assert_eq!(sanitize_filename("a/.."), "download");
        assert_eq!(sanitize_filename(""), "download");
    }

    #[test]
    fn replaces_bad_chars_nul_and_leading_dots() {
        assert_eq!(sanitize_filename("a\0b:c*.txt"), "a_b_c_.txt");
        assert_eq!(sanitize_filename(".bashrc"), "bashrc");
        assert_eq!(sanitize_filename("na\u{202e}me.txt"), "na_me.txt");
        assert_eq!(sanitize_filename("name. . "), "name");
    }

    #[test]
    fn suffixes_windows_reserved_names() {
        assert_eq!(sanitize_filename("CON"), "CON_");
        assert_eq!(sanitize_filename("nul.txt"), "nul_.txt");
        assert_eq!(sanitize_filename("Com1.tar.gz"), "Com1_.tar.gz");
        assert_eq!(sanitize_filename("console.txt"), "console.txt");
    }

    #[test]
    fn caps_length() {
        assert_eq!(sanitize_filename(&"a".repeat(500)).chars().count(), 120);
    }

    #[test]
    fn unique_name_adds_counter_before_extension() {
        let taken = ["a.csv", "a (1).csv"];
        assert_eq!(
            unique_name("b.csv", |n| taken.contains(&n)).unwrap(),
            "b.csv"
        );
        assert_eq!(
            unique_name("a.csv", |n| taken.contains(&n)).unwrap(),
            "a (2).csv"
        );
        assert_eq!(unique_name("a", |n| n == "a").unwrap(), "a (1)");
    }

    #[test]
    fn unique_name_gives_up_after_999() {
        assert_eq!(
            unique_name("a.txt", |n| n != "a (999).txt").unwrap(),
            "a (999).txt"
        );
        assert!(unique_name("a.txt", |_| true).is_none());
    }

    #[test]
    fn rejects_executable_and_unknown_types() {
        for name in [
            "invoice.bat",
            "a.cmd",
            "a.ps1",
            "a.vbs",
            "a.js",
            "a.hta",
            "a.scr",
            "a.lnk",
            "a.msi",
            "a.jar",
            "a.desktop",
            "a.command",
            "a.scpt",
            "a.exe",
            "a.app",
            "a.sh",
            "noext",
            "report.pdf.exe",
        ] {
            assert!(
                check_extension(&sanitize_filename(name)).is_err(),
                "{name} must be rejected"
            );
        }
        for name in [
            "x.csv",
            "X.PDF",
            "deadlines.ics",
            "lib.bib",
            "lib.ris",
            "b.zip",
            "d.md",
            "d.html",
        ] {
            assert!(
                check_extension(&sanitize_filename(name)).is_ok(),
                "{name} must be allowed"
            );
        }
        let dir = std::env::temp_dir().join(format!("mrscholar-ext-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        assert!(write_unique(&dir, "evil.bat", b"x").is_err());
        assert!(!dir.join("evil.bat").exists());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn rejects_oversize() {
        assert!(check_size(MAX_BYTES).is_ok());
        assert!(check_size(MAX_BYTES + 1).is_err());
    }

    #[test]
    fn writes_without_overwriting() {
        let dir = std::env::temp_dir().join(format!("mrscholar-dl-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let first = write_unique(&dir, "../x.txt", b"one").unwrap();
        let second = write_unique(&dir, "x.txt", b"two").unwrap();
        assert_eq!(first, dir.join("x.txt"));
        assert_eq!(second, dir.join("x (1).txt"));
        assert_eq!(std::fs::read(&first).unwrap(), b"one");
        assert_eq!(std::fs::read(&second).unwrap(), b"two");
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
