import { useState } from 'react'
import { GlassTabs } from '@/components/liquid-glass'
import { ChainsPage } from '@/features/chains/ChainsPage'
import { DnsPage } from '@/features/dns/DnsPage'
import { RoutingPage } from '@/features/routing/RoutingPage'
import { ServersPage } from '@/features/servers/ServersPage'
import { SettingsPage } from '@/features/settings/SettingsPage'
import { SubscriptionsPage } from '@/features/subscriptions/SubscriptionsPage'

type ServersTab = 'servers' | 'subscriptions' | 'chains'
type SettingsTab = 'general' | 'routing' | 'dns'

export function ServersHubPage() {
  const [tab, setTab] = useState<ServersTab>('servers')

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-white/6 px-6 py-3">
        <GlassTabs<ServersTab>
          aria-label="Servers section"
          value={tab}
          onValueChange={setTab}
          size="sm"
          highlightClassName="bg-violet-600/80"
          options={[
            { value: 'servers', label: 'Servers' },
            { value: 'subscriptions', label: 'Subscriptions' },
            { value: 'chains', label: 'Chains' },
          ]}
        />
      </div>
      <div className="min-h-0 flex-1 overflow-hidden">
        {tab === 'servers' && <ServersPage />}
        {tab === 'subscriptions' && <SubscriptionsPage />}
        {tab === 'chains' && <ChainsPage />}
      </div>
    </div>
  )
}

export function SettingsHubPage() {
  const [tab, setTab] = useState<SettingsTab>('general')

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-white/6 px-6 py-3">
        <GlassTabs<SettingsTab>
          aria-label="Settings section"
          value={tab}
          onValueChange={setTab}
          size="sm"
          highlightClassName="bg-violet-600/80"
          options={[
            { value: 'general', label: 'Settings' },
            { value: 'routing', label: 'Routing' },
            { value: 'dns', label: 'DNS' },
          ]}
        />
      </div>
      <div className="min-h-0 flex-1 overflow-hidden">
        {tab === 'general' && <SettingsPage />}
        {tab === 'routing' && <RoutingPage />}
        {tab === 'dns' && <DnsPage />}
      </div>
    </div>
  )
}
