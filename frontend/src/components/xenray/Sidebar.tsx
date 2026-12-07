import { SegmentedControl, SegmentedControlItem } from '@ui-sdk/react/segmented-control'
import { BarChart3, LayoutGrid, Network, Server, Settings, Terminal, Wifi } from 'lucide-react'
import { GlassLens } from '@/components/liquid-glass'
import { useAppStore } from '@/stores/appStore'
import type { PageId } from '@/types/ipc'

interface NavItem {
  id: PageId
  labelKey: string
  fallback: string
  icon: typeof LayoutGrid
}

const NAV_ITEMS: NavItem[] = [
  { id: 'dashboard', labelKey: 'nav.dashboard', fallback: 'Dashboard', icon: LayoutGrid },
  { id: 'servers', labelKey: 'nav.servers', fallback: 'Servers', icon: Server },
  { id: 'statistics', labelKey: 'nav.statistics', fallback: 'Statistics', icon: BarChart3 },
  { id: 'sni', labelKey: 'nav.sni_spoof', fallback: 'SNI Spoof', icon: Network },
  { id: 'logs', labelKey: 'nav.logs', fallback: 'Logs', icon: Terminal },
  { id: 'settings', labelKey: 'nav.settings', fallback: 'Settings', icon: Settings },
]

export function Sidebar() {
  const { activePage, setActivePage, settings, reducedEffects, t } = useAppStore()
  const lanActive = Boolean(settings?.allow_lan)
  const navValue = NAV_ITEMS.some((i) => i.id === activePage) ? activePage : null

  return (
    <aside className="flex h-full w-[58px] shrink-0 flex-col items-center justify-between border-e border-white/[0.05] bg-[#0B0813] py-3 select-none">
      <SegmentedControl<PageId>
        aria-label="Primary navigation"
        orientation="vertical"
        value={navValue}
        onValueChange={(next) => {
          if (next) setActivePage(next)
        }}
        data-glass-host=""
        className="relative isolate flex flex-col items-center gap-2 rounded-2xl bg-white/[0.03] p-1"
      >
        <GlassLens value={navValue} disabled={reducedEffects} />
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon
          const selected = activePage === item.id
          const label = t(item.labelKey, item.fallback)
          return (
            <SegmentedControlItem
              key={item.id}
              value={item.id}
              aria-label={label}
              title={label}
              className={`relative flex size-10 cursor-pointer items-center justify-center rounded-xl transition-colors duration-200 outline-none [[data-glass-moving]_&]:transition-none select-none focus-visible:ring-2 focus-visible:ring-purple-500 ${
                selected
                  ? 'text-white [[data-glass-traveling]_&]:text-zinc-400'
                  : 'text-zinc-400 hover:text-zinc-100'
              }`}
            >
              {selected && (
                <span
                  aria-hidden
                  data-glass-highlight=""
                  className="pointer-events-none absolute inset-0 rounded-xl bg-purple-600/45 ring-1 ring-purple-400/40 [[data-glass-moving]_&]:opacity-0"
                />
              )}
              <span className="relative z-20 flex items-center justify-center">
                <Icon className="size-[18px]" />
              </span>
            </SegmentedControlItem>
          )
        })}
      </SegmentedControl>

      <div className="flex flex-col items-center gap-2 border-t border-white/[0.06] pt-3">
        <button
          type="button"
          title={t('lan.page_title', 'LAN Sharing')}
          aria-label={t('lan.page_title', 'LAN Sharing')}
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
