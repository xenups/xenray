import { useEffect, useState } from 'react'
import { Plus, Save, Trash2 } from 'lucide-react'
import { GlassButton } from '@/components/liquid-glass'
import { GlassInput } from '@/components/liquid-glass/glass-input'
import { toast } from '@/components/liquid-glass/glass-toast'
import { backendCall } from '@/services/ipc'

const PRESET_DNS = [
  { label: 'Cloudflare', address: '1.1.1.1' },
  { label: 'Google', address: '8.8.8.8' },
  { label: 'Quad9', address: '9.9.9.9' },
]

export function DnsPage() {
  const [servers, setServers] = useState<string[]>([])
  const [newServer, setNewServer] = useState('')

  useEffect(() => {
    void backendCall<{ servers: unknown[] }>('dns.get').then((res) => {
      setServers(res.servers.map((s) => (typeof s === 'string' ? s : JSON.stringify(s))))
    })
  }, [])

  const saveServers = async (next: string[]) => {
    try {
      const res = await backendCall<{ servers: unknown[] }>('dns.update', { servers: next })
      setServers(res.servers.map((s) => (typeof s === 'string' ? s : JSON.stringify(s))))
      toast.success({ title: 'DNS settings saved' })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Save failed'
      toast.error({ title: 'DNS save failed', description: msg })
    }
  }

  const addServer = (addr: string) => {
    const trimmed = addr.trim()
    if (!trimmed || servers.includes(trimmed)) return
    const next = [...servers, trimmed]
    setServers(next)
    setNewServer('')
  }

  return (
    <div className="flex h-full flex-col gap-4 overflow-y-auto p-6">
      <header className="flex items-center justify-between">
        <div>
          <h1 className="text-lg font-semibold text-white">DNS</h1>
          <p className="text-xs text-zinc-400">Configure upstream DNS resolvers</p>
        </div>
        <GlassButton
          size="md"
          material="tinted"
          className="bg-violet-600 text-white"
          icon={<Save />}
          iconPosition="start"
          onClick={() => void saveServers(servers)}
        >
          Save DNS
        </GlassButton>
      </header>

      <section className="flex flex-wrap items-center gap-2 rounded-2xl border border-white/10 bg-[#12121b]/90 p-4">
        <GlassInput
          size="md"
          value={newServer}
          onValueChange={setNewServer}
          placeholder="1.1.1.1 or https://dns.google/dns-query"
          className="min-w-[260px] flex-1"
        />
        <GlassButton size="md" icon={<Plus />} iconPosition="start" onClick={() => addServer(newServer)}>
          Add
        </GlassButton>
        {PRESET_DNS.map((preset) => (
          <GlassButton key={preset.address} size="md" onClick={() => addServer(preset.address)}>
            + {preset.label}
          </GlassButton>
        ))}
      </section>

      <div className="space-y-2">
        {servers.length === 0 ? (
          <div className="flex h-36 items-center justify-center rounded-2xl border border-dashed border-white/10 text-sm text-zinc-500">
            No custom DNS servers configured.
          </div>
        ) : (
          servers.map((srv, idx) => (
            <div
              key={`${srv}-${idx}`}
              className="flex items-center justify-between rounded-2xl border border-white/8 bg-[#12121b]/90 px-4 py-3"
            >
              <span className="font-mono text-sm text-zinc-200">{srv}</span>
              <GlassButton
                size="sm"
                aria-label={`Remove ${srv}`}
                className="w-8 !px-0 text-rose-400"
                icon={<Trash2 />}
                onClick={() => setServers((prev) => prev.filter((_, i) => i !== idx))}
              />
            </div>
          ))
        )}
      </div>
    </div>
  )
}
