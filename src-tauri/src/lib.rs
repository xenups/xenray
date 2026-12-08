mod sidecar;
mod tray;

use std::sync::Arc;

use tauri::{Emitter, Manager, WindowEvent};

use crate::sidecar::SidecarManager;

#[cfg(target_os = "windows")]
fn wait_for_relaunch_parent_exit() {
    let mut args = std::env::args();
    while let Some(arg) = args.next() {
        if arg == "--relaunch-wait-pid" {
            if let Some(pid_str) = args.next() {
                if let Ok(pid) = pid_str.parse::<u32>() {
                    #[link(name = "kernel32")]
                    extern "system" {
                        fn OpenProcess(
                            dw_desired_access: u32,
                            b_inherit_handle: i32,
                            dw_process_id: u32,
                        ) -> isize;
                        fn WaitForSingleObject(h_handle: isize, dw_milliseconds: u32) -> u32;
                        fn CloseHandle(h_object: isize) -> i32;
                    }
                    const SYNCHRONIZE: u32 = 0x0010_0000;
                    unsafe {
                        let handle = OpenProcess(SYNCHRONIZE, 0, pid);
                        if handle != 0 {
                            WaitForSingleObject(handle, 10_000);
                            CloseHandle(handle);
                        }
                    }
                }
            }
            break;
        }
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    #[cfg(target_os = "windows")]
    wait_for_relaunch_parent_exit();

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
