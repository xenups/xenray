import { GlassStyles } from '@/components/liquid-glass'
import { GlassToaster } from '@/components/liquid-glass/glass-toast'
import { CloseDialog } from '@/components/xenray/CloseDialog'
import { Sidebar } from '@/components/xenray/Sidebar'
import { ChainsPage } from '@/features/chains/ChainsPage'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { DnsPage } from '@/features/dns/DnsPage'
import { LanPage } from '@/features/lan/LanPage'
import { LogsPage } from '@/features/logs/LogsPage'
import { RoutingPage } from '@/features/routing/RoutingPage'
import { ServersPage } from '@/features/servers/ServersPage'
import { SettingsPage } from '@/features/settings/SettingsPage'
import { SniPage } from '@/features/sni/SniPage'
import { StatisticsPage } from '@/features/statistics/StatisticsPage'
import { SubscriptionsPage } from '@/features/subscriptions/SubscriptionsPage'
import { AppStoreProvider, useAppStore } from '@/stores/appStore'

function AppShell() {
  const { activePage, reducedEffects } = useAppStore()

  return (
    <div
      className={`flex h-dvh w-screen overflow-hidden bg-[#09090d] text-zinc-100 ${
        reducedEffects ? 'motion-reduce' : ''
      }`}
    >
      <Sidebar />
      <main className="min-w-0 flex-1 overflow-hidden">
        {activePage === 'dashboard' && <DashboardPage />}
        {activePage === 'servers' && <ServersPage />}
        {activePage === 'subscriptions' && <SubscriptionsPage />}
        {activePage === 'statistics' && <StatisticsPage />}
        {activePage === 'chains' && <ChainsPage />}
        {activePage === 'dns' && <DnsPage />}
        {activePage === 'routing' && <RoutingPage />}
        {activePage === 'lan' && <LanPage />}
        {activePage === 'sni' && <SniPage />}
        {activePage === 'logs' && <LogsPage />}
        {activePage === 'settings' && <SettingsPage />}
      </main>
      <CloseDialog />
    </div>
  )
}

export function App() {
  return (
    <AppStoreProvider>
      <GlassStyles />
      <AppShell />
      <GlassToaster title="Notifications" />
    </AppStoreProvider>
  )
}

export default App
