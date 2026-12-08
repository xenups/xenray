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

const mockReadText = vi.fn().mockResolvedValue('')

vi.mock('@tauri-apps/plugin-clipboard-manager', () => ({
  writeText: vi.fn().mockResolvedValue(undefined),
  readText: (...args: unknown[]) => mockReadText(...args),
}))

describe('XenRay Desktop App', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    if (!Element.prototype.getAnimations) {
      Element.prototype.getAnimations = () => []
    }
    if (!globalThis.CSS || typeof globalThis.CSS.supports !== 'function') {
      ;(globalThis as unknown as { CSS: { supports: () => boolean } }).CSS = { supports: () => false }
    }
    if (!globalThis.ResizeObserver) {
      globalThis.ResizeObserver = class {
        observe() {}
        unobserve() {}
        disconnect() {}
      }
    }
    if (!window.matchMedia) {
      window.matchMedia = () =>
        ({
          matches: false,
          media: '',
          onchange: null,
          addListener: () => {},
          removeListener: () => {},
          addEventListener: () => {},
          removeEventListener: () => {},
          dispatchEvent: () => false,
        }) as unknown as MediaQueryList
    }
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
                startup_enabled: false,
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
          case 'logs.clear':
            return { cleared: true }
          case 'updates.check':
            return {
              app: { has_update: false, current_version: '0.4.6', latest_version: '0.4.6', download_url: null },
              xray: { local_version: '25.1.1', latest_version: '25.1.1', has_update: false },
              singbox: { local_version: '1.11.0', latest_version: '1.11.0', has_update: false },
            }
          case 'settings.update':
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
                startup_enabled: false,
                auto_reconnect_enabled: true,
                cipher_suites: 'default',
                core_engine: 'xray',
                tun_engine: 'xray',
                allow_lan: false,
                last_selected_profile_id: 'p1',
              },
            }
          case 'profiles.inspect':
            return { profile_id: 'p1', details: { protocol: 'vless' } }
          case 'profiles.share':
            return { profile_id: 'p1', link: 'vless://11111111-1111-1111-1111-111111111111@de.example.com:443#Frankfurt%20Edge' }
          case 'routing.update':
            return { rules: { direct: ['domain:example.com'], proxy: [], block: [] }, toggles: { bypass_lan: true }, routing_country: 'ir', direct_country: 'ir' }
          case 'dns.update':
            return { servers: [{ address: '1.1.1.1', protocol: 'udp', domains: [] }] }
          case 'lan.enable':
            return { enabled: true, lan_ip: '192.168.1.50', socks_port: 10808, http_port: 10809, proxy_uri: 'socks5://192.168.1.50:10808', qr_base64: null }
          case 'sni.update':
            return { enabled: false, running: false, fake_sni: 'speedtest.net', connect_ip: '1.1.1.1', connect_port: 443, listen_host: '127.0.0.1', listen_port: 8443 }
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

    // Verify Subscriptions sub-tab inside Servers
    fireEvent.click(screen.getByRole('button', { name: 'Subscriptions' }))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Subscriptions' })).toBeInTheDocument()
    })

    // Navigate to Settings and verify Routing & DNS inside Settings
    fireEvent.click(screen.getByRole('radio', { name: 'Settings' }))
    await waitFor(() => {
      expect(screen.getByText('Custom Routing Rules')).toBeInTheDocument()
      expect(screen.getByText('DNS Management')).toBeInTheDocument()
    })
    fireEvent.click(screen.getByText('Custom Routing Rules'))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Routing Rules' })).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: 'Back to Settings' }))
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
      ['button', 'LAN Sharing', 'LAN Proxy Sharing'],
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

  it('exercises all UI controls and IPC payloads across every page', async () => {
    render(<App />)
    await waitFor(() => expect(screen.getByText('Frankfurt Edge')).toBeInTheDocument())

    // 1. Servers: search, sort, ping all, add dialog, inspect
    fireEvent.click(screen.getByRole('radio', { name: 'Servers' }))
    await waitFor(() => expect(screen.getByText('Tokyo Relay')).toBeInTheDocument())

    fireEvent.change(screen.getByPlaceholderText(/Search server/i), { target: { value: 'Tokyo' } })
    await waitFor(() => expect(screen.queryByText('Frankfurt Edge')).not.toBeInTheDocument())
    fireEvent.change(screen.getByPlaceholderText(/Search server/i), { target: { value: '' } })

    fireEvent.click(screen.getByRole('button', { name: 'Toggle sort order' }))
    fireEvent.click(screen.getByRole('button', { name: 'Ping all servers' }))
    await waitFor(() =>
      expect(mockInvoke).toHaveBeenCalledWith('backend_call', expect.objectContaining({ method: 'profiles.ping_all' })),
    )

    fireEvent.click(screen.getByRole('button', { name: 'Actions Frankfurt Edge' }))
    fireEvent.click(screen.getByRole('button', { name: 'Share Frankfurt Edge' }))
    await waitFor(() =>
      expect(mockInvoke).toHaveBeenCalledWith(
        'backend_call',
        expect.objectContaining({ method: 'profiles.share', payload: { profile_id: 'p1' } }),
      ),
    )

    // Tab 1: Share Link + Paste button
    fireEvent.click(screen.getByRole('button', { name: 'Add server' }))
    mockReadText.mockResolvedValueOnce('vless://11111111-1111-1111-1111-111111111111@1.2.3.4:443#Demo')
    fireEvent.click(screen.getByRole('button', { name: 'Paste share link' }))
    await waitFor(() =>
      expect(screen.getByPlaceholderText('vless://... or vmess://...')).toHaveValue(
        'vless://11111111-1111-1111-1111-111111111111@1.2.3.4:443#Demo',
      ),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() =>
      expect(mockInvoke).toHaveBeenCalledWith(
        'backend_call',
        expect.objectContaining({
          method: 'profiles.add',
          payload: { link: 'vless://11111111-1111-1111-1111-111111111111@1.2.3.4:443#Demo' },
        }),
      ),
    )

    // Tab 2: Subscription + Paste buttons
    fireEvent.click(screen.getByRole('button', { name: 'Add server' }))
    fireEvent.click(screen.getByRole('radio', { name: 'Subscription' }))
    mockReadText.mockResolvedValueOnce('My Sub')
    fireEvent.click(screen.getByRole('button', { name: 'Paste subscription name' }))
    mockReadText.mockResolvedValueOnce('https://example.com/sub-tab')
    fireEvent.click(screen.getByRole('button', { name: 'Paste subscription URL' }))
    await waitFor(() =>
      expect(screen.getByPlaceholderText('https://example.com/sub')).toHaveValue('https://example.com/sub-tab'),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() =>
      expect(mockInvoke).toHaveBeenCalledWith(
        'backend_call',
        expect.objectContaining({
          method: 'subscriptions.import',
          payload: { name: 'My Sub', url: 'https://example.com/sub-tab' },
        }),
      ),
    )

    // Tab 3: Raw JSON + Paste button
    fireEvent.click(screen.getByRole('button', { name: 'Add server' }))
    fireEvent.click(screen.getByRole('radio', { name: 'Raw' }))
    mockReadText.mockResolvedValueOnce('{"outbounds":[{"protocol":"freedom"}]}')
    fireEvent.click(screen.getByRole('button', { name: 'Paste raw JSON' }))
    await waitFor(() =>
      expect(screen.getByPlaceholderText('Paste raw Xray JSON config...')).toHaveValue(
        '{"outbounds":[{"protocol":"freedom"}]}',
      ),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() =>
      expect(mockInvoke).toHaveBeenCalledWith(
        'backend_call',
        expect.objectContaining({
          method: 'profiles.add',
          payload: { config: { outbounds: [{ protocol: 'freedom' }] }, name: 'Manual Config' },
        }),
      ),
    )

    // 2. Subscriptions: import
    fireEvent.click(screen.getByRole('button', { name: 'Subscriptions' }))
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Subscriptions' })).toBeInTheDocument())
    fireEvent.input(screen.getByPlaceholderText('https://example.com/sub'), {
      target: { value: 'https://example.com/list.txt' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Import' }))
    await waitFor(() =>
      expect(mockInvoke).toHaveBeenCalledWith('backend_call', expect.objectContaining({ method: 'subscriptions.import' })),
    )

    // 3. Settings: ports save, updates check, Routing & DNS
    fireEvent.click(screen.getByRole('radio', { name: 'Settings' }))
    await waitFor(() => expect(screen.getByText('SOCKS Port')).toBeInTheDocument())
    fireEvent.click(screen.getByRole('button', { name: 'Save SOCKS Port' }))
    await waitFor(() =>
      expect(mockInvoke).toHaveBeenCalledWith('backend_call', expect.objectContaining({ method: 'settings.update' })),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Check' }))
    await waitFor(() =>
      expect(mockInvoke).toHaveBeenCalledWith(
        'backend_call',
        expect.objectContaining({ method: 'updates.check', payload: { target: 'all' } }),
      ),
    )
    await waitFor(() => expect(screen.getByText('25.1.1')).toBeInTheDocument())

    // Routing
    fireEvent.click(screen.getByText('Custom Routing Rules'))
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Routing Rules' })).toBeInTheDocument())
    fireEvent.click(screen.getByRole('tab', { name: 'Direct' }))
    fireEvent.input(screen.getByPlaceholderText(/domain:example\.com/i), { target: { value: 'domain:test.org' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add' }))
    await waitFor(() =>
      expect(mockInvoke).toHaveBeenCalledWith('backend_call', expect.objectContaining({ method: 'routing.update' })),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Back to Settings' }))

    // DNS
    fireEvent.click(screen.getByText('DNS Management'))
    await waitFor(() => expect(screen.getByRole('heading', { name: 'DNS' })).toBeInTheDocument())
    fireEvent.click(screen.getByRole('button', { name: '+ Google' }))
    fireEvent.click(screen.getByRole('button', { name: 'Save DNS' }))
    await waitFor(() =>
      expect(mockInvoke).toHaveBeenCalledWith('backend_call', expect.objectContaining({ method: 'dns.update' })),
    )

    // 5. SNI, Logs, LAN
    fireEvent.click(screen.getByRole('radio', { name: 'SNI Spoof' }))
    await waitFor(() => expect(screen.getByRole('heading', { name: 'SNI Spoofing' })).toBeInTheDocument())
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() =>
      expect(mockInvoke).toHaveBeenCalledWith('backend_call', expect.objectContaining({ method: 'sni.update' })),
    )

    fireEvent.click(screen.getByRole('radio', { name: 'Logs' }))
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Logs' })).toBeInTheDocument())
    fireEvent.click(screen.getAllByRole('button', { name: 'Clear' })[0]!)
    await waitFor(() =>
      expect(mockInvoke).toHaveBeenCalledWith('backend_call', expect.objectContaining({ method: 'logs.clear' })),
    )

    fireEvent.click(screen.getByRole('button', { name: 'LAN Sharing' }))
    await waitFor(() => expect(screen.getByRole('heading', { name: 'LAN Proxy Sharing' })).toBeInTheDocument())
    await waitFor(() =>
      expect(mockInvoke).toHaveBeenCalledWith('backend_call', expect.objectContaining({ method: 'lan.get_status' })),
    )
  })
})
