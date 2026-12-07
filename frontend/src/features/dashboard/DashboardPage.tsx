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

  const isConnected = connection.state === 'connected' || connection.state === 'degraded'
  const isBusy =
    connection.state === 'connecting' ||
    connection.state === 'disconnecting' ||
    connection.state === 'reconnecting'

  const statusLabel = isConnected
    ? 'Connected'
    : connection.state === 'connecting'
      ? 'Connecting...'
      : connection.state === 'disconnecting'
        ? 'Disconnecting...'
        : connection.state === 'reconnecting'
          ? 'Reconnecting...'
          : 'Disconnected'

  const handlePrimaryAction = () => {
    if (isConnected || connection.state === 'connecting' || connection.state === 'reconnecting') {
      void disconnect()
    } else {
      void connect(activeProfile?.id, connection.mode)
    }
  }

  return (
    <div className="relative flex h-full flex-col items-center justify-center px-6 pb-4 select-none">
      {backendError && (
        <div className="absolute inset-x-6 top-2 flex items-center justify-between gap-2 rounded-xl border border-rose-500/30 bg-rose-950/50 px-3 py-2 text-xs text-rose-200">
          <div className="flex items-center gap-2 truncate">
            <ShieldAlert className="size-4 shrink-0 text-rose-400" />
            <span className="truncate">{backendError}</span>
          </div>
          <GlassButton size="sm" material="tinted" className="bg-rose-600 text-white" onClick={() => void handleRestartBackend()}>
            Restart
          </GlassButton>
        </div>
      )}

      {/* Soft ambient aura behind hero button */}
      <div
        aria-hidden
        className={`pointer-events-none absolute size-64 rounded-full blur-3xl transition-opacity duration-500 ${
          isConnected
            ? 'bg-purple-500/35 opacity-100'
            : isBusy
              ? 'bg-amber-500/25 opacity-90'
              : 'bg-purple-700/15 opacity-60'
        }`}
      />

      {/* Central Circular Power Button */}
      <GlassButton
        size="xl"
        material="tinted"
        aria-label={isConnected ? 'Disconnect' : 'Connect'}
        disabled={!backendReady || (!activeProfile && !isConnected)}
        onClick={handlePrimaryAction}
        className={`relative z-10 !size-36 !rounded-full !px-0 transition-all duration-300 ${
          isConnected
            ? 'bg-gradient-to-b from-white to-purple-100 text-[#1e1435] shadow-[0_0_48px_rgba(168,85,247,0.55)]'
            : isBusy
              ? 'bg-amber-500/25 text-amber-100 ring-1 ring-amber-400/40'
              : 'bg-white/[0.06] text-white ring-1 ring-white/15 hover:bg-white/[0.1]'
        }`}
      >
        <div className="flex flex-col items-center justify-center gap-1">
          <Power className="size-8 stroke-[2.2]" />
          <span className="text-[13px] font-semibold tracking-tight">{statusLabel}</span>
          {isConnected && (
            <span className="font-mono text-[11px] opacity-65">{formatUptime(connection.uptime_seconds)}</span>
          )}
        </div>
      </GlassButton>

      {/* Active Server Name & Location */}
      <button
        type="button"
        onClick={() => setActivePage('servers')}
        className="relative z-10 mt-6 flex cursor-pointer flex-col items-center gap-1 rounded-xl px-4 py-1.5 transition-colors hover:bg-white/[0.04]"
      >
        <span className="text-xl font-semibold tracking-tight text-white">
          {connection.step
            ? connection.step
            : activeProfile
              ? activeProfile.name
              : 'Select a Server'}
        </span>
        {activeProfile && (
          <span className="text-xs text-zinc-400">
            {[activeProfile.country || activeProfile.country_code?.toUpperCase(), activeProfile.city]
              .filter(Boolean)
              .join(', ') || activeProfile.protocol.toUpperCase()}
          </span>
        )}
      </button>
    </div>
  )
}
