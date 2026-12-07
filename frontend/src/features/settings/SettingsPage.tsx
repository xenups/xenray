import { useState } from 'react'
import { Download, RefreshCw, Save } from 'lucide-react'
import { Switch } from '@/components/liquid-glass/controls/Switch'
import { GlassButton, GlassTabs } from '@/components/liquid-glass'
import { GlassSelect } from '@/components/liquid-glass/glass-select'
import { GlassInput } from '@/components/liquid-glass/glass-input'
import { toast } from '@/components/liquid-glass/glass-toast'
import { backendCall } from '@/services/ipc'
import { useAppStore } from '@/stores/appStore'
import type { ConnectionMode } from '@/types/ipc'

interface UpdateCheckResult {
  app?: { has_update: boolean; latest_version?: string }
  xray?: { local_version?: string; latest_version?: string; has_update: boolean }
  singbox?: { local_version?: string; latest_version?: string; has_update: boolean }
}

export function SettingsPage({ embedded = false }: { embedded?: boolean }) {
  const { settings, updateSettings, reducedEffects, setReducedEffects, webgl2Supported } = useAppStore()
  const [proxyPort, setProxyPort] = useState(String(settings?.proxy_port ?? 10808))
  const [httpPort, setHttpPort] = useState(String(settings?.http_port ?? 10809))
  const [updates, setUpdates] = useState<UpdateCheckResult | null>(null)
  const [checkingUpdates, setCheckingUpdates] = useState(false)

  if (!settings) {
    return <div className="p-6 text-sm text-zinc-400">Loading settings...</div>
  }

  const handleSavePorts = async () => {
    await updateSettings({
      proxy_port: Number(proxyPort) || 10808,
      http_port: Number(httpPort) || 10809,
    })
    toast.success({ title: 'Ports saved' })
  }

  const handleCheckUpdates = async () => {
    setCheckingUpdates(true)
    try {
      const res = await backendCall<UpdateCheckResult>('updates.check', { target: 'all' }, 45000)
      setUpdates(res)
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Check failed'
      toast.error({ title: 'Update check failed', description: msg })
    } finally {
      setCheckingUpdates(false)
    }
  }

  const handleInstallCore = async (target: 'xray' | 'singbox') => {
    try {
      await backendCall('updates.install', { target }, 120000)
      toast.success({ title: `${target} updated` })
      await handleCheckUpdates()
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Install failed'
      toast.error({ title: 'Update failed', description: msg })
    }
  }

  return (
    <div className={embedded ? 'flex flex-col gap-4' : 'flex h-full flex-col gap-4 overflow-y-auto p-6'}>
      {!embedded && (
        <header>
          <h1 className="text-lg font-semibold text-white">Settings</h1>
          <p className="text-xs text-zinc-400">Core engines, ports, language, and desktop preferences</p>
        </header>
      )}

      {/* Connection Mode & Engines */}
      <section className="space-y-4 rounded-xl border border-white/[0.06] bg-white/[0.03] p-4">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-sm font-medium text-white">Connection Mode</div>
            <div className="text-xs text-zinc-400">System Proxy or full-device TUN VPN</div>
          </div>
          <GlassTabs<ConnectionMode>
            aria-label="Connection mode"
            value={settings.connection_mode}
            onValueChange={(mode) => {
              void updateSettings({ connection_mode: mode })
            }}
            size="sm"
            highlightClassName="bg-purple-600/80"
            options={[
              { value: 'proxy', label: 'Proxy' },
              { value: 'vpn', label: 'VPN' },
            ]}
          />
        </div>

        <div className="grid grid-cols-1 gap-4 border-t border-white/[0.06] pt-4 sm:grid-cols-2">
        <GlassSelect
          label="Language"
          className="w-full"
          value={settings.language}
          onValueChange={(lang) => {
            if (lang) void updateSettings({ language: lang })
          }}
          options={[
            { value: 'en', label: 'English' },
            { value: 'fa', label: 'فارسی (Persian)' },
            { value: 'zh', label: '中文 (Chinese)' },
            { value: 'ru', label: 'Русский (Russian)' },
          ]}
        />

        <GlassSelect
          label="Core Engine"
          className="w-full"
          value={settings.core_engine}
          onValueChange={(engine) => {
            if (engine) void updateSettings({ core_engine: engine })
          }}
          options={[
            { value: 'xray', label: 'Xray-core' },
            { value: 'singbox', label: 'Sing-box' },
          ]}
        />

        <GlassSelect
          label="TUN Engine"
          className="w-full"
          value={settings.tun_engine}
          onValueChange={(engine) => {
            if (engine) void updateSettings({ tun_engine: engine })
          }}
          options={[
            { value: 'xray', label: 'Xray Native TUN' },
            { value: 'singbox', label: 'Sing-box TUN' },
          ]}
        />

        <GlassSelect
          label="Theme Mode"
          className="w-full"
          value={settings.theme_mode}
          onValueChange={(theme) => {
            if (theme) void updateSettings({ theme_mode: theme })
          }}
          options={[
            { value: 'dark', label: 'Dark' },
            { value: 'light', label: 'Light' },
            { value: 'system', label: 'System' },
          ]}
        />
        </div>
      </section>

      {/* Ports */}
      <section className="flex flex-wrap items-end gap-3 rounded-2xl border border-white/10 bg-[#12121b]/90 p-5">
        <div className="min-w-[160px] flex-1">
          <label className="mb-1.5 block text-xs font-medium text-zinc-400">SOCKS5 Port</label>
          <GlassInput size="lg" value={proxyPort} onValueChange={setProxyPort} className="w-full" />
        </div>
        <div className="min-w-[160px] flex-1">
          <label className="mb-1.5 block text-xs font-medium text-zinc-400">HTTP Port</label>
          <GlassInput size="lg" value={httpPort} onValueChange={setHttpPort} className="w-full" />
        </div>
        <GlassButton
          size="lg"
          material="tinted"
          className="bg-violet-600 text-white"
          icon={<Save />}
          iconPosition="start"
          onClick={() => void handleSavePorts()}
        >
          Save Ports
        </GlassButton>
      </section>

      {/* Toggles */}
      <section className="space-y-3 rounded-2xl border border-white/10 bg-[#12121b]/90 p-5">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-sm font-medium text-white">Auto Reconnect</div>
            <div className="text-xs text-zinc-400">Automatically recover dropped connections</div>
          </div>
          <Switch
            checked={settings.auto_reconnect_enabled}
            onChange={(checked) => void updateSettings({ auto_reconnect_enabled: checked })}
            theme="dark"
            color="#8b5cf6"
            size="md"
            label="Auto Reconnect"
          />
        </div>

        <div className="flex items-center justify-between border-t border-white/8 pt-3">
          <div>
            <div className="text-sm font-medium text-white">Remember Close-to-Tray Choice</div>
            <div className="text-xs text-zinc-400">Minimize to tray automatically when closing the window</div>
          </div>
          <Switch
            checked={settings.remember_close_choice}
            onChange={(checked) => void updateSettings({ remember_close_choice: checked })}
            theme="dark"
            color="#8b5cf6"
            size="md"
            label="Remember Close Choice"
          />
        </div>

        <div className="flex items-center justify-between border-t border-white/8 pt-3">
          <div>
            <div className="text-sm font-medium text-white">Reduced Glass Effects</div>
            <div className="text-xs text-zinc-400">
              WebGL2 {webgl2Supported ? 'available' : 'unavailable (CSS fallback active)'}
            </div>
          </div>
          <Switch
            checked={reducedEffects}
            onChange={setReducedEffects}
            theme="dark"
            color="#8b5cf6"
            size="md"
            label="Reduced Effects"
          />
        </div>
      </section>

      {/* Updates */}
      <section className="space-y-3 rounded-2xl border border-white/10 bg-[#12121b]/90 p-5">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-sm font-medium text-white">Core & App Updates</div>
            <div className="text-xs text-zinc-400">Check GitHub releases for Xray, Sing-box, and XenRay</div>
          </div>
          <GlassButton
            size="md"
            disabled={checkingUpdates}
            icon={<RefreshCw className={checkingUpdates ? 'animate-spin' : ''} />}
            iconPosition="start"
            onClick={() => void handleCheckUpdates()}
          >
            Check Updates
          </GlassButton>
        </div>

        {updates && (
          <div className="grid grid-cols-1 gap-2 pt-2 text-xs sm:grid-cols-3">
            <div className="rounded-xl border border-white/8 bg-black/30 p-3">
              <div className="font-medium text-white">XenRay App</div>
              <div className="mt-1 text-zinc-400">
                {updates.app?.has_update ? `Update: ${updates.app.latest_version}` : 'Up to date'}
              </div>
            </div>
            <div className="flex items-center justify-between rounded-xl border border-white/8 bg-black/30 p-3">
              <div>
                <div className="font-medium text-white">Xray-core</div>
                <div className="mt-1 text-zinc-400">{updates.xray?.local_version ?? 'Unknown'}</div>
              </div>
              {updates.xray?.has_update && (
                <GlassButton size="sm" icon={<Download />} onClick={() => void handleInstallCore('xray')}>
                  Update
                </GlassButton>
              )}
            </div>
            <div className="flex items-center justify-between rounded-xl border border-white/8 bg-black/30 p-3">
              <div>
                <div className="font-medium text-white">Sing-box</div>
                <div className="mt-1 text-zinc-400">{updates.singbox?.local_version ?? 'Unknown'}</div>
              </div>
              {updates.singbox?.has_update && (
                <GlassButton size="sm" icon={<Download />} onClick={() => void handleInstallCore('singbox')}>
                  Update
                </GlassButton>
              )}
            </div>
          </div>
        )}
      </section>
    </div>
  )
}
