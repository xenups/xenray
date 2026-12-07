import { Activity, Network, ScrollText, Server, Settings, Shield, Wifi } from 'lucide-react'
import { useAppStore } from '@/stores/appStore'
import type { PageId } from '@/types/ipc'

interface NavItem {
  id: PageId
  label: string
  icon: typeof Activity
}

const NAV_ITEMS: NavItem[] = [
  { id: 'dashboard', label: 'Dashboard', icon: Shield },
  { id: 'servers', label: 'Servers', icon: Server },
  { id: 'statistics', label: 'Statistics', icon: Activity },
  { id: 'sni', label: 'SNI Spoof', icon: Network },
  { id: 'logs', label: 'Logs', icon: ScrollText },
  { id: 'settings', label: 'Settings', icon: Settings },
]

export function Sidebar() {
  const { activePage, setActivePage, settings, backendReady, appVersion } = useAppStore()
  const lanActive = Boolean(settings?.allow_lan)

  return (
    <aside className="flex h-full w-44 shrink-0 flex-col border-r border-white/6 bg-[#0b0b10] p-2.5 select-none">
      <div className="mb-3 flex items-center justify-between px-2 py-1">
        <span className="text-sm font-semibold tracking-tight text-white">XenRay</span>
        <span className="text-[11px] text-zinc-500">v{appVersion}</span>
      </div>

      <nav className="flex-1 space-y-0.5" aria-label="Primary navigation">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon
          const active = activePage === item.id
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setActivePage(item.id)}
              className={`flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[13px] transition-colors ${
                active
                  ? 'bg-white/10 font-medium text-white'
                  : 'text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-200'
              }`}
            >
              <Icon className={`size-4 shrink-0 ${active ? 'text-violet-400' : 'text-zinc-500'}`} />
              <span className="truncate">{item.label}</span>
            </button>
          )
        })}
      </nav>

      <div className="mt-2 space-y-2 border-t border-white/6 pt-2">
        <button
          type="button"
          onClick={() => setActivePage('lan')}
          className={`flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[13px] transition-colors ${
            activePage === 'lan'
              ? 'bg-white/10 font-medium text-white'
              : lanActive
                ? 'text-emerald-400 hover:bg-white/[0.04]'
                : 'text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-200'
          }`}
        >
          <Wifi className="size-4 shrink-0" />
          <span>LAN Sharing</span>
        </button>

        <div className="px-2.5 text-[11px] text-zinc-500">
          <span className={backendReady ? 'text-emerald-400/80' : 'text-amber-400/80'}>
            {backendReady ? 'Core Ready' : 'Starting...'}
          </span>
        </div>
      </div>
    </aside>
  )
}
