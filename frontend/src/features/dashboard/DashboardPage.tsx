import { Power, ShieldAlert } from 'lucide-react'
import { GlassButton } from '@/components/liquid-glass'
import { useAppStore } from '@/stores/appStore'

function formatUptime(seconds: number): string {
  const hrs = Math.floor(seconds / 3600)
  const mins = Math.floor((seconds % 3600) / 60)
  const secs = seconds % 60
  return [hrs, mins, secs].map((v) => String(v).padStart(2, '0')).join(':')
}

export function DashboardPage() {
  const {
    connection,
    profiles,
    backendReady,
    backendError,
    setActivePage,
    connect,
    disconnect,
    handleRestartBackend,
  } = useAppStore()

  const activeProfile =
    connection.selected_profile ??
    profiles.find((p) => p.id === connection.selected_profile_id) ??
    profiles[0] ??
    null

  const isConnected = connection.state === 'connected'
  const isDegraded = connection.state === 'degraded'
  const isBusy =
    connection.state === 'connecting' ||
    connection.state === 'disconnecting' ||
    connection.state === 'reconnecting'

  const statusLabel = isConnected
    ? 'Connected'
    : isDegraded
      ? 'Degraded'
      : connection.step
        ? connection.step
        : connection.state === 'connecting'
          ? 'Connecting...'
          : connection.state === 'disconnecting'
            ? 'Disconnecting...'
            : connection.state === 'reconnecting'
              ? 'Reconnecting...'
              : 'Disconnected'

  const handlePrimaryAction = () => {
    if (isConnected || isDegraded || connection.state === 'connecting' || connection.state === 'reconnecting') {
      void disconnect()
    } else {
      void connect(activeProfile?.id, connection.mode)
    }
  }

  return (
    <div className="relative flex h-full flex-col items-center justify-center px-6 pb-2 select-none">
      {backendError && (
        <div className="absolute inset-x-6 top-2 z-20 flex items-center justify-between gap-2 rounded-xl border border-rose-500/30 bg-rose-950/60 px-3 py-2 text-xs text-rose-200">
          <div className="flex items-center gap-2 truncate">
            <ShieldAlert className="size-4 shrink-0 text-rose-400" />
            <span className="truncate">{backendError}</span>
          </div>
          <GlassButton size="sm" material="tinted" className="bg-rose-600 text-white" onClick={() => void handleRestartBackend()}>
            Restart
          </GlassButton>
        </div>
      )}

      {/* Animated Rim Halo + Clear Liquid Glass Hero Button */}
      <div className="relative flex items-center justify-center">
        {/* Outer soft ambient glow (masked hollow in center so glass button stays dark & translucent) */}
        <div
          aria-hidden
          className={`pointer-events-none absolute size-64 rounded-full blur-2xl transition-opacity duration-700 ${
            isConnected
              ? 'animate-xenray-breathe bg-purple-600/45 opacity-100'
              : isDegraded
                ? 'animate-xenray-breathe bg-rose-500/35 opacity-90'
                : isBusy
                  ? 'animate-xenray-breathe bg-amber-500/35 opacity-90'
                  : 'bg-violet-900/20 opacity-50'
          }`}
          style={{
            WebkitMaskImage: 'radial-gradient(circle, transparent 42%, black 56%, transparent 72%)',
            maskImage: 'radial-gradient(circle, transparent 42%, black 56%, transparent 72%)',
          }}
        />

        {/* Rotating conic aura strictly on the outer rim (center is transparent) */}
        {(isConnected || isBusy || isDegraded) && (
          <div
            aria-hidden
            className={`pointer-events-none absolute size-[208px] rounded-full blur-md ${
              isBusy ? 'animate-xenray-spin-fast' : 'animate-xenray-spin'
            }`}
            style={{
              background: isConnected
                ? 'conic-gradient(from 0deg, rgba(168,85,247,0.85), rgba(34,211,238,0.65), rgba(109,40,217,0.9), rgba(168,85,247,0.85))'
                : isDegraded
                  ? 'conic-gradient(from 0deg, rgba(244,63,94,0.75), rgba(245,158,11,0.6), rgba(244,63,94,0.75))'
                  : 'conic-gradient(from 0deg, rgba(245,158,11,0.8), rgba(168,85,247,0.65), rgba(245,158,11,0.8))',
              WebkitMaskImage: 'radial-gradient(circle, transparent 43%, black 49%, transparent 64%)',
              maskImage: 'radial-gradient(circle, transparent 43%, black 49%, transparent 64%)',
            }}
          />
        )}

        {/* Clear GlassButton: stays genuinely glassy & translucent in every state */}
        <div className="relative z-10 flex items-center justify-center">
          <GlassButton
            size="xl"
            material="clear"
            tint={0.22}
            aria-label={isConnected || isDegraded ? 'Disconnect' : 'Connect'}
            disabled={!backendReady || (!activeProfile && !isConnected && !isDegraded)}
            onClick={handlePrimaryAction}
            className={`!size-44 !rounded-full !px-0 text-white transition-shadow duration-500 ${
              isConnected
                ? 'shadow-[0_0_40px_rgba(168,85,247,0.35)]'
                : isDegraded
                  ? 'shadow-[0_0_35px_rgba(244,63,94,0.3)]'
                  : isBusy
                    ? 'shadow-[0_0_30px_rgba(245,158,11,0.25)]'
                    : 'shadow-[0_0_20px_rgba(109,40,217,0.15)]'
            }`}
          >
            <div className={`flex max-w-[140px] flex-col items-center justify-center gap-1 ${isConnected || isDegraded ? '-translate-y-2.5' : ''}`}>
              <Power className="size-10 stroke-[2.2]" />
              <span className="truncate text-center text-[13px] font-semibold tracking-tight">{statusLabel}</span>
            </div>
          </GlassButton>

          {/* Uptime tightly below Connected without triggering GlassSwap */}
          {(isConnected || isDegraded) && (
            <span className="pointer-events-none absolute top-[calc(50%+24px)] z-20 font-mono text-[11px] font-medium tracking-wider text-white/80 tabular-nums">
              {formatUptime(connection.uptime_seconds)}
            </span>
          )}
        </div>
      </div>

      {/* Config Name & Location — never overwritten by connection.step */}
      <button
        type="button"
        onClick={() => setActivePage('servers')}
        className="relative z-10 mt-6 flex w-full max-w-md cursor-pointer flex-col items-center gap-1 rounded-xl px-4 py-2 transition-colors hover:bg-white/[0.04]"
      >
        <span className="w-full truncate text-center text-2xl font-semibold tracking-normal text-white">
          {activeProfile ? activeProfile.name : 'Select a Server'}
        </span>
        {activeProfile && (
          <span className="text-[13px] font-normal text-zinc-400">
            {[activeProfile.country || activeProfile.country_code?.toUpperCase(), activeProfile.city]
              .filter(Boolean)
              .join(', ') || activeProfile.protocol.toUpperCase()}
          </span>
        )}
      </button>
    </div>
  )
}
