import { useEffect, useMemo, useState } from "react"
import { AlertTriangle, Check, Clipboard, FileText, Loader2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { renderWechatMarkdown, type UnsupportedMarkdown } from "@/lib/wechat-format"

const STORAGE_KEY = "smartdohub:wechat-format:markdown"

const unsupportedLabels: Record<UnsupportedMarkdown, string> = {
  image: "图片",
  table: "表格",
}

function initialMarkdown() {
  if (typeof window === "undefined") return ""
  try {
    return window.localStorage.getItem(STORAGE_KEY) || ""
  } catch {
    return ""
  }
}

function fallbackCopy(html: string) {
  const container = document.createElement("div")
  container.contentEditable = "true"
  container.setAttribute("aria-hidden", "true")
  container.style.position = "fixed"
  container.style.left = "-9999px"
  container.style.top = "0"
  container.innerHTML = html
  document.body.appendChild(container)

  const selection = window.getSelection()
  const range = document.createRange()
  range.selectNodeContents(container)
  selection?.removeAllRanges()
  selection?.addRange(range)

  const copied = document.execCommand("copy")
  selection?.removeAllRanges()
  container.remove()
  if (!copied) throw new Error("浏览器没有完成复制")
}

async function copyRichText(html: string, text: string) {
  if (navigator.clipboard?.write && typeof ClipboardItem !== "undefined") {
    await navigator.clipboard.write([
      new ClipboardItem({
        "text/html": new Blob([html], { type: "text/html" }),
        "text/plain": new Blob([text], { type: "text/plain" }),
      }),
    ])
    return
  }
  fallbackCopy(html)
}

export function WechatFormatPage() {
  const [markdown, setMarkdown] = useState(initialMarkdown)
  const [copyState, setCopyState] = useState<"idle" | "copying" | "success" | "error">("idle")
  const [copyMessage, setCopyMessage] = useState("")
  const rendered = useMemo(() => renderWechatMarkdown(markdown), [markdown])
  const isEmpty = !markdown.trim()
  const hasUnsupported = rendered.unsupported.length > 0
  const canCopy = !isEmpty && !hasUnsupported && copyState !== "copying"

  useEffect(() => {
    const timeout = window.setTimeout(() => {
      try {
        window.localStorage.setItem(STORAGE_KEY, markdown)
      } catch {
        // Storage is optional; the editor remains usable without persistence.
      }
    }, 250)
    return () => window.clearTimeout(timeout)
  }, [markdown])

  useEffect(() => {
    if (copyState === "idle") return
    const timeout = window.setTimeout(() => {
      setCopyState("idle")
      setCopyMessage("")
    }, 3200)
    return () => window.clearTimeout(timeout)
  }, [copyState])

  async function handleCopy() {
    if (!canCopy) return
    setCopyState("copying")
    setCopyMessage("正在复制")
    try {
      await copyRichText(rendered.html, rendered.text)
      setCopyState("success")
      setCopyMessage("富文本已复制")
    } catch (error) {
      setCopyState("error")
      setCopyMessage(error instanceof Error ? error.message : "复制失败，请检查浏览器剪贴板权限")
    }
  }

  const unsupportedText = rendered.unsupported.map((item) => unsupportedLabels[item]).join("、")

  return (
    <div className="flex min-h-[720px] flex-col gap-4 xl:h-[calc(100vh-154px)] xl:min-h-[620px]">
      <div className="flex min-h-11 flex-wrap items-center justify-between gap-3">
        <div
          role={copyState === "error" ? "alert" : "status"}
          aria-live="polite"
          className={`min-h-5 text-sm ${
            copyState === "error"
              ? "text-destructive"
              : copyState === "success"
                ? "text-emerald-700"
                : "text-muted-foreground"
          }`}
        >
          {copyState === "success" ? <Check className="mr-1.5 inline h-4 w-4" aria-hidden="true" /> : null}
          {copyMessage || "内容仅保存在当前浏览器"}
        </div>
        <Button onClick={handleCopy} disabled={!canCopy} className="gap-2">
          {copyState === "copying" ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Clipboard className="h-4 w-4" aria-hidden="true" />}
          复制到公众号
        </Button>
      </div>

      <div className="grid min-h-0 flex-1 gap-4 xl:grid-cols-2">
        <section className="flex min-h-[420px] min-w-0 flex-col overflow-hidden rounded-lg border bg-background">
          <header className="flex h-12 shrink-0 items-center justify-between border-b bg-muted/25 px-4">
            <div className="flex items-center gap-2 text-sm font-medium">
              <FileText className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
              Markdown
            </div>
            <span className="text-xs tabular-nums text-muted-foreground">{markdown.length.toLocaleString("zh-CN")} 字符</span>
          </header>
          <textarea
            value={markdown}
            onChange={(event) => {
              setMarkdown(event.target.value)
              if (copyState !== "idle") {
                setCopyState("idle")
                setCopyMessage("")
              }
            }}
            aria-label="Markdown 正文"
            placeholder="粘贴 Markdown"
            spellCheck={false}
            className="min-h-0 flex-1 resize-none bg-background p-5 font-mono text-[15px] leading-7 outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
          />
        </section>

        <section className="flex min-h-[420px] min-w-0 flex-col overflow-hidden rounded-lg border bg-background">
          <header className="flex h-12 shrink-0 items-center justify-between border-b bg-muted/25 px-4">
            <div className="text-sm font-medium">公众号预览</div>
            <span className="text-xs text-muted-foreground">固定样式</span>
          </header>
          <div className="min-h-0 flex-1 overflow-auto bg-muted/30 p-3 sm:p-5">
            {hasUnsupported ? (
              <div role="alert" className="mb-4 flex items-start gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <div>
                  <div className="font-medium">当前内容暂不能复制</div>
                  <div className="mt-0.5 leading-6">首版不支持{unsupportedText}，请移除相关 Markdown 后再复制。</div>
                </div>
              </div>
            ) : null}

            {isEmpty ? (
              <div className="flex min-h-full items-center justify-center rounded-md border border-dashed bg-background px-6 py-20 text-sm text-muted-foreground">
                暂无内容
              </div>
            ) : (
              <div className="min-h-full overflow-hidden rounded-md border bg-white shadow-sm" dangerouslySetInnerHTML={{ __html: rendered.html }} />
            )}
          </div>
        </section>
      </div>
    </div>
  )
}
