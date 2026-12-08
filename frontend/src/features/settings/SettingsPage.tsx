import { useState } from 'react'
import {
  Check,
  ChevronRight,
  Cpu,
  Download,
  Globe,
  Network,
  Radio,
  RefreshCw,
  Route,
  Shield,
  Wifi,
} from 'lucide-react'
import { Switch } from '@/components/liquid-glass/controls/Switch'
import { GlassButton } from '@/components/liquid-glass'
import { toast } from '@/components/liquid-glass/glass-toast'
import { backendCall } from '@/services/ipc'
import { useAppStore } from '@/stores/appStore'

interface UpdateCheckResult {
  app?: { has_update: boolean; current_version?: string; latest_version?: string; download_url?: string | null }
  xray?: { local_version?: string; latest_version?: string; has_update: boolean }
  singbox?: { local_version?: string; latest_version?: string; has_update: boolean }
}

interface SettingsPageProps {
  embedded?: boolean
  onOpenRouting?: () => void
  onOpenDns?: () => void
}

export function SettingsPage({ embedded = false, onOpenRouting, onOpenDns }: SettingsPageProps) {
  const {
    settings,
    appVersion,
    isAdmin,
    updateSettings,
    requireAdminPrompt,
    reducedEffects,
    setReducedEffects,
    webgl2Supported,
    t,
  } = useAppStore()
  const [proxyPort, setProxyPort] = useState(String(settings?.proxy_port ?? 10808))
  const [httpPort, setHttpPort] = useState(String(settings?.http_port ?? 10809))
  const [updates, setUpdates] = useState<UpdateCheckResult | null>(null)
  const [checkingUpdates, setCheckingUpdates] = useState(false)
  const [installingTarget, setInstallingTarget] = useState<'app' | 'xray' | 'singbox' | null>(null)

  if (!settings) {
    return <div className="p-5 text-xs text-zinc-400">{t('settings.loading', 'Loading settings...')}</div>
  }

  const handleSaveSocksPort = async () => {
    await updateSettings({ proxy_port: Number(proxyPort) || 10808 })
    toast.success({ title: t('settings.ports_saved', 'SOCKS port saved') })
  }

  const handleSaveHttpPort = async () => {
    await updateSettings({ http_port: Number(httpPort) || 10809 })
    toast.success({ title: t('settings.ports_saved', 'HTTP port saved') })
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

  const handleInstallUpdate = async (target: 'app' | 'xray' | 'singbox') => {
    setInstallingTarget(target)
    try {
      await backendCall(
        'updates.install',
        {
          target,
          ...(target === 'app' && updates?.app?.download_url
            ? { download_url: updates.app.download_url }
            : {}),
        },
        180000,
      )
      toast.success({ title: `${target === 'app' ? 'XenRay' : target} updated` })
      if (target !== 'app') {
        await handleCheckUpdates()
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Install failed'
      if (!isAdmin && msg.toLowerCase().includes('administrator')) {
        requireAdminPrompt(msg)
      } else {
        toast.error({ title: 'Update failed', description: msg })
      }
    } finally {
      setInstallingTarget(null)
    }
  }

  return (
    <div className={embedded ? 'flex flex-col gap-3' : 'flex h-full flex-col gap-3 overflow-y-auto p-5 pb-10'}>
      {/* Connectivity Settings (matches original XenRay screenshot order) */}
      <section className="rounded-2xl border border-white/[0.06] bg-white/[0.02] p-4">
        <div className="mb-3 flex items-center gap-2.5 border-b border-white/[0.06] pb-3">
          <Radio className="size-4 text-purple-400" />
          <h2 className="text-sm font-semibold text-white">
            {t('settings.connectivity_title', 'Connectivity Settings')}
          </h2>
        </div>

        <div className="space-y-2.5">
          {/* 1. Connection Mode */}
          <div className="flex items-center justify-between gap-3 rounded-xl bg-white/[0.04] px-4 py-3">
            <div className="flex items-center gap-3">
              <Shield className="size-4 shrink-0 text-zinc-400" />
              <div>
                <div className="text-[13px] font-medium text-white">{t('settings.connection_mode', 'Connection Mode')}</div>
                <div className="text-[11px] text-zinc-500">{t('settings.connection_mode_desc', 'Toggle between TUN/VPN and System Proxy')}</div>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <span className={`text-xs ${settings.connection_mode === 'vpn' ? 'font-medium text-white' : 'text-zinc-500'}`}>
                {t('settings.vpn', 'VPN')}
              </span>
              <Switch
                checked={settings.connection_mode === 'proxy'}
                onChange={(checked) => {
                  const nextMode = checked ? 'proxy' : 'vpn'
                  if (nextMode === 'vpn' && !isAdmin) {
                    requireAdminPrompt(
                      t(
                        'admin_dialog.vpn_reason',
                        'VPN (TUN) mode requires Administrator privileges to create the virtual network interface.',
                      ),
                    )
                    return
                  }
                  void updateSettings({ connection_mode: nextMode })
                }}
                theme="dark"
                color="#9333ea"
                size="sm"
                label=""
              />
              <span className={`text-xs ${settings.connection_mode === 'proxy' ? 'font-medium text-white' : 'text-zinc-500'}`}>
                {t('settings.proxy', 'Proxy')}
              </span>
            </div>
          </div>

          {/* 2. SOCKS Port */}
          <div className="flex items-center justify-between gap-3 rounded-xl bg-white/[0.04] px-4 py-3">
            <div className="flex items-center gap-3">
              <Network className="size-4 shrink-0 text-zinc-400" />
              <div>
                <div className="text-[13px] font-medium text-white">{t('settings.socks_port', 'SOCKS Port')}</div>
                <div className="text-[11px] text-zinc-500">{t('settings.socks_port_desc', 'Local SOCKS5 proxy port')}</div>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <input
                type="number"
                aria-label="SOCKS5 Port"
                value={proxyPort}
                onChange={(e) => setProxyPort(e.target.value)}
                className="h-8 w-24 rounded-lg border border-white/10 bg-black/35 px-2.5 text-center font-mono text-xs text-white outline-none focus:border-purple-500/60"
              />
              <button
                type="button"
                aria-label="Save SOCKS Port"
                onClick={() => void handleSaveSocksPort()}
                className="flex size-8 cursor-pointer items-center justify-center rounded-lg text-purple-300 transition-colors hover:bg-purple-500/20 hover:text-white"
              >
                <Check className="size-4" />
              </button>
            </div>
          </div>

          {/* 3. HTTP Proxy Port */}
          <div className="flex items-center justify-between gap-3 rounded-xl bg-white/[0.04] px-4 py-3">
            <div className="flex items-center gap-3">
              <span className="w-4 shrink-0 text-center font-mono text-[9px] font-bold text-zinc-400">HTTP</span>
              <div>
                <div className="text-[13px] font-medium text-white">{t('settings.http_port', 'HTTP Proxy Port')}</div>
                <div className="text-[11px] text-zinc-500">{t('settings.http_port_desc', 'Local HTTP/HTTPS proxy port')}</div>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <input
                type="number"
                aria-label="HTTP Port"
                value={httpPort}
                onChange={(e) => setHttpPort(e.target.value)}
                className="h-8 w-24 rounded-lg border border-white/10 bg-black/35 px-2.5 text-center font-mono text-xs text-white outline-none focus:border-purple-500/60"
              />
              <button
                type="button"
                aria-label="Save HTTP Port"
                onClick={() => void handleSaveHttpPort()}
                className="flex size-8 cursor-pointer items-center justify-center rounded-lg text-purple-300 transition-colors hover:bg-purple-500/20 hover:text-white"
              >
                <Check className="size-4" />
              </button>
            </div>
          </div>

          {/* 4. Allow LAN Sharing */}
          <div className="flex items-center justify-between gap-3 rounded-xl bg-white/[0.04] px-4 py-3">
            <div className="flex items-center gap-3">
              <Wifi className="size-4 shrink-0 text-zinc-400" />
              <div>
                <div className="text-[13px] font-medium text-white">{t('settings.allow_lan', 'Allow LAN Sharing')}</div>
                <div className="text-[11px] text-zinc-500">{t('settings.allow_lan_desc', "Let other devices on your local network use this system's proxy")}</div>
              </div>
            </div>
            <Switch
              checked={settings.allow_lan}
              onChange={(checked) => void updateSettings({ allow_lan: checked })}
              theme="dark"
              color="#9333ea"
              size="sm"
              label=""
            />
          </div>

          {/* 5. TUN Engine */}
          <div className="flex items-center justify-between gap-3 rounded-xl bg-white/[0.04] px-4 py-3">
            <div className="flex items-center gap-3">
              <Cpu className="size-4 shrink-0 text-zinc-400" />
              <div>
                <div className="text-[13px] font-medium text-white">{t('settings.tun_engine', 'TUN Engine')}</div>
                <div className="text-[11px] text-zinc-500">{t('settings.tun_engine_desc', 'Virtual interface driver for VPN mode')}</div>
              </div>
            </div>
            <select
              aria-label="TUN engine"
              value={settings.tun_engine}
              onChange={(e) => void updateSettings({ tun_engine: e.target.value })}
              className="h-8 cursor-pointer rounded-lg border border-white/10 bg-[#141022] px-2.5 text-xs text-white outline-none focus:border-purple-500/60"
            >
              <option value="xray">Xray</option>
              <option value="singbox">Sing-box</option>
            </select>
          </div>

          {/* 6. Direct Country Bypass */}
          <div className="flex items-center justify-between gap-3 rounded-xl bg-white/[0.04] px-4 py-3">
            <div className="flex items-center gap-3">
              <Globe className="size-4 shrink-0 text-zinc-400" />
              <div>
                <div className="text-[13px] font-medium text-white">{t('settings.direct_country', 'Direct Country Bypass')}</div>
                <div className="text-[11px] text-zinc-500">{t('settings.direct_country_desc', 'Bypass proxy for specified country traffic')}</div>
              </div>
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
        </div>
      </section>

      {/* Routing & Anti-Leak Bento (after Connectivity Settings) */}
      {(onOpenRouting || onOpenDns) && (
        <section className="divide-y divide-white/[0.05] rounded-2xl border border-white/[0.06] bg-white/[0.02]">
          {onOpenRouting && (
            <button
              type="button"
              onClick={onOpenRouting}
              className="flex w-full cursor-pointer items-center justify-between px-4 py-3 text-start transition-colors hover:bg-white/[0.04]"
            >
              <div className="flex items-center gap-3">
                <Route className="size-4 text-purple-400" />
                <div>
                  <div className="text-[13px] font-medium text-white">
                    {t('settings.routing_rules', 'Custom Routing Rules')}
                  </div>
                  <div className="text-[11px] text-zinc-500">
                    {t('settings.routing_description', 'Configure domain, IP, and country routing rules')}
                  </div>
                </div>
              </div>
              <ChevronRight className="size-4 text-zinc-500 rtl:rotate-180" />
            </button>
          )}

          {onOpenDns && (
            <button
              type="button"
              onClick={onOpenDns}
              className="flex w-full cursor-pointer items-center justify-between px-4 py-3 text-start transition-colors hover:bg-white/[0.04]"
            >
              <div className="flex items-center gap-3">
                <Globe className="size-4 text-purple-400" />
                <div>
                  <div className="text-[13px] font-medium text-white">
                    {t('settings.dns_manager', 'DNS Management')}
                  </div>
                  <div className="text-[11px] text-zinc-500">
                    {t('dns.subtitle', 'Configure custom DNS servers and resolution')}
                  </div>
                </div>
              </div>
              <ChevronRight className="size-4 text-zinc-500 rtl:rotate-180" />
            </button>
          )}
        </section>
      )}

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
            <div className="text-[13px] font-medium text-white">{t('settings.add_to_startup', 'Add to Startup')}</div>
            <div className="text-[11px] text-zinc-500">{t('settings.add_to_startup_desc', 'Launch XenRay automatically on system login')}</div>
          </div>
          <Switch
            checked={Boolean(settings.startup_enabled)}
            onChange={(checked) => {
              void updateSettings({ startup_enabled: checked }).then((ok) => {
                if (ok) {
                  toast.success({ title: t('settings.startup_saved', 'Startup setting updated') })
                }
              })
            }}
            theme="dark"
            color="#9333ea"
            size="sm"
            label=""
          />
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
            <div className="flex items-center justify-between rounded-lg border border-white/[0.05] bg-black/25 p-2.5">
              <div>
                <div className="font-medium text-white">XenRay</div>
                <div className="mt-0.5 text-zinc-400">
                  {updates.app?.has_update ? `v${updates.app.latest_version}` : 'Latest'}
                </div>
              </div>
              {updates.app?.has_update && (
                <GlassButton
                  size="sm"
                  className="w-7 !px-0"
                  disabled={installingTarget !== null}
                  icon={<Download className={installingTarget === 'app' ? 'animate-bounce' : ''} />}
                  onClick={() => void handleInstallUpdate('app')}
                />
              )}
            </div>
            <div className="flex items-center justify-between rounded-lg border border-white/[0.05] bg-black/25 p-2.5">
              <div>
                <div className="font-medium text-white">Xray</div>
                <div className="mt-0.5 text-zinc-400">{updates.xray?.local_version ?? '—'}</div>
              </div>
              {updates.xray?.has_update && (
                <GlassButton
                  size="sm"
                  className="w-7 !px-0"
                  disabled={installingTarget !== null}
                  icon={<Download className={installingTarget === 'xray' ? 'animate-bounce' : ''} />}
                  onClick={() => void handleInstallUpdate('xray')}
                />
              )}
            </div>
            <div className="flex items-center justify-between rounded-lg border border-white/[0.05] bg-black/25 p-2.5">
              <div>
                <div className="font-medium text-white">Sing-box</div>
                <div className="mt-0.5 text-zinc-400">{updates.singbox?.local_version ?? '—'}</div>
              </div>
              {updates.singbox?.has_update && (
                <GlassButton
                  size="sm"
                  className="w-7 !px-0"
                  disabled={installingTarget !== null}
                  icon={<Download className={installingTarget === 'singbox' ? 'animate-bounce' : ''} />}
                  onClick={() => void handleInstallUpdate('singbox')}
                />
              )}
            </div>
          </div>
        )}
      </section>
    </div>
  )
}
