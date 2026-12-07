import { useEffect, useState } from 'react'
import { Save } from 'lucide-react'
import { Switch } from '@/components/liquid-glass/controls/Switch'
import { GlassBadge, GlassButton } from '@/components/liquid-glass'
import { GlassInput } from '@/components/liquid-glass/glass-input'
import { toast } from '@/components/liquid-glass/glass-toast'
import { backendCall } from '@/services/ipc'
import { useAppStore } from '@/stores/appStore'
import type { SniStatus } from '@/types/ipc'

export function SniPage() {
  const { t } = useAppStore()
  const [sni, setSni] = useState<SniStatus | null>(null)

  useEffect(() => {
    void backendCall<SniStatus>('sni.get_status').then(setSni)
  }, [])

  const handleToggle = async (enabled: boolean) => {
    try {
      const updated = await backendCall<SniStatus>('sni.update', { enabled })
      setSni(updated)
      toast.success({ title: enabled ? 'SNI spoofing enabled' : 'SNI spoofing disabled' })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Update failed'
      toast.error({ title: 'SNI error', description: msg })
    }
  }

  const handleSave = async () => {
    if (!sni) return
    try {
      const updated = await backendCall<SniStatus>('sni.update', {
        fake_sni: sni.fake_sni,
        connect_ip: sni.connect_ip,
        connect_port: Number(sni.connect_port),
        listen_host: sni.listen_host,
        listen_port: Number(sni.listen_port),
      })
      setSni(updated)
      toast.success({ title: 'SNI configuration saved' })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Save failed'
      toast.error({ title: 'SNI save failed', description: msg })
    }
  }

  if (!sni) {
    return <div className="p-6 text-sm text-zinc-400">{t('sni_spoof.loading', 'Loading SNI configuration...')}</div>
  }

  return (
    <div className="flex h-full flex-col gap-4 overflow-y-auto p-6">
      <header className="flex items-center justify-between">
        <div>
          <h1 className="text-lg font-semibold text-white">{t('sni_spoof.title', 'SNI Spoofing')}</h1>
          <p className="text-xs text-zinc-400">{t('sni_spoof.subtitle', 'TLS ClientHello SNI spoofing configuration')}</p>
        </div>
        <div className="flex items-center gap-2">
          <GlassBadge className={sni.running ? 'bg-emerald-500/20 text-emerald-300' : 'bg-white/10 text-zinc-400'}>
            {sni.running ? t('sni_spoof.running', 'Active') : t('sni_spoof.stopped', 'Idle')}
          </GlassBadge>
          <GlassButton
            size="md"
            material="tinted"
            className="bg-violet-600 text-white"
            icon={<Save />}
            iconPosition="start"
            onClick={() => void handleSave()}
          >
            {t('settings.save', 'Save')}
          </GlassButton>
        </div>
      </header>

      <section className="flex items-center justify-between rounded-2xl border border-white/10 bg-[#12121b]/90 p-5">
        <div>
          <div className="text-sm font-medium text-white">{t('sni_spoof.enable', 'Enable SNI Spoofing')}</div>
          <div className="mt-0.5 text-xs text-zinc-400">{t('sni_spoof.admin_note', 'Requires administrator privileges on Windows (WinDivert)')}</div>
        </div>
        <Switch
          checked={sni.enabled}
          onChange={(checked) => void handleToggle(checked)}
          theme="dark"
          color="#8b5cf6"
          size="md"
          label={t('sni_spoof.enable', 'Enable SNI Spoofing')}
        />
      </section>

      <section className="grid grid-cols-1 gap-4 rounded-2xl border border-white/10 bg-[#12121b]/90 p-5 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <label className="mb-1.5 block text-xs font-medium text-zinc-400">{t('sni_spoof.fake_sni', 'Fake SNI Hostname')}</label>
          <GlassInput
            size="md"
            value={sni.fake_sni}
            onValueChange={(val) => setSni({ ...sni, fake_sni: val })}
            placeholder="e.g. speedtest.net"
            className="w-full"
          />
        </div>

        <div>
          <label className="mb-1.5 block text-xs font-medium text-zinc-400">{t('sni_spoof.connect_ip', 'Connect IP')}</label>
          <GlassInput
            size="md"
            value={sni.connect_ip}
            onValueChange={(val) => setSni({ ...sni, connect_ip: val })}
            className="w-full"
          />
        </div>

        <div>
          <label className="mb-1.5 block text-xs font-medium text-zinc-400">{t('sni_spoof.connect_port', 'Connect Port')}</label>
          <GlassInput
            size="md"
            value={String(sni.connect_port)}
            onValueChange={(val) => setSni({ ...sni, connect_port: Number(val) || 443 })}
            className="w-full"
          />
        </div>

        <div>
          <label className="mb-1.5 block text-xs font-medium text-zinc-400">{t('sni_spoof.listen_host', 'Listen Host')}</label>
          <GlassInput
            size="md"
            value={sni.listen_host}
            onValueChange={(val) => setSni({ ...sni, listen_host: val })}
            className="w-full"
          />
        </div>

        <div>
          <label className="mb-1.5 block text-xs font-medium text-zinc-400">{t('sni_spoof.listen_port', 'Listen Port')}</label>
          <GlassInput
            size="md"
            value={String(sni.listen_port)}
            onValueChange={(val) => setSni({ ...sni, listen_port: Number(val) || 0 })}
            className="w-full"
          />
        </div>
      </section>
    </div>
  )
}
