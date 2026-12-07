use std::sync::Arc;

use serde_json::json;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager};

use crate::sidecar::SidecarManager;

pub struct TrayMenuState {
    pub toggle_item: MenuItem<tauri::Wry>,
    pub status_item: MenuItem<tauri::Wry>,
}

pub fn show_main_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

pub fn setup_tray(app: &AppHandle) -> tauri::Result<()> {
    let status_item = MenuItem::with_id(
        app,
        "tray_status",
        "XenRay — Disconnected",
        false,
        None::<&str>,
    )?;
    let open_item = MenuItem::with_id(app, "tray_open", "Open XenRay", true, None::<&str>)?;
    let toggle_item = MenuItem::with_id(app, "tray_toggle", "Connect", true, None::<&str>)?;
    let quit_item = MenuItem::with_id(app, "tray_quit", "Quit", true, None::<&str>)?;

    let sep1 = PredefinedMenuItem::separator(app)?;
    let sep2 = PredefinedMenuItem::separator(app)?;

    let menu = Menu::with_items(
        app,
        &[
            &status_item,
            &sep1,
            &open_item,
            &toggle_item,
            &sep2,
            &quit_item,
        ],
    )?;

    app.manage(TrayMenuState {
        toggle_item: toggle_item.clone(),
        status_item: status_item.clone(),
    });

    let mut builder = TrayIconBuilder::with_id("xenray-tray")
        .menu(&menu)
        .tooltip("XenRay")
        .show_menu_on_left_click(false);

    if let Some(icon) = app.default_window_icon().cloned() {
        builder = builder.icon(icon);
    }

    builder
        .on_menu_event(|app, event| match event.id.as_ref() {
            "tray_open" => show_main_window(app),
            "tray_toggle" => {
                let app_handle = app.clone();
                tauri::async_runtime::spawn(async move {
                    let sidecar = app_handle.state::<Arc<SidecarManager>>();
                    if let Ok(status) = sidecar
                        .request("connection.get_status", json!({}), Some(5000))
                        .await
                    {
                        let state = status
                            .get("state")
                            .and_then(|v| v.as_str())
                            .unwrap_or("disconnected");
                        if state == "connected" || state == "connecting" || state == "reconnecting"
                        {
                            let _ = sidecar
                                .request("connection.disconnect", json!({}), Some(15000))
                                .await;
                        } else {
                            let _ = sidecar
                                .request("connection.connect", json!({}), Some(30000))
                                .await;
                        }
                    }
                });
            }
            "tray_quit" => {
                let app_handle = app.clone();
                tauri::async_runtime::spawn(async move {
                    let sidecar = app_handle.state::<Arc<SidecarManager>>();
                    sidecar.shutdown().await;
                    app_handle.exit(0);
                });
            }
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                show_main_window(tray.app_handle());
            }
        })
        .build(app)?;

    Ok(())
}

pub fn update_tray_connection_state(app: &AppHandle, state: &str) {
    if let Some(tray_state) = app.try_state::<TrayMenuState>() {
        let (status_label, toggle_label) = match state {
            "connected" => ("XenRay — Connected", "Disconnect"),
            "connecting" => ("XenRay — Connecting...", "Cancel"),
            "reconnecting" => ("XenRay — Reconnecting...", "Disconnect"),
            "degraded" => ("XenRay — Degraded", "Disconnect"),
            "disconnecting" => ("XenRay — Disconnecting...", "Disconnecting..."),
            _ => ("XenRay — Disconnected", "Connect"),
        };
        let _ = tray_state.status_item.set_text(status_label);
        let _ = tray_state.toggle_item.set_text(toggle_label);
    }
}
