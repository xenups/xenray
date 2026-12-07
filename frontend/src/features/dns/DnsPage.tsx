import { useEffect, useState } from 'react'
import { Plus, Save, Trash2 } from 'lucide-react'
import { toast } from '@/components/liquid-glass/glass-toast'
import { backendCall } from '@/services/ipc'
import { useAppStore } from '@/stores/appStore'

interface DnsEntry {
  address: string
  protocol: string
  domains: string[]
}

const PRESET_DNS = [
  { label: 'Cloudflare', address: '1.1.1.1', protocol: 'udp' },
  { label: 'Google', address: '8.8.8.8', protocol: 'udp' },
  { label: 'Quad9', address: '9.9.9.9', protocol: 'udp' },
]

function normalizeDnsEntry(raw: unknown): DnsEntry {
  if (typeof raw === 'string') {
    const proto = raw.startsWith('https://') ? 'doh' : raw.startsWith('tls://') ? 'dot' : 'udp'
    return { address: raw, protocol: proto, domains: [] }
  }
  if (raw && typeof raw === 'object') {
    const obj = raw as Record<string, unknown>
    return {
      address: String(obj.address ?? ''),
      protocol: String(obj.protocol ?? 'udp'),
      domains: Array.isArray(obj.domains) ? obj.domains.map(String) : [],
    }
  }
  return { address: String(raw ?? ''), protocol: 'udp', domains: [] }
}

export function DnsPage() {
  const { t } = useAppStore()
  const [servers, setServers] = useState<DnsEntry[]>([])
  const [newServer, setNewServer] = useState('')

  useEffect(() => {
    void backendCall<{ servers: unknown[] }>('dns.get').then((res) => {
      setServers(res.servers.map(normalizeDnsEntry).filter((s) => s.address.length > 0))
    })
  }, [])

  const saveServers = async (next: DnsEntry[]) => {
    try {
      const res = await backendCall<{ servers: unknown[] }>('dns.update', { servers: next })
      setServers(res.servers.map(normalizeDnsEntry).filter((s) => s.address.length > 0))
      toast.success({ title: 'DNS settings saved' })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Save failed'
      toast.error({ title: 'DNS save failed', description: msg })
    }
  }

  const addServer = (addr: string, protocol?: string) => {
    const trimmed = addr.trim()
    if (!trimmed || servers.some((s) => s.address === trimmed)) return
    const proto =
      protocol ?? (trimmed.startsWith('https://') ? 'doh' : trimmed.startsWith('tls://') ? 'dot' : 'udp')
    setServers((prev) => [...prev, { address: trimmed, protocol: proto, domains: [] }])
    setNewServer('')
  }

  return (
    <div className="flex h-full flex-col gap-3 overflow-y-auto px-5 pb-8 pt-3">
      <header className="flex items-center justify-between">
        <div>
          <h1 className="text-base font-semibold text-white">{t('dns.title', 'DNS')}</h1>
          <p className="text-xs text-zinc-400">{t('dns.subtitle', 'Upstream DNS resolvers')}</p>
        </div>
        <button
          type="button"
          onClick={() => void saveServers(servers)}
          className="flex h-9 cursor-pointer items-center gap-1.5 rounded-xl border border-purple-500/35 bg-purple-600/25 px-3.5 text-xs font-medium text-white transition-colors hover:bg-purple-600/40"
        >
          <Save className="size-3.5" />
          <span>{t('settings.save', 'Save DNS')}</span>
        </button>
      </header>

      <section className="flex flex-col gap-2.5 rounded-xl border border-white/[0.06] bg-white/[0.03] p-3">
        <div className="flex items-center gap-2">
          <input
            type="text"
            value={newServer}
            onChange={(e) => setNewServer(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && addServer(newServer)}
            placeholder="1.1.1.1 or https://dns.google/dns-query"
            className="h-9 min-w-0 flex-1 rounded-xl border border-white/[0.08] bg-[#110f1a]/90 px-3.5 text-xs text-white placeholder:text-zinc-500 outline-none focus:border-purple-500/50"
          />
          <button
            type="button"
            onClick={() => addServer(newServer)}
            className="flex h-9 shrink-0 cursor-pointer items-center gap-1.5 rounded-xl border border-purple-500/35 bg-purple-600/25 px-3.5 text-xs font-medium text-white transition-colors hover:bg-purple-600/40"
          >
            <Plus className="size-3.5" />
            <span>{t('dns.add', 'Add')}</span>
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {PRESET_DNS.map((preset) => (
            <button
              key={preset.address}
              type="button"
              onClick={() => addServer(preset.address, preset.protocol)}
              className="flex h-7 cursor-pointer items-center rounded-lg border border-white/[0.08] bg-white/[0.05] px-2.5 text-[11px] font-medium text-zinc-300 transition-colors hover:bg-white/[0.1] hover:text-white"
            >
              + {preset.label}
            </button>
          ))}
        </div>
      </section>

      <div className="space-y-1.5">
        {servers.length === 0 ? (
          <div className="flex h-32 items-center justify-center rounded-xl border border-dashed border-white/10 text-xs text-zinc-500">
            {t('dns.empty', 'No custom DNS servers configured.')}
          </div>
        ) : (
          servers.map((srv, idx) => (
            <div
              key={`${srv.address}-${idx}`}
              className="flex items-center justify-between rounded-xl border border-white/[0.06] bg-white/[0.03] px-3.5 py-2.5"
            >
              <div className="flex min-w-0 items-center gap-2.5">
                <span className="truncate font-mono text-[13px] font-medium text-white">{srv.address}</span>
                <span className="rounded bg-purple-500/20 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-purple-300">
                  {srv.protocol}
                </span>
                {srv.domains.length > 0 && (
                  <span className="text-[11px] text-zinc-400">{srv.domains.length} domains</span>
                )}
              </div>
              <button
                type="button"
                aria-label={`Remove ${srv.address}`}
                onClick={() => setServers((prev) => prev.filter((_, i) => i !== idx))}
                className="flex size-7 cursor-pointer items-center justify-center rounded-lg text-zinc-400 hover:bg-rose-500/15 hover:text-rose-400"
              >
                <Trash2 className="size-3.5" />
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
