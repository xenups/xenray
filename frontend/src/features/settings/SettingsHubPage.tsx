import { useState } from 'react'
import { ArrowLeft } from 'lucide-react'
import { GlassTabs } from '@/components/liquid-glass'
import { DnsPage } from '@/features/dns/DnsPage'
import { RoutingPage } from '@/features/routing/RoutingPage'
import { ServersPage } from '@/features/servers/ServersPage'
import { SettingsPage } from '@/features/settings/SettingsPage'
import { SubscriptionsPage } from '@/features/subscriptions/SubscriptionsPage'
import { useAppStore } from '@/stores/appStore'

type ServersTab = 'servers' | 'subscriptions'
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
            ]}
          />
        </div>
        <div className="min-h-0 flex-1 overflow-hidden">
          <SubscriptionsPage />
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

  if (view === 'routing') {
    return (
      <div className="h-full overflow-hidden">
        <RoutingPage onBack={() => setView('main')} />
      </div>
    )
  }

  if (view === 'dns') {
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
          <DnsPage />
        </div>
      </div>
    )
  }

  return (
    <div className="h-full overflow-y-auto overflow-x-hidden px-5 pb-10 pt-2">
      <SettingsPage
        embedded
        onOpenRouting={() => setView('routing')}
        onOpenDns={() => setView('dns')}
      />
    </div>
  )
}
