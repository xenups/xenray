import xenrayLogo from '@/assets/xenray-logo.png'
import { useAppStore } from '@/stores/appStore'

export function SplashScreen() {
  const { backendReady, appVersion, reducedEffects } = useAppStore()

  const statusText = !backendReady
    ? 'Starting XenRay core engine...'
    : 'Loading servers & configuration...'

  return (
    <div
      data-tauri-drag-region
      aria-label="Loading XenRay"
      className="fixed inset-0 z-50 flex flex-col items-center justify-center overflow-hidden bg-[#0B0813] select-none"
    >
      {/* Ambient glowing aura */}
      {!reducedEffects && (
        <>
          <div className="pointer-events-none absolute size-72 rounded-full bg-purple-600/25 blur-[90px] animate-xenray-breathe" />
          <div className="pointer-events-none absolute size-52 translate-x-10 translate-y-6 rounded-full bg-cyan-400/15 blur-[80px] animate-xenray-breathe" />
        </>
      )}

      {/* Center glowing logo emblem */}
      <div data-tauri-drag-region className="relative flex flex-col items-center">
        <div className="relative flex size-28 items-center justify-center rounded-3xl p-[2px] shadow-[0_0_50px_rgba(147,51,234,0.45)]">
          {/* Rotating neon border */}
          <div className="pointer-events-none absolute inset-0 overflow-hidden rounded-3xl">
            <div className="xenray-neon-sweep-disc opacity-90" />
          </div>

          {/* Inner frosted glass container */}
          <div className="relative flex size-full items-center justify-center rounded-[22px] border border-white/15 bg-[#120D20]/90 backdrop-blur-xl">
            <img
              src={xenrayLogo}
              alt="XenRay"
              draggable={false}
              className="size-16 object-contain drop-shadow-[0_0_22px_rgba(168,85,247,0.75)]"
            />
          </div>
        </div>

        <div className="mt-6 flex items-baseline gap-2">
          <h1 className="bg-gradient-to-r from-white via-purple-100 to-cyan-200 bg-clip-text text-xl font-bold tracking-tight text-transparent">
            XenRay
          </h1>
          <span className="text-xs font-medium text-zinc-500">v{appVersion}</span>
        </div>

        <p className="mt-1.5 text-xs text-zinc-400">{statusText}</p>

        {/* Glowing indeterminate progress bar */}
        <div className="mt-5 h-1 w-44 overflow-hidden rounded-full bg-white/[0.08]">
          <div className="animate-xenray-shimmer h-full w-1/2 rounded-full bg-gradient-to-r from-transparent via-purple-400 to-cyan-400 shadow-[0_0_12px_rgba(168,85,247,0.85)]" />
        </div>
      </div>
    </div>
  )
}
