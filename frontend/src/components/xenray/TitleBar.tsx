import { getCurrentWindow } from '@tauri-apps/api/window'
import { Minus, X } from 'lucide-react'
import xenrayLogo from '@/assets/xenray-logo.png'
import { isTauriRuntime } from '@/services/ipc'
import { useAppStore } from '@/stores/appStore'

export function TitleBar() {
  const { appVersion, setCloseDialogOpen, settings, handleMinimizeToTray } = useAppStore()

  const handleMinimize = () => {
    if (!isTauriRuntime()) return
    void getCurrentWindow().minimize()
  }

  const handleClose = () => {
    if (settings?.remember_close_choice) {
      void handleMinimizeToTray(false)
    } else {
      setCloseDialogOpen(true)
    }
  }

  return (
    <header
      data-tauri-drag-region
      className="flex h-10 shrink-0 items-center justify-between px-4 select-none"
    >
      <div data-tauri-drag-region className="flex items-center gap-2">
        <img
          src={xenrayLogo}
          alt="XenRay"
          draggable={false}
          className="size-5 rounded-md object-contain drop-shadow-[0_0_8px_rgba(168,85,247,0.55)]"
        />
        <span className="text-[13px] font-bold tracking-tight text-white">XenRay</span>
        <span className="text-[11px] text-zinc-500">v{appVersion}</span>
      </div>

      <div className="flex items-center gap-1">
        <button
          type="button"
          aria-label="Minimize"
          onClick={handleMinimize}
          className="flex size-7 cursor-pointer items-center justify-center rounded-lg text-zinc-400 transition-colors hover:bg-white/[0.06] hover:text-white"
        >
          <Minus className="size-3.5" />
        </button>
        <button
          type="button"
          aria-label="Close"
          onClick={handleClose}
          className="flex size-7 cursor-pointer items-center justify-center rounded-lg text-rose-400/80 transition-colors hover:bg-rose-500/15 hover:text-rose-300"
        >
          <X className="size-3.5" />
        </button>
      </div>
    </header>
  )
}
