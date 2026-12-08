export type ConnectionState =
  | 'disconnected'
  | 'connecting'
  | 'connected'
  | 'reconnecting'
  | 'degraded'
  | 'disconnecting'

export type ConnectionMode = 'vpn' | 'proxy'

export type PageId =
  | 'dashboard'
  | 'servers'
  | 'subscriptions'
  | 'statistics'
  | 'dns'
  | 'routing'
  | 'lan'
  | 'sni'
  | 'logs'
  | 'chains'
  | 'settings'

export interface ProfileSummary {
  id: string
  name: string
  protocol: string
  server: string
  port?: number | null
  country: string
  country_code: string
  city: string
  subscription_id?: string | null
  subscription_name?: string | null
  is_chain: boolean
  latency?: number | null
}

export interface ConnectionSnapshot {
  state: ConnectionState
  is_connected: boolean
  mode: ConnectionMode
  core_engine: string
  tun_engine: string
  selected_profile_id: string | null
  selected_profile: ProfileSummary | null
  connected_at: number | null
  uptime_seconds: number
  step: string
  event?: string
  detail?: Record<string, unknown>
}

export interface NetworkStats {
  download_speed: string
  upload_speed: string
  download_bps?: number
  upload_bps?: number
  total_bps: number
  total_download?: string
  total_upload?: string
  total_traffic?: string
  uptime_seconds?: number
}

export interface SubscriptionItem {
  id: string
  name: string
  url: string
  updated_at?: string | null
  profile_count: number
}

export interface ChainItem {
  id: string
  name: string
  profile_ids: string[]
  valid?: boolean
  error?: string
}

export interface AppSettings {
  proxy_port: number
  http_port: number
  connection_mode: ConnectionMode
  theme_mode: string
  language: string
  sort_mode: string
  routing_country: string
  direct_country: string
  remember_close_choice: boolean
  startup_enabled: boolean
  auto_reconnect_enabled: boolean
  cipher_suites: string
  core_engine: string
  tun_engine: string
  allow_lan: boolean
  last_selected_profile_id: string | null
}

export interface RoutingState {
  rules: Record<string, unknown>
  toggles: Record<string, boolean>
  routing_country: string
  direct_country: string
}

export interface LanStatus {
  enabled: boolean
  lan_ip: string | null
  socks_port: number
  http_port: number
  proxy_uri: string | null
  qr_base64: string | null
}

export interface SniStatus {
  enabled: boolean
  running: boolean
  fake_sni: string
  connect_ip: string
  connect_port: number
  listen_host: string
  listen_port: number
}

export interface BackendEvent {
  version: number
  type: 'event'
  name: string
  payload: Record<string, unknown>
}

export interface PingResultEvent {
  profile_id: string
  success: boolean
  result: string
  latency_ms: number | null
  country?: { code?: string; name?: string } | null
}
