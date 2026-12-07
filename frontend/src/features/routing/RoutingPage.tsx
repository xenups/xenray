import { useEffect, useState } from 'react'
import {
  ArrowLeft,
  Ban,
  CornerUpRight,
  Globe,
  Home,
  Network,
  Plus,
  ShieldAlert,
  ShieldBan,
  SlidersHorizontal,
  Trash2,
} from 'lucide-react'
import { Switch } from '@/components/liquid-glass/controls/Switch'
import { toast } from '@/components/liquid-glass/glass-toast'
import { backendCall } from '@/services/ipc'
import { useAppStore } from '@/stores/appStore'
import type { RoutingState } from '@/types/ipc'

type RoutingTab = 'general' | 'direct' | 'proxy' | 'block'

const TOGGLE_META: Record<
  string,
  { title: string; subtitle: string; icon: typeof Ban }
> = {
  block_quic: {
    title: 'Block UDP 443 (QUIC)',
    subtitle: 'Block QUIC protocol for better compatibility',
    icon: Ban,
  },
  block_ads: {
    title: 'Block Ads',
    subtitle: 'Block common ad domains',
    icon: ShieldBan,
  },
  bypass_lan: {
    title: 'Direct Private IPs',
    subtitle: 'Bypass proxy for local network (10.x, 192.168.x)',
    icon: Network,
  },
  direct_local_domains: {
    title: 'Direct Local Domains',
    subtitle: 'Bypass proxy for .local, .lan, .home domains',
    icon: Home,
  },
}

export function RoutingPage({ onBack }: { onBack?: () => void }) {
  const { t } = useAppStore()
  const [routing, setRouting] = useState<RoutingState | null>(null)
  const [activeTab, setActiveTab] = useState<RoutingTab>('general')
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

  const bucket = activeTab === 'general' ? 'direct' : activeTab
  const rawList = routing.rules?.[bucket]
  const currentItems: string[] = Array.isArray(rawList) ? rawList.map(String) : []

  const handleAddRule = () => {
    const val = newRule.trim()
    if (!val || currentItems.includes(val)) return
    const nextRules = { ...routing.rules, [bucket]: [...currentItems, val] }
    setNewRule('')
    void updateRules(nextRules)
  }

  const handleDeleteRule = (item: string) => {
    const nextRules = {
      ...routing.rules,
      [bucket]: currentItems.filter((r) => r !== item),
    }
    void updateRules(nextRules)
  }

  const tabs: { id: RoutingTab; label: string; icon: typeof SlidersHorizontal }[] = [
    { id: 'general', label: t('routing.general', 'General'), icon: SlidersHorizontal },
    { id: 'direct', label: t('routing.direct', 'Direct'), icon: CornerUpRight },
    { id: 'proxy', label: t('routing.proxy', 'Proxy'), icon: Globe },
    { id: 'block', label: t('routing.block', 'Block'), icon: ShieldAlert },
  ]

  return (
    <div className="flex h-full flex-col gap-4 overflow-y-auto px-5 pb-8 pt-3">
      {/* Header matching reference screenshot */}
      <header className="flex items-center gap-3">
        {onBack && (
          <button
            type="button"
            aria-label="Back to Settings"
            onClick={onBack}
            className="flex size-8 cursor-pointer items-center justify-center rounded-lg text-zinc-300 transition-colors hover:bg-white/[0.06] hover:text-white"
          >
            <ArrowLeft className="size-4 rtl:rotate-180" />
          </button>
        )}
        <div>
          <h1 className="text-lg font-semibold text-white">{t('routing.title', 'Routing Rules')}</h1>
          <p className="text-xs text-zinc-400">{t('routing.subtitle', 'Control traffic flow by domain or IP')}</p>
        </div>
      </header>

      {/* Tab bar with icon + label and active indicator */}
      <div className="flex items-center gap-6 border-b border-white/[0.06] px-1">
        {tabs.map((tab) => {
          const Icon = tab.icon
          const active = activeTab === tab.id
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setActiveTab(tab.id)}
              className={`relative flex cursor-pointer flex-col items-center gap-1.5 pb-2.5 text-xs font-medium transition-colors ${
                active ? 'text-purple-300' : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              <Icon className="size-4" />
              <span>{tab.label}</span>
              <span
                className={`absolute bottom-0 left-0 right-0 h-0.5 rounded-full bg-purple-400 transition-all duration-200 ${
                  active ? 'scale-x-100 opacity-100' : 'scale-x-0 opacity-0'
                }`}
              />
            </button>
          )
        })}
      </div>

      {/* Tab Content with transition effect */}
      <div key={activeTab} className="animate-xenray-page flex min-h-0 flex-1 flex-col gap-3">
        {activeTab === 'general' ? (
          <div className="divide-y divide-white/[0.06] rounded-2xl border border-white/[0.06] bg-white/[0.02]">
            {Object.entries(routing.toggles).map(([key, val]) => {
              const meta = TOGGLE_META[key]
              const Icon = meta?.icon ?? SlidersHorizontal
              return (
                <div key={key} className="flex items-center justify-between gap-3 px-4 py-3.5">
                  <div className="flex items-center gap-3">
                    <Icon className="size-4 shrink-0 text-zinc-400" />
                    <div>
                      <div className="text-[13px] font-medium text-white">
                        {meta ? meta.title : key.replace(/_/g, ' ')}
                      </div>
                      {meta?.subtitle && (
                        <div className="text-[11px] text-zinc-500">{meta.subtitle}</div>
                      )}
                    </div>
                  </div>
                  <Switch
                    checked={Boolean(val)}
                    onChange={(checked) => void handleToggle(key, checked)}
                    theme="dark"
                    color="#9333ea"
                    size="sm"
                    label=""
                  />
                </div>
              )
            })}
          </div>
        ) : (
          <section className="flex min-h-0 flex-1 flex-col gap-2.5 rounded-2xl border border-white/[0.06] bg-white/[0.02] p-3.5">
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={newRule}
                onChange={(e) => setNewRule(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && handleAddRule()}
                placeholder="domain:example.com or 192.168.0.0/16"
                className="h-9 min-w-0 flex-1 rounded-xl border border-white/[0.08] bg-[#110f1a]/90 px-3.5 text-xs text-white placeholder:text-zinc-500 outline-none focus:border-purple-500/50"
              />
              <button
                type="button"
                onClick={handleAddRule}
                className="flex h-9 shrink-0 cursor-pointer items-center gap-1.5 rounded-xl border border-purple-500/35 bg-purple-600/25 px-3.5 text-xs font-medium text-white transition-colors hover:bg-purple-600/40"
              >
                <Plus className="size-3.5" />
                <span>{t('routing.add', 'Add')}</span>
              </button>
            </div>

            <div className="min-h-[120px] flex-1 space-y-1.5 overflow-y-auto">
              {currentItems.length === 0 ? (
                <div className="flex h-28 items-center justify-center text-xs text-zinc-500">
                  {t('routing.empty', 'No rules configured.')}
                </div>
              ) : (
                currentItems.map((item) => (
                  <div
                    key={item}
                    className="flex items-center justify-between rounded-xl border border-white/[0.05] bg-black/25 px-3 py-2"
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
        )}
      </div>
    </div>
  )
}
