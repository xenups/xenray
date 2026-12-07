import { useCallback, useEffect, useState } from 'react'
import { writeText } from '@tauri-apps/plugin-clipboard-manager'
import { Copy, RefreshCw, Trash2 } from 'lucide-react'
import { GlassButton, GlassTabs } from '@/components/liquid-glass'
import { toast } from '@/components/liquid-glass/glass-toast'
import { backendCall, isTauriRuntime } from '@/services/ipc'
import { useAppStore } from '@/stores/appStore'

type LogSource = 'app' | 'core'

export function LogsPage() {
  const { t } = useAppStore()
  const [source, setSource] = useState<LogSource>('app')
  const [appLogs, setAppLogs] = useState<string[]>([])
  const [coreLogs, setCoreLogs] = useState<string[]>([])

  const loadLogs = useCallback(async () => {
    try {
      const res = await backendCall<{ app_logs: string[]; core_logs: string[] }>('logs.read', {
        source: 'all',
        limit: 400,
      })
      setAppLogs(res.app_logs)
      setCoreLogs(res.core_logs)
    } catch {
      // ignore transient read errors
    }
  }, [])

  useEffect(() => {
    void loadLogs()
  }, [loadLogs])

  const lines = source === 'app' ? appLogs : coreLogs

  const handleClear = async () => {
    await backendCall('logs.clear')
    setAppLogs([])
    setCoreLogs([])
    toast.success({ title: 'Logs cleared' })
  }

  const handleCopy = async () => {
    const text = lines.join('\n')
    if (isTauriRuntime()) {
      await writeText(text)
    } else if (navigator.clipboard) {
      await navigator.clipboard.writeText(text)
    }
    toast.success({ title: 'Logs copied to clipboard' })
  }

  return (
    <div className="flex h-full flex-col gap-4 p-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-white">{t('logs.title', 'Logs')}</h1>
          <p className="text-xs text-zinc-400">{t('logs.subtitle', 'Application and core engine diagnostics')}</p>
        </div>

        <div className="flex items-center gap-2">
          <GlassTabs<LogSource>
            aria-label="Log source"
            value={source}
            onValueChange={setSource}
            size="md"
            highlightClassName="bg-violet-600/80"
            options={[
              { value: 'app', label: `${t('logs.app_tab', 'App')} (${appLogs.length})` },
              { value: 'core', label: `${t('logs.core_tab', 'Core')} (${coreLogs.length})` },
            ]}
          />
          <GlassButton size="md" icon={<RefreshCw />} iconPosition="start" onClick={() => void loadLogs()}>
            {t('logs.refresh', 'Refresh')}
          </GlassButton>
          <GlassButton size="md" icon={<Copy />} iconPosition="start" onClick={() => void handleCopy()}>
            {t('logs.copy', 'Copy')}
          </GlassButton>
          <GlassButton size="md" className="text-rose-400" icon={<Trash2 />} iconPosition="start" onClick={() => void handleClear()}>
            {t('logs.clear', 'Clear')}
          </GlassButton>
        </div>
      </header>

      <pre className="min-h-0 flex-1 overflow-auto rounded-2xl border border-white/10 bg-black/50 p-4 font-mono text-xs leading-relaxed text-zinc-300">
        {lines.length === 0 ? t('logs.empty', 'No log entries recorded yet.') : lines.join('\n')}
      </pre>
    </div>
  )
}
