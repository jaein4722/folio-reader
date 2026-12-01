fn main() {
    // The page (served by the local Snowlit server) may call these commands, and only these (capabilities/).
    let manifest = tauri_build::AppManifest::new().commands(&["update_check", "update_download", "update_install"]);
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(manifest)).expect("tauri-build failed");
}
