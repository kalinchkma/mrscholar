mod backend;
mod ready;
mod token;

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
        .manage(BackendState::new(token))
        .setup(|app| {
            backend::start(app.handle());
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![backend_info])
        .build(tauri::generate_context!())
        .expect("error while building MrScholar");

    app.run(|handle, event| {
        if matches!(event, RunEvent::ExitRequested { .. } | RunEvent::Exit) {
            handle.state::<BackendState>().shutdown();
        }
    });
}
