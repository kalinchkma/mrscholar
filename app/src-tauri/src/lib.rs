mod backend;
mod ready;
mod secrets;
mod token;
mod tray;

use backend::{BackendInfo, BackendState};
use tauri::{Manager, RunEvent};

/// Port and token of the running backend, or its starting/error state.
#[tauri::command]
fn backend_info(state: tauri::State<'_, BackendState>) -> BackendInfo {
    state.info()
}

pub fn run() {
    let token = token::generate_token().expect("cannot generate auth token");

    let app = tauri::Builder::default()
        .plugin(tauri_plugin_log::Builder::new().build())
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_notification::init())
        .manage(BackendState::new(token))
        .setup(|app| {
            backend::start(app.handle());
            tray::setup(app.handle())?;
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            backend_info,
            secrets::secret_set,
            secrets::secret_is_set,
            secrets::secret_delete
        ])
        .on_window_event(|window, event| {
            // Closing the main window hides it; the app keeps running in the tray.
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                if window.label() == "main" {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building MrScholar");

    app.run(|handle, event| {
        if matches!(event, RunEvent::ExitRequested { .. } | RunEvent::Exit) {
            handle.state::<BackendState>().shutdown();
        }
    });
}
