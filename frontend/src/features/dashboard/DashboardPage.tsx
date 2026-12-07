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

      {/* Organic Multi-Layered Ambient Glow + Hero Button */}
      <div className="relative flex items-center justify-center">
        {/* Layer 1: Wide atmospheric bloom */}
        <div
          aria-hidden
          className={`pointer-events-none absolute size-80 rounded-full blur-[64px] transition-all duration-1000 ${
            isConnected
              ? 'scale-105 bg-purple-600/35 opacity-100'
              : isDegraded
                ? 'scale-100 bg-rose-500/25 opacity-90'
                : isBusy
                  ? 'scale-100 animate-pulse bg-amber-500/25 opacity-90'
                  : 'scale-90 bg-violet-900/15 opacity-60'
          }`}
        />

        {/* Layer 2: Secondary inner color wash (no hard border circle) */}
        <div
          aria-hidden
          className={`pointer-events-none absolute size-52 rounded-full blur-2xl transition-all duration-700 ${
            isConnected
              ? 'bg-gradient-to-tr from-purple-500/45 via-fuchsia-400/25 to-cyan-400/30 opacity-100'
              : isDegraded
                ? 'bg-gradient-to-tr from-rose-500/35 to-amber-400/25 opacity-90'
                : isBusy
                  ? 'animate-pulse bg-gradient-to-tr from-amber-400/35 to-purple-500/30 opacity-95'
                  : 'bg-purple-500/10 opacity-40'
          }`}
        />

        {/* Hero GlassButton — children only change on state transition, never every second */}
        <div className="relative z-10 flex items-center justify-center">
          <GlassButton
            size="xl"
            material="tinted"
            aria-label={isConnected || isDegraded ? 'Disconnect' : 'Connect'}
            disabled={!backendReady || (!activeProfile && !isConnected && !isDegraded)}
            onClick={handlePrimaryAction}
            className={`!size-44 !rounded-full !px-0 transition-all duration-500 ${
              isConnected
                ? 'bg-gradient-to-b from-white via-purple-50 to-purple-200 text-[#1b1133] shadow-[0_0_60px_rgba(168,85,247,0.55)]'
                : isDegraded
                  ? 'bg-gradient-to-b from-amber-50 to-rose-200 text-[#2b1018] shadow-[0_0_45px_rgba(244,63,94,0.4)]'
                  : isBusy
                    ? 'bg-amber-500/20 text-amber-100 shadow-[0_0_40px_rgba(245,158,11,0.3)]'
                    : 'bg-white/[0.06] text-white shadow-[0_0_30px_rgba(109,40,217,0.18)] hover:bg-white/[0.1]'
            }`}
          >
            <div className={`flex flex-col items-center justify-center gap-1.5 ${isConnected || isDegraded ? '-translate-y-2' : ''}`}>
              <Power className="size-10 stroke-[2.2]" />
              <span className="text-sm font-semibold tracking-tight">{statusLabel}</span>
            </div>
          </GlassButton>

          {/* Uptime rendered outside GlassSwap so it ticks smoothly every second with zero flicker */}
          {(isConnected || isDegraded) && (
            <span className="pointer-events-none absolute bottom-7 z-20 font-mono text-xs font-medium tracking-wider text-[#1b1133]/70 tabular-nums">
              {formatUptime(connection.uptime_seconds)}
            </span>
          )}
        </div>
      </div>

      {/* Active Server Name & Location (larger, crisp typography matching original XenRay) */}
      <button
        type="button"
        onClick={() => setActivePage('servers')}
        className="relative z-10 mt-7 flex cursor-pointer flex-col items-center gap-1 rounded-xl px-5 py-2 transition-colors hover:bg-white/[0.04]"
      >
        <span className="text-2xl font-bold tracking-tight text-white">
          {connection.step
            ? connection.step
            : activeProfile
              ? activeProfile.name
              : 'Select a Server'}
        </span>
        {activeProfile && (
          <span className="text-sm text-zinc-400">
            {[activeProfile.country || activeProfile.country_code?.toUpperCase(), activeProfile.city]
              .filter(Boolean)
              .join(', ') || activeProfile.protocol.toUpperCase()}
          </span>
        )}
      </button>
    </div>
  )
}
