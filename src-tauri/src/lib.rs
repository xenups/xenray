mod sidecar;
mod tray;

use std::sync::Arc;

use tauri::{Emitter, Manager, WindowEvent};

use crate::sidecar::SidecarManager;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let sidecar_manager = Arc::new(SidecarManager::new());

    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            tray::show_main_window(app);
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_notification::init())
        .plugin(tauri_plugin_clipboard_manager::init())
        .manage(Arc::clone(&sidecar_manager))
        .invoke_handler(tauri::generate_handler![
            sidecar::backend_call,
            sidecar::backend_status,
            sidecar::backend_restart,
            sidecar::app_quit,
            sidecar::app_hide_to_tray,
            sidecar::app_relaunch_as_admin,
        ])
        .setup(|app| {
            tray::setup_tray(app.handle())?;

            let app_handle = app.handle().clone();
            let manager = app.state::<Arc<SidecarManager>>().inner().clone();
            tauri::async_runtime::spawn(async move {
                if let Err(err) = manager.start(app_handle.clone()).await {
                    eprintln!("[xenray] Failed to start Python sidecar: {err}");
                    let _ = app_handle.emit(
                        "backend://event",
                        serde_json::json!({
                            "version": 1,
                            "type": "event",
                            "name": "backend.crashed",
                            "payload": { "message": err }
                        }),
                    );
                }
            });

            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.emit("window://close-requested", ());
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running XenRay Tauri application");
}
