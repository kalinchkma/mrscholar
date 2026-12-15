mod backend;
mod download;
mod ready;
mod secrets;
mod token;
mod tray;

use backend::{BackendInfo, BackendState};
use tauri::{Manager, PhysicalPosition, PhysicalSize, RunEvent, WebviewWindow};

/// Port and token of the running backend, or its starting/error state.
#[tauri::command]
fn backend_info(state: tauri::State<'_, BackendState>) -> BackendInfo {
    state.info()
}

/// Share of the monitor work area the window covers, and its clamp, in logical pixels.
const WIDTH_SHARE: f64 = 0.80;
const HEIGHT_SHARE: f64 = 0.85;
const MIN_SIZE: (f64, f64) = (1000.0, 660.0);
const MAX_SIZE: (f64, f64) = (1600.0, 1000.0);

/// Logical window size for a work area of `work` logical pixels: 80% x 85%, clamped to
/// 1000x660..1600x1000, but never larger than the work area itself.
fn target_size(work: (f64, f64)) -> (f64, f64) {
    let fit =
        |avail: f64, share: f64, min: f64, max: f64| (avail * share).clamp(min, max).min(avail);
    (
        fit(work.0, WIDTH_SHARE, MIN_SIZE.0, MAX_SIZE.0),
        fit(work.1, HEIGHT_SHARE, MIN_SIZE.1, MAX_SIZE.1),
    )
}

/// Size the (still hidden) main window to the current monitor's work area, centre it, then show it.
/// Falls back to the configured size when no monitor is known. Always shows the window.
fn fit_main_window(window: &WebviewWindow) {
    let monitor = window
        .current_monitor()
        .ok()
        .flatten()
        .or_else(|| window.primary_monitor().ok().flatten());
    if let Some(monitor) = monitor {
        let scale = monitor.scale_factor();
        let area = monitor.work_area();
        let (w, h) = target_size((
            area.size.width as f64 / scale,
            area.size.height as f64 / scale,
        ));
        let size = PhysicalSize::new((w * scale).round() as u32, (h * scale).round() as u32);
        let x = area.position.x + (area.size.width.saturating_sub(size.width) / 2) as i32;
        let y = area.position.y + (area.size.height.saturating_sub(size.height) / 2) as i32;
        let _ = window.set_size(size);
        let _ = window.set_position(PhysicalPosition::new(x, y));
    }
    let _ = window.show();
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
            if let Some(window) = app.get_webview_window("main") {
                fit_main_window(&window);
            }
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            backend_info,
            download::save_download,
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

#[cfg(test)]
mod tests {
    use super::target_size;

    #[test]
    fn scales_to_share_of_work_area() {
        assert_eq!(target_size((1440.0, 875.0)), (1152.0, 743.75));
    }

    #[test]
    fn clamps_to_max_on_large_screens() {
        assert_eq!(target_size((3840.0, 2160.0)), (1600.0, 1000.0));
    }

    #[test]
    fn clamps_to_min_but_never_exceeds_work_area() {
        assert_eq!(target_size((1100.0, 700.0)), (1000.0, 660.0));
        assert_eq!(target_size((900.0, 600.0)), (900.0, 600.0));
    }
}
