import { useEffect, useId, useRef, useState } from 'react'
import { ArrowDownLeft, ArrowUpDown, ArrowUpRight, Radio } from 'lucide-react'
import { GlassSwap } from '@/components/liquid-glass'
import { backendCall } from '@/services/ipc'
import { useAppStore } from '@/stores/appStore'

interface Point {
  x: number
  y: number
}

function buildSmoothPath(points: Point[]): string {
  if (points.length === 0) return ''
  if (points.length === 1) return `M ${points[0].x} ${points[0].y}`
  let d = `M ${points[0].x.toFixed(1)} ${points[0].y.toFixed(1)}`
  for (let i = 0; i < points.length - 1; i++) {
    const p0 = points[Math.max(0, i - 1)]
    const p1 = points[i]
    const p2 = points[i + 1]
    const p3 = points[Math.min(points.length - 1, i + 2)]
    const cp1x = p1.x + (p2.x - p0.x) / 6
    const cp1y = p1.y + (p2.y - p0.y) / 6
    const cp2x = p2.x - (p3.x - p1.x) / 6
    const cp2y = p2.y - (p3.y - p1.y) / 6
    d += ` C ${cp1x.toFixed(1)} ${cp1y.toFixed(1)}, ${cp2x.toFixed(1)} ${cp2y.toFixed(1)}, ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`
  }
  return d
}

const W = 500
const H = 160
const PAD_Y = 16
const VISIBLE_STEPS = 28
const BUFFER_LEN = VISIBLE_STEPS + 3
const STEP_MS = 450 // slow, calm horizontal pace (~12.6s across the chart) while rendering at 60fps

