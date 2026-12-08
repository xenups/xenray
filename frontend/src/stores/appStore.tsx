import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { isPermissionGranted, requestPermission, sendNotification } from '@tauri-apps/plugin-notification'
import { toast } from '@/components/liquid-glass/glass-toast'
import { useGraphicsCapabilities } from '@/hooks/useWebGL2'
import {
  backendCall,
  getBackendStatus,
  hideToTray,
  isTauriRuntime,
  quitApp,
  relaunchAsAdmin,
  restartBackend,
  subscribeBackendEvents,
  subscribeWindowCloseRequested,
} from '@/services/ipc'
import type {
  AppSettings,
  ChainItem,
  ConnectionMode,
  ConnectionSnapshot,
  NetworkStats,
  PageId,
  PingResultEvent,
  ProfileSummary,
  SubscriptionItem,
} from '@/types/ipc'

export interface StatsPoint {
  timestamp: number
  downloadBps: number
  uploadBps: number
}

interface AppContextValue {
  backendReady: boolean
  backendError: string | null
  activePage: PageId
  setActivePage: (page: PageId) => void
  connection: ConnectionSnapshot
  stats: NetworkStats
  statsHistory: StatsPoint[]
  profiles: ProfileSummary[]
  pingResults: Record<string, PingResultEvent>
  pingingIds: Record<string, boolean>
  isPingingAll: boolean
  subscriptions: SubscriptionItem[]
  chains: ChainItem[]
  settings: AppSettings | null
  appVersion: string
  isAdmin: boolean
  reducedEffects: boolean
  setReducedEffects: (v: boolean) => void
  webgl2Supported: boolean
  closeDialogOpen: boolean
  setCloseDialogOpen: (open: boolean) => void
  adminPromptOpen: boolean
  setAdminPromptOpen: (open: boolean) => void
  adminPromptReason: string
  requireAdminPrompt: (reason: string) => void
  handleRelaunchAsAdmin: () => Promise<void>
  t: (key: string, fallback?: string) => string
  refreshAll: () => Promise<void>
  refreshProfiles: () => Promise<void>
  refreshSubscriptions: () => Promise<void>
  refreshChains: () => Promise<void>
  connect: (profileId?: string, mode?: ConnectionMode) => Promise<void>
  disconnect: () => Promise<void>
  reconnect: (profileId?: string) => Promise<void>
  selectProfile: (profileId: string) => Promise<void>
  pingProfile: (profileId: string) => Promise<PingResultEvent | null>
  pingAllProfiles: () => Promise<void>
  updateSettings: (patch: Partial<AppSettings> & { startup_enabled?: boolean }) => Promise<boolean>
  handleRestartBackend: () => Promise<void>
  handleMinimizeToTray: (remember?: boolean) => Promise<void>
  handleQuitApp: () => Promise<void>
}

const DEFAULT_CONNECTION: ConnectionSnapshot = {
  state: 'disconnected',
  is_connected: false,
  mode: 'proxy',
  core_engine: 'xray',
  tun_engine: 'xray',
  selected_profile_id: null,
  selected_profile: null,
  connected_at: null,
  uptime_seconds: 0,
  step: '',
}

function parseSpeedToBps(label?: string): number {
  if (!label) return 0
  const match = /^([\d.]+)\s*(B|KB|MB|GB)\/s$/i.exec(label.trim())
  if (!match) return 0
  const val = parseFloat(match[1])
  const unit = match[2].toUpperCase()
  const mult = unit === 'GB' ? 1024 ** 3 : unit === 'MB' ? 1024 ** 2 : unit === 'KB' ? 1024 : 1
  return Number.isFinite(val) ? val * mult : 0
}
const DEFAULT_STATS: NetworkStats = {
  download_speed: '0 B/s',
  upload_speed: '0 B/s',
  download_bps: 0,
  upload_bps: 0,
  total_bps: 0,
  total_download: '0 B',
  total_upload: '0 B',
  uptime_seconds: 0,
}

const AppStoreContext = createContext<AppContextValue | null>(null)

