"use client"

import Link from "next/link"
import { FileText, Megaphone, ArrowRight, Scissors, CalendarClock, AudioLines } from "lucide-react"
import { BandToolsLogo } from "@/components/band-tools-logo"
import { GoogleAuth } from "@/components/google-auth"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"

const tools = [
  {
    id: "setlist-loader",
    title: "Setlist Loader",
    description:
      "Turn PDF set lists into Song Book Pro backups — match songs, map titles, and download ready-to-import sets.",
    href: "/setlist-loader",
    icon: FileText,
    accent: "from-indigo-500 to-violet-600",
    available: true,
  },
  {
    id: "flyer-forge",
    title: "Flyer Forge",
    description:
      "Your gig calendar (synced from the band's Facebook events), flyer design with your real photos and logos, set lists, and print-ready exports.",
    href: "/forge/",
    external: true,
    icon: Megaphone,
    accent: "from-amber-500 to-orange-600",
    available: true,
  },
  {
    id: "day-schedule",
    title: "Day Schedule",
    description:
      "Pick a published gig and build its departure & setup schedule — pull-out, arrival, soundcheck, dead stage and teardown.",
    href: "/flyers/logistics",
    external: true,
    icon: CalendarClock,
    accent: "from-emerald-500 to-teal-600",
    available: true,
  },
  {
    id: "show-recap",
    title: "Show Recap",
    description:
      "Upload multitrack recordings from your mixer and automatically split them into individual sets as MP3s.",
    href: "/show-recap",
    icon: Scissors,
    accent: "from-purple-500 to-pink-600",
    available: true,
  },
  {
    id: "show-analyzer",
    title: "Show Analyzer",
    description:
      "Drop each week's board mixes in Dropbox and get the set list back — titles, artists, keys and who sang lead, with trends across shows.",
    href: "/show-analyzer",
    icon: AudioLines,
    accent: "from-sky-500 to-indigo-600",
    available: true,
  },
]

export default function BandToolsHome() {
  return (
    <div className="min-h-screen bg-gradient-to-b from-indigo-50/80 via-background to-amber-50/40">
      <header className="border-b border-border/60 bg-card/80 backdrop-blur-sm">
        <div className="container mx-auto px-4 py-6">
          <BandToolsLogo size="lg" />
        </div>
      </header>

      <main className="container mx-auto px-4 py-10">
        <div className="mx-auto max-w-3xl space-y-8">
          <section className="space-y-3 text-center sm:text-left">
            <h1 className="text-3xl font-bold tracking-tight text-foreground sm:text-4xl">
              Your band&apos;s toolkit
            </h1>
            <p className="text-lg text-muted-foreground">
              Set lists, flyers, and more — built for musicians who play out.
            </p>
          </section>

          <section className="max-w-md">
            <GoogleAuth />
          </section>

          <section className="grid gap-4 sm:grid-cols-2">
            {tools.map((tool) => {
              const Icon = tool.icon
              return (
                <Card
                  key={tool.id}
                  className="group relative overflow-hidden border-border/80 transition-shadow hover:shadow-md"
                >
                  <div
                    className={`absolute inset-x-0 top-0 h-1 bg-gradient-to-r ${tool.accent}`}
                  />
                  <CardHeader className="pb-3">
                    <div
                      className={`mb-3 flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br ${tool.accent} text-white shadow-sm`}
                    >
                      <Icon className="h-5 w-5" />
                    </div>
                    <CardTitle className="text-xl">{tool.title}</CardTitle>
                    <CardDescription className="text-sm leading-relaxed">
                      {tool.description}
                    </CardDescription>
                  </CardHeader>
                  <CardContent>
                    <Button asChild className="w-full gap-2 group-hover:gap-3 transition-all">
                      {/* Other apps behind the same host need a full page load, not client-side routing */}
                      {"external" in tool && tool.external ? (
                        <a href={tool.href}>
                          Open {tool.title}
                          <ArrowRight className="h-4 w-4" />
                        </a>
                      ) : (
                        <Link href={tool.href}>
                          Open {tool.title}
                          <ArrowRight className="h-4 w-4" />
                        </Link>
                      )}
                    </Button>
                  </CardContent>
                </Card>
              )
            })}
          </section>
        </div>
      </main>

      <footer className="container mx-auto px-4 py-8 text-center text-sm text-muted-foreground">
        Band Tools
      </footer>
    </div>
  )
}
