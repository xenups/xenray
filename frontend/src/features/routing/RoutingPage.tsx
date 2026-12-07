import { useEffect, useState } from 'react'
import { Plus, Trash2 } from 'lucide-react'
import { Switch } from '@/components/liquid-glass/controls/Switch'
import { GlassButton, GlassTabs } from '@/components/liquid-glass'
import { GlassInput } from '@/components/liquid-glass/glass-input'
import { toast } from '@/components/liquid-glass/glass-toast'
import { backendCall } from '@/services/ipc'
import { useAppStore } from '@/stores/appStore'
import type { RoutingState } from '@/types/ipc'

type RuleBucket = 'direct' | 'proxy' | 'block'

export function RoutingPage() {
  const { t } = useAppStore()
  const [routing, setRouting] = useState<RoutingState | null>(null)
  const [activeBucket, setActiveBucket] = useState<RuleBucket>('direct')
  const [newRule, setNewRule] = useState('')

  useEffect(() => {
    void backendCall<RoutingState>('routing.get').then(setRouting)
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

  const updateRules = async (nextRules: Record<string, unknown>) => {
    if (!routing) return
    try {
      const updated = await backendCall<RoutingState>('routing.update', { rules: nextRules })
      setRouting(updated)
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Update failed'
      toast.error({ title: 'Rule update failed', description: msg })
    }
  }

  if (!routing) {
    return <div className="p-5 text-xs text-zinc-400">{t('routing.loading', 'Loading routing rules...')}</div>
  }

  const rawList = routing.rules?.[activeBucket]
  const currentItems: string[] = Array.isArray(rawList) ? rawList.map(String) : []

  const handleAddRule = () => {
    const val = newRule.trim()
    if (!val || currentItems.includes(val)) return
    const nextRules = { ...routing.rules, [activeBucket]: [...currentItems, val] }
    setNewRule('')
    void updateRules(nextRules)
  }

  const handleDeleteRule = (item: string) => {
    const nextRules = {
      ...routing.rules,
      [activeBucket]: currentItems.filter((r) => r !== item),
    }
    void updateRules(nextRules)
  }

  return (
    <div className="flex h-full flex-col gap-3 overflow-y-auto px-5 pb-8 pt-3">
      <header>
        <h1 className="text-base font-semibold text-white">{t('routing.title', 'Routing')}</h1>
        <p className="text-xs text-zinc-400">{t('routing.subtitle', 'Traffic bypass, ad-blocking, and custom domain/IP rules')}</p>
      </header>

      <section className="divide-y divide-white/[0.05] rounded-xl border border-white/[0.06] bg-white/[0.03]">
        {Object.entries(routing.toggles).map(([key, val]) => (
          <div key={key} className="flex items-center justify-between px-4 py-2.5">
            <span className="text-[13px] capitalize text-zinc-200">{key.replace(/_/g, ' ')}</span>
            <Switch
              checked={Boolean(val)}
              onChange={(checked) => void handleToggle(key, checked)}
              theme="dark"
              color="#9333ea"
              size="sm"
              label=""
            />
          </div>
        ))}
      </section>

      <section className="flex flex-1 flex-col gap-2.5 rounded-xl border border-white/[0.06] bg-white/[0.03] p-3.5">
        <div className="flex items-center justify-between gap-2">
          <GlassTabs<RuleBucket>
            aria-label="Rule bucket"
            value={activeBucket}
            onValueChange={setActiveBucket}
            size="sm"
            highlightClassName="bg-purple-600/85"
            options={[
              { value: 'direct', label: t('routing.direct', 'Direct') },
              { value: 'proxy', label: t('routing.proxy', 'Proxy') },
              { value: 'block', label: t('routing.block', 'Block') },
            ]}
          />
          <span className="text-[11px] text-zinc-500">{currentItems.length} {t('routing.rules_count', 'rules')}</span>
        </div>

        <div className="flex items-center gap-2">
          <GlassInput
            size="sm"
            value={newRule}
            onValueChange={setNewRule}
            placeholder="domain:example.com or 192.168.0.0/16"
            className="min-w-0 flex-1"
          />
          <GlassButton size="sm" material="tinted" className="bg-purple-600 text-white" icon={<Plus />} iconPosition="start" onClick={handleAddRule}>
            {t('routing.add', 'Add')}
          </GlassButton>
        </div>

        <div className="min-h-[100px] flex-1 space-y-1 overflow-y-auto">
          {currentItems.length === 0 ? (
            <div className="flex h-24 items-center justify-center text-xs text-zinc-500">
              {t('routing.empty', 'No rules configured.')}
            </div>
          ) : (
            currentItems.map((item) => (
              <div
                key={item}
                className="flex items-center justify-between rounded-lg border border-white/[0.05] bg-black/25 px-3 py-1.5"
              >
                <span className="truncate font-mono text-xs text-zinc-200">{item}</span>
                <button
                  type="button"
                  aria-label={`Delete ${item}`}
                  onClick={() => handleDeleteRule(item)}
                  className="flex size-6 cursor-pointer items-center justify-center rounded text-zinc-400 hover:bg-rose-500/15 hover:text-rose-400"
                >
                  <Trash2 className="size-3.5" />
                </button>
              </div>
            ))
          )}
        </div>
      </section>
    </div>
  )
}
