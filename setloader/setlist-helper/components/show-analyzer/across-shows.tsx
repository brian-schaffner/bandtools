"use client"

import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { format, parseISO } from "date-fns"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { singerColor, type CrossShowStats } from "@/lib/show-analyzer"

function Kpi({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
  return (
    <Card>
      <CardContent className="p-4">
        <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</div>
        <div className="mt-1 truncate text-2xl font-semibold">{value}</div>
        {hint && <div className="truncate text-xs text-muted-foreground">{hint}</div>}
      </CardContent>
    </Card>
  )
}

export function AcrossShows({ stats, singers }: { stats: CrossShowStats; singers: string[] }) {
  if (!stats.show_count) {
    return <p className="py-10 text-center text-muted-foreground">Cross-show trends appear once a show has been analyzed.</p>
  }
  const totalPlays = stats.songs.reduce((n, s) => n + s.plays, 0)
  const top = stats.songs[0]
  const singerData = Object.entries(stats.singers).map(([name, songs]) => ({ name, songs }))
  const keyData = Object.entries(stats.keys)
    .slice(0, 12)
    .map(([key, songs]) => ({ key, songs }))

  return (
    <div className="space-y-5">
      <div className="grid gap-3 sm:grid-cols-4">
        <Kpi label="Shows analyzed" value={stats.show_count} />
        <Kpi label="Songs played" value={totalPlays} />
        <Kpi label="Different songs" value={stats.songs.length} />
        <Kpi
          label="Most played"
          value={top && top.plays > 1 ? top.title : "—"}
          hint={top && top.plays > 1 ? `${top.plays} times` : "No repeats yet"}
        />
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">Lead vocals</CardTitle>
            <CardDescription>Songs sung by each singer across all shows</CardDescription>
          </CardHeader>
          <CardContent className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={singerData} layout="vertical" margin={{ left: 8, right: 16 }}>
                <CartesianGrid horizontal={false} strokeDasharray="3 3" />
                <XAxis type="number" allowDecimals={false} />
                <YAxis type="category" dataKey="name" width={110} tick={{ fontSize: 12 }} />
                <Tooltip />
                <Bar dataKey="songs" radius={[0, 4, 4, 0]}>
                  {singerData.map((d) => (
                    <Cell key={d.name} fill={singerColor(d.name, singers)} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">Keys</CardTitle>
            <CardDescription>How often the band plays in each key</CardDescription>
          </CardHeader>
          <CardContent className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={keyData} margin={{ right: 8 }}>
                <CartesianGrid vertical={false} strokeDasharray="3 3" />
                <XAxis dataKey="key" tick={{ fontSize: 12 }} />
                <YAxis allowDecimals={false} width={28} />
                <Tooltip />
                <Bar dataKey="songs" fill="#6366f1" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base">Repertoire</CardTitle>
          <CardDescription>Every song heard so far, most played first. An amber key means it was played in more than one key.</CardDescription>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Song</TableHead>
                <TableHead className="w-14 text-right">Plays</TableHead>
                <TableHead className="w-28">Last played</TableHead>
                <TableHead>Singers</TableHead>
                <TableHead>Keys</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {stats.songs.map((song) => (
                <TableRow key={`${song.title}|${song.artist}`}>
                  <TableCell>
                    <div className="font-medium">{song.title}</div>
                    <div className="text-xs text-muted-foreground">{song.artist}</div>
                  </TableCell>
                  <TableCell className="text-right font-semibold">{song.plays}</TableCell>
                  <TableCell className="text-sm">{format(parseISO(song.last_played), "MMM d, yyyy")}</TableCell>
                  <TableCell>
                    <div className="flex flex-wrap gap-x-3 gap-y-1 text-sm">
                      {Object.entries(song.singers).map(([name, n]) => (
                        <span key={name} className="inline-flex items-center gap-1">
                          <span className="h-2 w-2 rounded-full" style={{ background: singerColor(name, singers) }} />
                          {name}
                          {n > 1 && <span className="text-muted-foreground">×{n}</span>}
                        </span>
                      ))}
                    </div>
                  </TableCell>
                  <TableCell>
                    <span className={song.key_varies ? "font-mono font-semibold text-amber-600" : "font-mono"}>
                      {Object.keys(song.keys).join(" / ") || "?"}
                    </span>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  )
}
