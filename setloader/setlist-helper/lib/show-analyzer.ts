import { getApiAuthHeaders, getApiBaseUrl } from "@/lib/api"

export type ShowStatus = "waiting" | "queued" | "analyzing" | "complete" | "partial" | "error"
export type Confidence = "high" | "medium" | "low"

export interface Song {
  position: number
  set_position: number
  title: string
  artist: string
  title_confidence: Confidence
  start_sec: number
  end_sec: number
  duration_sec: number
  lead_singer: string
  singer_confidence: Confidence
  key: string
  key_source: "audio" | "audio+gemini" | "gemini" | "none"
  audio_key: string | null
  audio_key_confidence: Confidence | null
  gemini_key: string
  keys_agree: boolean | null
  tempo_bpm: number | null
  notes: string
}

export interface ShowSet {
  index: number
  label: string
  file_name: string
  dropbox_path: string
  size_bytes: number
  status: "pending" | "analyzing" | "complete" | "error"
  error: string | null
  duration_sec: number | null
  summary: string
  songs: Song[]
}

export interface ShowRecord {
  id: string
  name: string
  folder: string
  show_date: string
  status: ShowStatus
  error: string | null
  detected_at: string
  last_upload_at: string
  started_at: string | null
  completed_at: string | null
  notified_at: string | null
  notify_error?: string | null
  model: string | null
  singers: string[]
  sets: ShowSet[]
}

export interface ShowSummary {
  id: string
  name: string
  show_date: string
  status: ShowStatus
  error: string | null
  set_count: number
  song_count: number
  duration_sec: number
  singers: Record<string, number>
  detected_at: string
  completed_at: string | null
  notified_at: string | null
}

export interface AnalyzerStatus {
  poller: {
    running?: boolean
    last_check_at?: string
    last_check_started_at?: string
    next_check_at?: string
    last_error?: string | null
    files_seen?: number
    shows_seen?: number
    singer_clips?: string[]
  }
  config: {
    dropbox_folder: string | null
    dropbox_configured: boolean
    gemini_configured: boolean
    email_configured: boolean
    notify_email: string | null
    model: string
    singers: string[]
    poll_minutes: number
    settle_minutes: number
  }
}

export interface SongStats {
  title: string
  artist: string
  plays: number
  shows: string[]
  last_played: string
  singers: Record<string, number>
  keys: Record<string, number>
  key_varies: boolean
}

export interface CrossShowStats {
  show_count: number
  songs: SongStats[]
  singers: Record<string, number>
  keys: Record<string, number>
}

export class NotSignedInError extends Error {}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${getApiBaseUrl()}/show-analyzer${path}`, {
    ...init,
    headers: { ...getApiAuthHeaders(), ...(init?.headers ?? {}) },
    cache: "no-store",
  })
  if (res.status === 401) throw new NotSignedInError("Sign in to Band Tools first.")
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.detail || `Request failed (${res.status})`)
  }
  return res.json() as Promise<T>
}

export const showAnalyzerApi = {
  status: () => call<AnalyzerStatus>("/status"),
  shows: () => call<ShowSummary[]>("/shows"),
  show: (id: string) => call<ShowRecord>(`/shows/${encodeURIComponent(id)}`),
  stats: () => call<CrossShowStats>("/stats"),
  check: () => call<{ ok: boolean }>("/check", { method: "POST" }),
  reanalyze: (id: string) => call<{ ok: boolean }>(`/shows/${encodeURIComponent(id)}/reanalyze`, { method: "POST" }),
}

export function formatClock(seconds: number | null | undefined): string {
  if (seconds == null) return "—"
  const s = Math.round(seconds)
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = s % 60
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}` : `${m}:${String(sec).padStart(2, "0")}`
}

const SINGER_COLORS = ["#6366f1", "#f59e0b", "#10b981", "#ec4899", "#0ea5e9", "#8b5cf6", "#ef4444", "#14b8a6"]
const NEUTRAL = { Instrumental: "#94a3b8", Guest: "#64748b" } as Record<string, string>

export function singerColor(name: string, singers: string[]): string {
  if (NEUTRAL[name]) return NEUTRAL[name]
  const first = name.split(" & ")[0]
  const index = singers.findIndex((s) => s.toLowerCase() === first.toLowerCase())
  if (index >= 0) return SINGER_COLORS[index % SINGER_COLORS.length]
  let hash = 0
  for (const ch of first) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0
  return SINGER_COLORS[hash % SINGER_COLORS.length]
}
