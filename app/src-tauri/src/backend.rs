//! Sidecar lifecycle: spawn, ready-line handshake, shared state, shutdown.

use std::io::{BufRead, BufReader};
use std::path::Path;
use std::process::Command;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;

use serde::Serialize;
use tauri::{AppHandle, Manager};
use tauri_plugin_shell::process::{CommandChild, CommandEvent};
use tauri_plugin_shell::ShellExt;

use crate::ready::parse_ready_line;

/// Reply of the `backend_info` command. Deliberately not `Debug`: it carries the token.
#[derive(Serialize, Clone, PartialEq)]
#[serde(tag = "state", rename_all = "lowercase")]
pub enum BackendInfo {
    Starting,
    Ready { port: u16, token: String },
    Error { message: String },
}

enum ChildHandle {
    Sidecar(CommandChild),
    /// A plain child process: `uv run` from source (debug) or the embedded Windows Python.
    #[cfg(any(debug_assertions, windows))]
    Dev(std::process::Child),
}

pub struct BackendState {
    token: String,
    status: Mutex<BackendStatus>,
    child: Mutex<Option<ChildHandle>>,
    shutting_down: AtomicBool,
}

enum BackendStatus {
    Starting,
    Ready(u16),
    Failed(String),
}

impl BackendState {
    pub fn new(token: String) -> Self {
        Self {
            token,
            status: Mutex::new(BackendStatus::Starting),
            child: Mutex::new(None),
            shutting_down: AtomicBool::new(false),
        }
    }

    pub fn info(&self) -> BackendInfo {
        match &*lock(&self.status) {
            BackendStatus::Starting => BackendInfo::Starting,
            BackendStatus::Ready(port) => BackendInfo::Ready {
                port: *port,
                token: self.token.clone(),
            },
            BackendStatus::Failed(message) => BackendInfo::Error {
                message: message.clone(),
            },
        }
    }

    /// Handle one stdout line from the backend. Only the first valid ready line counts.
    fn on_stdout(&self, line: &str) {
        if let Some(port) = parse_ready_line(line) {
            let mut status = lock(&self.status);
            if matches!(*status, BackendStatus::Starting) {
                *status = BackendStatus::Ready(port);
                log::info!("backend ready on 127.0.0.1:{port}");
            }
        } else {
            log::debug!("backend stdout: {}", line.trim_end());
        }
    }

    fn on_terminated(&self, detail: String) {
        if self.shutting_down.load(Ordering::SeqCst) {
            return;
        }
        log::error!("backend terminated: {detail}");
        *lock(&self.status) = BackendStatus::Failed(format!("backend exited ({detail})"));
    }

    fn fail(&self, message: String) {
        log::error!("backend start failed: {message}");
        *lock(&self.status) = BackendStatus::Failed(message);
    }

    /// Kill the backend and its whole process tree. Safe to call more than once.
    pub fn shutdown(&self) {
        self.shutting_down.store(true, Ordering::SeqCst);
        let Some(handle) = lock(&self.child).take() else {
            return;
        };
        match handle {
            ChildHandle::Sidecar(child) => {
                kill_tree(child.pid());
                if let Err(e) = child.kill() {
                    log::warn!("killing sidecar failed: {e}");
                }
            }
            #[cfg(any(debug_assertions, windows))]
            ChildHandle::Dev(mut child) => {
                kill_tree(child.id());
                if let Err(e) = child.kill() {
                    log::warn!("killing dev backend failed: {e}");
                }
                let _ = child.wait();
            }
        }
    }
}

fn lock<T>(m: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
}

/// Start the backend and wire its output into the managed `BackendState`.
pub fn start(app: &AppHandle) {
    let state = app.state::<BackendState>();
    let data_dir = match app
        .path()
        .app_data_dir()
        .map_err(|e| e.to_string())
        .and_then(|dir| {
            std::fs::create_dir_all(&dir)
                .map(|_| dir)
                .map_err(|e| e.to_string())
        }) {
        Ok(dir) => dir,
        Err(e) => return state.fail(format!("cannot prepare data dir: {e}")),
    };

    #[cfg(debug_assertions)]
    if std::env::var("MRSCHOLAR_BACKEND_DEV").as_deref() == Ok("1") {
        return match spawn_dev(app, &data_dir, &state.token) {
            Ok(handle) => *lock(&state.child) = Some(handle),
            Err(e) => state.fail(e),
        };
    }

    // Windows release: the cross-built app ships an embeddable Python instead of a sidecar.
    #[cfg(all(windows, not(debug_assertions)))]
    if let Some(python) = embedded_python(app) {
        return match spawn_embedded(app, &python, &data_dir, &state.token) {
            Ok(handle) => *lock(&state.child) = Some(handle),
            Err(e) => state.fail(e),
        };
    }

    match spawn_sidecar(app, &data_dir, &state.token) {
        Ok(handle) => *lock(&state.child) = Some(handle),
        Err(e) => state.fail(e),
    }
}

