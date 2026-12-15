fn main() {
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(
        tauri_build::AppManifest::new().commands(&[
            "backend_info",
            "save_download",
            "secret_set",
            "secret_is_set",
            "secret_delete",
        ]),
    ))
    .expect("failed to run tauri-build");
}
