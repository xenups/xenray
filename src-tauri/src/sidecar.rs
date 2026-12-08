use std::collections::HashMap;
use std::path::PathBuf;
use std::process::Stdio;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::Duration;

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use tauri::{AppHandle, Emitter, Manager};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::process::{Child, ChildStdin, Command};
use tokio::sync::{oneshot, Mutex};
use uuid::Uuid;

const PROTOCOL_VERSION: u32 = 1;
const MAX_LINE_BYTES: usize = 4 * 1024 * 1024;
const DEFAULT_TIMEOUT_MS: u64 = 30_000;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ProtocolError {
    pub code: String,
    pub message: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ProtocolResponse {
    pub version: u32,
    pub id: String,
    #[serde(rename = "type")]
    pub msg_type: String,
    pub success: bool,
    #[serde(default)]
    pub payload: Value,
    #[serde(default)]
    pub error: Option<ProtocolError>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ProtocolEvent {
    pub version: u32,
    #[serde(rename = "type")]
    pub msg_type: String,
    pub name: String,
    #[serde(default)]
    pub payload: Value,
}

pub struct SidecarManager {
    stdin: Mutex<Option<ChildStdin>>,
    child: Mutex<Option<Child>>,
    pending: Arc<Mutex<HashMap<String, oneshot::Sender<ProtocolResponse>>>>,
    ready: Arc<AtomicBool>,
    shutting_down: Arc<AtomicBool>,
}

impl SidecarManager {
    pub fn new() -> Self {
        Self {
            stdin: Mutex::new(None),
            child: Mutex::new(None),
            pending: Arc::new(Mutex::new(HashMap::new())),
            ready: Arc::new(AtomicBool::new(false)),
            shutting_down: Arc::new(AtomicBool::new(false)),
        }
    }

    pub fn is_ready(&self) -> bool {
        self.ready.load(Ordering::SeqCst)
    }

    fn resolve_backend_command(app: &AppHandle) -> (String, Vec<String>, Option<PathBuf>) {
        if let Ok(custom_cmd) = std::env::var("XENRAY_BACKEND_CMD") {
            let parts: Vec<String> = custom_cmd.split_whitespace().map(String::from).collect();
            if let Some((prog, args)) = parts.split_first() {
                return (prog.clone(), args.to_vec(), None);
            }
        }

        // Check for bundled sidecar executable next to the Tauri binary (release builds)
        if !cfg!(debug_assertions) {
            if let Ok(exe_path) = std::env::current_exe() {
                if let Some(exe_dir) = exe_path.parent() {
                    let sidecar_name = if cfg!(windows) {
                        "xenray-backend.exe"
                    } else {
                        "xenray-backend"
                    };
                    let candidate = exe_dir.join(sidecar_name);
                    if candidate.exists() {
                        return (
                            candidate.to_string_lossy().to_string(),
                            vec![],
                            Some(exe_dir.to_path_buf()),
                        );
                    }
                }
            }
        }

        // Development fallback: locate repo root and run `python -u -m src.backend.main`
        let mut repo_root = std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
        if repo_root.ends_with("src-tauri") {
            if let Some(parent) = repo_root.parent() {
                repo_root = parent.to_path_buf();
            }
        }

        let venv_python = if cfg!(windows) {
            let local_venv = repo_root.join(".venv").join("Scripts").join("python.exe");
            let sibling_venv = repo_root.parent().map(|p| {
                p.join("xenray")
                    .join(".venv")
                    .join("Scripts")
                    .join("python.exe")
            });
            if local_venv.exists() {
                Some(local_venv)
            } else {
                sibling_venv.filter(|p| p.exists())
            }
        } else {
            let local_venv = repo_root.join(".venv").join("bin").join("python");
            if local_venv.exists() {
                Some(local_venv)
            } else {
                None
            }
        };

        let python_bin = venv_python
            .map(|p| p.to_string_lossy().to_string())
            .unwrap_or_else(|| {
                if cfg!(windows) {
                    "python".to_string()
                } else {
                    "python3".to_string()
                }
            });

        let _ = app;
        (
            python_bin,
            vec![
                "-u".to_string(),
                "-m".to_string(),
                "src.backend.main".to_string(),
            ],
            Some(repo_root),
        )
    }

    pub async fn start(&self, app: AppHandle) -> Result<(), String> {
        self.shutting_down.store(false, Ordering::SeqCst);
        self.ready.store(false, Ordering::SeqCst);

        let (prog, args, cwd) = Self::resolve_backend_command(&app);
        let mut cmd = Command::new(&prog);
        cmd.args(&args)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .kill_on_drop(true);

        if let Some(dir) = cwd {
            cmd.current_dir(dir);
        }

        if !cfg!(debug_assertions) {
            if let Ok(exe_path) = std::env::current_exe() {
                cmd.env("XENRAY_HOST_EXE", exe_path);
            }
        }

        #[cfg(windows)]
        {
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }

        let mut child = cmd
            .spawn()
            .map_err(|e| format!("Failed to spawn Python backend ({prog}): {e}"))?;

        let stdin = child
            .stdin
            .take()
            .ok_or_else(|| "Failed to acquire backend stdin".to_string())?;
        let stdout = child
            .stdout
            .take()
            .ok_or_else(|| "Failed to acquire backend stdout".to_string())?;
        let stderr = child
            .stderr
            .take()
            .ok_or_else(|| "Failed to acquire backend stderr".to_string())?;

        *self.stdin.lock().await = Some(stdin);
        *self.child.lock().await = Some(child);

        // Spawn stderr logger
        tokio::spawn(async move {
            let mut reader = BufReader::new(stderr).lines();
            while let Ok(Some(line)) = reader.next_line().await {
                eprintln!("[xenray-backend] {line}");
            }
        });

        // Spawn stdout protocol reader
        let pending = Arc::clone(&self.pending);
        let ready = Arc::clone(&self.ready);
        let shutting_down = Arc::clone(&self.shutting_down);
        let app_for_reader = app.clone();

        tokio::spawn(async move {
            let mut reader = BufReader::new(stdout);
            let mut buf = Vec::with_capacity(4096);

            loop {
                buf.clear();
                match reader.read_until(b'\n', &mut buf).await {
                    Ok(0) => break, // EOF
                    Ok(n) => {
                        if n > MAX_LINE_BYTES {
                            eprintln!(
                                "[xenray-backend] Dropping oversized IPC message ({n} bytes)"
                            );
                            continue;
                        }
                        let line = String::from_utf8_lossy(&buf).trim().to_string();
                        if line.is_empty() {
                            continue;
                        }
                        let parsed: Value = match serde_json::from_str(&line) {
                            Ok(v) => v,
                            Err(err) => {
                                eprintln!("[xenray-backend] Malformed JSON from backend: {err}");
                                continue;
                            }
                        };

                        let version = parsed.get("version").and_then(|v| v.as_u64()).unwrap_or(0);
                        if version != u64::from(PROTOCOL_VERSION) {
                            eprintln!("[xenray-backend] Unsupported protocol version: {version}");
                            continue;
                        }

                        match parsed.get("type").and_then(|v| v.as_str()) {
                            Some("response") => {
                                if let Ok(resp) = serde_json::from_value::<ProtocolResponse>(parsed)
                                {
                                    if let Some(tx) = pending.lock().await.remove(&resp.id) {
                                        let _ = tx.send(resp);
                                    }
                                }
                            }
                            Some("event") => {
                                if let Ok(evt) = serde_json::from_value::<ProtocolEvent>(parsed) {
                                    if evt.name == "backend.ready" {
                                        ready.store(true, Ordering::SeqCst);
                                    }
                                    if evt.name == "connection.state_changed" {
                                        if let Some(state) =
                                            evt.payload.get("state").and_then(|v| v.as_str())
                                        {
                                            crate::tray::update_tray_connection_state(
                                                &app_for_reader,
                                                state,
                                            );
                                        }
                                    }
                                    let _ = app_for_reader.emit("backend://event", &evt);
                                }
                            }
                            _ => {
                                eprintln!("[xenray-backend] Unknown IPC message type");
                            }
                        }
                    }
                    Err(err) => {
                        eprintln!("[xenray-backend] Stdout read error: {err}");
                        break;
                    }
                }
            }

            ready.store(false, Ordering::SeqCst);

            // Fail all pending requests
            let mut map = pending.lock().await;
            for (id, tx) in map.drain() {
                let _ = tx.send(ProtocolResponse {
                    version: PROTOCOL_VERSION,
                    id,
                    msg_type: "response".to_string(),
                    success: false,
                    payload: Value::Null,
                    error: Some(ProtocolError {
                        code: "BACKEND_EXITED".to_string(),
                        message: "Backend process exited unexpectedly".to_string(),
                    }),
                });
            }

            if !shutting_down.load(Ordering::SeqCst) {
                let _ = app_for_reader.emit(
                    "backend://event",
                    ProtocolEvent {
                        version: PROTOCOL_VERSION,
                        msg_type: "event".to_string(),
                        name: "backend.crashed".to_string(),
                        payload: json!({ "message": "Backend process exited unexpectedly" }),
                    },
                );
            }
        });

        Ok(())
    }

    pub async fn request(
        &self,
        method: &str,
        payload: Value,
        timeout_ms: Option<u64>,
    ) -> Result<Value, ProtocolError> {
        let id = Uuid::new_v4().to_string();
        let (tx, rx) = oneshot::channel::<ProtocolResponse>();

        {
            let mut pending = self.pending.lock().await;
            pending.insert(id.clone(), tx);
        }

        let req = json!({
            "version": PROTOCOL_VERSION,
            "id": id,
            "type": "request",
            "method": method,
            "payload": payload,
        });

        let mut encoded = serde_json::to_string(&req).map_err(|e| ProtocolError {
            code: "SERIALIZATION_ERROR".to_string(),
            message: e.to_string(),
        })?;
        encoded.push('\n');

        {
            let mut guard = self.stdin.lock().await;
            let Some(stdin) = guard.as_mut() else {
                self.pending.lock().await.remove(&id);
                return Err(ProtocolError {
                    code: "BACKEND_NOT_RUNNING".to_string(),
                    message: "Backend process is not running".to_string(),
                });
            };
            if let Err(e) = stdin.write_all(encoded.as_bytes()).await {
                self.pending.lock().await.remove(&id);
                return Err(ProtocolError {
                    code: "IPC_WRITE_ERROR".to_string(),
                    message: e.to_string(),
                });
            }
            let _ = stdin.flush().await;
        }

        let timeout = Duration::from_millis(timeout_ms.unwrap_or(DEFAULT_TIMEOUT_MS));
        match tokio::time::timeout(timeout, rx).await {
            Ok(Ok(resp)) => {
                if resp.success {
                    Ok(resp.payload)
                } else {
                    Err(resp.error.unwrap_or(ProtocolError {
                        code: "BACKEND_ERROR".to_string(),
                        message: "Backend returned an unspecified error".to_string(),
                    }))
                }
            }
            Ok(Err(_)) => Err(ProtocolError {
                code: "IPC_CHANNEL_CLOSED".to_string(),
                message: "Response channel closed".to_string(),
            }),
            Err(_) => {
                self.pending.lock().await.remove(&id);
                Err(ProtocolError {
                    code: "REQUEST_TIMEOUT".to_string(),
                    message: format!(
                        "Request '{method}' timed out after {}ms",
                        timeout.as_millis()
                    ),
                })
            }
        }
    }

    pub async fn shutdown(&self) {
        self.shutting_down.store(true, Ordering::SeqCst);
        let _ = self
            .request("application.shutdown", json!({}), Some(2500))
            .await;

        *self.stdin.lock().await = None;
        if let Some(mut child) = self.child.lock().await.take() {
            let _ = tokio::time::timeout(Duration::from_secs(2), child.wait()).await;
            let _ = child.kill().await;
        }
        self.ready.store(false, Ordering::SeqCst);
    }
}

#[tauri::command]
pub async fn backend_call(
    state: tauri::State<'_, Arc<SidecarManager>>,
    method: String,
    payload: Option<Value>,
    timeout_ms: Option<u64>,
) -> Result<Value, ProtocolError> {
    state
        .request(&method, payload.unwrap_or_else(|| json!({})), timeout_ms)
        .await
}

#[tauri::command]
pub async fn backend_status(state: tauri::State<'_, Arc<SidecarManager>>) -> Result<Value, String> {
    Ok(json!({
        "ready": state.is_ready(),
    }))
}

#[tauri::command]
pub async fn backend_restart(
    app: AppHandle,
    state: tauri::State<'_, Arc<SidecarManager>>,
) -> Result<(), String> {
    state.shutdown().await;
    state.start(app).await
}

#[tauri::command]
pub async fn app_quit(
    app: AppHandle,
    state: tauri::State<'_, Arc<SidecarManager>>,
) -> Result<(), String> {
    state.shutdown().await;
    app.exit(0);
    Ok(())
}

#[tauri::command]
pub async fn app_hide_to_tray(app: AppHandle) -> Result<(), String> {
    if let Some(window) = app.get_webview_window("main") {
        window.hide().map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
pub async fn app_relaunch_as_admin(
    app: AppHandle,
    state: tauri::State<'_, Arc<SidecarManager>>,
) -> Result<(), String> {
    #[cfg(target_os = "windows")]
    {
        use std::ffi::OsStr;
        use std::os::windows::ffi::OsStrExt;

        #[link(name = "shell32")]
        extern "system" {
            fn ShellExecuteW(
                hwnd: isize,
                lp_operation: *const u16,
                lp_file: *const u16,
                lp_parameters: *const u16,
                lp_directory: *const u16,
                n_show_cmd: i32,
            ) -> isize;
        }

        fn to_wide(s: &OsStr) -> Vec<u16> {
            s.encode_wide().chain(std::iter::once(0)).collect()
        }

        let exe = std::env::current_exe().map_err(|e| e.to_string())?;
        let pid = std::process::id();
        let params = format!("--relaunch-wait-pid {pid}");

        let op_w = to_wide(OsStr::new("runas"));
        let file_w = to_wide(exe.as_os_str());
        let params_w = to_wide(OsStr::new(&params));
        let dir_w = exe.parent().map(|p| to_wide(p.as_os_str()));

        let ret = unsafe {
            ShellExecuteW(
                0,
                op_w.as_ptr(),
                file_w.as_ptr(),
                params_w.as_ptr(),
                dir_w.as_ref().map_or(std::ptr::null(), |v| v.as_ptr()),
                1, // SW_SHOWNORMAL
            )
        };

        if ret <= 32 {
            return Err("Administrator elevation was cancelled or failed.".to_string());
        }

        state.shutdown().await;
        app.exit(0);
        Ok(())
    }
    #[cfg(not(target_os = "windows"))]
    {
        let _ = (app, state);
        Err("Interactive elevation is only supported on Windows.".to_string())
    }
}
