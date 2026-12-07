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

      {/* Animated Aura + Pure Liquid Glass Hero Button */}
      <div className="relative flex items-center justify-center">
        {/* Breathing outer ambient glow */}
        <div
          aria-hidden
          className={`pointer-events-none absolute size-64 rounded-full blur-[52px] transition-colors duration-700 ${
            isConnected
              ? 'animate-xenray-breathe bg-purple-600/45'
              : isDegraded
                ? 'animate-xenray-breathe bg-rose-500/35'
                : isBusy
                  ? 'animate-xenray-breathe bg-amber-500/35'
                  : 'bg-violet-900/20 opacity-60'
          }`}
        />

        {/* Rotating conic energy aura behind the clear glass lens */}
        {(isConnected || isBusy || isDegraded) && (
          <div
            aria-hidden
            className={`pointer-events-none absolute size-[196px] rounded-full blur-xl ${
              isBusy ? 'animate-xenray-spin-fast' : 'animate-xenray-spin'
            }`}
            style={{
              background: isConnected
                ? 'conic-gradient(from 0deg, rgba(168,85,247,0.75), rgba(34,211,238,0.5), rgba(109,40,217,0.8), rgba(168,85,247,0.75))'
                : isDegraded
                  ? 'conic-gradient(from 0deg, rgba(244,63,94,0.65), rgba(245,158,11,0.5), rgba(244,63,94,0.65))'
                  : 'conic-gradient(from 0deg, rgba(245,158,11,0.7), rgba(168,85,247,0.55), rgba(245,158,11,0.7))',
            }}
          />
        )}

        {/* Clear GlassButton: preserves WebGL2 glass refraction in all states */}
        <div className="relative z-10 flex items-center justify-center">
          <GlassButton
            size="xl"
            material="clear"
            tint={isConnected ? 0.16 : isBusy ? 0.24 : 0.35}
            aria-label={isConnected || isDegraded ? 'Disconnect' : 'Connect'}
            disabled={!backendReady || (!activeProfile && !isConnected && !isDegraded)}
            onClick={handlePrimaryAction}
            className={`!size-44 !rounded-full !px-0 text-white transition-shadow duration-500 ${
              isConnected
                ? 'shadow-[0_0_55px_rgba(168,85,247,0.45)]'
                : isDegraded
                  ? 'shadow-[0_0_40px_rgba(244,63,94,0.4)]'
                  : isBusy
                    ? 'shadow-[0_0_35px_rgba(245,158,11,0.35)]'
                    : 'shadow-[0_0_24px_rgba(109,40,217,0.18)]'
            }`}
          >
            <div className={`flex flex-col items-center justify-center gap-1 ${isConnected || isDegraded ? '-translate-y-2.5' : ''}`}>
              <Power className="size-10 stroke-[2.2]" />
              <span className="text-sm font-semibold tracking-tight">{statusLabel}</span>
            </div>
          </GlassButton>

          {/* Uptime positioned tightly below Connected without triggering GlassSwap */}
          {(isConnected || isDegraded) && (
            <span className="pointer-events-none absolute top-[calc(50%+24px)] z-20 font-mono text-[11px] font-medium tracking-wider text-white/85 tabular-nums">
              {formatUptime(connection.uptime_seconds)}
            </span>
          )}
        </div>
      </div>

      {/* Wide, bold Server Name & Location */}
      <button
        type="button"
        onClick={() => setActivePage('servers')}
        className="relative z-10 mt-6 flex w-full max-w-md cursor-pointer flex-col items-center gap-1 rounded-xl px-4 py-2 transition-colors hover:bg-white/[0.04]"
      >
        <span className="w-full truncate text-center text-[28px] font-extrabold tracking-wide text-white">
          {connection.step
            ? connection.step
            : activeProfile
              ? activeProfile.name
              : 'Select a Server'}
        </span>
        {activeProfile && (
          <span className="text-sm font-normal text-zinc-400">
            {[activeProfile.country || activeProfile.country_code?.toUpperCase(), activeProfile.city]
              .filter(Boolean)
              .join(', ') || activeProfile.protocol.toUpperCase()}
          </span>
        )}
      </button>
    </div>
  )
}
