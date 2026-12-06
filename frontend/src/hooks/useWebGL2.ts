import { useEffect, useState } from 'react'

export interface GraphicsCapabilities {
  webgl2Supported: boolean
  reducedMotion: boolean
}

export function detectWebGL2(): boolean {
  if (typeof document === 'undefined') return false
  try {
    const canvas = document.createElement('canvas')
    const gl = canvas.getContext('webgl2', {
      powerPreference: 'default',
      failIfMajorPerformanceCaveat: false,
    })
    return gl !== null
  } catch {
    return false
  }
}

export function useGraphicsCapabilities(): GraphicsCapabilities {
  const [webgl2Supported] = useState<boolean>(() => detectWebGL2())
  const [reducedMotion, setReducedMotion] = useState<boolean>(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return false
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches
  })

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)')
    const onChange = (e: MediaQueryListEvent) => setReducedMotion(e.matches)
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [])

  return { webgl2Supported, reducedMotion }
}