/// Stored secrets forwarded to the backend child: (secret name, environment variable).
const KEY_ENV: [(&str, &str); 4] = [
    ("openalex_api_key", "MRSCHOLAR_OPENALEX_API_KEY"),
    ("core_api_key", "MRSCHOLAR_CORE_API_KEY"),
    ("grants_api_key", "MRSCHOLAR_GRANTS_API_KEY"),
    ("ai_api_key", "MRSCHOLAR_AI_API_KEY"),
];

/// Environment for the backend child. Each API key is included only when one is stored and non-blank.
fn child_env(token: &str, lookup: impl Fn(&str) -> Option<String>) -> Vec<(&'static str, String)> {
    let mut env = vec![("MRSCHOLAR_TOKEN", token.to_string())];
    for (name, var) in KEY_ENV {
        if let Some(key) = lookup(name).filter(|k| !k.trim().is_empty()) {
            env.push((var, key.trim().to_string()));
        }
    }
    env
}

/// Read a stored key (Rust only). Failures are logged with the name only, never a value.
fn stored_key(name: &str) -> Option<String> {
    match crate::secrets::read_secret(name) {
        Ok(v) => v,
        Err(e) => {
            log::warn!("{name} not available: {e}");
            None
        }
    }
}

fn spawn_sidecar(app: &AppHandle, data_dir: &Path, token: &str) -> Result<ChildHandle, String> {
    let mut cmd = app
        .shell()
        .sidecar("mrscholar-backend")
        .map_err(|e| format!("sidecar not found: {e}"))?
        .args(["--data-dir", &data_dir.to_string_lossy()]);
    for (k, v) in child_env(token, stored_key) {
        cmd = cmd.env(k, v);
    }
    let (mut rx, child) = cmd
        .spawn()
        .map_err(|e| format!("cannot spawn sidecar: {e}"))?;

    let handle = app.clone();
    tauri::async_runtime::spawn(async move {
        let state = handle.state::<BackendState>();
        while let Some(event) = rx.recv().await {
            match event {
                CommandEvent::Stdout(bytes) => {
                    for line in String::from_utf8_lossy(&bytes).lines() {
                        state.on_stdout(line);
                    }
                }
                CommandEvent::Stderr(bytes) => {
                    log::info!("backend: {}", String::from_utf8_lossy(&bytes).trim_end());
                }
                CommandEvent::Error(e) => log::error!("backend stream error: {e}"),
                CommandEvent::Terminated(p) => {
                    state.on_terminated(format!("code {:?}, signal {:?}", p.code, p.signal));
                    break;
                }
                _ => {}
            }
        }
    });
    Ok(ChildHandle::Sidecar(child))
}

/// Debug-only: run the backend from source via `uv run python -m mrscholar_backend`.
#[cfg(debug_assertions)]
fn spawn_dev(app: &AppHandle, data_dir: &Path, token: &str) -> Result<ChildHandle, String> {
    use std::process::Stdio;

    let backend_dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../backend");
    let mut child = Command::new("uv");
    child
        .args(["run", "python", "-m", "mrscholar_backend", "--data-dir"])
        .arg(data_dir)
        .current_dir(backend_dir)
        .envs(child_env(token, stored_key));
    let mut child = child
        .stdin(Stdio::piped()) // kept open in `child`; closing it stops the backend
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("cannot run `uv` in backend/: {e}"))?;
    log::info!("backend started from source (MRSCHOLAR_BACKEND_DEV=1)");

    pump_output(app, &mut child);
    Ok(ChildHandle::Dev(child))
}

/// Forward a piped child's stdout (ready line, termination) and stderr (log) to the app state.
#[cfg(any(debug_assertions, windows))]
fn pump_output(app: &AppHandle, child: &mut std::process::Child) {
    if let Some(stdout) = child.stdout.take() {
        let handle = app.clone();
        std::thread::spawn(move || {
            let state = handle.state::<BackendState>();
            for line in BufReader::new(stdout).lines().map_while(Result::ok) {
                state.on_stdout(&line);
            }
            state.on_terminated("stdout closed".into());
        });
    }
    if let Some(stderr) = child.stderr.take() {
        std::thread::spawn(move || {
            for line in BufReader::new(stderr).lines().map_while(Result::ok) {
                log::info!("backend: {line}");
            }
        });
    }
}

/// `<resource_dir>/pyruntime/python.exe` when the Windows runtime is bundled.
#[cfg(all(windows, not(debug_assertions)))]
fn embedded_python(app: &AppHandle) -> Option<std::path::PathBuf> {
    let python = app
        .path()
        .resource_dir()
        .ok()?
        .join("pyruntime")
        .join("python.exe");
    python.is_file().then_some(python)
}

/// Where the embedded runtime keeps built-in content and the university seed, as env vars.
#[cfg(any(windows, test))]
fn runtime_env(root: &Path) -> Vec<(&'static str, std::ffi::OsString)> {
    vec![
        ("MRSCHOLAR_CONTENT_DIR", root.join("content").into()),
        ("MRSCHOLAR_SEED_DIR", root.join("data").join("seed").into()),
    ]
}

