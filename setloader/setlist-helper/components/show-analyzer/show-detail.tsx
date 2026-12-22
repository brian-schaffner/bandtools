"use client"

import { AlertCircle, AlertTriangle, Loader2, Mail, RefreshCw } from "lucide-react"
import { format, formatDistanceToNow, parseISO } from "date-fns"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip"
import { StatusBadge } from "@/components/show-analyzer/status-badge"
import { formatClock, singerColor, type ShowRecord, type ShowSet, type Song } from "@/lib/show-analyzer"

function SingerSplit({ show }: { show: ShowRecord }) {
  const counts = new Map<string, number>()
  for (const set of show.sets) for (const song of set.songs) counts.set(song.lead_singer, (counts.get(song.lead_singer) ?? 0) + 1)
  const total = [...counts.values()].reduce((a, b) => a + b, 0)
  if (!total) return null
  const entries = [...counts.entries()].sort((a, b) => b[1] - a[1])
  return (
    <div className="space-y-2">
      <div className="flex h-3 overflow-hidden rounded-full bg-muted">
        {entries.map(([name, n]) => (
          <div key={name} style={{ width: `${(n / total) * 100}%`, background: singerColor(name, show.singers) }} title={`${name}: ${n}`} />
        ))}
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        {entries.map(([name, n]) => (
          <span key={name} className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full" style={{ background: singerColor(name, show.singers) }} />
            {name} <span className="text-muted-foreground">{n}</span>
          </span>
        ))}
      </div>
    </div>
  )
}

function KeyCell({ song }: { song: Song }) {
  const source =
    song.key_source === "audio"
      ? "Measured from the audio"
      : song.key_source === "audio+gemini"
        ? "Notes measured from the audio; major/minor from Gemini"
        : song.key_source === "gemini"
          ? "Gemini's estimate (the audio measurement was unsure)"
          : "Not detected"
  return (
    <TooltipProvider delayDuration={150}>
      <Tooltip>
        <TooltipTrigger asChild>
          <span className="inline-flex cursor-help items-center gap-1 font-mono font-semibold">
            {song.key}
            {song.keys_agree === false && <AlertTriangle className="h-3.5 w-3.5 text-amber-500" aria-label="Sources disagree" />}
          </span>
        </TooltipTrigger>
        <TooltipContent className="max-w-xs text-xs">
          <p>{source}.</p>
          {song.audio_key && (
            <p>
              Audio: {song.audio_key} ({song.audio_key_confidence})
            </p>
          )}
          <p>Gemini: {song.gemini_key}</p>
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  )
}

function SetCard({ set, singers }: { set: ShowSet; singers: string[] }) {
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="flex flex-wrap items-baseline gap-x-3 text-lg">
          {set.label}
          <span className="text-sm font-normal text-muted-foreground">
            {formatClock(set.duration_sec)} · {set.songs.length} songs · {set.file_name}
          </span>
        </CardTitle>
        {set.summary && <CardDescription className="text-sm leading-relaxed">{set.summary}</CardDescription>}
      </CardHeader>
      <CardContent>
        {set.status === "error" && (
          <Alert variant="destructive">
            <AlertCircle className="h-4 w-4" />
            <AlertDescription>Could not analyze this set: {set.error}</AlertDescription>
          </Alert>
        )}
        {(set.status === "analyzing" || set.status === "pending") && (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            {set.status === "analyzing" ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            {set.status === "analyzing" ? "Listening to this set…" : "Waiting for the sets before it."}
          </p>
        )}
        {set.songs.length > 0 && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-8">#</TableHead>
                <TableHead>Song</TableHead>
                <TableHead className="w-16">Start</TableHead>
                <TableHead className="w-16">Length</TableHead>
                <TableHead className="w-16">Key</TableHead>
                <TableHead>Singer</TableHead>
                <TableHead className="hidden md:table-cell">Notes</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {set.songs.map((song) => (
                <TableRow key={song.position}>
                  <TableCell className="text-muted-foreground">{song.set_position}</TableCell>
                  <TableCell>
                    <div className="font-medium">
                      {song.title}
                      {song.title_confidence === "low" && (
                        <span className="ml-1.5 rounded bg-amber-100 px-1 text-[10px] font-semibold uppercase text-amber-800">unsure</span>
                      )}
                    </div>
                    <div className="text-xs text-muted-foreground">{song.artist}</div>
                  </TableCell>
                  <TableCell className="font-mono text-xs">{formatClock(song.start_sec)}</TableCell>
                  <TableCell className="font-mono text-xs">{formatClock(song.duration_sec)}</TableCell>
                  <TableCell>
                    <KeyCell song={song} />
                  </TableCell>
                  <TableCell>
                    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
                      <span className="h-2.5 w-2.5 rounded-full" style={{ background: singerColor(song.lead_singer, singers) }} />
                      {song.lead_singer}
                      {song.singer_confidence === "low" && <span className="text-muted-foreground">?</span>}
                    </span>
                  </TableCell>
                  <TableCell className="hidden text-xs text-muted-foreground md:table-cell">
                    {[song.tempo_bpm ? `~${song.tempo_bpm} bpm` : "", song.notes].filter(Boolean).join(" · ")}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  )
}

export function ShowDetail({
  show,
  onReanalyze,
  reanalyzing,
}: {
  show: ShowRecord
  onReanalyze: () => void
  reanalyzing: boolean
}) {
  const songCount = show.sets.reduce((n, s) => n + s.songs.length, 0)
  const length = show.sets.reduce((n, s) => n + (s.duration_sec ?? 0), 0)
  const busy = show.status === "analyzing" || show.status === "queued" || show.status === "waiting"
  return (
    <div className="space-y-5">
      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <CardTitle className="text-2xl">{show.name}</CardTitle>
              <StatusBadge status={show.status} />
            </div>
            <CardDescription>
              {format(parseISO(show.show_date), "EEEE, MMMM d, yyyy")} · {show.sets.length} sets · {songCount} songs
              {length > 0 && ` · ${formatClock(length)}`}
            </CardDescription>
            {show.notified_at && (
              <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <Mail className="h-3.5 w-3.5" /> Emailed {formatDistanceToNow(parseISO(show.notified_at), { addSuffix: true })}
              </p>
            )}
          </div>
          <Button variant="outline" size="sm" onClick={onReanalyze} disabled={busy || reanalyzing} className="gap-2">
            <RefreshCw className={reanalyzing ? "h-4 w-4 animate-spin" : "h-4 w-4"} />
            Re-analyze
          </Button>
        </CardHeader>
        <CardContent className="space-y-3">
          {show.status === "waiting" && (
            <p className="text-sm text-muted-foreground">
              Files are still arriving in Dropbox. Analysis starts once nothing new has landed for a while.
            </p>
          )}
          {show.error && show.status !== "waiting" && (
            <Alert variant={show.status === "error" ? "destructive" : "default"}>
              <AlertCircle className="h-4 w-4" />
              <AlertDescription>{show.error}</AlertDescription>
            </Alert>
          )}
          {show.notify_error && (
            <p className="text-xs text-amber-700">Email failed: {show.notify_error}</p>
          )}
          <SingerSplit show={show} />
        </CardContent>
      </Card>
      {show.sets.map((set) => (
        <SetCard key={set.index} set={set} singers={show.singers} />
      ))}
    </div>
  )
}
