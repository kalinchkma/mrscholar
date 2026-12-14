//! Tray icon: Show MrScholar, Run collection now, Quit.

use tauri::menu::{Menu, MenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::{AppHandle, Emitter, Manager};

use crate::backend::BackendState;

/// Event the UI listens for to start a collection run.
pub const RUN_COLLECTION_EVENT: &str = "tray-run-collection";

fn show_main(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
    }
}

pub fn setup(app: &AppHandle) -> tauri::Result<()> {
    let show = MenuItem::with_id(app, "show", "Show MrScholar", true, None::<&str>)?;
    let run = MenuItem::with_id(app, "run", "Run collection now", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&show, &run, &quit])?;

    let mut builder = TrayIconBuilder::new()
        .tooltip("MrScholar")
        .menu(&menu)
        .on_menu_event(|app, event| match event.id.as_ref() {
            "show" => show_main(app),
            "run" => {
                show_main(app);
                if let Err(e) = app.emit(RUN_COLLECTION_EVENT, ()) {
                    log::warn!("could not emit tray event: {e}");
                }
            }
            "quit" => {
                app.state::<BackendState>().shutdown();
                app.exit(0);
            }
            _ => {}
        });
    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone());
    }
    builder.build(app)?;
    Ok(())
}
