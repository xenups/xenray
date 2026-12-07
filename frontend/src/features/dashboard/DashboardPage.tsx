import { ArrowDown, ArrowUp, Power, RefreshCw, ShieldAlert } from 'lucide-react'
import { GlassButton, GlassTabs } from '@/components/liquid-glass'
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
    <div className="flex h-full flex-col justify-between p-8">
      {/* Top Bar */}
      <header className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-base font-semibold text-white">Dashboard</h1>
          <p className="text-xs text-zinc-500">
            {connection.core_engine.toUpperCase()}
            {connection.mode === 'vpn' ? ` · ${connection.tun_engine.toUpperCase()} TUN` : ' · Proxy'}
          </p>
        </div>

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
      </header>

      {backendError && (
        <div className="flex items-center justify-between gap-3 rounded-xl border border-rose-500/30 bg-rose-950/40 px-4 py-2.5 text-xs text-rose-200">
          <div className="flex items-center gap-2">
            <ShieldAlert className="size-4 shrink-0 text-rose-400" />
            <span>{backendError}</span>
          </div>
          <GlassButton size="sm" material="tinted" className="bg-rose-600 text-white" onClick={() => void handleRestartBackend()}>
            Restart
          </GlassButton>
        </div>
      )}

      {/* Center Hero */}
      <div className="mx-auto flex w-full max-w-md flex-col items-center gap-6 text-center">
        <div className="space-y-1.5">
          <div className="text-2xl font-semibold tracking-tight text-white capitalize">{connection.state}</div>
          <div className="text-sm text-zinc-400">
            {connection.step
              ? connection.step
              : activeProfile
                ? activeProfile.name
                : 'No server selected'}
          </div>
        </div>

        <GlassButton
          size="xl"
          material="tinted"
          className={buttonColor}
          disabled={!backendReady || (!activeProfile && !isConnected)}
          icon={<Power />}
          iconPosition="start"
          onClick={handlePrimaryAction}
        >
          {buttonLabel}
        </GlassButton>

        <div className="flex w-full items-end gap-2 text-left">
          <div className="min-w-0 flex-1">
            <GlassSelect
              label="Server"
              placeholder={profiles.length === 0 ? 'Add a server in Servers tab' : 'Select server'}
              className="w-full"
              value={activeProfile?.id ?? null}
              onValueChange={(id) => {
                if (id) void selectProfile(id)
              }}
              options={profiles.map((p) => ({
                value: p.id,
                label: p.name,
              }))}
            />
          </div>
          <GlassButton
            size="lg"
            aria-label="Test ping"
            className="w-12 !px-0"
            disabled={!activeProfile}
            icon={<RefreshCw />}
            onClick={() => activeProfile && void pingProfile(activeProfile.id)}
          />
        </div>

        {profiles.length === 0 && (
          <button
            type="button"
            onClick={() => setActivePage('servers')}
            className="cursor-pointer text-xs text-violet-400 hover:text-violet-300"
          >
            + Add or import servers
          </button>
        )}
      </div>

      {/* Minimal Footer Metrics */}
      <footer className="flex items-center justify-between border-t border-white/6 pt-4 text-xs text-zinc-400">
        <div className="flex items-center gap-5">
          <span className="flex items-center gap-1.5 font-mono">
            <ArrowDown className="size-3.5 text-emerald-400" />
            {stats.download_speed}
          </span>
          <span className="flex items-center gap-1.5 font-mono">
            <ArrowUp className="size-3.5 text-violet-400" />
            {stats.upload_speed}
          </span>
        </div>

        <div className="flex items-center gap-5 font-mono">
          <span>Ping: {pingLabel}</span>
          <span>{formatUptime(connection.uptime_seconds)}</span>
        </div>
      </footer>
    </div>
  )
}
