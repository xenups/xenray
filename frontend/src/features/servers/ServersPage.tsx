import { useEffect, useMemo, useRef, useState } from 'react'
import { readText, writeText } from '@tauri-apps/plugin-clipboard-manager'
import { open as openFileDialog } from '@tauri-apps/plugin-dialog'
import { ClipboardPaste, FileUp, Gauge, Globe, ListFilter, MoreVertical, Play, Plus, Search, Share2, Trash2 } from 'lucide-react'
import { GlassButton, GlassTabs } from '@/components/liquid-glass'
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

type SortMode = 'name_asc' | 'ping_asc' | 'ping_desc'
type AddTab = 'link' | 'subscription' | 'raw'

export function ServersPage({ onOpenTab }: { onOpenTab?: (tab: 'subscriptions') => void }) {
  const {
    profiles,
    connection,
    pingResults,
    pingingIds,
    isPingingAll,
    settings,
    updateSettings,
    selectProfile,
    pingProfile,
    pingAllProfiles,
    refreshProfiles,
    refreshSubscriptions,
    connect,
    t,
  } = useAppStore()

  const sortMode: SortMode =
    settings?.sort_mode === 'ping_asc' || settings?.sort_mode === 'ping_desc'
      ? settings.sort_mode
      : 'name_asc'
  const [query, setQuery] = useState('')
  const [addOpen, setAddOpen] = useState(false)
  const [addTab, setAddTab] = useState<AddTab>('link')
  const [linkInput, setLinkInput] = useState('')
  const [subNameInput, setSubNameInput] = useState('')
  const [subUrlInput, setSubUrlInput] = useState('')
  const [manualConfigInput, setManualConfigInput] = useState('')
  const [openMenuId, setOpenMenuId] = useState<string | null>(null)
  const [justSelectedId, setJustSelectedId] = useState<string | null>(null)
  const selectAnimTimerRef = useRef<number | null>(null)

  useEffect(() => {
    return () => {
      if (selectAnimTimerRef.current !== null) {
        window.clearTimeout(selectAnimTimerRef.current)
      }
    }
  }, [])

  const handleCardSelect = (profileId: string) => {
    setJustSelectedId(profileId)
    if (selectAnimTimerRef.current !== null) {
      window.clearTimeout(selectAnimTimerRef.current)
    }
    selectAnimTimerRef.current = window.setTimeout(() => {
      setJustSelectedId(null)
    }, 550)
    void selectProfile(profileId)
  }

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
      if (sortMode === 'ping_asc') {
        const la = pingResults[a.id]?.latency_ms ?? a.latency ?? 999999
        const lb = pingResults[b.id]?.latency_ms ?? b.latency ?? 999999
        return la - lb
      }
      if (sortMode === 'ping_desc') {
        const la = pingResults[a.id]?.latency_ms ?? a.latency ?? -1
        const lb = pingResults[b.id]?.latency_ms ?? b.latency ?? -1
        return lb - la
      }
      return a.name.localeCompare(b.name)
    })
    return list
  }, [profiles, query, sortMode, pingResults])

  const pasteFromClipboard = async (setter: (value: string) => void) => {
    try {
      const text = isTauriRuntime()
        ? await readText()
        : navigator.clipboard
          ? await navigator.clipboard.readText()
          : ''
      if (text) {
        setter(text)
      }
    } catch {
      toast.error({ title: t('common.clipboard_error', 'Unable to read clipboard') })
    }
  }

  const handleAddProfile = async () => {
    try {
      if (addTab === 'link') {
        if (!linkInput.trim()) {
          toast.error({ title: t('add_dialog.link_required', 'Share link is required') })
          return
        }
        await backendCall('profiles.add', { link: linkInput.trim() }, 60000)
        toast.success({ title: t('add_dialog.added', 'Server added') })
      } else if (addTab === 'subscription') {
        if (!subUrlInput.trim()) {
          toast.error({ title: t('subscriptions.url_required', 'Subscription URL is required') })
          return
        }
        await backendCall(
          'subscriptions.import',
          { name: subNameInput.trim() || 'Subscription', url: subUrlInput.trim() },
          60000,
        )
        toast.success({ title: t('subscriptions.imported', 'Subscription imported') })
      } else {
        if (!manualConfigInput.trim()) {
          toast.error({ title: t('add_dialog.json_required', 'Raw JSON config is required') })
          return
        }
        const parsed = JSON.parse(manualConfigInput) as Record<string, unknown>
        await backendCall('profiles.add', { config: parsed, name: 'Manual Config' })
        toast.success({ title: t('add_dialog.added', 'Server added') })
      }
      setLinkInput('')
      setSubNameInput('')
      setSubUrlInput('')
      setManualConfigInput('')
      setAddOpen(false)
      await Promise.all([refreshProfiles(), refreshSubscriptions()])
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

  const handleShare = async (profile: ProfileSummary) => {
    try {
      const res = await backendCall<{ link: string }>('profiles.share', { profile_id: profile.id })
      if (isTauriRuntime()) {
        await writeText(res.link)
      } else if (navigator.clipboard) {
        await navigator.clipboard.writeText(res.link)
      }
      toast.success({ title: t('server_list.link_copied', 'Config link copied') })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Share failed'
      toast.error({ title: 'Share failed', description: msg })
    }
  }

  return (
    <div
      className="flex h-full flex-col gap-3 px-4 pb-4 pt-2"
      onClick={() => openMenuId && setOpenMenuId(null)}
    >
      {/* Top Search & + Add Server Bar (matches original XenRay screenshot) */}
      <div className="flex items-center gap-2.5">
        <div className="flex h-9 min-w-0 flex-1 items-center gap-2.5 rounded-xl border border-white/[0.08] bg-[#110f1a]/90 px-3.5 transition-colors focus-within:border-purple-500/50">
          <Search className="size-4 shrink-0 text-zinc-400" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t('server_list.search_placeholder', 'Search server name, region or IP...')}
            className="w-full bg-transparent text-[13px] text-white placeholder:text-zinc-500 outline-none"
          />
        </div>

        <button
          type="button"
          aria-label="Add server"
          onClick={() => setAddOpen(true)}
          className="flex h-9 shrink-0 cursor-pointer items-center gap-1 whitespace-nowrap rounded-xl border border-purple-500/35 bg-purple-600/20 px-3 text-xs font-medium text-white transition-colors hover:bg-purple-600/35"
        >
          <Plus className="size-3.5" />
          <span>Add Server</span>
        </button>
      </div>

      {/* Servers Panel */}
      <div className="flex min-h-0 flex-1 flex-col gap-3 rounded-2xl border border-white/[0.05] bg-white/[0.02] p-3.5">
        <div className="flex items-center justify-between px-0.5">
          <div className="flex items-baseline gap-3">
            <h1 className="text-[20px] font-normal tracking-tight text-white">
              {t('server_list.title', 'Servers')}
            </h1>
            {onOpenTab && (
              <button
                type="button"
                onClick={() => onOpenTab('subscriptions')}
                className="cursor-pointer text-[11px] text-zinc-500 transition-colors hover:text-zinc-200"
              >
                {t('nav.subscriptions', 'Subscriptions')}
              </button>
            )}
          </div>

          <div className="flex items-center gap-1">
            <button
              type="button"
              aria-label="Ping all servers"
              title={t('server_list.test_latency', 'Test Latency')}
              disabled={isPingingAll || profiles.length === 0}
              onClick={() => void pingAllProfiles()}
              className="flex size-8 cursor-pointer items-center justify-center rounded-lg text-zinc-300 transition-colors hover:bg-white/[0.06] hover:text-white disabled:opacity-40"
            >
              <Gauge className={`size-[18px] ${isPingingAll ? 'animate-pulse text-purple-400' : ''}`} />
            </button>

            <button
              type="button"
              aria-label="Toggle sort order"
              title={`${t('server_list.sort_label', 'Sort')}: ${
                sortMode === 'name_asc'
                  ? t('server_list.sort_name', 'Name')
                  : sortMode === 'ping_asc'
                    ? `${t('server_list.sort_ping', 'Ping')} ↑`
                    : `${t('server_list.sort_ping', 'Ping')} ↓`
              }`}
              onClick={() => {
                const next: SortMode =
                  sortMode === 'name_asc' ? 'ping_asc' : sortMode === 'ping_asc' ? 'ping_desc' : 'name_asc'
                void updateSettings({ sort_mode: next })
              }}
              className={`flex size-8 cursor-pointer items-center justify-center rounded-lg transition-colors hover:bg-white/[0.06] hover:text-white ${
                sortMode === 'name_asc' ? 'text-zinc-300' : 'text-purple-300'
              }`}
            >
              <ListFilter className="size-[18px]" />
            </button>
          </div>
        </div>

        {/* Server List */}
        <div className="min-h-0 flex-1 space-y-2 overflow-y-auto pr-0.5">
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

            const isPinging = Boolean(pingingIds[p.id])
            const isJustSelected = justSelectedId === p.id

            return (
              <div
                key={p.id}
                onClick={() => handleCardSelect(p.id)}
                onDoubleClick={() => void connect(p.id, connection.mode)}
                className={`group relative cursor-pointer rounded-xl p-[1.5px] transition-all duration-200 ${
                  openMenuId === p.id ? 'z-30' : 'z-0'
                } ${isJustSelected ? 'animate-xenray-select' : ''} ${
                  isPinging
                    ? 'shadow-[0_0_18px_rgba(0,242,254,0.22)]'
                    : selected
                      ? 'bg-purple-500/55 shadow-[0_0_24px_rgba(168,85,247,0.22)] hover:bg-purple-400/75 hover:shadow-[0_0_28px_rgba(168,85,247,0.36)]'
                      : 'bg-white/[0.06] hover:bg-purple-400/45 hover:shadow-[0_0_24px_rgba(168,85,247,0.28)]'
                }`}
              >
                {isPinging && (
                  <div className="pointer-events-none absolute inset-0 overflow-hidden rounded-xl">
                    <div className="xenray-neon-sweep-disc" />
                  </div>
                )}

                <div
                  style={{ backgroundImage: getFlagGradient(p.country_code) }}
                  className="relative z-10 flex items-center justify-between gap-3 rounded-[10.5px] bg-[#161922] px-3.5 py-2.5 shadow-[inset_0_1px_0_rgba(255,255,255,0.05)]"
                >
                  {isJustSelected && (
                    <div className="pointer-events-none absolute inset-0 overflow-hidden rounded-[10.5px]">
                      <div className="xenray-select-sheen" />
                    </div>
                  )}
                  <div className="flex min-w-0 flex-1 items-center gap-3">
                    <CountryFlag code={p.country_code} />

                    <div className="min-w-0 flex-1">
                      <div className="truncate text-[13px] font-medium text-white">{p.name}</div>
                      <div className="mt-0.5 truncate text-[11px] text-zinc-400/90">
                        {subtitleParts.join(' | ')}
                      </div>
                    </div>
                  </div>

                  <div className="relative flex shrink-0 items-center gap-2" onClick={(e) => e.stopPropagation()}>
                    <button
                      type="button"
                      onClick={() => void pingProfile(p.id)}
                      title="Test ping"
                      className={`cursor-pointer rounded-md px-1.5 py-1 text-right text-xs font-medium hover:bg-white/[0.06] ${latencyColor}`}
                    >
                      {latencyText}
                    </button>

                    <button
                      type="button"
                      aria-label={`Actions ${p.name}`}
                      onClick={() => setOpenMenuId((cur) => (cur === p.id ? null : p.id))}
                      className="flex size-7 cursor-pointer items-center justify-center rounded-lg text-zinc-400 transition-colors hover:bg-white/[0.08] hover:text-white"
                    >
                      <MoreVertical className="size-4" />
                    </button>

                    {openMenuId === p.id && (
                      <div className="absolute end-0 top-8 z-50 min-w-[140px] rounded-xl border border-white/10 bg-[#181526]/95 p-1 shadow-xl backdrop-blur-xl">
                        <button
                          type="button"
                          aria-label={`Connect ${p.name}`}
                          onClick={() => {
                            setOpenMenuId(null)
                            void connect(p.id, connection.mode)
                          }}
                          className="flex w-full cursor-pointer items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs text-zinc-200 hover:bg-purple-600/25 hover:text-white"
                        >
                          <Play className="size-3.5" />
                          <span>{t('app.connect', 'Connect')}</span>
                        </button>
                        <button
                          type="button"
                          aria-label={`Share ${p.name}`}
                          onClick={() => {
                            setOpenMenuId(null)
                            void handleShare(p)
                          }}
                          className="flex w-full cursor-pointer items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs text-zinc-200 hover:bg-white/[0.08] hover:text-white"
                        >
                          <Share2 className="size-3.5" />
                          <span>{t('server_list.share', 'Share')}</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setOpenMenuId(null)
                            void handleImportFile()
                          }}
                          className="flex w-full cursor-pointer items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs text-zinc-200 hover:bg-white/[0.08] hover:text-white"
                        >
                          <FileUp className="size-3.5" />
                          <span>{t('server_list.import_file', 'Import JSON')}</span>
                        </button>
                        {!p.subscription_id && (
                          <button
                            type="button"
                            aria-label={`Remove ${p.name}`}
                            onClick={() => {
                              setOpenMenuId(null)
                              void handleRemove(p.id)
                            }}
                            className="flex w-full cursor-pointer items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs text-rose-400 hover:bg-rose-500/15"
                          >
                            <Trash2 className="size-3.5" />
                            <span>{t('server_list.delete', 'Delete')}</span>
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            )
          })
        )}
        </div>
      </div>

      {/* Add Server Dialog — 3 compact tabs: Share Link, Subscription, Raw */}
      <GlassDialog open={addOpen} onOpenChange={setAddOpen}>
        <GlassDialogContent className="max-w-sm p-5">
          <GlassDialogTitle className="text-base font-semibold text-white">
            {t('add_dialog.title', 'Add Server')}
          </GlassDialogTitle>
          <GlassDialogDescription className="mt-0.5 text-[11px] text-zinc-400">
            {t('add_dialog.subtitle', 'Import a share link, subscription URL, or raw JSON config')}
          </GlassDialogDescription>

          <div className="mt-3">
            <GlassTabs<AddTab>
              aria-label="Add config mode"
              value={addTab}
              onValueChange={setAddTab}
              size="sm"
              highlightClassName="bg-purple-600/80"
              options={[
                { value: 'link', label: t('add_dialog.tab_link', 'Share Link') },
                { value: 'subscription', label: t('add_dialog.tab_sub', 'Subscription') },
                { value: 'raw', label: t('add_dialog.tab_raw', 'Raw') },
              ]}
            />
          </div>

          <div key={addTab} className="animate-xenray-page mt-3 h-[132px] space-y-2.5">
            {addTab === 'link' && (
              <div className="relative h-full">
                <textarea
                  value={linkInput}
                  onChange={(e) => setLinkInput(e.target.value)}
                  placeholder="vless://... or vmess://..."
                  className="h-full w-full resize-none rounded-xl border border-white/12 bg-black/40 p-2.5 pe-9 font-mono text-xs text-zinc-200 outline-none focus:border-purple-500/50"
                />
                <button
                  type="button"
                  aria-label="Paste share link"
                  title={t('common.paste', 'Paste')}
                  onClick={() => void pasteFromClipboard(setLinkInput)}
                  className="absolute end-2 top-2 flex size-7 cursor-pointer items-center justify-center rounded-lg border border-white/10 bg-white/[0.06] text-zinc-300 transition-colors hover:bg-white/15 hover:text-white"
                >
                  <ClipboardPaste className="size-3.5" />
                </button>
              </div>
            )}

            {addTab === 'subscription' && (
              <>
                <GlassInput
                  size="md"
                  value={subNameInput}
                  onValueChange={setSubNameInput}
                  placeholder={t('subscriptions.name_placeholder', 'Subscription name')}
                  className="w-full"
                  end={
                    <button
                      type="button"
                      aria-label="Paste subscription name"
                      title={t('common.paste', 'Paste')}
                      onClick={() => void pasteFromClipboard(setSubNameInput)}
                      className="flex size-6 cursor-pointer items-center justify-center rounded-md text-zinc-400 transition-colors hover:bg-white/10 hover:text-white"
                    >
                      <ClipboardPaste className="size-3.5" />
                    </button>
                  }
                />
                <GlassInput
                  size="md"
                  value={subUrlInput}
                  onValueChange={setSubUrlInput}
                  placeholder="https://example.com/sub"
                  className="w-full"
                  end={
                    <button
                      type="button"
                      aria-label="Paste subscription URL"
                      title={t('common.paste', 'Paste')}
                      onClick={() => void pasteFromClipboard(setSubUrlInput)}
                      className="flex size-6 cursor-pointer items-center justify-center rounded-md text-zinc-400 transition-colors hover:bg-white/10 hover:text-white"
                    >
                      <ClipboardPaste className="size-3.5" />
                    </button>
                  }
                />
              </>
            )}

            {addTab === 'raw' && (
              <div className="relative h-full">
                <textarea
                  value={manualConfigInput}
                  onChange={(e) => setManualConfigInput(e.target.value)}
                  placeholder={t('add_dialog.json_placeholder', 'Paste raw Xray JSON config...')}
                  className="h-full w-full resize-none rounded-xl border border-white/12 bg-black/40 p-2.5 pe-9 font-mono text-xs text-zinc-200 outline-none focus:border-purple-500/50"
                />
                <button
                  type="button"
                  aria-label="Paste raw JSON"
                  title={t('common.paste', 'Paste')}
                  onClick={() => void pasteFromClipboard(setManualConfigInput)}
                  className="absolute end-2 top-2 flex size-7 cursor-pointer items-center justify-center rounded-lg border border-white/10 bg-white/[0.06] text-zinc-300 transition-colors hover:bg-white/15 hover:text-white"
                >
                  <ClipboardPaste className="size-3.5" />
                </button>
              </div>
            )}
          </div>

          <div className="mt-4 flex justify-end gap-2">
            <GlassButton size="sm" onClick={() => setAddOpen(false)}>
              {t('add_dialog.cancel', 'Cancel')}
            </GlassButton>
            <GlassButton size="sm" material="tinted" className="bg-purple-600 text-white" onClick={() => void handleAddProfile()}>
              {t('settings.save', 'Save')}
            </GlassButton>
          </div>
        </GlassDialogContent>
      </GlassDialog>

    </div>
  )
}
