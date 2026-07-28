import DOMPurify from "dompurify"
import { marked } from "marked"

export type UnsupportedMarkdown = "image" | "table"

export type WechatRenderResult = {
  html: string
  text: string
  unsupported: UnsupportedMarkdown[]
}

const ALLOWED_TAGS = [
  "h1",
  "h2",
  "h3",
  "h4",
  "p",
  "strong",
  "b",
  "em",
  "i",
  "s",
  "del",
  "a",
  "ul",
  "ol",
  "li",
  "blockquote",
  "pre",
  "code",
  "hr",
  "br",
]

const ROOT_STYLE = [
  "box-sizing:border-box",
  "max-width:677px",
  "margin:0 auto",
  "padding:24px 8px 48px",
  "background:#ffffff",
  "color:#1f2329",
  "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','Microsoft YaHei',Arial,sans-serif",
  "font-size:16px",
  "line-height:1.85",
  "letter-spacing:0",
  "word-break:break-word",
]

const TAG_STYLES: Record<string, string> = {
  h1: "margin:0 0 24px;padding:0;color:#111111;font-size:24px;line-height:1.4;font-weight:700;letter-spacing:0;text-align:left",
  h2: "margin:32px 0 16px;padding:0;color:#111111;font-size:21px;line-height:1.5;font-weight:700;letter-spacing:0;text-align:left",
  h3: "margin:28px 0 14px;padding:0;color:#202124;font-size:18px;line-height:1.55;font-weight:700;letter-spacing:0;text-align:left",
  h4: "margin:24px 0 12px;padding:0;color:#202124;font-size:16px;line-height:1.6;font-weight:700;letter-spacing:0;text-align:left",
  p: "margin:16px 0;padding:0;color:#1f2329;font-size:16px;line-height:1.85;letter-spacing:0;text-align:left",
  strong: "color:#111111;font-weight:700",
  b: "color:#111111;font-weight:700",
  em: "font-style:italic",
  i: "font-style:italic",
  s: "text-decoration:line-through",
  del: "text-decoration:line-through",
  a: "color:#576b95;text-decoration:none;word-break:break-all",
  ul: "margin:16px 0;padding:0 0 0 1.5em;color:#1f2329;font-size:16px;line-height:1.85;list-style-type:disc;list-style-position:outside",
  ol: "margin:16px 0;padding:0 0 0 1.5em;color:#1f2329;font-size:16px;line-height:1.85;list-style-type:decimal;list-style-position:outside",
  li: "display:list-item;margin:8px 0;padding:0;color:#1f2329;font-size:16px;line-height:1.75",
  blockquote: "margin:20px 0;padding:14px 16px;border:1px solid #dfe3e8;border-radius:4px;background:#f7f8fa;color:#5f6368;font-size:15px;line-height:1.8",
  pre: "box-sizing:border-box;margin:20px 0;padding:16px;border:1px solid #e2e5e9;border-radius:4px;background:#f6f7f8;color:#202124;font-family:Consolas,'SFMono-Regular',Menlo,monospace;font-size:14px;line-height:1.65;white-space:pre-wrap;word-break:break-word;overflow-wrap:anywhere",
  code: "padding:2px 5px;border-radius:3px;background:#f1f3f4;color:#c7254e;font-family:Consolas,'SFMono-Regular',Menlo,monospace;font-size:0.9em;word-break:break-word",
  hr: "box-sizing:content-box;height:1px;margin:28px 0;padding:0;border:0;background:#e5e7eb",
  br: "line-height:1.85",
}

function detectUnsupported(markdown: string, parsedHtml: string) {
  const found = new Set<UnsupportedMarkdown>()
  const tokens = marked.lexer(markdown, { gfm: true })

  marked.walkTokens(tokens, (token) => {
    if (token.type === "image") found.add("image")
    if (token.type === "table") found.add("table")
  })

  const probe = document.createElement("template")
  probe.innerHTML = parsedHtml
  if (probe.content.querySelector("img")) found.add("image")
  if (probe.content.querySelector("table")) found.add("table")

  return Array.from(found)
}

function applyInlineStyles(root: HTMLElement) {
  root.querySelectorAll<HTMLElement>("*").forEach((element) => {
    const tag = element.tagName.toLowerCase()
    const style = TAG_STYLES[tag]
    if (style) element.setAttribute("style", style)

    if (tag === "a") {
      element.setAttribute("target", "_blank")
      element.setAttribute("rel", "noopener noreferrer")
    }

    if (tag === "code" && element.parentElement?.tagName.toLowerCase() === "pre") {
      element.setAttribute(
        "style",
        "padding:0;border:0;background:transparent;color:inherit;font:inherit;white-space:inherit;word-break:inherit",
      )
    }
  })
}

export function renderWechatMarkdown(markdown: string): WechatRenderResult {
  const parsed = marked.parse(markdown, {
    async: false,
    breaks: false,
    gfm: true,
  }) as string
  const unsupported = detectUnsupported(markdown, parsed)
  const sanitized = DOMPurify.sanitize(parsed, {
    ALLOWED_TAGS,
    ALLOWED_ATTR: ["href", "title"],
    ALLOW_DATA_ATTR: false,
  })

  const section = document.createElement("section")
  section.setAttribute("style", ROOT_STYLE.join(";"))
  section.innerHTML = sanitized
  applyInlineStyles(section)

  return {
    html: section.outerHTML,
    text: section.textContent || "",
    unsupported,
  }
}