function lookupTranslation(dict: Record<string, unknown>, key: string): string | undefined {
  const parts = key.split('.')
  let cur: unknown = dict
  for (const part of parts) {
    if (cur && typeof cur === 'object' && part in cur) {
      cur = (cur as Record<string, unknown>)[part]
    } else {
      return undefined
    }
  }
  return typeof cur === 'string' ? cur : undefined
}

export function AppStoreProvider({ children }: { children: ReactNode }) {
  const { webgl2Supported, reducedMotion } = useGraphicsCapabilities()
  const [reducedEffectsPref, setReducedEffectsPref] = useState<boolean>(() => {
    try {
      return localStorage.getItem('xenray.reducedEffects') === 'true'
    } catch {
      return false
    }
  })

  const reducedEffects = reducedEffectsPref || reducedMotion || !webgl2Supported

  const setReducedEffects = useCallback((v: boolean) => {
    setReducedEffectsPref(v)
    try {
      localStorage.setItem('xenray.reducedEffects', String(v))
    } catch {
      // ignore storage errors
    }
  }, [])

  const [backendReady, setBackendReady] = useState(false)
  const [backendError, setBackendError] = useState<string | null>(null)
  const [activePage, setActivePage] = useState<PageId>('dashboard')
  const [connection, setConnection] = useState<ConnectionSnapshot>(DEFAULT_CONNECTION)
  const [stats, setStats] = useState<NetworkStats>(DEFAULT_STATS)
  const [statsHistory, setStatsHistory] = useState<StatsPoint[]>([])
  const [profiles, setProfiles] = useState<ProfileSummary[]>([])
  const [pingResults, setPingResults] = useState<Record<string, PingResultEvent>>({})
  const [pingingIds, setPingingIds] = useState<Record<string, boolean>>({})
  const [isPingingAll, setIsPingingAll] = useState(false)
  const [subscriptions, setSubscriptions] = useState<SubscriptionItem[]>([])
  const [chains, setChains] = useState<ChainItem[]>([])
  const [settings, setSettings] = useState<AppSettings | null>(null)
  const [translations, setTranslations] = useState<Record<string, unknown>>({})
  const [appVersion, setAppVersion] = useState('0.4.6')
  const [isAdmin, setIsAdmin] = useState(false)
  const [closeDialogOpen, setCloseDialogOpen] = useState(false)
  const [adminPromptOpen, setAdminPromptOpen] = useState(false)
  const [adminPromptReason, setAdminPromptReason] = useState('')

  const settingsRef = useRef<AppSettings | null>(null)
  settingsRef.current = settings
  const connectionRef = useRef<ConnectionSnapshot>(DEFAULT_CONNECTION)
  connectionRef.current = connection

  const notifyUser = useCallback(async (title: string, body: string) => {
    if (!isTauriRuntime()) return
    try {
      let granted = await isPermissionGranted()
      if (!granted) {
        const perm = await requestPermission()
        granted = perm === 'granted'
      }
      if (granted) {
        sendNotification({ title, body })
      }
    } catch {
      // notifications are best-effort
    }
  }, [])

  const refreshProfiles = useCallback(async () => {
    const res = await backendCall<{ profiles: ProfileSummary[]; selected_profile_id: string | null }>(
      'profiles.list',
    )
    setProfiles(res.profiles)
    setConnection((prev) => ({
      ...prev,
      selected_profile_id: res.selected_profile_id ?? prev.selected_profile_id,
    }))
  }, [])

  const refreshSubscriptions = useCallback(async () => {
    const res = await backendCall<{ subscriptions: SubscriptionItem[] }>('subscriptions.list')
    setSubscriptions(res.subscriptions)
  }, [])

  const refreshChains = useCallback(async () => {
    const res = await backendCall<{ chains: ChainItem[] }>('chains.list')
    setChains(res.chains)
  }, [])

  const refreshAll = useCallback(async () => {
    try {
      const [statusRes, settingsRes, profilesRes, subsRes, chainsRes, transRes] = await Promise.all([
        backendCall<{ version: string; is_admin: boolean; connection: ConnectionSnapshot }>('application.get_status'),
        backendCall<{ settings: AppSettings }>('settings.get'),
        backendCall<{ profiles: ProfileSummary[]; selected_profile_id: string | null }>('profiles.list'),
        backendCall<{ subscriptions: SubscriptionItem[] }>('subscriptions.list'),
        backendCall<{ chains: ChainItem[] }>('chains.list'),
        backendCall<{ translations: Record<string, unknown> }>('application.get_translations'),
      ])
      setAppVersion(statusRes.version)
      setIsAdmin(statusRes.is_admin)
      setConnection(statusRes.connection)
      setSettings(settingsRes.settings)
      setProfiles(profilesRes.profiles)
      setSubscriptions(subsRes.subscriptions)
      setChains(chainsRes.chains)
      setTranslations(transRes.translations)
      const lang = settingsRes.settings.language || 'en'
      document.documentElement.lang = lang
      document.documentElement.dir = lang === 'fa' ? 'rtl' : 'ltr'
      setBackendError(null)
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err)
      setBackendError(message)
    }
  }, [])

  useEffect(() => {
    let active = true
    let unlistenBackend: (() => void) | undefined
    let unlistenClose: (() => void) | undefined

    async function init() {
      unlistenBackend = await subscribeBackendEvents((evt) => {
        if (!active) return
        if (evt.name === 'backend.ready') {
          setBackendReady(true)
          setBackendError(null)
          void refreshAll()
        } else if (evt.name === 'backend.crashed') {
          setBackendReady(false)
          const msg = String(evt.payload.message ?? 'Python backend exited unexpectedly')
          setBackendError(msg)
          toast.error({ title: 'Backend disconnected', description: msg })
        } else if (evt.name === 'connection.state_changed') {
          const snap = evt.payload as unknown as ConnectionSnapshot
          setConnection(snap)
          if (snap.event === 'connected') {
            toast.success({
              title: 'Connected',
              description: snap.selected_profile?.name ?? 'Tunnel active',
            })
            void notifyUser('XenRay Connected', snap.selected_profile?.name ?? 'VPN tunnel is active')
          } else if (snap.event === 'connect_failed' || snap.event === 'reconnect_failed') {
            toast.error({ title: 'Connection failed', description: 'Check server status or logs.' })
          } else if (snap.event === 'disconnected') {
            setStats(DEFAULT_STATS)
          }
        } else if (evt.name === 'connection.progress') {
          const step = String(evt.payload.step ?? '')
          setConnection((prev) => ({ ...prev, step }))
        } else if (evt.name === 'statistics.updated') {
          const s = evt.payload as unknown as NetworkStats
          setStats(s)
          if (typeof s.uptime_seconds === 'number') {
            setConnection((prev) => ({ ...prev, uptime_seconds: s.uptime_seconds ?? prev.uptime_seconds }))
          }
          setStatsHistory((prev) => {
            const down = typeof s.download_bps === 'number' ? s.download_bps : parseSpeedToBps(s.download_speed)
            const up = typeof s.upload_bps === 'number' ? s.upload_bps : parseSpeedToBps(s.upload_speed)
            const next = [
              ...prev,
              {
                timestamp: Date.now(),
                downloadBps: down,
                uploadBps: up,
              },
            ]
            return next.length > 60 ? next.slice(next.length - 60) : next
          })
        } else if (evt.name === 'profiles.ping_start') {
          const pid = String(evt.payload.profile_id ?? '')
          if (pid) {
            setPingingIds((prev) => ({ ...prev, [pid]: true }))
          }
        } else if (evt.name === 'profiles.ping_result') {
          const res = evt.payload as unknown as PingResultEvent
          setPingResults((prev) => ({ ...prev, [res.profile_id]: res }))
          setPingingIds((prev) => {
            if (!prev[res.profile_id]) return prev
            const next = { ...prev }
            delete next[res.profile_id]
            return next
          })
          if (res.success && res.latency_ms !== null) {
            setProfiles((prev) =>
              prev.map((p) => (p.id === res.profile_id ? { ...p, latency: res.latency_ms } : p)),
            )
          }
        } else if (evt.name === 'profiles.ping_all_complete') {
          setIsPingingAll(false)
          setPingingIds({})
        }
      })

      unlistenClose = await subscribeWindowCloseRequested(() => {
        if (!active) return
        if (settingsRef.current?.remember_close_choice) {
          void hideToTray()
        } else {
          setCloseDialogOpen(true)
        }
      })

      let readyResolved = false
      const markReady = async () => {
        if (readyResolved || !active) return
        readyResolved = true
        setBackendReady(true)
        await refreshAll()
      }

      const status = await getBackendStatus()
      if (active && status.ready) {
        await markReady()
      } else if (isTauriRuntime()) {
        // Poll briefly in case backend.ready fired before webview event listener attached
        const pollId = window.setInterval(async () => {
          if (!active || readyResolved) {
            window.clearInterval(pollId)
            return
          }
          try {
            const s = await getBackendStatus()
            if (s.ready) {
              window.clearInterval(pollId)
              await markReady()
            }
          } catch {
            // ignore transient check errors
          }
        }, 250)
      }
    }

    void init()
    return () => {
      active = false
      unlistenBackend?.()
      unlistenClose?.()
    }
  }, [notifyUser, refreshAll])

  const t = useCallback(
    (key: string, fallback?: string) => {
      return lookupTranslation(translations, key) ?? fallback ?? key
    },
    [translations],
  )

  const requireAdminPrompt = useCallback((reason: string) => {
    setAdminPromptReason(reason)
    setAdminPromptOpen(true)
  }, [])

  const handleRelaunchAsAdmin = useCallback(async () => {
    try {
      await relaunchAsAdmin()
      setAdminPromptOpen(false)
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err)
      toast.error({ title: 'Administrator elevation failed', description: msg })
    }
  }, [])

  const connect = useCallback(async (profileId?: string, mode?: ConnectionMode) => {
    try {
      await backendCall('connection.connect', {
        ...(profileId ? { profile_id: profileId } : {}),
        ...(mode ? { mode } : {}),
      })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Connect failed'
      const code = (err as { code?: string })?.code
      if (code === 'ERR_ADMIN_REQUIRED' || msg.toLowerCase().includes('administrator')) {
        requireAdminPrompt(msg)
      } else {
        toast.error({ title: 'Unable to connect', description: msg })
      }
    }
  }, [requireAdminPrompt])

  const disconnect = useCallback(async () => {
    try {
      await backendCall('connection.disconnect')
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Disconnect failed'
      toast.error({ title: 'Disconnect error', description: msg })
    }
  }, [])

  const reconnect = useCallback(async (profileId?: string) => {
    try {
      await backendCall('connection.reconnect', profileId ? { profile_id: profileId } : {})
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Reconnect failed'
      toast.error({ title: 'Reconnect failed', description: msg })
    }
  }, [])

  const selectProfile = useCallback(async (profileId: string) => {
    const prevConn = connectionRef.current
    const shouldReconnect =
      prevConn.selected_profile_id !== profileId &&
      (prevConn.is_connected ||
        prevConn.state === 'connected' ||
        prevConn.state === 'degraded' ||
        prevConn.state === 'connecting' ||
        prevConn.state === 'reconnecting')
    try {
      const res = await backendCall<{ selected_profile_id: string; profile: ProfileSummary }>('profiles.select', {
        profile_id: profileId,
      })
      setConnection((prev) => ({
        ...prev,
        selected_profile_id: res.selected_profile_id,
        selected_profile: res.profile,
      }))
      if (shouldReconnect) {
        await backendCall('connection.reconnect', { profile_id: profileId })
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Select failed'
      toast.error({ title: 'Profile selection failed', description: msg })
    }
  }, [])

  const pingProfile = useCallback(async (profileId: string): Promise<PingResultEvent | null> => {
    setPingingIds((prev) => ({ ...prev, [profileId]: true }))
    try {
      const res = await backendCall<PingResultEvent>('profiles.ping', { profile_id: profileId }, 20000)
      setPingResults((prev) => ({ ...prev, [profileId]: res }))
      if (res.success && res.latency_ms !== null) {
        setProfiles((prev) =>
          prev.map((p) => (p.id === profileId ? { ...p, latency: res.latency_ms } : p)),
        )
      }
      return res
    } catch {
      return null
    } finally {
      setPingingIds((prev) => {
        const next = { ...prev }
        delete next[profileId]
        return next
      })
    }
  }, [])

  const pingAllProfiles = useCallback(async () => {
    setIsPingingAll(true)
    setPingingIds({})
    try {
      await backendCall('profiles.ping_all')
    } catch (err) {
      setIsPingingAll(false)
      setPingingIds({})
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Ping failed'
      toast.error({ title: 'Latency test failed', description: msg })
    }
  }, [])

  const updateSettings = useCallback(
    async (patch: Partial<AppSettings> & { startup_enabled?: boolean }): Promise<boolean> => {
      try {
        const res = await backendCall<{ settings: AppSettings }>('settings.update', patch as Record<string, unknown>)
        setSettings(res.settings)
        if (patch.connection_mode) {
          setConnection((prev) => ({ ...prev, mode: res.settings.connection_mode }))
        }
        if (patch.language) {
          const trans = await backendCall<{ translations: Record<string, unknown> }>(
            'application.get_translations',
            { language: patch.language },
          )
          setTranslations(trans.translations)
          document.documentElement.lang = patch.language
          document.documentElement.dir = patch.language === 'fa' ? 'rtl' : 'ltr'
        }
        return true
      } catch (err) {
        const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Settings error'
        toast.error({ title: 'Failed to update settings', description: msg })
        return false
      }
    },
    [],
  )

  const handleRestartBackend = useCallback(async () => {
    setBackendError(null)
    await restartBackend()
  }, [])

  const handleMinimizeToTray = useCallback(
    async (remember = false) => {
      if (remember) {
        await updateSettings({ remember_close_choice: true })
      }
      setCloseDialogOpen(false)
      await hideToTray()
    },
    [updateSettings],
  )

  const handleQuitApp = useCallback(async () => {
    setCloseDialogOpen(false)
    await quitApp()
  }, [])

  const value = useMemo<AppContextValue>(
    () => ({
      backendReady,
      backendError,
      activePage,
      setActivePage,
      connection,
      stats,
      statsHistory,
      profiles,
      pingResults,
      pingingIds,
      isPingingAll,
      subscriptions,
      chains,
      settings,
      appVersion,
      isAdmin,
      reducedEffects,
      setReducedEffects,
      webgl2Supported,
      closeDialogOpen,
      setCloseDialogOpen,
      adminPromptOpen,
      setAdminPromptOpen,
      adminPromptReason,
      requireAdminPrompt,
      handleRelaunchAsAdmin,
      t,
      refreshAll,
      refreshProfiles,
      refreshSubscriptions,
      refreshChains,
      connect,
      disconnect,
      reconnect,
      selectProfile,
      pingProfile,
      pingAllProfiles,
      updateSettings,
      handleRestartBackend,
      handleMinimizeToTray,
      handleQuitApp,
    }),
    [
      backendReady,
      backendError,
      activePage,
      connection,
      stats,
      statsHistory,
      profiles,
      pingResults,
      pingingIds,
      isPingingAll,
      subscriptions,
      chains,
      settings,
      appVersion,
      isAdmin,
      reducedEffects,
      setReducedEffects,
      webgl2Supported,
      closeDialogOpen,
      adminPromptOpen,
      adminPromptReason,
      requireAdminPrompt,
      handleRelaunchAsAdmin,
      t,
      refreshAll,
      refreshProfiles,
      refreshSubscriptions,
      refreshChains,
      connect,
      disconnect,
      reconnect,
      selectProfile,
      pingProfile,
      pingAllProfiles,
      updateSettings,
      handleRestartBackend,
      handleMinimizeToTray,
      handleQuitApp,
    ],
  )

  return <AppStoreContext.Provider value={value}>{children}</AppStoreContext.Provider>
}

export function useAppStore(): AppContextValue {
  const ctx = useContext(AppStoreContext)
  if (!ctx) {
    throw new Error('useAppStore must be used inside AppStoreProvider')
  }
  return ctx
}
