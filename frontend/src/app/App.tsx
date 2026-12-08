import { GlassStyles } from '@/components/liquid-glass'
import { GlassToaster } from '@/components/liquid-glass/glass-toast'
import { AdminDialog } from '@/components/xenray/AdminDialog'
import { CloseDialog } from '@/components/xenray/CloseDialog'
import { Sidebar } from '@/components/xenray/Sidebar'
import { SplashScreen } from '@/components/xenray/SplashScreen'
import { TitleBar } from '@/components/xenray/TitleBar'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { LanPage } from '@/features/lan/LanPage'
import { LogsPage } from '@/features/logs/LogsPage'
import { ServersHubPage, SettingsHubPage } from '@/features/settings/SettingsHubPage'
import { SniPage } from '@/features/sni/SniPage'
import { StatisticsPage } from '@/features/statistics/StatisticsPage'
import { AppStoreProvider, useAppStore } from '@/stores/appStore'

function AppShell() {
  const { activePage, reducedEffects, backendReady, backendError, settings } = useAppStore()
  const isInitializing = !backendError && (!backendReady || !settings)

  if (isInitializing) {
    return <SplashScreen />
  }

  return (
    <div
      className={`flex h-dvh w-screen overflow-hidden bg-[#0B0813] text-zinc-100 ${
        reducedEffects ? 'motion-reduce' : ''
      }`}
    >
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <TitleBar />
        <main className="min-h-0 flex-1 overflow-hidden">
          <div key={activePage} className="animate-xenray-page h-full w-full">
            {activePage === 'dashboard' && <DashboardPage />}
            {activePage === 'servers' && <ServersHubPage />}
            {activePage === 'statistics' && <StatisticsPage />}
            {activePage === 'lan' && <LanPage />}
            {activePage === 'sni' && <SniPage />}
            {activePage === 'logs' && <LogsPage />}
            {activePage === 'settings' && <SettingsHubPage />}
          </div>
        </main>
      </div>
      <CloseDialog />
      <AdminDialog />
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
