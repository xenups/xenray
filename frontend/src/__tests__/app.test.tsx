import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { App } from '@/app/App'
import { detectWebGL2 } from '@/hooks/useWebGL2'

const mockInvoke = vi.fn()
const mockListen = vi.fn()

vi.mock('@tauri-apps/api/core', () => ({
  invoke: (...args: unknown[]) => mockInvoke(...args),
}))

vi.mock('@tauri-apps/api/event', () => ({
  listen: (...args: unknown[]) => mockListen(...args),
}))

vi.mock('@tauri-apps/plugin-notification', () => ({
  isPermissionGranted: vi.fn().mockResolvedValue(false),
  requestPermission: vi.fn().mockResolvedValue('denied'),
  sendNotification: vi.fn(),
}))

vi.mock('@tauri-apps/plugin-dialog', () => ({
  open: vi.fn().mockResolvedValue(null),
}))

vi.mock('@tauri-apps/plugin-clipboard-manager', () => ({
  writeText: vi.fn().mockResolvedValue(undefined),
}))

describe('XenRay Desktop App', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    ;(window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {}

    mockListen.mockResolvedValue(() => {})
    mockInvoke.mockImplementation(async (cmd: string, args?: { method?: string }) => {
      if (cmd === 'backend_status') return { ready: true }
      if (cmd === 'backend_call') {
        switch (args?.method) {
          case 'application.get_status':
            return {
              version: '0.4.6',
              is_admin: false,
              connection: {
                state: 'disconnected',
                is_connected: false,
                mode: 'proxy',
                core_engine: 'xray',
                tun_engine: 'xray',
                selected_profile_id: 'p1',
                selected_profile: {
                  id: 'p1',
                  name: 'Frankfurt Edge',
                  protocol: 'vless',
                  server: 'de.example.com',
                  country: 'Germany',
                  country_code: 'de',
                  city: 'Frankfurt',
                  is_chain: false,
                },
                connected_at: null,
                uptime_seconds: 0,
                step: '',
              },
            }
          case 'settings.get':
            return {
              settings: {
                proxy_port: 10808,
                http_port: 10809,
                connection_mode: 'proxy',
                theme_mode: 'dark',
                language: 'en',
                sort_mode: 'name',
                routing_country: 'ir',
                direct_country: 'ir',
                remember_close_choice: false,
                auto_reconnect_enabled: true,
                cipher_suites: 'default',
                core_engine: 'xray',
                tun_engine: 'xray',
                allow_lan: false,
                last_selected_profile_id: 'p1',
              },
            }
          case 'profiles.list':
            return {
              selected_profile_id: 'p1',
              profiles: [
                {
                  id: 'p1',
                  name: 'Frankfurt Edge',
                  protocol: 'vless',
                  server: 'de.example.com',
                  country: 'Germany',
                  country_code: 'de',
                  city: 'Frankfurt',
                  is_chain: false,
                },
                {
                  id: 'p2',
                  name: 'Tokyo Relay',
                  protocol: 'vmess',
                  server: 'jp.example.com',
                  country: 'Japan',
                  country_code: 'jp',
                  city: 'Tokyo',
                  is_chain: false,
                },
              ],
            }
          case 'subscriptions.list':
            return { subscriptions: [] }
          case 'chains.list':
            return { chains: [] }
          case 'application.get_translations':
            return { translations: {} }
          case 'dns.get':
            return { servers: ['1.1.1.1'] }
          case 'routing.get':
            return { rules: {}, toggles: { bypass_lan: true }, routing_country: 'ir', direct_country: 'ir' }
          case 'lan.get_status':
            return { enabled: false, lan_ip: '192.168.1.50', socks_port: 10808, http_port: 10809, proxy_uri: null, qr_base64: null }
          case 'sni.get_status':
            return { enabled: false, running: false, fake_sni: 'speedtest.net', connect_ip: '1.1.1.1', connect_port: 443, listen_host: '127.0.0.1', listen_port: 8443 }
          case 'logs.read':
            return { app_logs: ['[INFO] XenRay started'], core_logs: [] }
          case 'connection.connect':
            return { initiated: true }
          default:
            return {}
        }
      }
      return {}
    })
  })

  it('detects WebGL2 unavailability gracefully in jsdom', () => {
    expect(detectWebGL2()).toBe(false)
  })

  it('loads real backend state and navigates across all pages', async () => {
    render(<App />)

    await waitFor(() => {
      expect(screen.getByText('Frankfurt Edge')).toBeInTheDocument()
    })

    expect(screen.getByRole('button', { name: 'Connect' })).toBeInTheDocument()

    // Navigate to Servers and verify profiles render
    fireEvent.click(screen.getByRole('radio', { name: 'Servers' }))
    await waitFor(() => {
      expect(screen.getByText('Frankfurt Edge')).toBeInTheDocument()
      expect(screen.getByText('Tokyo Relay')).toBeInTheDocument()
    })

    // Verify Subscriptions & Chains sub-tabs inside Servers
    fireEvent.click(screen.getByRole('radio', { name: 'Subscriptions' }))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Subscriptions' })).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('radio', { name: 'Chains' }))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Chain Builder' })).toBeInTheDocument()
    })

    // Navigate to Settings and verify Routing & DNS inside Settings
    fireEvent.click(screen.getByRole('radio', { name: 'Settings' }))
    await waitFor(() => {
      expect(screen.getByText('Custom Routing Rules')).toBeInTheDocument()
      expect(screen.getByText('DNS Management')).toBeInTheDocument()
    })
    fireEvent.click(screen.getByText('Custom Routing Rules'))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Routing' })).toBeInTheDocument()
    })
    fireEvent.click(screen.getByText('Back to Settings'))
    fireEvent.click(screen.getByText('DNS Management'))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'DNS' })).toBeInTheDocument()
    })

    // Navigate to remaining sidebar pages
    fireEvent.click(screen.getByRole('radio', { name: 'Statistics' }))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'NETWORK TRAFFIC' })).toBeInTheDocument()
    })
    for (const [role, btn, heading] of [
      ['radio', 'SNI Spoof', 'SNI Spoofing'],
      ['radio', 'Logs', 'Logs'],
      ['button', 'LAN Sharing', 'LAN Sharing'],
    ] as const) {
      fireEvent.click(screen.getByRole(role, { name: btn }))
      await waitFor(() => {
        expect(screen.getByRole('heading', { name: heading })).toBeInTheDocument()
      })
    }
  })

  it('invokes backend connection.connect when Connect is clicked', async () => {
    render(<App />)
    await waitFor(() => expect(screen.getByText('Frankfurt Edge')).toBeInTheDocument())

    fireEvent.click(screen.getByRole('button', { name: 'Connect' }))
    await waitFor(() => {
      expect(mockInvoke).toHaveBeenCalledWith('backend_call', expect.objectContaining({ method: 'connection.connect' }))
    })
  })
})
