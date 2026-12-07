import { useState } from 'react'
import { Plus, Trash2 } from 'lucide-react'
import { Checkbox } from '@/components/liquid-glass/controls/Checkbox'
import { GlassButton } from '@/components/liquid-glass'
import { GlassInput } from '@/components/liquid-glass/glass-input'
import { toast } from '@/components/liquid-glass/glass-toast'
import { backendCall } from '@/services/ipc'
import { useAppStore } from '@/stores/appStore'

export function ChainsPage() {
  const { chains, profiles, connection, refreshChains, refreshProfiles, connect, t } = useAppStore()
  const [name, setName] = useState('')
  const [selectedIds, setSelectedIds] = useState<string[]>([])

  const toggleNode = (id: string, checked: boolean) => {
    setSelectedIds((prev) => (checked ? [...prev, id] : prev.filter((item) => item !== id)))
  }

  const handleCreate = async () => {
    if (!name.trim() || selectedIds.length < 2) {
      toast.error({ title: 'Invalid chain', description: 'Enter a name and select at least 2 servers.' })
      return
    }
    try {
      await backendCall('chains.create', { name: name.trim(), profile_ids: selectedIds })
      setName('')
      setSelectedIds([])
      await Promise.all([refreshChains(), refreshProfiles()])
      toast.success({ title: 'Proxy chain created' })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Create failed'
      toast.error({ title: 'Chain error', description: msg })
    }
  }

  const handleRemove = async (chainId: string) => {
    try {
      await backendCall('chains.remove', { chain_id: chainId })
      await Promise.all([refreshChains(), refreshProfiles()])
      toast.success({ title: 'Chain removed' })
    } catch (err) {
      const msg = err instanceof Error ? err.message : (err as { message?: string })?.message ?? 'Remove failed'
      toast.error({ title: 'Error', description: msg })
    }
  }

  return (
    <div className="flex h-full flex-col gap-4 overflow-y-auto p-6">
      <header>
        <h1 className="text-lg font-semibold text-white">{t('chain.title', 'Chain Builder')}</h1>
        <p className="text-xs text-zinc-400">{t('chain.subtitle', 'Combine multiple hops into a single proxy chain')}</p>
      </header>

      <section className="space-y-3 rounded-2xl border border-white/10 bg-[#12121b]/90 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <GlassInput
            size="md"
            value={name}
            onValueChange={setName}
            placeholder={t('chain.name_label', 'Chain name (e.g. Entry → Exit)')}
            className="w-72"
          />
          <GlassButton
            size="md"
            material="tinted"
            className="bg-violet-600 text-white"
            icon={<Plus />}
            iconPosition="start"
            onClick={() => void handleCreate()}
          >
            {t('chain.create', 'Create Chain')} ({selectedIds.length} {t('chain.hops', 'hops')})
          </GlassButton>
        </div>

        <div className="grid max-h-44 grid-cols-1 gap-2 overflow-y-auto pt-1 sm:grid-cols-2">
          {profiles
            .filter((p) => !p.is_chain)
            .map((p) => (
              <div key={p.id} className="rounded-xl border border-white/8 bg-black/25 px-3 py-2">
                <Checkbox
                  checked={selectedIds.includes(p.id)}
                  onChange={(checked) => toggleNode(p.id, checked)}
                  theme="dark"
                  color="#8b5cf6"
                  size="sm"
                  label={p.name}
                />
              </div>
            ))}
        </div>
      </section>

      <div className="space-y-2">
        {chains.length === 0 ? (
          <div className="flex h-36 items-center justify-center rounded-2xl border border-dashed border-white/10 text-sm text-zinc-500">
            {t('chain.empty', 'No proxy chains configured yet.')}
          </div>
        ) : (
          chains.map((chain) => (
            <div
              key={chain.id}
              className="flex items-center justify-between gap-3 rounded-2xl border border-white/8 bg-[#12121b]/90 px-4 py-3"
            >
              <div>
                <div className="text-sm font-medium text-white">{chain.name}</div>
                <div className="text-xs text-zinc-400">{chain.profile_ids.length} hops</div>
              </div>
              <div className="flex items-center gap-2">
                <GlassButton
                  size="sm"
                  material="tinted"
                  className="bg-violet-600/80 text-white"
                  onClick={() => void connect(chain.id, connection.mode)}
                >
                  {t('app.connect', 'Connect')}
                </GlassButton>
                <GlassButton
                  size="sm"
                  aria-label={`Remove ${chain.name}`}
                  className="w-8 !px-0 text-rose-400"
                  icon={<Trash2 />}
                  onClick={() => void handleRemove(chain.id)}
                />
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
