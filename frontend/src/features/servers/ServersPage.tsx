import { useMemo, useState } from 'react'
import { open as openFileDialog } from '@tauri-apps/plugin-dialog'
import { Check, FileUp, Globe, Info, Play, Plus, RefreshCw, Search, Trash2 } from 'lucide-react'
import { GlassButton } from '@/components/liquid-glass'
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
import { getFlagGradient } from '@/utils/flagColors'

function CountryFlag({ code }: { code?: string }) {
  const [failed, setFailed] = useState(false)
  const cc = code?.trim().toLowerCase()
  if (!cc || failed) {
    return (
      <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-white/[0.06] text-zinc-400">
        <Globe className="size-4" />
      </span>
    )
  }
  return (
    <span className="flex size-8 shrink-0 items-center justify-center overflow-hidden rounded-full ring-1 ring-white/15">
      <img
        src={`/flags/${cc}.svg`}
        alt={cc.toUpperCase()}
        onError={() => setFailed(true)}
        className="size-full object-cover"
      />
    </span>
  )
}

type SortMode = 'name' | 'latency'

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
    t,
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
    <div className="flex h-full flex-col gap-3 px-5 pb-4 pt-3">
      {/* Compact Toolbar */}
      <div className="flex items-center gap-2">
        <GlassInput
          size="sm"
          value={query}
          onValueChange={setQuery}
          placeholder={`${t('server_list.search', 'Search')} (${profiles.length})...`}
          start={<Search className="text-zinc-400" />}
          className="min-w-0 flex-1"
        />

        <button
          type="button"
          onClick={() => setSortMode((m) => (m === 'name' ? 'latency' : 'name'))}
          className="h-8 shrink-0 cursor-pointer rounded-full border border-white/[0.08] bg-white/[0.03] px-3 text-[11px] font-medium text-zinc-300 transition-colors hover:bg-white/[0.08]"
          title={t('server_list.sort', 'Toggle sort order')}
        >
          {t('server_list.sort_label', 'Sort')}: {sortMode === 'name' ? t('server_list.sort_name', 'Name') : t('server_list.sort_ping', 'Ping')}
        </button>

        <GlassButton
          size="sm"
          aria-label="Ping all servers"
          className="w-8 !px-0"
          disabled={isPingingAll || profiles.length === 0}
          icon={<RefreshCw className={isPingingAll ? 'animate-spin' : ''} />}
          onClick={() => void pingAllProfiles()}
        />
        <GlassButton
          size="sm"
          aria-label="Import config file"
          className="w-8 !px-0"
          icon={<FileUp />}
          onClick={() => void handleImportFile()}
        />
        <GlassButton
          size="sm"
          material="tinted"
          aria-label="Add server"
          className="bg-purple-600 text-white"
          icon={<Plus />}
          iconPosition="start"
          onClick={() => setAddOpen(true)}
        >
          {t('add_dialog.add', 'Add')}
        </GlassButton>
      </div>

      {/* Clean Server List */}
      <div className="min-h-0 flex-1 space-y-1.5 overflow-y-auto pr-0.5">
        {filteredProfiles.length === 0 ? (
          <div className="flex h-44 flex-col items-center justify-center rounded-xl border border-dashed border-white/[0.08] text-xs text-zinc-500">
            {t('server_list.no_server', 'No servers found. Click Add to import a link or config.')}
          </div>
        ) : (
          filteredProfiles.map((p) => {
            const selected = connection.selected_profile_id === p.id
            const ping = pingResults[p.id]
            const latencyText = ping
              ? ping.success && ping.latency_ms !== null
                ? `${ping.latency_ms}ms`
                : 'Timeout'
              : p.latency != null
                ? `${p.latency}ms`
                : '—'
            const latencyColor =
              ping && !ping.success
                ? 'text-rose-400'
                : (ping?.latency_ms ?? p.latency ?? 9999) < 800
                  ? 'text-emerald-400'
                  : 'text-amber-400'

            const subtitleParts = [
              (p.protocol || 'cfg').toUpperCase(),
              p.server ? `${p.server}${p.port ? `:${p.port}` : ''}` : p.country || 'Custom',
            ].filter(Boolean)

            return (
              <div
                key={p.id}
                onClick={() => void selectProfile(p.id)}
                onDoubleClick={() => void connect(p.id, connection.mode)}
                style={{ backgroundImage: getFlagGradient(p.country_code) }}
                className={`group flex cursor-pointer items-center justify-between gap-3 rounded-xl border bg-[#161922]/90 px-3.5 py-2.5 backdrop-blur-md transition-all ${
                  selected
                    ? 'border-purple-400/50 ring-1 ring-purple-500/25 shadow-[0_0_24px_rgba(168,85,247,0.16),inset_0_1px_0_rgba(255,255,255,0.12)]'
                    : 'border-white/[0.06] shadow-[inset_0_1px_0_rgba(255,255,255,0.05)] hover:border-white/[0.16]'
                }`}
              >
                <div className="flex min-w-0 flex-1 items-center gap-3">
                  <CountryFlag code={p.country_code} />

                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="truncate text-[13px] font-medium text-white">{p.name}</span>
                      {selected && (
                        <span className="flex size-3.5 shrink-0 items-center justify-center rounded-full bg-purple-500 text-white">
                          <Check className="size-2.5 stroke-[3]" />
                        </span>
                      )}
                    </div>
                    <div className="mt-0.5 truncate text-[11px] text-zinc-400/90">
                      {subtitleParts.join(' | ')}
                    </div>
                  </div>
                </div>

                <div className="flex shrink-0 items-center gap-1.5" onClick={(e) => e.stopPropagation()}>
                  <button
                    type="button"
                    onClick={() => void pingProfile(p.id)}
                    title="Test ping"
                    className={`min-w-[54px] cursor-pointer rounded-md px-1.5 py-1 text-right font-mono text-[11px] hover:bg-white/[0.06] ${latencyColor}`}
                  >
                    {latencyText}
                  </button>

                  <button
                    type="button"
                    aria-label={`Connect ${p.name}`}
                    title="Connect"
                    onClick={() => void connect(p.id, connection.mode)}
                    className="flex size-7 cursor-pointer items-center justify-center rounded-lg bg-purple-600/20 text-purple-300 opacity-80 transition-all hover:bg-purple-600 hover:text-white group-hover:opacity-100"
                  >
                    <Play className="size-3.5 fill-current" />
                  </button>

                  <button
                    type="button"
                    aria-label={`Inspect ${p.name}`}
                    title="Details"
                    onClick={() => void handleInspect(p)}
                    className="hidden size-7 cursor-pointer items-center justify-center rounded-lg text-zinc-400 hover:bg-white/[0.08] hover:text-white group-hover:flex"
                  >
                    <Info className="size-3.5" />
                  </button>

                  {!p.subscription_id && (
                    <button
                      type="button"
                      aria-label={`Remove ${p.name}`}
                      title="Delete"
                      onClick={() => void handleRemove(p.id)}
                      className="hidden size-7 cursor-pointer items-center justify-center rounded-lg text-zinc-400 hover:bg-rose-500/15 hover:text-rose-400 group-hover:flex"
                    >
                      <Trash2 className="size-3.5" />
                    </button>
                  )}
                </div>
              </div>
            )
          })
        )}
      </div>

      {/* Add Server Dialog */}
      <GlassDialog open={addOpen} onOpenChange={setAddOpen}>
        <GlassDialogContent className="max-w-md p-5">
          <GlassDialogTitle className="text-base font-semibold text-white">
            {t('add_dialog.title', 'Add Server')}
          </GlassDialogTitle>
          <GlassDialogDescription className="mt-1 text-xs text-zinc-400">
            {t('add_dialog.link_label', 'Paste a VLESS, VMess, Trojan, Shadowsocks, or Hysteria2 link, or raw JSON config.')}
          </GlassDialogDescription>

          <div className="mt-3.5 space-y-2.5">
            <GlassInput
              size="md"
              value={nameInput}
              onValueChange={setNameInput}
              placeholder={t('add_dialog.name_label', 'Optional profile name')}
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
              placeholder={t('add_dialog.json_placeholder', 'Or paste raw Xray JSON config...')}
              rows={3}
              className="w-full rounded-xl border border-white/12 bg-black/40 p-2.5 font-mono text-xs text-zinc-200 outline-none focus:border-purple-500/50"
            />
          </div>

          <div className="mt-4 flex justify-end gap-2">
            <GlassButton size="md" onClick={() => setAddOpen(false)}>
              {t('add_dialog.cancel', 'Cancel')}
            </GlassButton>
            <GlassButton size="md" material="tinted" className="bg-purple-600 text-white" onClick={() => void handleAddProfile()}>
              {t('settings.save', 'Save')}
            </GlassButton>
          </div>
        </GlassDialogContent>
      </GlassDialog>

      {/* Inspect Server Dialog */}
      <GlassDialog open={inspectProfile !== null} onOpenChange={(o) => !o && setInspectProfile(null)}>
        <GlassDialogContent className="max-w-md p-5">
          <GlassDialogTitle className="text-base font-semibold text-white">
            {inspectProfile?.name ?? t('server_list.details', 'Server Details')}
          </GlassDialogTitle>
          <pre className="mt-3 max-h-60 overflow-auto rounded-xl border border-white/10 bg-black/50 p-3 font-mono text-[11px] text-zinc-300">
            {JSON.stringify(inspectDetails ?? { loading: true }, null, 2)}
          </pre>
          <div className="mt-3 flex justify-end">
            <GlassButton size="sm" onClick={() => setInspectProfile(null)}>
              {t('close_dialog.cancel', 'Close')}
            </GlassButton>
          </div>
        </GlassDialogContent>
      </GlassDialog>
    </div>
  )
}
