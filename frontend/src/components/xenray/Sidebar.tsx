import { BarChart3, LayoutGrid, Network, Server, Settings, Terminal, Wifi } from 'lucide-react'
import { useAppStore } from '@/stores/appStore'
import type { PageId } from '@/types/ipc'

interface NavItem {
  id: PageId
  label: string
  icon: typeof LayoutGrid
}

const NAV_ITEMS: NavItem[] = [
  { id: 'dashboard', label: 'Dashboard', icon: LayoutGrid },
  { id: 'servers', label: 'Servers', icon: Server },
  { id: 'statistics', label: 'Statistics', icon: BarChart3 },
  { id: 'sni', label: 'SNI Spoof', icon: Network },
  { id: 'logs', label: 'Logs', icon: Terminal },
  { id: 'settings', label: 'Settings', icon: Settings },
]

export function Sidebar() {
  const { activePage, setActivePage, settings } = useAppStore()
  const lanActive = Boolean(settings?.allow_lan)

  return (
    <aside className="flex h-full w-[58px] shrink-0 flex-col items-center justify-between border-r border-white/[0.05] bg-[#0B0813] py-3 select-none">
      <nav className="flex flex-col items-center gap-2" aria-label="Primary navigation">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon
          const active = activePage === item.id
          return (
            <button
              key={item.id}
              type="button"
              title={item.label}
              aria-label={item.label}
              onClick={() => setActivePage(item.id)}
              className={`flex size-10 cursor-pointer items-center justify-center rounded-xl transition-all ${
                active
                  ? 'border border-purple-400/40 bg-purple-600/30 text-white shadow-[0_0_18px_rgba(168,85,247,0.35)]'
                  : 'text-zinc-400 hover:bg-white/[0.05] hover:text-zinc-100'
              }`}
            >
              <Icon className="size-[18px]" />
            </button>
          )
        })}
      </nav>

      <div className="flex flex-col items-center gap-2 border-t border-white/[0.06] pt-3">
        <button
          type="button"
          title="LAN Sharing"
          aria-label="LAN Sharing"
          onClick={() => setActivePage('lan')}
          className={`flex size-10 cursor-pointer items-center justify-center rounded-xl border transition-all ${
            activePage === 'lan'
              ? 'border-purple-400/40 bg-purple-600/30 text-white shadow-[0_0_16px_rgba(168,85,247,0.3)]'
              : lanActive
                ? 'border-purple-500/35 bg-purple-600/20 text-purple-300'
                : 'border-white/[0.06] bg-white/[0.03] text-zinc-400 hover:bg-white/[0.06] hover:text-white'
          }`}
        >
          <Wifi className="size-[18px]" />
        </button>
      </div>
    </aside>
  )
}
