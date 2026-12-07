import { GlassStyles } from '@/components/liquid-glass'
import { GlassToaster } from '@/components/liquid-glass/glass-toast'
import { CloseDialog } from '@/components/xenray/CloseDialog'
import { Sidebar } from '@/components/xenray/Sidebar'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { LanPage } from '@/features/lan/LanPage'
import { LogsPage } from '@/features/logs/LogsPage'
import { ServersHubPage, SettingsHubPage } from '@/features/settings/SettingsHubPage'
import { SniPage } from '@/features/sni/SniPage'
import { StatisticsPage } from '@/features/statistics/StatisticsPage'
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
        {activePage === 'servers' && <ServersHubPage />}
        {activePage === 'statistics' && <StatisticsPage />}
        {activePage === 'lan' && <LanPage />}
        {activePage === 'sni' && <SniPage />}
        {activePage === 'logs' && <LogsPage />}
        {activePage === 'settings' && <SettingsHubPage />}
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
