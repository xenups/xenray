import { useEffect, useState } from 'react'
import { Save } from 'lucide-react'
import { Switch } from '@/components/liquid-glass/controls/Switch'
import { GlassButton } from '@/components/liquid-glass'
import { GlassInput } from '@/components/liquid-glass/glass-input'
import { toast } from '@/components/liquid-glass/glass-toast'
import { backendCall } from '@/services/ipc'
import type { RoutingState } from '@/types/ipc'

export function RoutingPage() {
  const [routing, setRouting] = useState<RoutingState | null>(null)
  const [rulesText, setRulesText] = useState('{}')

  useEffect(() => {
    void backendCall<RoutingState>('routing.get').then((res) => {
      setRouting(res)
      setRulesText(JSON.stringify(res.rules ?? {}, null, 2))
    })
  }, [])

  const handleToggle = async (key: string, value: boolean) => {
    if (!routing) return
    const nextToggles = { ...routing.toggles, [key]: value }
    setRouting({ ...routing, toggles: nextToggles })
    try {
      const updated = await backendCall<RoutingState>('routing.update', { toggles: { [key]: value } })
      setRouting(updated)
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Update failed'
      toast.error({ title: 'Routing toggle failed', description: msg })
    }
  }

  const handleSave = async () => {
    if (!routing) return
    try {
      const parsed = JSON.parse(rulesText) as Record<string, unknown>
      const updated = await backendCall<RoutingState>('routing.update', {
        rules: parsed,
        routing_country: routing.routing_country,
        direct_country: routing.direct_country,
      })
      setRouting(updated)
      toast.success({ title: 'Routing rules saved' })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Invalid JSON'
      toast.error({ title: 'Save failed', description: msg })
    }
  }

  if (!routing) {
    return <div className="p-6 text-sm text-zinc-400">Loading routing rules...</div>
  }

  return (
    <div className="flex h-full flex-col gap-4 overflow-y-auto p-6">
      <header className="flex items-center justify-between">
        <div>
          <h1 className="text-lg font-semibold text-white">Routing</h1>
          <p className="text-xs text-zinc-400">Bypass, block, and country routing rules</p>
        </div>
        <GlassButton
          size="md"
          material="tinted"
          className="bg-violet-600 text-white"
          icon={<Save />}
          iconPosition="start"
          onClick={() => void handleSave()}
        >
          Save Routing
        </GlassButton>
      </header>

      <section className="grid grid-cols-1 gap-3 rounded-2xl border border-white/10 bg-[#12121b]/90 p-4 sm:grid-cols-2">
        <div>
          <label className="mb-1.5 block text-xs font-medium text-zinc-400">Routing Country Code</label>
          <GlassInput
            size="md"
            value={routing.routing_country ?? ''}
            onValueChange={(val) => setRouting({ ...routing, routing_country: val })}
            placeholder="e.g. ir, cn, ru"
            className="w-full"
          />
        </div>
        <div>
          <label className="mb-1.5 block text-xs font-medium text-zinc-400">Direct Country Code</label>
          <GlassInput
            size="md"
            value={routing.direct_country ?? ''}
            onValueChange={(val) => setRouting({ ...routing, direct_country: val })}
            placeholder="e.g. ir, cn, ru"
            className="w-full"
          />
        </div>
      </section>

      <section className="space-y-3 rounded-2xl border border-white/10 bg-[#12121b]/90 p-4">
        <div className="text-xs font-medium uppercase tracking-wider text-zinc-400">Rule Toggles</div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {Object.entries(routing.toggles).map(([key, val]) => (
            <div key={key} className="flex items-center justify-between rounded-xl border border-white/8 bg-black/25 px-3 py-2.5">
              <span className="text-sm text-zinc-200">{key.replace(/_/g, ' ')}</span>
              <Switch
                checked={Boolean(val)}
                onChange={(checked) => void handleToggle(key, checked)}
                theme="dark"
                color="#8b5cf6"
                size="sm"
                label={key}
              />
            </div>
          ))}
        </div>
      </section>

      <section className="flex min-h-[200px] flex-1 flex-col rounded-2xl border border-white/10 bg-[#12121b]/90 p-4">
        <div className="mb-2 text-xs font-medium text-zinc-400">Custom Rules JSON</div>
        <textarea
          value={rulesText}
          onChange={(e) => setRulesText(e.target.value)}
          className="min-h-[160px] flex-1 rounded-xl border border-white/10 bg-black/40 p-3 font-mono text-xs text-zinc-200 outline-none focus:border-violet-500/50"
        />
      </section>
    </div>
  )
}
