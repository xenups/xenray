import { useMemo, useState } from 'react'
import { open as openFileDialog } from '@tauri-apps/plugin-dialog'
import { Check, FileUp, Info, Plus, RefreshCw, Search, Trash2, Zap } from 'lucide-react'
import { GlassBadge, GlassButton, GlassTabs } from '@/components/liquid-glass'
import {
  GlassDialog,
  GlassDialogContent,
  GlassDialogDescription,
  GlassDialogTitle,
} from '@/components/liquid-glass/glass-dialog'
import { GlassInput } from '@/components/liquid-glass/glass-input'
import { toast } from '@/components/liquid-glass/glass-toast'
import { backendCall, isTauriRuntime } from '@/services/ipc'
import { useAppStore } from '@/stores/appStore'
import type { ProfileSummary } from '@/types/ipc'

type SortMode = 'name' | 'latency' | 'country'

export function ServersPage() {
  const {
    profiles,
    connection,
    pingResults,
    isPingingAll,
    selectProfile,
    pingProfile,
    pingAllProfiles,
    refreshProfiles,
    connect,
  } = useAppStore()

  const [query, setQuery] = useState('')
  const [sortMode, setSortMode] = useState<SortMode>('name')
  const [addOpen, setAddOpen] = useState(false)
  const [linkInput, setLinkInput] = useState('')
  const [nameInput, setNameInput] = useState('')
  const [manualConfigInput, setManualConfigInput] = useState('')
  const [inspectProfile, setInspectProfile] = useState<ProfileSummary | null>(null)
  const [inspectDetails, setInspectDetails] = useState<Record<string, unknown> | null>(null)

  const filteredProfiles = useMemo(() => {
    const q = query.trim().toLowerCase()
    const list = q
      ? profiles.filter(
          (p) =>
            p.name.toLowerCase().includes(q) ||
            p.server.toLowerCase().includes(q) ||
            p.protocol.toLowerCase().includes(q) ||
            p.country.toLowerCase().includes(q),
        )
      : [...profiles]

    list.sort((a, b) => {
      if (sortMode === 'latency') {
        const la = pingResults[a.id]?.latency_ms ?? a.latency ?? 999999
        const lb = pingResults[b.id]?.latency_ms ?? b.latency ?? 999999
        return la - lb
      }
      if (sortMode === 'country') {
        return (a.country || 'ZZZ').localeCompare(b.country || 'ZZZ')
      }
      return a.name.localeCompare(b.name)
    })
    return list
  }, [profiles, query, sortMode, pingResults])

  const handleAddProfile = async () => {
    try {
      if (linkInput.trim()) {
        await backendCall('profiles.add', { link: linkInput.trim(), name: nameInput.trim() })
      } else if (manualConfigInput.trim()) {
        const parsed = JSON.parse(manualConfigInput) as Record<string, unknown>
        await backendCall('profiles.add', { config: parsed, name: nameInput.trim() || 'Manual Config' })
      } else {
        toast.error({ title: 'Input required', description: 'Paste a proxy link or JSON config.' })
        return
      }
      setLinkInput('')
      setNameInput('')
      setManualConfigInput('')
      setAddOpen(false)
      await refreshProfiles()
      toast.success({ title: 'Server added' })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Failed to add server'
      toast.error({ title: 'Import failed', description: msg })
    }
  }

  const handleImportFile = async () => {
    if (!isTauriRuntime()) return
    const selected = await openFileDialog({
      multiple: false,
      filters: [{ name: 'Xray Config', extensions: ['json'] }],
    })
    if (!selected || typeof selected !== 'string') return
    try {
      await backendCall('profiles.import_file', { file_path: selected })
      await refreshProfiles()
      toast.success({ title: 'Config imported' })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Import error'
      toast.error({ title: 'Import failed', description: msg })
    }
  }

  const handleRemove = async (profileId: string) => {
    try {
      await backendCall('profiles.remove', { profile_id: profileId })
      await refreshProfiles()
      toast.success({ title: 'Server removed' })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Remove failed'
      toast.error({ title: 'Error', description: msg })
    }
  }

  const handleInspect = async (profile: ProfileSummary) => {
    setInspectProfile(profile)
    setInspectDetails(null)
    try {
      const res = await backendCall<{ details: Record<string, unknown> }>('profiles.inspect', {
        profile_id: profile.id,
      })
      setInspectDetails(res.details)
    } catch {
      setInspectDetails({ error: 'Unable to inspect profile details' })
    }
  }

  return (
    <div className="flex h-full flex-col gap-4 p-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-white">Servers</h1>
          <p className="text-xs text-zinc-400">{profiles.length} available profiles</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <GlassButton
            size="md"
            disabled={isPingingAll || profiles.length === 0}
            icon={<RefreshCw className={isPingingAll ? 'animate-spin' : ''} />}
            iconPosition="start"
            onClick={() => void pingAllProfiles()}
          >
            {isPingingAll ? 'Testing...' : 'Ping All'}
          </GlassButton>
          <GlassButton size="md" icon={<FileUp />} iconPosition="start" onClick={() => void handleImportFile()}>
            Import File
          </GlassButton>
          <GlassButton
            size="md"
            material="tinted"
            className="bg-violet-600 text-white"
            icon={<Plus />}
            iconPosition="start"
            onClick={() => setAddOpen(true)}
          >
            Add Server
          </GlassButton>
        </div>
      </header>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <GlassInput
          size="md"
          value={query}
          onValueChange={setQuery}
          placeholder="Search servers, protocols, countries..."
          start={<Search className="text-zinc-400" />}
          className="w-72"
        />

        <GlassTabs<SortMode>
          aria-label="Sort servers"
          value={sortMode}
          onValueChange={setSortMode}
          size="md"
          highlightClassName="bg-violet-600/80"
          options={[
            { value: 'name', label: 'Name' },
            { value: 'latency', label: 'Latency' },
            { value: 'country', label: 'Country' },
          ]}
        />
      </div>

      <div className="min-h-0 flex-1 space-y-2 overflow-y-auto pr-1">
        {filteredProfiles.length === 0 ? (
          <div className="flex h-48 flex-col items-center justify-center rounded-2xl border border-dashed border-white/10 text-sm text-zinc-500">
            No servers match your filter. Add a link or import a subscription.
          </div>
        ) : (
          filteredProfiles.map((p) => {
            const selected = connection.selected_profile_id === p.id
            const ping = pingResults[p.id]
            const latencyText = ping
              ? ping.success && ping.latency_ms !== null
                ? `${ping.latency_ms} ms`
                : 'Timeout'
              : p.latency != null
                ? `${p.latency} ms`
                : '—'
            const latencyColor =
              ping && !ping.success
                ? 'text-rose-400'
                : (ping?.latency_ms ?? p.latency ?? 9999) < 400
                  ? 'text-emerald-400'
                  : 'text-amber-400'

            return (
              <div
                key={p.id}
                onClick={() => void selectProfile(p.id)}
                className={`flex cursor-pointer items-center justify-between gap-3 rounded-2xl border px-4 py-3 transition-colors ${
                  selected
                    ? 'border-violet-500/40 bg-violet-500/12'
                    : 'border-white/8 bg-[#12121b]/90 hover:border-white/15 hover:bg-white/[0.04]'
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    {selected && <Check className="size-4 shrink-0 text-violet-400" />}
                    <span className="truncate text-sm font-medium text-white">{p.name}</span>
                    <GlassBadge className="bg-white/10 text-[11px] uppercase">{p.protocol || 'cfg'}</GlassBadge>
                  </div>
                  <div className="mt-1 flex items-center gap-3 text-xs text-zinc-400">
                    <span>{p.country || p.country_code?.toUpperCase() || 'Unknown'}</span>
                    {p.server && <span className="truncate font-mono text-zinc-500">{p.server}</span>}
                  </div>
                </div>

                <div className="flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
                  <span className={`min-w-[60px] text-right font-mono text-xs ${latencyColor}`}>{latencyText}</span>
                  <GlassButton
                    size="sm"
                    aria-label={`Ping ${p.name}`}
                    className="w-8 !px-0"
                    icon={<Zap />}
                    onClick={() => void pingProfile(p.id)}
                  />
                  <GlassButton
                    size="sm"
                    aria-label={`Inspect ${p.name}`}
                    className="w-8 !px-0"
                    icon={<Info />}
                    onClick={() => void handleInspect(p)}
                  />
                  <GlassButton
                    size="sm"
                    material="tinted"
                    className="bg-violet-600/80 text-white"
                    onClick={() => void connect(p.id, connection.mode)}
                  >
                    Connect
                  </GlassButton>
                  {!p.subscription_id && (
                    <GlassButton
                      size="sm"
                      aria-label={`Remove ${p.name}`}
                      className="w-8 !px-0 text-rose-400"
                      icon={<Trash2 />}
                      onClick={() => void handleRemove(p.id)}
                    />
                  )}
                </div>
              </div>
            )
          })
        )}
      </div>

      {/* Add Server Dialog */}
      <GlassDialog open={addOpen} onOpenChange={setAddOpen}>
        <GlassDialogContent className="max-w-lg p-6">
          <GlassDialogTitle className="text-lg font-semibold text-white">Add Server</GlassDialogTitle>
          <GlassDialogDescription className="mt-1 text-sm text-zinc-400">
            Paste a VLESS, VMess, Trojan, Shadowsocks, or Hysteria2 link, or provide raw JSON config.
          </GlassDialogDescription>

          <div className="mt-4 space-y-3">
            <GlassInput
              size="md"
              value={nameInput}
              onValueChange={setNameInput}
              placeholder="Optional profile name"
              className="w-full"
            />
            <GlassInput
              size="md"
              value={linkInput}
              onValueChange={setLinkInput}
              placeholder="vless://... or vmess://..."
              className="w-full"
            />
            <textarea
              value={manualConfigInput}
              onChange={(e) => setManualConfigInput(e.target.value)}
              placeholder="Or paste raw Xray JSON config here..."
              rows={4}
              className="w-full rounded-2xl border border-white/12 bg-black/40 p-3 font-mono text-xs text-zinc-200 outline-none focus:border-violet-500/50"
            />
          </div>

          <div className="mt-5 flex justify-end gap-2">
            <GlassButton size="md" onClick={() => setAddOpen(false)}>
              Cancel
            </GlassButton>
            <GlassButton size="md" material="tinted" className="bg-violet-600 text-white" onClick={() => void handleAddProfile()}>
              Save Server
            </GlassButton>
          </div>
        </GlassDialogContent>
      </GlassDialog>

      {/* Inspect Server Dialog */}
      <GlassDialog open={inspectProfile !== null} onOpenChange={(o) => !o && setInspectProfile(null)}>
        <GlassDialogContent className="max-w-lg p-6">
          <GlassDialogTitle className="text-lg font-semibold text-white">
            {inspectProfile?.name ?? 'Server Details'}
          </GlassDialogTitle>
          <pre className="mt-4 max-h-72 overflow-auto rounded-xl border border-white/10 bg-black/50 p-3 font-mono text-xs text-zinc-300">
            {JSON.stringify(inspectDetails ?? { loading: true }, null, 2)}
          </pre>
          <div className="mt-4 flex justify-end">
            <GlassButton size="md" onClick={() => setInspectProfile(null)}>
              Close
            </GlassButton>
          </div>
        </GlassDialogContent>
      </GlassDialog>
    </div>
  )
}
