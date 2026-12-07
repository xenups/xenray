import { useEffect, useState } from 'react'
import { writeText } from '@tauri-apps/plugin-clipboard-manager'
import { Copy, RefreshCw } from 'lucide-react'
import { Switch } from '@/components/liquid-glass/controls/Switch'
import { GlassButton } from '@/components/liquid-glass'
import { toast } from '@/components/liquid-glass/glass-toast'
import { backendCall, isTauriRuntime } from '@/services/ipc'
import { useAppStore } from '@/stores/appStore'
import type { LanStatus } from '@/types/ipc'

export function LanPage() {
  const { t } = useAppStore()
  const [status, setStatus] = useState<LanStatus | null>(null)

  const loadStatus = async () => {
    const res = await backendCall<LanStatus>('lan.get_status')
    setStatus(res)
  }

  useEffect(() => {
    void loadStatus()
  }, [])

  const handleToggle = async (enabled: boolean) => {
    try {
      const res = await backendCall<LanStatus>(enabled ? 'lan.enable' : 'lan.disable')
      setStatus(res)
      toast.success({ title: enabled ? 'LAN sharing enabled' : 'LAN sharing disabled' })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Toggle failed'
      toast.error({ title: 'LAN error', description: msg })
    }
  }

  const handleCopy = async () => {
    if (!status?.proxy_uri) return
    try {
      if (isTauriRuntime()) {
        await writeText(status.proxy_uri)
      } else if (navigator.clipboard) {
        await navigator.clipboard.writeText(status.proxy_uri)
      }
      toast.success({ title: 'Copied proxy URI' })
    } catch {
      toast.error({ title: 'Clipboard write failed' })
    }
  }

  return (
    <div className="flex h-full flex-col gap-4 overflow-y-auto p-6">
      <header className="flex items-center justify-between">
        <div>
          <h1 className="text-lg font-semibold text-white">{t('lan.page_title', 'LAN Sharing')}</h1>
          <p className="text-xs text-zinc-400">{t('lan.subtitle', 'Share your XenRay proxy with devices on your local network')}</p>
        </div>
        <GlassButton size="md" icon={<RefreshCw />} iconPosition="start" onClick={() => void loadStatus()}>
          {t('lan.refresh', 'Refresh')}
        </GlassButton>
      </header>

      <section className="flex items-center justify-between rounded-2xl border border-white/10 bg-[#12121b]/90 p-5">
        <div>
          <div className="text-sm font-medium text-white">{t('lan.allow_lan', 'Allow LAN Connections')}</div>
          <div className="mt-0.5 text-xs text-zinc-400">
            {t('lan.bind_desc', 'Bind proxy listeners to your physical LAN interface')} ({status?.lan_ip ?? t('lan.no_ip', 'No physical IP')})
          </div>
        </div>
        <Switch
          checked={Boolean(status?.enabled)}
          onChange={(checked) => void handleToggle(checked)}
          theme="dark"
          color="#8b5cf6"
          size="md"
          label={t('lan.allow_lan_short', 'Allow LAN')}
        />
      </section>

      {status && (
        <section className="grid grid-cols-1 gap-4 rounded-2xl border border-white/10 bg-[#12121b]/90 p-5 md:grid-cols-[1fr_auto]">
          <div className="space-y-3 text-sm">
            <div className="flex justify-between border-b border-white/8 pb-2">
              <span className="text-zinc-400">{t('lan.local_ip', 'LAN IP')}</span>
              <span className="font-mono text-white">{status.lan_ip ?? t('lan.unavailable', 'Unavailable')}</span>
            </div>
            <div className="flex justify-between border-b border-white/8 pb-2">
              <span className="text-zinc-400">{t('lan.socks5_port', 'SOCKS5 Port')}</span>
              <span className="font-mono text-white">{status.socks_port}</span>
            </div>
            <div className="flex justify-between border-b border-white/8 pb-2">
              <span className="text-zinc-400">{t('lan.http_port', 'HTTP Port')}</span>
              <span className="font-mono text-white">{status.http_port}</span>
            </div>
            {status.proxy_uri && (
              <div className="flex items-center justify-between gap-3 pt-1">
                <span className="truncate font-mono text-xs text-violet-300">{status.proxy_uri}</span>
                <GlassButton size="sm" icon={<Copy />} iconPosition="start" onClick={() => void handleCopy()}>
                  {t('lan.copy_ip', 'Copy URI')}
                </GlassButton>
              </div>
            )}
          </div>

          {status.qr_base64 && (
            <div className="flex items-center justify-center rounded-2xl bg-white p-3">
              <img
                src={`data:image/png;base64,${status.qr_base64}`}
                alt="LAN Proxy QR Code"
                className="size-36"
              />
            </div>
          )}
        </section>
      )}
    </div>
  )
}