/// Windows release: run the bundled embeddable Python (`python.exe -I -m mrscholar_backend`).
#[cfg(all(windows, not(debug_assertions)))]
fn spawn_embedded(
    app: &AppHandle,
    python: &Path,
    data_dir: &Path,
    token: &str,
) -> Result<ChildHandle, String> {
    use std::os::windows::process::CommandExt;
    use std::process::Stdio;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;

    let root = python.parent().ok_or("bad runtime path")?;
    let mut cmd = Command::new(python);
    cmd.args(["-I", "-m", "mrscholar_backend", "--data-dir"])
        .arg(data_dir)
        .current_dir(root)
        .envs(child_env(token, stored_key))
        .envs(runtime_env(root))
        .creation_flags(CREATE_NO_WINDOW);
    let mut child = cmd
        .stdin(Stdio::piped()) // kept open in `child`; closing it stops the backend
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("cannot start bundled Python: {e}"))?;
    pump_output(app, &mut child);
    Ok(ChildHandle::Dev(child))
}

/// Kill every descendant of `pid` (PyInstaller onefile bootloader spawns a child).
/// The process `pid` itself is killed by the caller.
#[cfg(unix)]
fn kill_tree(pid: u32) {
    fn children(pid: u32) -> Vec<u32> {
        Command::new("pgrep")
            .args(["-P", &pid.to_string()])
            .output()
            .map(|o| {
                String::from_utf8_lossy(&o.stdout)
                    .lines()
                    .filter_map(|l| l.trim().parse().ok())
                    .collect()
            })
            .unwrap_or_default()
    }
    fn descendants(pid: u32, out: &mut Vec<u32>) {
        for c in children(pid) {
            descendants(c, out);
            out.push(c);
        }
    }
    let mut all = Vec::new();
    descendants(pid, &mut all);
    for p in all {
        let _ = Command::new("kill")
            .args(["-KILL", &p.to_string()])
            .status();
    }
}

#[cfg(windows)]
fn kill_tree(pid: u32) {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    let _ = Command::new("taskkill")
        .args(["/F", "/T", "/PID", &pid.to_string()])
        .creation_flags(CREATE_NO_WINDOW)
        .status();
}

#[cfg(test)]
mod tests {
    #[test]
    fn runtime_env_points_into_runtime_root() {
        let env = super::runtime_env(std::path::Path::new("rt"));
        assert_eq!(env[0].0, "MRSCHOLAR_CONTENT_DIR");
        assert!(std::path::Path::new(&env[0].1).ends_with("content"));
        assert!(std::path::Path::new(&env[1].1).ends_with("data/seed"));
    }

    use super::*;

    #[test]
    fn key_env_absent_without_key() {
        for key in [None, Some(String::new()), Some("  ".to_string())] {
            let env = child_env("tok", |_| key.clone());
            assert_eq!(env, vec![("MRSCHOLAR_TOKEN", "tok".to_string())]);
        }
    }

    #[test]
    fn key_env_present_with_keys() {
        let env = child_env("tok", |n| match n {
            "openalex_api_key" => Some(" k123 ".into()),
            "core_api_key" => Some("c1".into()),
            "grants_api_key" => Some("g1".into()),
            "ai_api_key" => Some("a1".into()),
            _ => None,
        });
        assert!(env.contains(&("MRSCHOLAR_OPENALEX_API_KEY", "k123".to_string())));
        assert!(env.contains(&("MRSCHOLAR_CORE_API_KEY", "c1".to_string())));
        assert!(env.contains(&("MRSCHOLAR_GRANTS_API_KEY", "g1".to_string())));
        assert!(env.contains(&("MRSCHOLAR_AI_API_KEY", "a1".to_string())));
        assert_eq!(env.len(), 5);
    }

    #[test]
    fn key_env_only_stored_keys() {
        let env = child_env("tok", |n| (n == "core_api_key").then(|| "c1".to_string()));
        assert_eq!(env.len(), 2);
        assert!(env.contains(&("MRSCHOLAR_CORE_API_KEY", "c1".to_string())));
    }

    #[test]
    fn state_transitions_and_first_ready_wins() {
        let s = BackendState::new("tok".into());
        assert!(s.info() == BackendInfo::Starting);
        s.on_stdout("some banner");
        s.on_stdout(r#"{"event":"ready"}"#);
        assert!(s.info() == BackendInfo::Starting);
        s.on_stdout(r#"{"event":"ready","port":4000}"#);
        s.on_stdout(r#"{"event":"ready","port":5000}"#);
        assert!(
            s.info()
                == BackendInfo::Ready {
                    port: 4000,
                    token: "tok".into()
                }
        );
    }

    #[test]
    fn termination_is_an_error_unless_shutting_down() {
        let s = BackendState::new("t".into());
        s.on_terminated("code 1".into());
        assert!(matches!(s.info(), BackendInfo::Error { .. }));

        let s = BackendState::new("t".into());
        s.shutdown();
        s.on_terminated("code 0".into());
        assert!(s.info() == BackendInfo::Starting);
    }
}