export function StatisticsPage() {
  const { stats, statsHistory, t } = useAppStore()
  const uid = useId().replace(/:/g, '')

  const targetDownRef = useRef(0)
  const targetUpRef = useRef(0)
  const smoothDownRef = useRef(0)
  const smoothUpRef = useRef(0)
  const historyRef = useRef<{ d: number; u: number }[]>(
    Array.from({ length: BUFFER_LEN }, () => ({ d: 0, u: 0 })),
  )
  const progressRef = useRef(0)
  const [, setFrameTick] = useState(0)

  useEffect(() => {
    void backendCall('statistics.subscribe', { subscribed: true }).catch(() => {})
    return () => {
      void backendCall('statistics.subscribe', { subscribed: false }).catch(() => {})
    }
  }, [])

  useEffect(() => {
    const latest = statsHistory[statsHistory.length - 1]
    if (latest) {
      targetDownRef.current = latest.downloadBps
      targetUpRef.current = latest.uploadBps
    }
  }, [statsHistory])

  // 60fps sub-pixel scrolling spline at a calm horizontal pace
  useEffect(() => {
    let rafId = 0
    let lastFrame = performance.now()
    let phase = 0

    const loop = (now: number) => {
      const dtMs = Math.min(50, now - lastFrame)
      lastFrame = now
      phase += (dtMs / 1000) * 1.1

      // Smoothly ease toward latest telemetry every single frame
      smoothDownRef.current += (targetDownRef.current - smoothDownRef.current) * 0.05
      smoothUpRef.current += (targetUpRef.current - smoothUpRef.current) * 0.05

      progressRef.current += dtMs / STEP_MS
      while (progressRef.current >= 1) {
        progressRef.current -= 1
        const waveD = Math.max(0, smoothDownRef.current * (0.97 + 0.03 * Math.sin(phase)))
        const waveU = Math.max(0, smoothUpRef.current * (0.97 + 0.03 * Math.cos(phase * 1.1)))
        const buf = historyRef.current
        buf.push({ d: waveD, u: waveU })
        if (buf.length > BUFFER_LEN) buf.shift()
      }

      setFrameTick((t) => (t + 1) % 100000)
      rafId = requestAnimationFrame(loop)
    }

    rafId = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(rafId)
  }, [])

  const buf = historyRef.current
  const progress = progressRef.current
  const stepW = W / VISIBLE_STEPS
  const maxBps = Math.max(1024, ...buf.map((s) => Math.max(s.d, s.u)))
  const usableH = H - PAD_Y * 2
  const toY = (v: number) => H - PAD_Y - (v / maxBps) * usableH
  const toX = (i: number) => (i - 1 - progress) * stepW

  const dPts = buf.map((s, i) => ({ x: toX(i), y: toY(s.d) }))
  const uPts = buf.map((s, i) => ({ x: toX(i), y: toY(s.u) }))
  const downLine = buildSmoothPath(dPts)
  const upLine = buildSmoothPath(uPts)
  const firstX = dPts[0]?.x ?? 0
  const lastX = dPts[dPts.length - 1]?.x ?? W
  const downArea = `${downLine} L ${lastX.toFixed(1)} ${H} L ${firstX.toFixed(1)} ${H} Z`
  const upArea = `${upLine} L ${lastX.toFixed(1)} ${H} L ${firstX.toFixed(1)} ${H} Z`

  // Interpolated live tip at right edge x = W
  const tipDownY = toY(smoothDownRef.current)
  const tipUpY = toY(smoothUpRef.current)

  const totalSpeedLabel = stats.download_speed !== '0 B/s' ? stats.download_speed : stats.upload_speed

  return (
    <div className="flex h-full flex-col gap-3 overflow-y-auto px-5 pb-4 pt-2">
      <header className="flex items-center justify-between">
        <h1 className="text-base font-bold tracking-wide text-white">
          {t('statistics.network_traffic', 'NETWORK TRAFFIC')}
        </h1>
        <div className="flex items-center gap-2 rounded-full border border-purple-500/35 bg-purple-950/35 px-3 py-1 text-xs font-semibold text-white tabular-nums">
          <Radio className="size-3.5 text-cyan-400" />
          <span className="relative inline-flex items-center">
            <GlassSwap>{totalSpeedLabel}</GlassSwap>
          </span>
        </div>
      </header>

      <div className="grid grid-cols-3 gap-2.5">
        <div className="rounded-xl border border-white/[0.06] bg-white/[0.03] p-3">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <span className="flex size-6 items-center justify-center rounded-full bg-purple-500/20 text-purple-400">
              <ArrowDownLeft className="size-3.5" />
            </span>
            <span>{t('statistics.download', 'Download')}</span>
          </div>
          <div className="relative mt-2 font-mono text-sm font-bold text-white tabular-nums">
            <GlassSwap>{stats.download_speed}</GlassSwap>
          </div>
          <div className="mt-0.5 text-[11px] text-zinc-500 tabular-nums">
            Session: <span className="relative inline-flex"><GlassSwap>{stats.total_download ?? '0 B'}</GlassSwap></span>
          </div>
        </div>

        <div className="rounded-xl border border-white/[0.06] bg-white/[0.03] p-3">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <span className="flex size-6 items-center justify-center rounded-full bg-cyan-500/20 text-cyan-400">
              <ArrowUpRight className="size-3.5" />
            </span>
            <span>{t('statistics.upload', 'Upload')}</span>
          </div>
          <div className="relative mt-2 font-mono text-sm font-bold text-white tabular-nums">
            <GlassSwap>{stats.upload_speed}</GlassSwap>
          </div>
          <div className="mt-0.5 text-[11px] text-zinc-500 tabular-nums">
            Session: <span className="relative inline-flex"><GlassSwap>{stats.total_upload ?? '0 B'}</GlassSwap></span>
          </div>
        </div>

        <div className="rounded-xl border border-white/[0.06] bg-white/[0.03] p-3">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <span className="flex size-6 items-center justify-center rounded-full bg-violet-500/20 text-violet-400">
              <ArrowUpDown className="size-3.5" />
            </span>
            <span>{t('statistics.total', 'Total')}</span>
          </div>
          <div className="relative mt-2 font-mono text-sm font-bold text-cyan-400 tabular-nums">
            <GlassSwap>{stats.total_traffic ?? stats.total_download ?? '0 B'}</GlassSwap>
          </div>
          <div className="mt-0.5 text-[11px] text-zinc-500 tabular-nums">
            Up: <span className="relative inline-flex"><GlassSwap>{stats.total_upload ?? '0 B'}</GlassSwap></span>
          </div>
        </div>
      </div>

      {/* Glowing 60fps Sub-Pixel Scrolling Dual-Spline Area Chart */}
      <section className="relative flex min-h-[190px] flex-1 flex-col overflow-hidden rounded-xl border border-white/[0.06] bg-gradient-to-b from-white/[0.03] to-purple-950/10 p-4">
        <div className="mb-2 flex items-center justify-between text-xs">
          <span className="font-medium text-white">Real-Time Throughput</span>
          <div className="flex items-center gap-3 text-[11px] text-zinc-400">
            <span className="flex items-center gap-1.5">
              <span className="size-2 rounded-full bg-purple-400 shadow-[0_0_8px_#a855f7]" />
              Download
            </span>
            <span className="flex items-center gap-1.5">
              <span className="size-2 rounded-full bg-cyan-400 shadow-[0_0_8px_#22d3ee]" />
              Upload
            </span>
          </div>
        </div>

        <div className="relative min-h-0 flex-1 overflow-hidden">
          <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="h-full w-full">
            <defs>
              <clipPath id={`${uid}-clip`}>
                <rect x="0" y="0" width={W} height={H} />
              </clipPath>
              <linearGradient id={`${uid}-down-fill`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#a855f7" stopOpacity="0.42" />
                <stop offset="100%" stopColor="#a855f7" stopOpacity="0.0" />
              </linearGradient>
              <linearGradient id={`${uid}-up-fill`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#22d3ee" stopOpacity="0.28" />
                <stop offset="100%" stopColor="#22d3ee" stopOpacity="0.0" />
              </linearGradient>
              <filter id={`${uid}-glow`} x="-20%" y="-20%" width="140%" height="140%">
                <feGaussianBlur stdDeviation="3" result="blur" />
                <feMerge>
                  <feMergeNode in="blur" />
                  <feMergeNode in="SourceGraphic" />
                </feMerge>
              </filter>
            </defs>

            {[0.25, 0.5, 0.75].map((frac) => (
              <line
                key={frac}
                x1="0"
                y1={H * frac}
                x2={W}
                y2={H * frac}
                stroke="rgba(255,255,255,0.05)"
                strokeDasharray="4 4"
              />
            ))}

            <g clipPath={`url(#${uid}-clip)`}>
              <path d={downArea} fill={`url(#${uid}-down-fill)`} />
              <path d={upArea} fill={`url(#${uid}-up-fill)`} />

              <path
                d={downLine}
                fill="none"
                stroke="#a855f7"
                strokeWidth="2.4"
                strokeLinecap="round"
                filter={`url(#${uid}-glow)`}
              />
              <path
                d={upLine}
                fill="none"
                stroke="#22d3ee"
                strokeWidth="2"
                strokeLinecap="round"
                filter={`url(#${uid}-glow)`}
              />
            </g>

            <circle cx={W - 4} cy={tipDownY} r="3.5" fill="#e9d5ff" stroke="#a855f7" strokeWidth="2" />
            <circle cx={W - 4} cy={tipUpY} r="3" fill="#cffafe" stroke="#22d3ee" strokeWidth="2" />
          </svg>
        </div>
      </section>
    </div>
  )
}
