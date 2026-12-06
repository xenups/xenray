import { useEffect } from 'react'
import { ArrowDown, ArrowUp, Clock, Gauge } from 'lucide-react'
import { backendCall } from '@/services/ipc'
import { useAppStore } from '@/stores/appStore'

export function StatisticsPage() {
  const { stats, statsHistory, connection } = useAppStore()

  useEffect(() => {
    void backendCall('statistics.subscribe', { subscribed: true }).catch(() => {})
    return () => {
      void backendCall('statistics.subscribe', { subscribed: false }).catch(() => {})
    }
  }, [])

  const maxBps = Math.max(1024, ...statsHistory.map((p) => Math.max(p.downloadBps, p.uploadBps)))

  return (
    <div className="flex h-full flex-col gap-4 overflow-y-auto p-6">
      <header>
        <h1 className="text-lg font-semibold text-white">Statistics</h1>
        <p className="text-xs text-zinc-400">Live throughput and session traffic</p>
      </header>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div className="rounded-2xl border border-white/10 bg-[#12121b]/90 p-4">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <ArrowDown className="size-3.5 text-emerald-400" />
            <span>Download Speed</span>
          </div>
          <div className="mt-2 font-mono text-xl font-semibold text-white">{stats.download_speed}</div>
        </div>

        <div className="rounded-2xl border border-white/10 bg-[#12121b]/90 p-4">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <ArrowUp className="size-3.5 text-violet-400" />
            <span>Upload Speed</span>
          </div>
          <div className="mt-2 font-mono text-xl font-semibold text-white">{stats.upload_speed}</div>
        </div>

        <div className="rounded-2xl border border-white/10 bg-[#12121b]/90 p-4">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <Gauge className="size-3.5 text-sky-400" />
            <span>Total Downloaded</span>
          </div>
          <div className="mt-2 font-mono text-xl font-semibold text-white">{stats.total_download ?? '0 B'}</div>
        </div>

        <div className="rounded-2xl border border-white/10 bg-[#12121b]/90 p-4">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <Clock className="size-3.5 text-amber-400" />
            <span>Total Uploaded</span>
          </div>
          <div className="mt-2 font-mono text-xl font-semibold text-white">{stats.total_upload ?? '0 B'}</div>
        </div>
      </div>

      <section className="flex min-h-[260px] flex-1 flex-col rounded-2xl border border-white/10 bg-[#12121b]/90 p-5">
        <div className="mb-4 flex items-center justify-between text-xs text-zinc-400">
          <span>Throughput History (last {statsHistory.length} samples)</span>
          <span className="capitalize text-zinc-300">State: {connection.state}</span>
        </div>

        <div className="flex flex-1 items-end gap-1 rounded-xl border border-white/5 bg-black/30 p-3">
          {statsHistory.length === 0 ? (
            <div className="flex w-full items-center justify-center self-center text-xs text-zinc-500">
              Connect to a server to record live throughput samples.
            </div>
          ) : (
            statsHistory.map((pt, idx) => {
              const downPct = Math.max(4, Math.round((pt.downloadBps / maxBps) * 100))
              const upPct = Math.max(4, Math.round((pt.uploadBps / maxBps) * 100))
              return (
                <div key={`${pt.timestamp}-${idx}`} className="flex h-full flex-1 items-end gap-0.5">
                  <div
                    className="w-1/2 rounded-t bg-emerald-500/75 transition-all"
                    style={{ height: `${downPct}%` }}
                  />
                  <div
                    className="w-1/2 rounded-t bg-violet-500/75 transition-all"
                    style={{ height: `${upPct}%` }}
                  />
                </div>
              )
            })
          )}
        </div>
      </section>
    </div>
  )
}
