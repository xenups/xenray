import { useState } from 'react'
import { Download, RefreshCw, Save } from 'lucide-react'
import { Switch } from '@/components/liquid-glass/controls/Switch'
import { GlassButton, GlassTabs } from '@/components/liquid-glass'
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
  const { settings, appVersion, updateSettings, reducedEffects, setReducedEffects, webgl2Supported, t } = useAppStore()
  const [proxyPort, setProxyPort] = useState(String(settings?.proxy_port ?? 10808))
  const [httpPort, setHttpPort] = useState(String(settings?.http_port ?? 10809))
  const [updates, setUpdates] = useState<UpdateCheckResult | null>(null)
  const [checkingUpdates, setCheckingUpdates] = useState(false)

  if (!settings) {
    return <div className="p-5 text-xs text-zinc-400">{t('settings.loading', 'Loading settings...')}</div>
  }

  const handleSavePorts = async () => {
    await updateSettings({
      proxy_port: Number(proxyPort) || 10808,
      http_port: Number(httpPort) || 10809,
    })
    toast.success({ title: t('settings.ports_saved', 'Ports saved') })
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
    <div className={embedded ? 'flex flex-col gap-3' : 'flex h-full flex-col gap-3 overflow-y-auto p-5 pb-10'}>
      {/* Connectivity Bento */}
      <section className="divide-y divide-white/[0.05] rounded-xl border border-white/[0.06] bg-white/[0.03]">
        <div className="flex items-center justify-between px-4 py-2.5">
          <div>
            <div className="text-[13px] font-medium text-white">{t('settings.connection_mode', 'Connection Mode')}</div>
            <div className="text-[11px] text-zinc-500">{t('settings.connection_mode_desc', 'System Proxy or full-device TUN VPN')}</div>
          </div>
          <GlassTabs<ConnectionMode>
            aria-label="Connection mode"
            value={settings.connection_mode}
            onValueChange={(mode) => void updateSettings({ connection_mode: mode })}
            size="sm"
            highlightClassName="bg-purple-600/85"
            options={[
              { value: 'proxy', label: t('settings.proxy', 'Proxy') },
              { value: 'vpn', label: t('settings.vpn', 'VPN') },
            ]}
          />
        </div>

        <div className="flex items-center justify-between px-4 py-2.5">
          <div>
            <div className="text-[13px] font-medium text-white">{t('settings.tun_engine', 'TUN Engine')}</div>
            <div className="text-[11px] text-zinc-500">{t('settings.tun_engine_desc', 'Virtual interface driver for VPN mode')}</div>
          </div>
          <GlassTabs<string>
            aria-label="TUN engine"
            value={settings.tun_engine}
            onValueChange={(tun_engine) => void updateSettings({ tun_engine })}
            size="sm"
            highlightClassName="bg-purple-600/85"
            options={[
              { value: 'xray', label: 'Xray' },
              { value: 'singbox', label: 'Sing-box' },
            ]}
          />
        </div>

        <div className="flex items-center justify-between px-4 py-2.5">
          <div>
            <div className="text-[13px] font-medium text-white">{t('settings.direct_country', 'Direct Country Bypass')}</div>
            <div className="text-[11px] text-zinc-500">{t('settings.direct_country_desc', 'Bypass proxy for specified country traffic')}</div>
          </div>
          <select
            aria-label="Direct Country"
            value={settings.direct_country || 'none'}
            onChange={(e) => {
              const val = e.target.value
              void updateSettings({ direct_country: val === 'none' ? '' : val })
            }}
            className="h-8 cursor-pointer rounded-lg border border-white/10 bg-[#141022] px-2.5 text-xs text-white outline-none focus:border-purple-500/60"
          >
            <option value="none">{t('countries.none', 'None')}</option>
            <option value="ir">{t('countries.ir', 'Iran (ir)')}</option>
            <option value="cn">{t('countries.cn', 'China (cn)')}</option>
            <option value="ru">{t('countries.ru', 'Russia (ru)')}</option>
          </select>
        </div>

        <div className="flex items-center justify-between gap-3 px-4 py-2.5">
          <div>
            <div className="text-[13px] font-medium text-white">{t('settings.local_ports', 'Local Ports')}</div>
            <div className="text-[11px] text-zinc-500">{t('settings.local_ports_desc', 'SOCKS5 & HTTP inbound ports')}</div>
          </div>
          <div className="flex items-center gap-2">
            <input
              type="number"
              aria-label="SOCKS5 Port"
              value={proxyPort}
              onChange={(e) => setProxyPort(e.target.value)}
              className="h-8 w-20 rounded-lg border border-white/10 bg-black/40 px-2.5 text-center font-mono text-xs text-white outline-none focus:border-purple-500/60"
            />
            <input
              type="number"
              aria-label="HTTP Port"
              value={httpPort}
              onChange={(e) => setHttpPort(e.target.value)}
              className="h-8 w-20 rounded-lg border border-white/10 bg-black/40 px-2.5 text-center font-mono text-xs text-white outline-none focus:border-purple-500/60"
            />
            <GlassButton
              size="sm"
              material="tinted"
              className="bg-purple-600 text-white"
              icon={<Save />}
              iconPosition="start"
              onClick={() => void handleSavePorts()}
            >
              {t('settings.save', 'Save')}
            </GlassButton>
          </div>
        </div>
      </section>

      {/* Preferences Bento */}
      <section className="divide-y divide-white/[0.05] rounded-xl border border-white/[0.06] bg-white/[0.03]">
        <div className="flex items-center justify-between px-4 py-2.5">
          <div>
            <div className="text-[13px] font-medium text-white">{t('settings.language', 'Language')}</div>
            <div className="text-[11px] text-zinc-500">{t('settings.language_desc', 'Interface localization')}</div>
          </div>
          <select
            aria-label="Language"
            value={settings.language}
            onChange={(e) => void updateSettings({ language: e.target.value })}
            className="h-8 cursor-pointer rounded-lg border border-white/10 bg-[#141022] px-2.5 text-xs text-white outline-none focus:border-purple-500/60"
          >
            <option value="en">English</option>
            <option value="fa">فارسی</option>
            <option value="zh">中文</option>
            <option value="ru">Русский</option>
          </select>
        </div>

        <div className="flex items-center justify-between px-4 py-2.5">
          <div>
            <div className="text-[13px] font-medium text-white">{t('settings.auto_reconnect', 'Auto Reconnect')}</div>
            <div className="text-[11px] text-zinc-500">{t('settings.auto_reconnect_desc', 'Recover dropped connections automatically')}</div>
          </div>
          <Switch
            checked={settings.auto_reconnect_enabled}
            onChange={(checked) => void updateSettings({ auto_reconnect_enabled: checked })}
            theme="dark"
            color="#9333ea"
            size="sm"
            label=""
          />
        </div>

        <div className="flex items-center justify-between px-4 py-2.5">
          <div>
            <div className="text-[13px] font-medium text-white">{t('settings.minimize_to_tray', 'Minimize to Tray on Close')}</div>
            <div className="text-[11px] text-zinc-500">{t('settings.minimize_to_tray_desc', 'Keep VPN active when closing window')}</div>
          </div>
          <Switch
            checked={settings.remember_close_choice}
            onChange={(checked) => void updateSettings({ remember_close_choice: checked })}
            theme="dark"
            color="#9333ea"
            size="sm"
            label=""
          />
        </div>

        <div className="flex items-center justify-between px-4 py-2.5">
          <div>
            <div className="text-[13px] font-medium text-white">{t('settings.reduced_effects', 'Reduced Glass Effects')}</div>
            <div className="text-[11px] text-zinc-500">
              WebGL2 {webgl2Supported ? t('settings.webgl_active', 'active') : t('settings.webgl_fallback', 'unavailable (CSS fallback)')}
            </div>
          </div>
          <Switch
            checked={reducedEffects}
            onChange={setReducedEffects}
            theme="dark"
            color="#9333ea"
            size="sm"
            label=""
          />
        </div>
      </section>

      {/* Updates Bento */}
      <section className="rounded-xl border border-white/[0.06] bg-white/[0.03] px-4 py-3">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-[13px] font-medium text-white">{t('settings.updates', 'Updates & Core Binaries')}</div>
            <div className="text-[11px] text-zinc-500">XenRay v{appVersion}</div>
          </div>
          <GlassButton
            size="sm"
            material="tinted"
            className="bg-[#251e3d] text-white"
            disabled={checkingUpdates}
            icon={<RefreshCw className={checkingUpdates ? 'animate-spin' : ''} />}
            iconPosition="start"
            onClick={() => void handleCheckUpdates()}
          >
            {t('settings.check_updates', 'Check')}
          </GlassButton>
        </div>

        {updates && (
          <div className="mt-3 grid grid-cols-3 gap-2 text-[11px]">
            <div className="rounded-lg border border-white/[0.05] bg-black/25 p-2.5">
              <div className="font-medium text-white">XenRay</div>
              <div className="mt-0.5 text-zinc-400">
                {updates.app?.has_update ? `v${updates.app.latest_version}` : 'Latest'}
              </div>
            </div>
            <div className="flex items-center justify-between rounded-lg border border-white/[0.05] bg-black/25 p-2.5">
              <div>
                <div className="font-medium text-white">Xray</div>
                <div className="mt-0.5 text-zinc-400">{updates.xray?.local_version ?? '—'}</div>
              </div>
              {updates.xray?.has_update && (
                <GlassButton size="sm" className="w-7 !px-0" icon={<Download />} onClick={() => void handleInstallCore('xray')} />
              )}
            </div>
            <div className="flex items-center justify-between rounded-lg border border-white/[0.05] bg-black/25 p-2.5">
              <div>
                <div className="font-medium text-white">Sing-box</div>
                <div className="mt-0.5 text-zinc-400">{updates.singbox?.local_version ?? '—'}</div>
              </div>
              {updates.singbox?.has_update && (
                <GlassButton size="sm" className="w-7 !px-0" icon={<Download />} onClick={() => void handleInstallCore('singbox')} />
              )}
            </div>
          </div>
        )}
      </section>
    </div>
  )
}
