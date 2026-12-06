import {
  Activity,
  Globe,
  Link2,
  Network,
  Radio,
  Route,
  ScrollText,
  Server,
  Settings,
  Shield,
  Wifi,
} from 'lucide-react'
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
  { id: 'subscriptions', label: 'Subscriptions', icon: Radio },
  { id: 'statistics', label: 'Statistics', icon: Activity },
  { id: 'chains', label: 'Chain Builder', icon: Link2 },
  { id: 'dns', label: 'DNS', icon: Globe },
  { id: 'routing', label: 'Routing', icon: Route },
  { id: 'lan', label: 'LAN Sharing', icon: Wifi },
  { id: 'sni', label: 'SNI Spoofing', icon: Network },
  { id: 'logs', label: 'Logs', icon: ScrollText },
  { id: 'settings', label: 'Settings', icon: Settings },
]

export function Sidebar() {
  const { activePage, setActivePage, connection, backendReady, appVersion } = useAppStore()

  const statusColor =
    connection.state === 'connected'
      ? 'bg-emerald-400'
      : connection.state === 'connecting' || connection.state === 'reconnecting'
        ? 'bg-amber-400 animate-pulse'
        : connection.state === 'degraded'
          ? 'bg-rose-400'
          : 'bg-zinc-500'

  return (
    <aside className="flex h-full w-56 shrink-0 flex-col border-r border-white/8 bg-[#0d0d14]/95 p-3 select-none">
      <div className="mb-4 flex items-center gap-2.5 px-2.5 py-2">
        <div className="flex size-8 items-center justify-center rounded-xl bg-violet-600/20 text-violet-400 ring-1 ring-violet-500/30">
          <Shield className="size-4" />
        </div>
        <div className="min-w-0">
          <div className="text-sm font-semibold tracking-tight text-white">XenRay</div>
          <div className="flex items-center gap-1.5 text-[11px] text-zinc-400">
            <span className={`inline-block size-1.5 rounded-full ${statusColor}`} />
            <span className="capitalize">{connection.state}</span>
          </div>
        </div>
      </div>

      <nav className="flex-1 space-y-0.5 overflow-y-auto pr-0.5" aria-label="Primary navigation">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon
          const active = activePage === item.id
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setActivePage(item.id)}
              className={`flex w-full cursor-pointer items-center gap-2.5 rounded-xl px-3 py-2 text-left text-[13px] font-medium transition-colors ${
                active
                  ? 'bg-violet-500/18 text-white ring-1 ring-violet-400/25'
                  : 'text-zinc-400 hover:bg-white/5 hover:text-zinc-100'
              }`}
            >
              <Icon className={`size-4 shrink-0 ${active ? 'text-violet-400' : 'text-zinc-500'}`} />
              <span className="truncate">{item.label}</span>
            </button>
          )
        })}
      </nav>

      <div className="mt-3 border-t border-white/8 px-2.5 pt-3 text-[11px] text-zinc-500">
        <div className="flex items-center justify-between">
          <span>v{appVersion}</span>
          <span className={backendReady ? 'text-emerald-400/90' : 'text-amber-400/90'}>
            {backendReady ? 'Core Ready' : 'Starting...'}
          </span>
        </div>
      </div>
    </aside>
  )
}
