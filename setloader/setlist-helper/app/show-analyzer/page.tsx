"use client"

import { Suspense, useCallback, useEffect, useMemo, useState } from "react"
import { useRouter, useSearchParams } from "next/navigation"
import { AlertCircle, AudioLines, FolderOpen, Loader2, RefreshCw } from "lucide-react"
import { format, formatDistanceToNow, parseISO } from "date-fns"
import { BandToolsShell } from "@/components/band-tools-shell"
import { GoogleAuth } from "@/components/google-auth"
import { AcrossShows } from "@/components/show-analyzer/across-shows"
import { ShowDetail } from "@/components/show-analyzer/show-detail"
import { StatusBadge } from "@/components/show-analyzer/status-badge"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { cn } from "@/lib/utils"
import {
  NotSignedInError,
  showAnalyzerApi,
  type AnalyzerStatus,
  type CrossShowStats,
  type ShowRecord,
  type ShowSummary,
} from "@/lib/show-analyzer"

const BUSY = new Set(["waiting", "queued", "analyzing"])

function ago(iso?: string | null) {
  return iso ? formatDistanceToNow(parseISO(iso), { addSuffix: true }) : "never"
}

function StatusStrip({ status, onCheck, checking }: { status: AnalyzerStatus; onCheck: () => void; checking: boolean }) {
  const { config, poller } = status
  const problems = [
    !config.dropbox_configured && "Dropbox is not connected yet, so new shows won't be picked up.",
    !config.gemini_configured && "No Gemini API key is set, so shows can't be analyzed.",
    !config.email_configured && "Email is not set up, so you won't get a message when a show is done.",
    config.singers.length === 0 &&
      (poller.singer_clips ?? []).length === 0 &&
      "No singer names are set, so singers will be described rather than named.",
  ].filter(Boolean) as string[]

  return (
    <Card>
      <CardContent className="flex flex-col gap-3 p-4 md:flex-row md:items-center md:justify-between">
        <div className="space-y-1 text-sm">
          <div className="flex items-center gap-2 font-medium">
            <FolderOpen className="h-4 w-4 text-muted-foreground" />
            {config.dropbox_folder ? <span className="font-mono">{config.dropbox_folder}</span> : "No Dropbox folder"}
            <span className="font-normal text-muted-foreground">· checked every {config.poll_minutes} min</span>
          </div>
          <div className="text-muted-foreground">
            {poller.running ? (
              <span className="inline-flex items-center gap-1.5 text-indigo-700">
                <Loader2 className="h-3.5 w-3.5 animate-spin" /> Checking Dropbox now…
              </span>
            ) : (
              <>Last checked {ago(poller.last_check_at)}</>
            )}
            {!poller.running && poller.next_check_at && <> · next check {ago(poller.next_check_at)}</>}
            {config.singers.length > 0 && <> · Singers: {config.singers.join(", ")}</>}
            {config.notify_email && config.email_configured && <> · Emails {config.notify_email}</>}
          </div>
          {poller.last_error && (
            <div className="flex items-start gap-1.5 text-red-700">
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {poller.last_error}
            </div>
          )}
          {problems.map((p) => (
            <div key={p} className="text-amber-700">
              {p}
            </div>
          ))}
        </div>
        <Button onClick={onCheck} disabled={checking || poller.running || !config.dropbox_configured} className="gap-2">
          <RefreshCw className={cn("h-4 w-4", (checking || poller.running) && "animate-spin")} />
          Check Dropbox now
        </Button>
      </CardContent>
    </Card>
  )
}

function ShowList({ shows, selected, onSelect }: { shows: ShowSummary[]; selected: string | null; onSelect: (id: string) => void }) {
  if (!shows.length) {
    return (
      <Card>
        <CardContent className="p-6 text-sm text-muted-foreground">
          No shows yet. Put each show&apos;s set recordings in their own folder inside the Dropbox folder, and they&apos;ll
          show up here after the next check.
        </CardContent>
      </Card>
    )
  }
  return (
    <nav className="space-y-2" aria-label="Shows">
      {shows.map((show) => (
        <button
          key={show.id}
          onClick={() => onSelect(show.id)}
          className={cn(
            "w-full rounded-lg border bg-card p-3 text-left transition-colors hover:border-indigo-300",
            selected === show.id && "border-indigo-500 ring-1 ring-indigo-500",
          )}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              {format(parseISO(show.show_date), "EEE, MMM d, yyyy")}
            </span>
            <StatusBadge status={show.status} />
          </div>
          <div className="mt-1 truncate font-medium">{show.name}</div>
          <div className="text-xs text-muted-foreground">
            {show.set_count} sets{show.song_count > 0 && ` · ${show.song_count} songs`}
          </div>
        </button>
      ))}
    </nav>
  )
}

