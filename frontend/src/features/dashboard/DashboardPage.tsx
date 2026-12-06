import {
  Activity,
  ArrowDown,
  ArrowUp,
  Clock,
  Gauge,
  Power,
  RefreshCw,
  Server,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react'
import { GlassBadge, GlassButton, GlassCard, GlassTabs } from '@/components/liquid-glass'
import { GlassSelect } from '@/components/liquid-glass/glass-select'
import { useAppStore } from '@/stores/appStore'
import type { ConnectionMode } from '@/types/ipc'

function formatUptime(seconds: number): string {
  const hrs = Math.floor(seconds / 3600)
  const mins = Math.floor((seconds % 3600) / 60)
  const secs = seconds % 60
  return [hrs, mins, secs].map((v) => String(v).padStart(2, '0')).join(':')
}

export function DashboardPage() {
  const {
    connection,
    stats,
    profiles,
    pingResults,
    backendReady,
    backendError,
    isAdmin,
    setActivePage,
    connect,
    disconnect,
    selectProfile,
    pingProfile,
    updateSettings,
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

  const activePing = activeProfile ? pingResults[activeProfile.id] : undefined
  const pingLabel = activePing
    ? activePing.success && activePing.latency_ms !== null
      ? `${activePing.latency_ms} ms`
      : activePing.result || 'Failed'
    : activeProfile?.latency != null
      ? `${activeProfile.latency} ms`
      : '—'

  const glowClass =
    connection.state === 'connected'
      ? 'from-violet-600/30 via-purple-600/15 to-transparent'
      : connection.state === 'connecting' || connection.state === 'reconnecting'
        ? 'from-amber-500/25 via-violet-600/15 to-transparent'
        : connection.state === 'degraded'
          ? 'from-rose-600/25 via-amber-500/15 to-transparent'
          : 'from-zinc-700/15 via-violet-950/10 to-transparent'

  const buttonColor = isConnected
    ? 'bg-emerald-600 text-white'
    : isBusy
      ? 'bg-amber-600 text-white'
      : 'bg-violet-600 text-white'

  const buttonLabel = isConnected
    ? 'Disconnect'
    : connection.state === 'connecting'
      ? 'Cancel'
      : connection.state === 'disconnecting'
        ? 'Disconnecting...'
        : 'Connect'

  const handlePrimaryAction = () => {
    if (isConnected || connection.state === 'connecting' || connection.state === 'reconnecting') {
      void disconnect()
    } else {
      void connect(activeProfile?.id, connection.mode)
    }
  }

  return (
    <div className="relative flex h-full flex-col gap-4 overflow-y-auto p-6">
      {/* Ambient backdrop so clear glass controls have real colour to refract */}
      <div
        aria-hidden
        className={`pointer-events-none absolute inset-x-0 top-0 h-72 bg-radial-[at_50%_0%] ${glowClass} transition-colors duration-500`}
      />

      {backendError && (
        <div className="relative z-10 flex items-center justify-between gap-3 rounded-2xl border border-rose-500/30 bg-rose-950/50 px-4 py-3 text-sm text-rose-200">
          <div className="flex items-center gap-2.5">
            <ShieldAlert className="size-4 shrink-0 text-rose-400" />
            <span>Backend unavailable: {backendError}</span>
          </div>
          <GlassButton size="sm" material="tinted" className="bg-rose-600 text-white" onClick={() => void handleRestartBackend()}>
            Restart Core
          </GlassButton>
        </div>
      )}

      {/* Top Bar */}
      <header className="relative z-10 flex h-12 items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold tracking-tight text-white">Dashboard</h1>
          <p className="text-xs text-zinc-400">
            Engine: <span className="font-medium text-zinc-200 uppercase">{connection.core_engine}</span>
            {connection.mode === 'vpn' && (
              <>
                {' '}
                · TUN: <span className="font-medium text-zinc-200 uppercase">{connection.tun_engine}</span>
              </>
            )}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <GlassTabs<ConnectionMode>
            aria-label="Connection mode"
            value={connection.mode}
            onValueChange={(mode) => {
              void updateSettings({ connection_mode: mode })
            }}
            size="md"
            highlightClassName="bg-violet-600/80"
            options={[
              { value: 'proxy', label: 'Proxy' },
              { value: 'vpn', label: 'VPN' },
            ]}
          />
          {connection.mode === 'vpn' && !isAdmin && (
            <GlassBadge className="bg-amber-500/20 text-amber-200">Admin</GlassBadge>
          )}
        </div>
      </header>

      {/* Hero Connection Card */}
      <GlassCard className="relative z-10 p-6">
        <div className="flex flex-wrap items-center justify-between gap-6">
          <div className="min-w-0 flex-1 space-y-2">
            <div className="flex items-center gap-2">
              {isConnected ? (
                <ShieldCheck className="size-5 text-emerald-400" />
              ) : (
                <Activity className="size-5 text-violet-400" />
              )}
              <span className="text-xl font-semibold tracking-tight text-white capitalize">
                {connection.state}
              </span>
            </div>

            <p className="text-sm text-zinc-300">
              {connection.step
                ? connection.step
                : activeProfile
                  ? `${activeProfile.name} (${activeProfile.protocol.toUpperCase() || 'CONFIG'})`
                  : 'No server profile selected'}
            </p>

            {activeProfile && (
              <div className="flex flex-wrap items-center gap-3 pt-1 text-xs text-zinc-400">
                <span>
                  {activeProfile.country || 'Unknown'}
                  {activeProfile.city ? ` · ${activeProfile.city}` : ''}
                </span>
                {activeProfile.server && <span className="font-mono text-zinc-500">{activeProfile.server}</span>}
              </div>
            )}
          </div>

          <div className="flex items-center gap-3">
            <GlassButton
              size="lg"
              material="tinted"
              className={buttonColor}
              disabled={!backendReady || (!activeProfile && !isConnected)}
              icon={<Power />}
              iconPosition="start"
              onClick={handlePrimaryAction}
            >
              {buttonLabel}
            </GlassButton>
          </div>
        </div>
      </GlassCard>

      {/* Quick Server Selector & Ping */}
      <section className="relative z-10 flex flex-wrap items-end justify-between gap-3 rounded-2xl border border-white/10 bg-[#12121b]/90 p-4">
        <div className="min-w-[240px] flex-1">
          <GlassSelect
            label="Active Server"
            placeholder="Select a server profile"
            className="w-full"
            value={activeProfile?.id ?? null}
            onValueChange={(id) => {
              if (id) void selectProfile(id)
            }}
            options={profiles.map((p) => ({
              value: p.id,
              label: `${p.name}${p.country_code ? ` (${p.country_code.toUpperCase()})` : ''}`,
            }))}
          />
        </div>

        <div className="flex items-center gap-2">
          <GlassButton
            size="lg"
            disabled={!activeProfile}
            icon={<RefreshCw />}
            iconPosition="start"
            onClick={() => activeProfile && void pingProfile(activeProfile.id)}
          >
            Test Ping
          </GlassButton>
          <GlassButton
            size="lg"
            icon={<Server />}
            iconPosition="start"
            onClick={() => setActivePage('servers')}
          >
            Manage
          </GlassButton>
        </div>
      </section>

      {/* Live Telemetry Row */}
      <section className="relative z-10 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div className="rounded-2xl border border-white/10 bg-[#12121b]/90 p-4">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <ArrowDown className="size-3.5 text-emerald-400" />
            <span>Download</span>
          </div>
          <div className="mt-2 font-mono text-lg font-semibold text-white">{stats.download_speed}</div>
        </div>

        <div className="rounded-2xl border border-white/10 bg-[#12121b]/90 p-4">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <ArrowUp className="size-3.5 text-violet-400" />
            <span>Upload</span>
          </div>
          <div className="mt-2 font-mono text-lg font-semibold text-white">{stats.upload_speed}</div>
        </div>

        <div className="rounded-2xl border border-white/10 bg-[#12121b]/90 p-4">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <Gauge className="size-3.5 text-sky-400" />
            <span>Latency</span>
          </div>
          <div className="mt-2 font-mono text-lg font-semibold text-white">{pingLabel}</div>
        </div>

        <div className="rounded-2xl border border-white/10 bg-[#12121b]/90 p-4">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <Clock className="size-3.5 text-amber-400" />
            <span>Uptime</span>
          </div>
          <div className="mt-2 font-mono text-lg font-semibold text-white">
            {formatUptime(connection.uptime_seconds)}
          </div>
        </div>
      </section>

      {/* Diagnostics / Total Traffic */}
      <section className="relative z-10 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/10 bg-[#12121b]/90 px-4 py-3 text-xs text-zinc-400">
        <div className="flex items-center gap-4">
          <span>
            Total Down: <strong className="font-mono text-zinc-200">{stats.total_download ?? '0 B'}</strong>
          </span>
          <span>
            Total Up: <strong className="font-mono text-zinc-200">{stats.total_upload ?? '0 B'}</strong>
          </span>
        </div>
        <button
          type="button"
          onClick={() => setActivePage('statistics')}
          className="cursor-pointer font-medium text-violet-400 hover:text-violet-300"
        >
          View Statistics →
        </button>
      </section>
    </div>
  )
}
