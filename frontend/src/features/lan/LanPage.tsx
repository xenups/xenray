import { useEffect, useState } from 'react'
import { writeText } from '@tauri-apps/plugin-clipboard-manager'
import { Copy, HelpCircle } from 'lucide-react'
import { Switch } from '@/components/liquid-glass/controls/Switch'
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
      toast.success({
        title: enabled
          ? t('lan.enabled', 'LAN sharing enabled')
          : t('lan.disabled', 'LAN sharing disabled'),
      })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Toggle failed'
      toast.error({ title: 'LAN error', description: msg })
    }
  }

  const copyValue = async (value: string, label: string) => {
    if (!value) return
    try {
      if (isTauriRuntime()) {
        await writeText(value)
      } else if (navigator.clipboard) {
        await navigator.clipboard.writeText(value)
      }
      toast.success({ title: `${label} ${t('lan.copied', 'copied')}` })
    } catch {
      toast.error({ title: 'Clipboard write failed' })
    }
  }

  return (
    <div className="flex h-full flex-col gap-3 overflow-y-auto px-5 pb-4 pt-2">
      {/* Header with green toggle matching reference screenshot */}
      <header className="flex items-center justify-between">
        <h1 className="text-[20px] font-normal tracking-tight text-white">
          {t('lan.page_title', 'LAN Proxy Sharing')}
        </h1>
        <Switch
          checked={Boolean(status?.enabled)}
          onChange={(checked) => void handleToggle(checked)}
          theme="dark"
          color="#22c55e"
          size="md"
          label=""
        />
      </header>

      {/* 3 Compact Info Cards (Local IP, HTTP Port, SOCKS5 Port) */}
      <section className="grid grid-cols-3 gap-2.5">
        <button
          type="button"
          onClick={() => status?.lan_ip && void copyValue(status.lan_ip, t('lan.local_ip', 'Local IP'))}
          className="flex cursor-pointer items-center justify-between gap-2 rounded-xl border border-white/[0.06] bg-white/[0.02] px-3.5 py-2.5 text-start transition-colors hover:bg-white/[0.05]"
        >
          <div className="min-w-0">
            <div className="text-[11px] text-zinc-400">{t('lan.local_ip', 'Local IP')}</div>
            <div className="mt-0.5 truncate font-mono text-[13px] font-medium text-white">
              {status?.lan_ip ?? '—'}
            </div>
          </div>
          <Copy className="size-3.5 shrink-0 text-zinc-400" />
        </button>

        <button
          type="button"
          onClick={() => status && void copyValue(String(status.http_port), t('lan.http_port', 'HTTP Port'))}
          className="flex cursor-pointer items-center justify-between gap-2 rounded-xl border border-white/[0.06] bg-white/[0.02] px-3.5 py-2.5 text-start transition-colors hover:bg-white/[0.05]"
        >
          <div className="min-w-0">
            <div className="text-[11px] text-zinc-400">{t('lan.http_port', 'HTTP Port')}</div>
            <div className="mt-0.5 truncate font-mono text-[13px] font-medium text-white">
              {status?.http_port ?? '—'}
            </div>
          </div>
          <Copy className="size-3.5 shrink-0 text-zinc-400" />
        </button>

        <button
          type="button"
          onClick={() => status && void copyValue(String(status.socks_port), t('lan.socks5_port', 'SOCKS5 Port'))}
          className="flex cursor-pointer items-center justify-between gap-2 rounded-xl border border-white/[0.06] bg-white/[0.02] px-3.5 py-2.5 text-start transition-colors hover:bg-white/[0.05]"
        >
          <div className="min-w-0">
            <div className="text-[11px] text-zinc-400">{t('lan.socks5_port', 'SOCKS5 Port')}</div>
            <div className="mt-0.5 truncate font-mono text-[13px] font-medium text-white">
              {status?.socks_port ?? '—'}
            </div>
          </div>
          <Copy className="size-3.5 shrink-0 text-zinc-400" />
        </button>
      </section>

      {/* Center QR Card */}
      <section className="flex flex-col items-center justify-center rounded-2xl border border-white/[0.06] bg-white/[0.02] px-4 py-4">
        <div className="mb-2.5 text-xs text-zinc-400">{t('lan.scan_to_connect', 'Scan to Connect')}</div>
        {status?.qr_base64 ? (
          <div className="rounded-2xl bg-white p-2.5 shadow-lg">
            <img
              src={`data:image/png;base64,${status.qr_base64}`}
              alt="LAN Proxy QR Code"
              className="size-32"
            />
          </div>
        ) : (
          <div className="flex size-32 items-center justify-center rounded-2xl border border-dashed border-white/10 px-3 text-center text-[11px] text-zinc-500">
            {t('lan.enable_hint', 'Enable LAN sharing to generate QR code')}
          </div>
        )}
      </section>

      {/* Quick Connection Guide */}
      <section className="rounded-2xl border border-white/[0.06] bg-white/[0.02] px-4 py-3">
        <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-zinc-300">
          <HelpCircle className="size-3.5 text-zinc-400" />
          <span>{t('lan.guide_title', 'Quick Connection Guide')}</span>
        </div>
        <ol className="space-y-0.5 text-[11px] leading-relaxed text-zinc-400">
          <li>1. {t('lan.guide_1', "Enable 'Allow Sharing' on your main Windows network adapter properties.")}</li>
          <li>2. {t('lan.guide_2', 'Connect target device (phone, TV, or PC) to the same Wi-Fi network.')}</li>
          <li>3. {t('lan.guide_3', 'Set Proxy to Manual mode on the target device.')}</li>
          <li>4. {t('lan.guide_4', 'Enter the Local IP and HTTP/SOCKS5 Port shown above and save.')}</li>
        </ol>
      </section>
    </div>
  )
}
