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
    isAdmin,
    setActivePage,
    connect,
    disconnect,
    requireAdminPrompt,
    handleRestartBackend,
    t,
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
    ? t('app.connected', 'Connected')
    : isDegraded
      ? t('connection.degraded', 'Degraded')
      : connection.step
        ? connection.step
        : connection.state === 'connecting'
          ? t('app.connecting', 'Connecting...')
          : connection.state === 'disconnecting'
            ? t('app.disconnecting', 'Disconnecting...')
            : connection.state === 'reconnecting'
              ? t('connection.reconnecting', 'Reconnecting...')
              : t('app.disconnected', 'Disconnected')

  const handlePrimaryAction = () => {
    if (isConnected || isDegraded || connection.state === 'connecting' || connection.state === 'reconnecting') {
      void disconnect()
    } else if (connection.mode === 'vpn' && !isAdmin) {
      requireAdminPrompt(
        t(
          'admin_dialog.vpn_reason',
          'VPN (TUN) mode requires Administrator privileges to create the virtual network interface.',
        ),
      )
    } else {
      void connect(activeProfile?.id, connection.mode)
    }
  }

  return (
    <div className="relative flex h-full flex-col items-center justify-center px-6 pt-4 select-none">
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

      {/* Multi-color harmonious breathing & pulsing aura + Clear Glass Hero Button */}
      <div className="relative flex items-center justify-center">
        {/* Layer 1: Wide breathing ambient glow */}
        <div
          aria-hidden
          className={`pointer-events-none absolute size-[320px] rounded-full blur-2xl transition-opacity duration-700 ${
            isConnected || isBusy || isDegraded ? 'animate-xenray-breathe' : ''
          }`}
          style={{
            background: isConnected
              ? 'radial-gradient(circle, rgba(168,85,247,0.45) 0%, rgba(56,189,248,0.22) 42%, rgba(11,8,19,0) 72%)'
              : isDegraded
                ? 'radial-gradient(circle, rgba(244,63,94,0.4) 0%, rgba(251,146,60,0.18) 45%, rgba(11,8,19,0) 72%)'
                : isBusy
                  ? 'radial-gradient(circle, rgba(139,92,246,0.42) 0%, rgba(192,132,252,0.24) 45%, rgba(11,8,19,0) 72%)'
                  : 'radial-gradient(circle, rgba(109,40,217,0.18) 0%, rgba(11,8,19,0) 68%)',
          }}
        />

        {/* Layer 2: Slow rotating multi-tone aurora wash (harmonious violet-indigo-cyan, or violet-lavender while connecting) */}
        {(isConnected || isBusy) && (
          <div
            aria-hidden
            className={`pointer-events-none absolute size-[236px] rounded-full blur-2xl ${
              isBusy ? 'animate-xenray-spin-fast opacity-75' : 'animate-xenray-spin opacity-80'
            }`}
            style={{
              background: isConnected
                ? 'conic-gradient(from 0deg, rgba(168,85,247,0.45), rgba(56,189,248,0.38), rgba(124,58,237,0.48), rgba(192,132,252,0.4), rgba(168,85,247,0.45))'
                : 'conic-gradient(from 0deg, rgba(124,58,237,0.45), rgba(167,139,250,0.4), rgba(99,102,241,0.42), rgba(124,58,237,0.45))',
            }}
          />
        )}

        <div className="relative z-10 flex items-center justify-center">
          <GlassButton
            size="xl"
            material="clear"
            tint={isConnected ? 0.18 : isBusy ? 0.22 : 0.32}
            aria-label={isConnected || isDegraded ? 'Disconnect' : 'Connect'}
            disabled={!backendReady || (!activeProfile && !isConnected && !isDegraded)}
            onClick={handlePrimaryAction}
            className={`!size-44 !rounded-full !px-0 text-white transition-shadow duration-500 ${
              isConnected
                ? 'shadow-[0_0_55px_rgba(168,85,247,0.45)]'
                : isDegraded
                  ? 'shadow-[0_0_40px_rgba(244,63,94,0.4)]'
                  : isBusy
                    ? 'shadow-[0_0_40px_rgba(139,92,246,0.38)]'
                    : 'shadow-[0_0_24px_rgba(109,40,217,0.16)]'
            }`}
          >
            <div className={`flex max-w-[140px] flex-col items-center justify-center gap-1 ${isConnected || isDegraded ? '-translate-y-2.5' : ''}`}>
              <Power className="size-10 stroke-[2.2]" />
              <span className="truncate text-center text-[13px] font-semibold tracking-tight">{statusLabel}</span>
            </div>
          </GlassButton>

          {(isConnected || isDegraded) && (
            <span
              data-glass-skip=""
              className="pointer-events-none absolute top-[calc(50%+22px)] z-20 font-mono text-[11px] font-medium tracking-wider text-white/85 tabular-nums"
            >
              {formatUptime(connection.uptime_seconds)}
            </span>
          )}
        </div>
      </div>

      {/* Config Name & Location — lower with clean breathing room */}
      <button
        type="button"
        onClick={() => setActivePage('servers')}
        className="group relative z-10 mt-10 flex w-full max-w-md cursor-pointer flex-col items-center gap-1 px-4 py-2 outline-none"
      >
        <span className="w-full truncate text-center text-[28px] font-light tracking-normal text-white/95 transition-all duration-300 group-hover:text-white group-hover:[text-shadow:0_0_20px_rgba(192,132,252,0.8),0_0_8px_rgba(255,255,255,0.45)]">
          {activeProfile ? activeProfile.name : t('server_list.no_server', 'Select a Server')}
        </span>
        {activeProfile && (
          <span className="text-[13px] font-normal text-zinc-400 transition-colors duration-300 group-hover:text-zinc-300">
            {[activeProfile.country || activeProfile.country_code?.toUpperCase(), activeProfile.city]
              .filter(Boolean)
              .join(', ') || activeProfile.protocol.toUpperCase()}
          </span>
        )}
      </button>
    </div>
  )
}
