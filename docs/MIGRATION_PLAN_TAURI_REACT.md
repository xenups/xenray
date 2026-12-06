# XenRay Desktop UI Migration — Phase 0 Audit & Architecture Report

## 1. Git & Environment Baseline

- **Repository**: `xenups/xenray`
- **Base Commit (`origin/main`)**: `9bfbe64ef877c5c078809bffef162d8b8321ad8d`
- **Feature Branch**: `feat/react-tauri-liquid-glass`
- **Worktree Path**: `C:\Users\Xenups\Desktop\gorzer\pub\xenray-react-tauri-liquid-glass`
- **Baseline Python Test Suite**: `1582 passed, 9 skipped, 8 failed` (7 failures in `tests/test_libxray_parser.py` due to untracked `bin/xray-parser.exe` not present in fresh worktree; 1 failure in `tests/test_sni_spoof_core.py::TestPhysicalNicRejectsVirtual::test_virtual_egress_rejected_for_physical` due to host NIC `192.168.70.106` matching before mocked fallback).

## 2. Flet Dependency & Coupling Audit

### Non-UI files importing `flet`
1. `src/main.py` — Flet desktop app entry point (`ft.run`, `ft.Page`), also routes CLI args to `src/cli.py`.
2. `src/core/app_initializer.py` — `configure_window_properties(page: ft.Page)` and `AppColors` import from `src.ui.theme`.
3. `src/services/connection/latency_tester.py` — imports `flet as ft` (must be decoupled from Flet so backend can use `LatencyTester` cleanly).

### UI layer (`src/ui/`)
- **10 Pages**:
  1. `dashboard_page.py`
  2. `servers_page.py`
  3. `statistics_page.py`
  4. `settings_page.py`
  5. `dns_page.py`
  6. `routing_page.py`
  7. `lan_sharing_page.py`
  8. `sni_spoof_page.py`
  9. `logs_page.py`
  10. `chain_builder_page.py`
- **Handlers & Services with Flet UI references**:
  - `src/ui/main_window.py`
  - `src/ui/handlers/connection_handler.py`
  - `src/ui/handlers/network_stats_handler.py`
  - `src/ui/handlers/reconnect_event_handler.py`
  - `src/ui/handlers/systray_handler.py`
  - `src/ui/handlers/window_lifecycle_handler.py`
  - `src/ui/handlers/connection_notification_handler.py`
  - `src/ui/services/handler_binding_service.py`
- **Preserved Core / Services / Repositories / Platform**:
  - `src/core/`: `AppContext`, `ConnectionManager`, `ConnectionOrchestrator`, `ProfileResolver`, `SubscriptionManager`, `i18n`, `validators`, `parsers/*`, `config_builders/*`, `fsm/*`
  - `src/services/`: `XrayService`, `SingboxService`, `NetworkStatsService`, `ConnectionTester`, `LatencyTester`, `PingService`, `ServerInspector`, `LanService`, `SniSpoofService`, `installer/*`, `monitoring/*`
  - `src/repositories/`: `ProfileRepository`, `SubscriptionRepository`, `ChainRepository`, `SettingsRepository`, `RoutingRepository`, `DNSRepository`, `RecentFilesRepository`, `ConfigFileLoader`
  - `src/platform/`: Windows/Linux/macOS/POSIX adapters
  - `src/cli.py`: Headless CLI (preserved intact)

## 3. Target Architecture

```text
React 19 + TypeScript + Tailwind CSS 4 + Official Liquid Glass UI (WebGL2)
   ↕ Tauri invoke() / listen()
Tauri 2 Rust Host (Window, System Tray, Notifications, Single Instance, Dialogs, Sidecar Supervisor)
   ↕ Newline-delimited JSON v1 over stdin/stdout (stderr reserved for logs)
Python Backend Sidecar (src/backend/main.py → AppContext, ConnectionManager, Services, Repositories)
```

### IPC Protocol (v1)
- **Request**: `{"version": 1, "id": "<uuid>", "type": "request", "method": "<ns.op>", "payload": {...}}`
- **Response**: `{"version": 1, "id": "<uuid>", "type": "response", "success": true|false, "payload": {...}, "error": {"code": "...", "message": "..."}}`
- **Event**: `{"version": 1, "type": "event", "name": "<event_name>", "payload": {...}}`
- **Security**: `stdout` exclusively for JSON lines; all logs go to `stderr` / loguru file; secret redaction on error messages; no raw tracebacks sent to frontend; message size limit enforced.

## 4. Feature Parity Checklist

- [ ] **Phase 1**: Tauri 2 + React 19 + Tailwind 4 + Official Liquid Glass + Python Sidecar IPC handshake
- [ ] **Phase 2**: Dashboard (Connect/Disconnect, VPN/Proxy mode, Xray/Sing-box, active server, ping, uptime, live download/upload speed, total traffic, diagnostics, backend failure recovery)
- [ ] **Phase 3**:
  - [ ] Servers & Subscriptions (list, search, sort, flags, latency test, import links/files, manual config, add/remove, subscription refresh)
  - [ ] Statistics (live speeds, session/total traffic, waveform/chart)
  - [ ] Settings (language `en`/`fa`/`zh`/`ru`, theme/appearance, auto-reconnect, startup, ports, engine selection, core updates)
  - [ ] DNS (DNS servers, presets, custom DNS)
  - [ ] Routing (routing rules, bypass/proxy/block, geoip/geosite)
  - [ ] LAN Sharing (enable/disable, port, QR code, local IP)
  - [ ] SNI Spoofing (enable/disable, WinDivert/engine settings)
  - [ ] Logs (live/recent logs, clear, copy, filter)
  - [ ] Chain Builder (create/edit/delete/validate proxy chains)
- [ ] **Phase 4**: Native Desktop Integration (Tray Open/Connect/Disconnect/Exit, close-to-tray + close confirmation, window geometry persistence, native notifications, single-instance, file dialogs, clipboard, core updates)
- [ ] **Phase 5**: Remove Flet (`flet`, `flet-desktop`, `src/ui/*` obsolete Flet code), PyInstaller sidecar build
- [ ] **Phase 6**: Release Validation (Windows & Linux builds, Python/Frontend/Rust tests, WebGL2 fallback, RAM/CPU benchmarks)
