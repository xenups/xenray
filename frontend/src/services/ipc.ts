import { invoke } from '@tauri-apps/api/core'
import { listen, type UnlistenFn } from '@tauri-apps/api/event'
import type { BackendEvent } from '@/types/ipc'

export interface IpcError {
  code: string
  message: string
}

export function isTauriRuntime(): boolean {
  return typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window
}

export async function backendCall<T = Record<string, unknown>>(
  method: string,
  payload: Record<string, unknown> = {},
  timeoutMs?: number,
): Promise<T> {
  if (!isTauriRuntime()) {
    throw new Error(`Tauri runtime unavailable for backendCall(${method})`)
  }
  return invoke<T>('backend_call', {
    method,
    payload,
    timeoutMs,
  })
}

export async function getBackendStatus(): Promise<{ ready: boolean }> {
  if (!isTauriRuntime()) return { ready: false }
  return invoke<{ ready: boolean }>('backend_status')
}

export async function restartBackend(): Promise<void> {
  if (!isTauriRuntime()) return
  await invoke('backend_restart')
}

export async function hideToTray(): Promise<void> {
  if (!isTauriRuntime()) return
  await invoke('app_hide_to_tray')
}

export async function quitApp(): Promise<void> {
  if (!isTauriRuntime()) return
  await invoke('app_quit')
}

export async function relaunchAsAdmin(): Promise<void> {
  if (!isTauriRuntime()) return
  await invoke('app_relaunch_as_admin')
}

export async function subscribeBackendEvents(
  handler: (event: BackendEvent) => void,
): Promise<UnlistenFn> {
  if (!isTauriRuntime()) return () => {}
  return listen<BackendEvent>('backend://event', (evt) => {
    handler(evt.payload)
  })
}

export async function subscribeWindowCloseRequested(
  handler: () => void,
): Promise<UnlistenFn> {
  if (!isTauriRuntime()) return () => {}
  return listen('window://close-requested', () => {
    handler()
  })
}
