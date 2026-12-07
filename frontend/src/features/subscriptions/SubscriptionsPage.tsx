import { useState } from 'react'
import { Plus, RefreshCw, Trash2 } from 'lucide-react'
import { GlassButton } from '@/components/liquid-glass'
import { GlassInput } from '@/components/liquid-glass/glass-input'
import { toast } from '@/components/liquid-glass/glass-toast'
import { backendCall } from '@/services/ipc'
import { useAppStore } from '@/stores/appStore'

export function SubscriptionsPage() {
  const { subscriptions, refreshSubscriptions, refreshProfiles, t } = useAppStore()
  const [name, setName] = useState('')
  const [url, setUrl] = useState('')
  const [busy, setBusy] = useState(false)

  const handleImport = async () => {
    if (!url.trim()) {
      toast.error({ title: 'Subscription URL required' })
      return
    }
    setBusy(true)
    try {
      await backendCall('subscriptions.import', {
        name: name.trim() || 'Subscription',
        url: url.trim(),
      }, 60000)
      setName('')
      setUrl('')
      await Promise.all([refreshSubscriptions(), refreshProfiles()])
      toast.success({ title: 'Subscription imported' })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Import failed'
      toast.error({ title: 'Import failed', description: msg })
    } finally {
      setBusy(false)
    }
  }

  const handleUpdate = async (subId?: string) => {
    setBusy(true)
    try {
      await backendCall('subscriptions.update', subId ? { subscription_id: subId } : {}, 60000)
      await Promise.all([refreshSubscriptions(), refreshProfiles()])
      toast.success({ title: 'Subscriptions updated' })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Update failed'
      toast.error({ title: 'Update failed', description: msg })
    } finally {
      setBusy(false)
    }
  }

  const handleRemove = async (subId: string) => {
    try {
      await backendCall('subscriptions.remove', { subscription_id: subId })
      await Promise.all([refreshSubscriptions(), refreshProfiles()])
      toast.success({ title: 'Subscription removed' })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Remove failed'
      toast.error({ title: 'Error', description: msg })
    }
  }

  return (
    <div className="flex h-full flex-col gap-4 p-6">
      <header className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-white">{t('nav.subscriptions', 'Subscriptions')}</h1>
          <p className="text-xs text-zinc-400">{t('subscriptions.subtitle', 'Import and refresh remote server lists')}</p>
        </div>
        <GlassButton
          size="md"
          disabled={busy || subscriptions.length === 0}
          icon={<RefreshCw className={busy ? 'animate-spin' : ''} />}
          iconPosition="start"
          onClick={() => void handleUpdate()}
        >
          {t('subscriptions.update_all', 'Update All')}
        </GlassButton>
      </header>

      <section className="flex flex-wrap items-center gap-2 rounded-2xl border border-white/10 bg-[#12121b]/90 p-4">
        <GlassInput
          size="md"
          value={name}
          onValueChange={setName}
          placeholder={t('subscriptions.name_placeholder', 'Subscription name')}
          className="w-48"
        />
        <GlassInput
          size="md"
          value={url}
          onValueChange={setUrl}
          placeholder="https://example.com/sub"
          className="min-w-[260px] flex-1"
        />
        <GlassButton
          size="md"
          material="tinted"
          className="bg-violet-600 text-white"
          disabled={busy}
          icon={<Plus />}
          iconPosition="start"
          onClick={() => void handleImport()}
        >
          {t('subscriptions.import', 'Import')}
        </GlassButton>
      </section>

      <div className="min-h-0 flex-1 space-y-2 overflow-y-auto">
        {subscriptions.length === 0 ? (
          <div className="flex h-48 items-center justify-center rounded-2xl border border-dashed border-white/10 text-sm text-zinc-500">
            {t('subscriptions.empty', 'No subscriptions added yet.')}
          </div>
        ) : (
          subscriptions.map((sub) => (
            <div
              key={sub.id}
              className="flex items-center justify-between gap-3 rounded-2xl border border-white/8 bg-[#12121b]/90 px-4 py-3"
            >
              <div className="min-w-0 flex-1">
                <div className="text-sm font-medium text-white">{sub.name}</div>
                <div className="truncate font-mono text-xs text-zinc-500">{sub.url}</div>
                <div className="mt-1 text-xs text-zinc-400">{sub.profile_count} servers</div>
              </div>
              <div className="flex items-center gap-2">
                <GlassButton
                  size="sm"
                  disabled={busy}
                  icon={<RefreshCw />}
                  iconPosition="start"
                  onClick={() => void handleUpdate(sub.id)}
                >
                  {t('lan.refresh', 'Refresh')}
                </GlassButton>
                <GlassButton
                  size="sm"
                  aria-label={`Remove ${sub.name}`}
                  className="w-8 !px-0 text-rose-400"
                  icon={<Trash2 />}
                  onClick={() => void handleRemove(sub.id)}
                />
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
