import { AlertCircle, CheckCircle2, Clock, Hourglass, Loader2 } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"
import type { ShowStatus } from "@/lib/show-analyzer"

const STYLES: Record<ShowStatus, { label: string; className: string; icon: React.ElementType }> = {
  waiting: { label: "Uploading", className: "bg-slate-100 text-slate-700", icon: Hourglass },
  queued: { label: "Queued", className: "bg-slate-100 text-slate-700", icon: Clock },
  analyzing: { label: "Analyzing", className: "bg-indigo-100 text-indigo-700", icon: Loader2 },
  complete: { label: "Ready", className: "bg-emerald-100 text-emerald-700", icon: CheckCircle2 },
  partial: { label: "Partly ready", className: "bg-amber-100 text-amber-800", icon: AlertCircle },
  error: { label: "Failed", className: "bg-red-100 text-red-700", icon: AlertCircle },
}

export function StatusBadge({ status, className }: { status: ShowStatus; className?: string }) {
  const style = STYLES[status] ?? STYLES.queued
  const Icon = style.icon
  return (
    <Badge className={cn("border-transparent", style.className, className)}>
      <Icon className={cn(status === "analyzing" && "animate-spin")} />
      {style.label}
    </Badge>
  )
}
