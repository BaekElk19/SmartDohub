import type { ReactNode } from "react"
import { AlertTriangle, CheckCircle2, CircleAlert, Info, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

type StatusTone = "success" | "warning" | "error" | "info"

const toneStyles: Record<StatusTone, string> = {
  success: "border-emerald-200 bg-emerald-50 text-emerald-950",
  warning: "border-amber-200 bg-amber-50 text-amber-950",
  error: "border-rose-200 bg-rose-50 text-rose-950",
  info: "border-sky-200 bg-sky-50 text-sky-950",
}

const toneIcons: Record<StatusTone, typeof Info> = {
  success: CheckCircle2,
  warning: AlertTriangle,
  error: CircleAlert,
  info: Info,
}

export function StatusNotice({
  message,
  tone = "info",
  title,
  action,
  onDismiss,
  className,
}: {
  message: string
  tone?: StatusTone
  title?: string
  action?: ReactNode
  onDismiss?: () => void
  className?: string
}) {
  const Icon = toneIcons[tone]

  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      aria-live={tone === "error" ? "assertive" : "polite"}
      className={cn("flex items-start gap-3 rounded-lg border px-4 py-3 text-sm", toneStyles[tone], className)}
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        {title ? <div className="font-medium">{title}</div> : null}
        <div className={cn("leading-6", title && "mt-0.5")}>{message}</div>
        {action ? <div className="mt-2">{action}</div> : null}
      </div>
      {onDismiss ? (
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="-mr-2 -mt-2 h-11 w-11 shrink-0 hover:bg-black/5"
          onClick={onDismiss}
          aria-label="关闭提示"
        >
          <X className="h-4 w-4" />
        </Button>
      ) : null}
    </div>
  )
}
