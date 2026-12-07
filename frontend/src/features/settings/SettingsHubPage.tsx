import { useState } from 'react'
import { ArrowLeft, ChevronRight, Globe, Route } from 'lucide-react'
import { GlassTabs } from '@/components/liquid-glass'
import { ChainsPage } from '@/features/chains/ChainsPage'
import { DnsPage } from '@/features/dns/DnsPage'
import { RoutingPage } from '@/features/routing/RoutingPage'
import { ServersPage } from '@/features/servers/ServersPage'
import { SettingsPage } from '@/features/settings/SettingsPage'
import { SubscriptionsPage } from '@/features/subscriptions/SubscriptionsPage'
import { useAppStore } from '@/stores/appStore'

type ServersTab = 'servers' | 'subscriptions' | 'chains'
type SettingsView = 'main' | 'routing' | 'dns'

export function ServersHubPage() {
  const { t } = useAppStore()
  const [tab, setTab] = useState<ServersTab>('servers')

  if (tab !== 'servers') {
    return (
      <div className="flex h-full flex-col">
        <div className="flex items-center justify-between border-b border-white/[0.05] px-5 py-2.5">
          <GlassTabs<ServersTab>
            aria-label="Servers section"
            value={tab}
            onValueChange={setTab}
            size="sm"
            highlightClassName="bg-purple-600/80"
            options={[
              { value: 'servers', label: t('nav.servers', 'Servers') },
              { value: 'subscriptions', label: t('nav.subscriptions', 'Subscriptions') },
              { value: 'chains', label: t('chain.title', 'Chains') },
            ]}
          />
        </div>
        <div className="min-h-0 flex-1 overflow-hidden">
          {tab === 'subscriptions' && <SubscriptionsPage />}
          {tab === 'chains' && <ChainsPage />}
        </div>
      </div>
    )
  }

  return (
    <div className="h-full overflow-hidden">
      <ServersPage onOpenTab={setTab} />
    </div>
  )
}

export function SettingsHubPage() {
  const { t } = useAppStore()
  const [view, setView] = useState<SettingsView>('main')

  if (view === 'routing' || view === 'dns') {
    return (
      <div className="flex h-full flex-col">
        <div className="flex items-center gap-2 border-b border-white/[0.05] px-5 py-2.5">
          <button
            type="button"
            onClick={() => setView('main')}
            className="flex cursor-pointer items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-medium text-zinc-300 hover:bg-white/[0.06] hover:text-white"
          >
            <ArrowLeft className="size-3.5 rtl:rotate-180" />
            <span>{t('settings.back', 'Back to Settings')}</span>
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-hidden">
          {view === 'routing' ? <RoutingPage /> : <DnsPage />}
        </div>
      </div>
    )
  }

  return (
    <div className="h-full overflow-y-auto overflow-x-hidden px-5 pb-10 pt-2">
      {/* Routing & Anti-Leak Bento Card (matches original XenRay Settings) */}
      <section className="mb-3 divide-y divide-white/[0.05] rounded-xl border border-white/[0.06] bg-white/[0.03]">
        <button
          type="button"
          onClick={() => setView('routing')}
          className="flex w-full cursor-pointer items-center justify-between px-4 py-2.5 text-start transition-colors hover:bg-white/[0.04]"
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

        <button
          type="button"
          onClick={() => setView('dns')}
          className="flex w-full cursor-pointer items-center justify-between px-4 py-2.5 text-start transition-colors hover:bg-white/[0.04]"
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
      </section>

      <SettingsPage embedded />
    </div>
  )
}
