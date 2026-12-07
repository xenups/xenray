import { useEffect } from 'react'
import { ArrowDownLeft, ArrowUpDown, ArrowUpRight, Radio } from 'lucide-react'
import { backendCall } from '@/services/ipc'
import { useAppStore } from '@/stores/appStore'

export function StatisticsPage() {
  const { stats, statsHistory } = useAppStore()

  useEffect(() => {
    void backendCall('statistics.subscribe', { subscribed: true }).catch(() => {})
    return () => {
      void backendCall('statistics.subscribe', { subscribed: false }).catch(() => {})
    }
  }, [])

  const maxBps = Math.max(1024, ...statsHistory.map((p) => Math.max(p.downloadBps, p.uploadBps)))
  const totalSpeedLabel = stats.download_speed !== '0 B/s' ? stats.download_speed : stats.upload_speed

  return (
    <div className="flex h-full flex-col gap-3.5 overflow-y-auto px-5 pb-5 pt-2">
      <header className="flex items-center justify-between">
        <div>
          <div className="text-xs text-zinc-400">Statistics</div>
          <h1 className="text-base font-bold tracking-wide text-white">NETWORK TRAFFIC</h1>
        </div>
        <div className="flex items-center gap-2 rounded-full border border-purple-500/35 bg-purple-950/35 px-3 py-1 text-xs font-semibold text-white">
          <Radio className="size-3.5 text-cyan-400" />
          <span>{totalSpeedLabel}</span>
        </div>
      </header>

      <div className="grid grid-cols-3 gap-2.5">
        <div className="rounded-xl border border-white/[0.06] bg-white/[0.03] p-3.5">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <span className="flex size-6 items-center justify-center rounded-full bg-purple-500/20 text-purple-400">
              <ArrowDownLeft className="size-3.5" />
            </span>
            <span>Download</span>
          </div>
          <div className="mt-2.5 font-mono text-base font-bold text-white">{stats.download_speed}</div>
          <div className="mt-1 text-[11px] text-zinc-500">Session: {stats.total_download ?? '0 B'}</div>
        </div>

        <div className="rounded-xl border border-white/[0.06] bg-white/[0.03] p-3.5">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <span className="flex size-6 items-center justify-center rounded-full bg-cyan-500/20 text-cyan-400">
              <ArrowUpRight className="size-3.5" />
            </span>
            <span>Upload</span>
          </div>
          <div className="mt-2.5 font-mono text-base font-bold text-white">{stats.upload_speed}</div>
          <div className="mt-1 text-[11px] text-zinc-500">Session: {stats.total_upload ?? '0 B'}</div>
        </div>

        <div className="rounded-xl border border-white/[0.06] bg-white/[0.03] p-3.5">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <span className="flex size-6 items-center justify-center rounded-full bg-violet-500/20 text-violet-400">
              <ArrowUpDown className="size-3.5" />
            </span>
            <span>Total</span>
          </div>
          <div className="mt-2.5 font-mono text-base font-bold text-cyan-400">
            {stats.total_download ?? '0 B'}
          </div>
          <div className="mt-1 text-[11px] text-zinc-500">Up: {stats.total_upload ?? '0 B'}</div>
        </div>
      </div>

      <section className="flex min-h-[180px] flex-1 flex-col rounded-xl border border-white/[0.06] bg-white/[0.03] p-4">
        <div className="mb-3 flex items-center justify-between text-xs">
          <span className="font-medium text-white">Real-Time Traffic Wave Stream</span>
          <div className="flex items-center gap-3 text-[11px] text-zinc-400">
            <span className="flex items-center gap-1.5">
              <span className="size-2 rounded-full bg-purple-500" />
              Download
            </span>
            <span className="flex items-center gap-1.5">
              <span className="size-2 rounded-full bg-cyan-400" />
              Upload
            </span>
          </div>
        </div>

        <div className="flex flex-1 items-end gap-1 pt-2">
          {statsHistory.length === 0 ? (
            <div className="flex w-full items-center justify-center self-center text-xs text-zinc-500">
              Connect to a server to stream traffic telemetry.
            </div>
          ) : (
            statsHistory.map((pt, idx) => {
              const downPct = Math.max(6, Math.round((pt.downloadBps / maxBps) * 100))
              const upPct = Math.max(6, Math.round((pt.uploadBps / maxBps) * 100))
              return (
                <div key={`${pt.timestamp}-${idx}`} className="flex h-full flex-1 items-end gap-0.5">
                  <div
                    className="w-1/2 rounded-t bg-gradient-to-t from-purple-700/40 to-purple-500 transition-all"
                    style={{ height: `${downPct}%` }}
                  />
                  <div
                    className="w-1/2 rounded-t bg-gradient-to-t from-cyan-700/40 to-cyan-400 transition-all"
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