function ShowAnalyzer() {
  const router = useRouter()
  const params = useSearchParams()
  const [status, setStatus] = useState<AnalyzerStatus | null>(null)
  const [shows, setShows] = useState<ShowSummary[]>([])
  const [detail, setDetail] = useState<ShowRecord | null>(null)
  const [stats, setStats] = useState<CrossShowStats | null>(null)
  const [signedOut, setSignedOut] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [checking, setChecking] = useState(false)
  const [reanalyzing, setReanalyzing] = useState(false)
  const [loaded, setLoaded] = useState(false)

  const selected = params.get("show") ?? shows[0]?.id ?? null
  const tab = params.get("view") === "trends" ? "trends" : "shows"

  const setQuery = useCallback(
    (changes: Record<string, string | null>) => {
      const next = new URLSearchParams(params.toString())
      for (const [k, v] of Object.entries(changes)) (v === null ? next.delete(k) : next.set(k, v))
      router.replace(`/show-analyzer${next.size ? `?${next}` : ""}`, { scroll: false })
    },
    [params, router],
  )

  const handle = useCallback((err: unknown) => {
    if (err instanceof NotSignedInError) setSignedOut(true)
    else setError(err instanceof Error ? err.message : String(err))
  }, [])

  const load = useCallback(async () => {
    try {
      const [s, list, st] = await Promise.all([showAnalyzerApi.status(), showAnalyzerApi.shows(), showAnalyzerApi.stats()])
      setStatus(s)
      setShows(list)
      setStats(st)
      setSignedOut(false)
      setError(null)
    } catch (err) {
      handle(err)
    } finally {
      setLoaded(true)
    }
  }, [handle])

  const loadDetail = useCallback(async () => {
    if (!selected) return setDetail(null)
    try {
      setDetail(await showAnalyzerApi.show(selected))
    } catch (err) {
      handle(err)
    }
  }, [selected, handle])

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => {
    loadDetail()
  }, [loadDetail])

  const busy = useMemo(
    () => Boolean(status?.poller.running) || shows.some((s) => BUSY.has(s.status)) || checking,
    [status, shows, checking],
  )

  useEffect(() => {
    if (!busy) return
    const timer = setInterval(() => {
      load()
      loadDetail()
    }, 5000)
    return () => clearInterval(timer)
  }, [busy, load, loadDetail])

  const check = async () => {
    setChecking(true)
    try {
      await showAnalyzerApi.check()
      // The check runs in the background; poll until the service reports it finished.
      setTimeout(() => setChecking(false), 8000)
      await load()
    } catch (err) {
      handle(err)
      setChecking(false)
    }
  }

  const reanalyze = async () => {
    if (!selected) return
    setReanalyzing(true)
    try {
      await showAnalyzerApi.reanalyze(selected)
      await Promise.all([load(), loadDetail()])
    } catch (err) {
      handle(err)
    } finally {
      setReanalyzing(false)
    }
  }

  return (
    <BandToolsShell showBack className="max-w-6xl space-y-6">
      <section className="flex items-center gap-3">
        <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-sky-500 to-indigo-600 text-white shadow-sm">
          <AudioLines className="h-5 w-5" />
        </div>
        <div>
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Show Analyzer</h1>
          <p className="text-muted-foreground">Set lists, keys and singers from each week&apos;s board mixes.</p>
        </div>
      </section>

      {signedOut ? (
        <div className="max-w-md space-y-3">
          <p className="text-muted-foreground">Sign in with your Band Tools account to see the analyses.</p>
          <GoogleAuth onAuthChange={(ok) => ok && load()} />
        </div>
      ) : !loaded ? (
        <p className="flex items-center gap-2 text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading…
        </p>
      ) : (
        <>
          {error && (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
          {status && <StatusStrip status={status} onCheck={check} checking={checking} />}
          <Tabs value={tab} onValueChange={(v) => setQuery({ view: v === "trends" ? "trends" : null })}>
            <TabsList>
              <TabsTrigger value="shows">Shows</TabsTrigger>
              <TabsTrigger value="trends">Across shows</TabsTrigger>
            </TabsList>
            <TabsContent value="shows" className="mt-4">
              <div className="grid gap-5 lg:grid-cols-[260px_1fr]">
                <ShowList shows={shows} selected={selected} onSelect={(id) => setQuery({ show: id })} />
                <div>{detail && <ShowDetail show={detail} onReanalyze={reanalyze} reanalyzing={reanalyzing} />}</div>
              </div>
            </TabsContent>
            <TabsContent value="trends" className="mt-4">
              {stats && <AcrossShows stats={stats} singers={status?.config.singers ?? []} />}
            </TabsContent>
          </Tabs>
        </>
      )}
    </BandToolsShell>
  )
}

export default function ShowAnalyzerPage() {
  return (
    <Suspense>
      <ShowAnalyzer />
    </Suspense>
  )
}
