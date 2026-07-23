import { useEffect, useMemo, useState } from "react"
import {
  ArrowDownToLine,
  ArrowUpDown,
  BarChart3,
  CalendarDays,
  Check,
  CheckCircle2,
  ChevronRight,
  Clock3,
  Copy,
  Cookie,
  Database,
  ExternalLink,
  FileVideo,
  Headphones,
  Link2,
  ListVideo,
  Loader2,
  Newspaper,
  Power,
  Puzzle,
  RefreshCw,
  Rss,
  Search,
  Sparkles,
  Target,
  TrendingUp,
  UserRound,
} from "lucide-react"
import { SettingsPage } from "@/pages/SettingsPage"
import { TopicsPage } from "@/pages/TopicsPage"
import { DouyinLoopPage } from "@/pages/DouyinLoopPage"
import { WechatLoopPage } from "@/pages/WechatLoopPage"
import { WechatCollectPage } from "@/pages/WechatCollectPage"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Textarea } from "@/components/ui/textarea"

type Author = {
  sec_user_id: string
  nickname?: string
  input?: string
  resolved_url?: string
  updated_at?: string
  post_count?: number
  downloaded_count?: number
  latest_post_time?: number | null
  total_like_count?: number
  total_comment_count?: number
}

type Post = {
  aweme_id: string
  url: string
  desc: string
  create_time?: number
  duration_sec?: number
  author?: { nickname?: string; uid?: string; sec_uid?: string }
  statistics?: {
    digg_count?: number
    comment_count?: number
    collect_count?: number
    share_count?: number
    play_count?: number
  }
  hashtags?: Array<{ hashtag_name?: string; hashtag_id?: string }>
  cover?: string
  downloaded?: boolean
  download_path?: string | null
  downloaded_at?: string
}

type AuthorDetail = {
  author: Author
  posts: Post[]
  run_state?: Record<string, unknown>
}

type TranscribeJob = {
  job_id?: string
  sec_user_id?: string
  aweme_id?: string
  state: "not_started" | "queued" | "transcribing" | "saving" | "completed" | "failed"
  message?: string
  error?: string
  updated_at?: string | null
  char_count?: number
  segment_count?: number
  transcript_path?: string
  transcript_json_path?: string
}

type PostDetail = {
  post: Post
  media: {
    exists: boolean
    url?: string | null
    audio_url?: string | null
    path?: string | null
    content_type?: string | null
  }
  copy: {
    text: string
    source?: string | null
    path?: string | null
  }
  transcript: {
    exists: boolean
    markdown_path: string
    json_path: string
    status_path: string
    status: TranscribeJob
    data?: Record<string, unknown> | null
  }
}

type TabValue = "douyin" | "wechat" | "topics" | "douyin-loop" | "wechat-loop" | "ai-settings"
type DouyinView = "search" | "authors" | "videos" | "detail"
type AuthorSort = "updated" | "posts" | "likes"

type CookieStatus = {
  ok: boolean
  checked_at: string
  message: string
  login_url: string
  config_path: string
  webhook_url: string
  extension_path: string
  sync_state?: {
    service: string
    source: string
    updated_at: string
    cookie_length: number
    fingerprint: string
    config_path: string
  } | null
  checks: Array<Record<string, unknown>>
}

type ExtensionSetupResult = {
  ok: boolean
  mode: "quick" | "manual"
  message: string
  extension_path: string
  edge_profile?: string
  edge_extensions_url: string
  webhook_url: string
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  })
  const data = await response.json().catch(() => ({}))
  if (!response.ok || data.error) {
    throw new Error(data.error || `HTTP ${response.status}`)
  }
  return data as T
}

function formatNumber(value?: number) {
  if (value === null || value === undefined) return "-"
  return value.toLocaleString("zh-CN")
}

function formatDate(seconds?: number) {
  if (!seconds) return "-"
  return new Date(seconds * 1000).toLocaleDateString("zh-CN")
}

function formatIsoDate(value?: string) {
  if (!value) return "-"
  return new Date(value).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  })
}

function formatMixedDate(value?: string | number | null) {
  if (!value) return "-"
  if (typeof value === "number") {
    const ms = value > 10_000_000_000 ? value : value * 1000
    return new Date(ms).toLocaleDateString("zh-CN")
  }
  const numeric = Number(value)
  if (Number.isFinite(numeric) && numeric > 0) {
    const ms = numeric > 10_000_000_000 ? numeric : numeric * 1000
    return new Date(ms).toLocaleDateString("zh-CN")
  }
  return new Date(value).toLocaleDateString("zh-CN")
}

function formatPercent(value?: number | null) {
  if (value === null || value === undefined || Number.isNaN(value)) return "-"
  return `${(value * 100).toFixed(1)}%`
}

function formatDuration(seconds?: number) {
  if (!seconds) return "-"
  const minutes = Math.floor(seconds / 60)
  const rest = Math.round(seconds % 60)
  return `${minutes}:${String(rest).padStart(2, "0")}`
}

function formatSeconds(value?: number | null) {
  if (value === null || value === undefined) return "-"
  if (value < 60) return `${value} 秒`
  return `${Math.floor(value / 60)} 分 ${Math.round(value % 60)} 秒`
}

function ratio(numerator?: number, denominator?: number) {
  if (!numerator || !denominator) return "-"
  return `${((numerator / denominator) * 100).toFixed(1)}%`
}

function isActiveTranscribe(state?: string) {
  return state === "queued" || state === "transcribing" || state === "saving"
}

function transcribeStateLabel(state?: string) {
  switch (state) {
    case "queued":
      return "排队中"
    case "transcribing":
      return "转写中"
    case "saving":
      return "保存中"
    case "completed":
      return "已完成"
    case "failed":
      return "失败"
    default:
      return "未转写"
  }
}

function tabFromHash(): TabValue {
  const value = parseHashState().tab
  if (["douyin", "wechat", "topics", "douyin-loop", "wechat-loop", "ai-settings"].includes(value)) {
    return value
  }
  return "douyin"
}

function parseHashState() {
  if (typeof window === "undefined") {
    return { tab: "douyin" as TabValue, params: new URLSearchParams() }
  }
  const raw = window.location.hash.replace(/^#/, "")
  const [path = "", query = ""] = raw.split("?")
  return { tab: path as TabValue, params: new URLSearchParams(query) }
}

function buildHash(tab: TabValue, params: URLSearchParams) {
  const query = params.toString()
  return `#${tab}${query ? `?${query}` : ""}`
}

function coerceDouyinView(value: string | null | undefined): DouyinView {
  return value === "authors" || value === "videos" || value === "detail" ? value : "search"
}

function filteredHashParamsForTab(tab: TabValue, source: URLSearchParams) {
  const next = new URLSearchParams()
  const keysByTab: Record<TabValue, string[]> = {
    douyin: ["douyinView", "author", "post"],
    wechat: [],
    topics: ["topicsTab", "topicTargetForm"],
    "douyin-loop": ["douyinLoopTab"],
    "wechat-loop": ["wechatLoopTab"],
    "ai-settings": [],
  }
  for (const key of keysByTab[tab]) {
    const value = source.get(key)
    if (value) next.set(key, value)
  }
  return next
}

export default function App() {
  const [tab, setTab] = useState<TabValue>(() => tabFromHash())
  const [douyinView, setDouyinView] = useState<DouyinView>(() => coerceDouyinView(parseHashState().params.get("douyinView")))
  const [authors, setAuthors] = useState<Author[]>([])
  const [selectedAuthorId, setSelectedAuthorId] = useState<string>(() => parseHashState().params.get("author") || "")
  const [authorQuery, setAuthorQuery] = useState("")
  const [authorSort, setAuthorSort] = useState<AuthorSort>("updated")
  const [detail, setDetail] = useState<AuthorDetail | null>(null)
  const [selectedPostId, setSelectedPostId] = useState<string>(() => parseHashState().params.get("post") || "")
  const [selectedPost, setSelectedPost] = useState<Post | null>(null)
  const [input, setInput] = useState("")
  const [limit, setLimit] = useState(30)
  const [busy, setBusy] = useState("")
  const [message, setMessage] = useState("")
  const [cookieStatus, setCookieStatus] = useState<CookieStatus | null>(null)
  const [extensionSetup, setExtensionSetup] = useState<ExtensionSetupResult | null>(null)
  const webhookUrl = cookieStatus?.webhook_url || "http://127.0.0.1:8765/api/cookie-webhook"
  const extensionPath =
    extensionSetup?.extension_path ||
    cookieStatus?.extension_path ||
    "D:\\codex\\HappyCoding\\ExpressionLab\\Douyin_TikTok_Download_API-main\\chrome-cookie-sniffer"

  const posts = detail?.posts ?? []
  const currentAuthor = detail?.author
  const downloadedCount = useMemo(() => posts.filter((post) => post.downloaded).length, [posts])
  const filteredAuthors = useMemo(() => {
    const query = authorQuery.trim().toLowerCase()
    const candidates = query
      ? authors.filter((author) =>
          [author.nickname, author.sec_user_id, author.input, author.resolved_url]
            .filter(Boolean)
            .some((value) => String(value).toLowerCase().includes(query)),
        )
      : authors

    return [...candidates].sort((left, right) => {
      if (authorSort === "posts") {
        return (right.post_count || 0) - (left.post_count || 0)
      }
      if (authorSort === "likes") {
        return (right.total_like_count || 0) - (left.total_like_count || 0)
      }
      return new Date(right.updated_at || 0).getTime() - new Date(left.updated_at || 0).getTime()
    })
  }, [authorQuery, authorSort, authors])

  async function loadAuthors() {
    const data = await api<{ authors: Author[] }>("/api/authors")
    setAuthors(data.authors ?? [])
  }

  function setSelectedPostState(post: Post | null) {
    setSelectedPost(post)
    setSelectedPostId(post?.aweme_id || "")
  }

  function updateHashState(nextTab: TabValue, update: (params: URLSearchParams) => void, mode: "push" | "replace" = "replace") {
    const current = parseHashState()
    const params = filteredHashParamsForTab(nextTab, current.params)
    update(params)
    const nextHash = buildHash(nextTab, params)
    if (typeof window === "undefined" || window.location.hash === nextHash) return
    if (mode === "push") {
      window.location.hash = nextHash.slice(1)
      return
    }
    window.history.replaceState(null, "", nextHash)
  }

  function syncDouyinHash(nextView: DouyinView, authorId?: string, postId?: string, mode: "push" | "replace" = "replace") {
    updateHashState(
      "douyin",
      (params) => {
        params.set("douyinView", nextView)
        if (authorId) {
          params.set("author", authorId)
        } else {
          params.delete("author")
        }
        if (postId) {
          params.set("post", postId)
        } else {
          params.delete("post")
        }
      },
      mode,
    )
  }

  async function selectAuthor(secUserId: string, nextView?: DouyinView, preferredPostId?: string) {
    setSelectedAuthorId(secUserId)
    const data = await api<AuthorDetail>(`/api/authors/${encodeURIComponent(secUserId)}`)
    setDetail(data)
    const nextPost = data.posts.find((item) => item.aweme_id === preferredPostId) || data.posts[0] || null
    setSelectedPostState(nextPost)
    setTab("douyin")
    const resolvedView = nextView ?? "videos"
    setDouyinView(resolvedView)
    syncDouyinHash(resolvedView, secUserId, nextPost?.aweme_id, "push")
  }

  async function collect() {
    if (!input.trim()) {
      setMessage("请粘贴博主名片分享链接、短链，或用户页 URL。")
      return
    }
    setBusy("collect")
    setMessage("")
    try {
      const data = await api<AuthorDetail & { author_dir: string }>("/api/collect", {
        method: "POST",
        body: JSON.stringify({ input, limit }),
      })
      await loadAuthors()
      setDetail(data)
      setSelectedAuthorId(data.author.sec_user_id)
      setSelectedPostState(data.posts[0] ?? null)
      setTab("douyin")
      setDouyinView("videos")
      syncDouyinHash("videos", data.author.sec_user_id, data.posts[0]?.aweme_id, "push")
      setMessage(`已保存 ${data.posts.length} 条 metadata。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function checkCookie() {
    setBusy("cookie")
    setMessage("")
    try {
      const data = await api<CookieStatus>("/api/cookie-status")
      setCookieStatus(data)
      setMessage(data.message)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function copyWebhookUrl() {
    await navigator.clipboard.writeText(webhookUrl)
    setMessage("已复制 Cookie Webhook 地址。")
  }

  async function openExtensionSetup(mode: "quick" | "manual" = "quick") {
    setBusy(mode === "quick" ? "extension" : "extension-manual")
    setMessage("")
    try {
      const result = await api<ExtensionSetupResult>("/api/open-extension-setup", {
        method: "POST",
        body: JSON.stringify({ mode }),
      })
      setExtensionSetup(result)
      await navigator.clipboard.writeText(result.extension_path).catch(() => undefined)
      setMessage(`${result.message} 扩展盽已制到剴板`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function download(post: Post) {
    if (!currentAuthor?.sec_user_id) return
    setBusy(`download:${post.aweme_id}`)
    setMessage("")
    try {
      const result = await api<{ bytes_written: number }>("/api/download", {
        method: "POST",
        body: JSON.stringify({ sec_user_id: currentAuthor.sec_user_id, aweme_id: post.aweme_id }),
      })
      setMessage(`已下?${post.aweme_id}?{formatNumber(result.bytes_written)} bytes。`)
      const data = await api<AuthorDetail>(`/api/authors/${encodeURIComponent(currentAuthor.sec_user_id)}`)
      const refreshedPost = data.posts.find((item) => item.aweme_id === post.aweme_id)
      setDetail(data)
      setSelectedAuthorId(currentAuthor.sec_user_id)
      setSelectedPostState(refreshedPost ?? { ...post, downloaded: true })
      setTab("douyin")
      setDouyinView("detail")
      syncDouyinHash("detail", currentAuthor.sec_user_id, post.aweme_id)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  useEffect(() => {
    loadAuthors().catch((error) => setMessage(error instanceof Error ? error.message : String(error)))
  }, [])

  useEffect(() => {
    const onHashChange = () => {
      const { params } = parseHashState()
      setTab(tabFromHash())
      setDouyinView(coerceDouyinView(params.get("douyinView")))
      setSelectedAuthorId(params.get("author") || "")
      setSelectedPostId(params.get("post") || "")
    }
    window.addEventListener("hashchange", onHashChange)
    return () => window.removeEventListener("hashchange", onHashChange)
  }, [])

  useEffect(() => {
    const { tab: hashTab, params } = parseHashState()
    if (hashTab !== "douyin") return
    const authorFromHash = params.get("author") || ""
    const postFromHash = params.get("post") || ""
    const nextView = coerceDouyinView(params.get("douyinView"))
    if (nextView !== douyinView) {
      setDouyinView(nextView)
    }
    if (!authorFromHash) return

    let cancelled = false
    const restore = async () => {
      if (!detail || detail.author.sec_user_id !== authorFromHash) {
        try {
          const data = await api<AuthorDetail>(`/api/authors/${encodeURIComponent(authorFromHash)}`)
          if (cancelled) return
          setDetail(data)
          setSelectedAuthorId(authorFromHash)
          const matchedPost = data.posts.find((item) => item.aweme_id === postFromHash) || data.posts[0] || null
          setSelectedPostState(matchedPost)
          return
        } catch (error) {
          if (!cancelled) {
            setMessage(error instanceof Error ? error.message : String(error))
          }
          return
        }
      }
      if (postFromHash && detail.posts.length && selectedPost?.aweme_id !== postFromHash) {
        const matchedPost = detail.posts.find((item) => item.aweme_id === postFromHash) || detail.posts[0] || null
        setSelectedPostState(matchedPost)
      }
    }

    restore().catch((error) => {
      if (!cancelled) {
        setMessage(error instanceof Error ? error.message : String(error))
      }
    })
    return () => {
      cancelled = true
    }
  }, [tab, detail, douyinView, selectedPost?.aweme_id])

  function setAppTab(value: TabValue) {
    setTab(value)
    updateHashState(value, () => undefined, "push")
  }

  return (
    <div className="min-h-screen bg-background text-foreground">
      <div className="border-b bg-card">
        <div className="mx-auto flex max-w-[1500px] items-center justify-between px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-md border bg-background">
              <Database className="h-4 w-4" />
            </div>
            <div>
              <h1 className="text-lg font-semibold tracking-normal">SmartDohub</h1>
              <p className="text-xs text-muted-foreground">抖音 / 公众号采集 {"->"} 统一选题池 {"->"} 双闭环工作台</p>
            </div>
          </div>
          <Button variant="outline" size="sm" onClick={() => loadAuthors()} className="gap-2">
            <RefreshCw className="h-3.5 w-3.5" />
            刷新
          </Button>
        </div>
      </div>

      <main className="mx-auto max-w-[1500px] px-6 py-5">
        <Tabs value={tab} onValueChange={(value) => setAppTab(value as TabValue)} className="space-y-5">
          <div className="grid gap-2">
            <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-muted-foreground">
              <span>主流程：采集 {"->"} 统一选题池 {"->"} 对应闭环页</span>
              <span>全局：AI设置</span>
            </div>
            <TabsList className="flex h-auto w-full flex-wrap items-center justify-between gap-3 bg-transparent p-0">
              <div className="flex flex-1 flex-wrap gap-2">
                <TabsTrigger value="douyin" className="gap-2">
                  <Search className="h-3.5 w-3.5" />
                  抖音
                </TabsTrigger>
                <TabsTrigger value="wechat" className="gap-2">
                  <Newspaper className="h-3.5 w-3.5" />
                  微信公众号
                </TabsTrigger>
                <TabsTrigger value="topics" className="gap-2">
                  <Target className="h-3.5 w-3.5" />
                  统一选题池
                </TabsTrigger>
                <TabsTrigger value="douyin-loop" className="gap-2">
                  <BarChart3 className="h-3.5 w-3.5" />
                  抖音闭环工作台
                </TabsTrigger>
                <TabsTrigger value="wechat-loop" className="gap-2">
                  <Newspaper className="h-3.5 w-3.5" />
                  微信闭环工作台
                </TabsTrigger>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <TabsTrigger value="ai-settings" className="gap-2">
                  <Sparkles className="h-3.5 w-3.5" />
                  AI设置
                </TabsTrigger>
              </div>
            </TabsList>
          </div>

          {message ? (
            <div className="rounded-md border bg-card px-4 py-3 text-sm text-muted-foreground">{message}</div>
          ) : null}

          <TabsContent value="douyin">
            <div className="grid gap-5">
              <Tabs
                value={douyinView}
                onValueChange={(value) => {
                  const nextView = value as DouyinView
                  setDouyinView(nextView)
                  syncDouyinHash(nextView, selectedAuthorId, selectedPostId)
                }}
                className="space-y-5"
              >
                <Card>
                  <CardHeader className="gap-4">
                    <div className="flex flex-col gap-3 xl:flex-row xl:items-start xl:justify-between">
                      <div>
                        <CardTitle>抖音素材工作台</CardTitle>
                        <CardDescription>采集前置条件、作者列表、视频详情和转写沉淀都在这个入口内完成。</CardDescription>
                      </div>
                      <TabsList className="grid w-full grid-cols-2 md:w-auto md:grid-cols-4">
                        <TabsTrigger value="search" className="gap-2">
                          <Search className="h-3.5 w-3.5" />
                          采集
                        </TabsTrigger>
                        <TabsTrigger value="authors" className="gap-2">
                          <UserRound className="h-3.5 w-3.5" />
                          本地博主
                        </TabsTrigger>
                        <TabsTrigger value="videos" className="gap-2">
                          <ListVideo className="h-3.5 w-3.5" />
                          视列表
                        </TabsTrigger>
                        <TabsTrigger value="detail" className="gap-2">
                          <FileVideo className="h-3.5 w-3.5" />
                          视详情
                        </TabsTrigger>
                      </TabsList>
                    </div>
                  </CardHeader>
                </Card>

              <TabsContent value="search" className="mt-0">
                <div className="grid gap-5 lg:grid-cols-[minmax(420px,560px)_1fr]">
                  <div className="grid gap-5">
                    <Card>
                      <CardHeader>
                        <CardTitle>抖音采集前置条件</CardTitle>
                          <CardDescription>抖音 Cookie / 扩展 / 同步状态属于抖音采集的一部分，因此直接放在采集页内。</CardDescription>
                      </CardHeader>
                      <CardContent className="grid gap-5 xl:grid-cols-2">
                        <Card className="border-dashed">
                          <CardHeader className="flex-row items-start justify-between gap-4">
                            <div>
                              <CardTitle>Cookie 状态</CardTitle>
                              <CardDescription>检查当前抖音 Cookie 是否能拉取博主作品列表。</CardDescription>
                            </div>
                            <Badge variant={cookieStatus?.ok ? "secondary" : "outline"}>
                              {cookieStatus ? (cookieStatus.ok ? "正常" : "待处理") : "未知"}
                            </Badge>
                          </CardHeader>
                          <CardContent className="space-y-4">
                            <Button variant="outline" onClick={checkCookie} disabled={busy === "cookie"} className="gap-2">
                              {busy === "cookie" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Cookie className="h-4 w-4" />}
                              检查 Cookie
                            </Button>
                            {cookieStatus ? (
                              <div className="space-y-3 rounded-md border bg-background p-3 text-sm">
                                <div className={cookieStatus.ok ? "text-emerald-700" : "text-amber-700"}>{cookieStatus.message}</div>
                                <div className="grid gap-2">
                                  {cookieStatus.checks.map((check, index) => (
                                    <div key={index} className="flex items-center justify-between gap-3 text-xs">
                                      <span className="font-medium">{String(check.name)}</span>
                                      <span className={check.ok ? "text-emerald-700" : "text-amber-700"}>{check.ok ? "OK" : "FAILED"}</span>
                                    </div>
                                  ))}
                                </div>
                                <div className="space-y-2 text-xs text-muted-foreground">
                                  {cookieStatus.sync_state ? (
                                    <div>
                                      最近同步：{new Date(cookieStatus.sync_state.updated_at).toLocaleString("zh-CN")}，来源：{cookieStatus.sync_state.source}，指纹：{cookieStatus.sync_state.fingerprint}
                                    </div>
                                  ) : (
                                      <div>尚未收到浏览器扩展同步。</div>
                                  )}
                                  <div className="break-all">Cookie 配置文件：{cookieStatus.config_path}</div>
                                </div>
                              </div>
                            ) : null}
                          </CardContent>
                        </Card>

                        <Card className="border-dashed">
                          <CardHeader>
                            <CardTitle>同步 Cookie</CardTitle>
                            <CardDescription>扩展与同步配置和抖音采集强相关，因此不再放在全局设置里。</CardDescription>
                          </CardHeader>
                          <CardContent className="space-y-4">
                            <Button onClick={() => openExtensionSetup("quick")} disabled={busy === "extension"} className="w-full gap-2">
                              {busy === "extension" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Puzzle className="h-4 w-4" />}
                              打开已加载插件的 Edge
                            </Button>
                            <Button
                              variant="outline"
                              onClick={() => openExtensionSetup("manual")}
                              disabled={busy === "extension-manual"}
                              className="w-full gap-2"
                            >
                              {busy === "extension-manual" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ExternalLink className="h-4 w-4" />}
                              手动安装到当前 Edge
                            </Button>
                            <div className="grid gap-3 rounded-md border bg-background p-3 text-sm">
                              <div className="grid gap-1">
                                <div className="text-xs font-medium text-muted-foreground">扩展盽</div>
                                <div className="break-all font-mono text-xs">{extensionPath}</div>
                              </div>
                              {extensionSetup?.edge_profile ? (
                                <div className="grid gap-1">
                                  <div className="text-xs font-medium text-muted-foreground">独立 Edge 配置路径</div>
                                  <div className="break-all font-mono text-xs">{extensionSetup.edge_profile}</div>
                                </div>
                              ) : null}
                              <div className="grid gap-1">
                                <div className="text-xs font-medium text-muted-foreground">Webhook 地址</div>
                                <div className="flex gap-2">
                                  <Input readOnly value={webhookUrl} className="font-mono text-xs" />
                                  <Button variant="outline" size="icon" onClick={copyWebhookUrl} aria-label="复制 Webhook 地址">
                                    <Copy className="h-4 w-4" />
                                  </Button>
                                </div>
                              </div>
                            </div>
                            <div className="grid gap-2 text-sm text-muted-foreground">
                              <div>1. 在这个采集页内完成抖音登录前置准备。</div>
                              <div>2. 登录或刷新抖音后，扩展会把 Cookie 回写到当前 Webhook。</div>
                              <div>3. 采集失败时优先回这里查状态，而不是去别的一级页。</div>
                            </div>
                          </CardContent>
                        </Card>
                      </CardContent>
                    </Card>

                    <Card>
                      <CardHeader>
                        <CardTitle>采集近公视 Metadata</CardTitle>
                        <CardDescription>粘贴博主名片分享口令、短链，或用户主页 URL。默认只采集 metadata，作品页必须对当前抖音 Cookie 可见。</CardDescription>
                      </CardHeader>
                      <CardContent className="space-y-4">
                        <Textarea
                          value={input}
                          onChange={(event) => setInput(event.target.value)}
                          placeholder="长按复制此条消息，打开抖音搜索，查看 TA 的更多作品。https://v.douyin.com/..."
                        />
                        <div className="grid gap-3 sm:grid-cols-[140px_1fr]">
                          <Input
                            type="number"
                            min={1}
                            max={100}
                            value={limit}
                            onChange={(event) => setLimit(Number(event.target.value))}
                          />
                          <Button onClick={collect} disabled={busy === "collect"} className="gap-2">
                            {busy === "collect" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
                            拉取 Metadata
                          </Button>
                        </div>
                      </CardContent>
                    </Card>
                  </div>

                  <div className="grid gap-5">
                    <div className="grid gap-5 md:grid-cols-3">
                      <MetricCard label="本地博主" value={authors.length} icon={<UserRound className="h-4 w-4" />} />
                      <MetricCard label="当前视频" value={posts.length} icon={<ListVideo className="h-4 w-4" />} />
                      <MetricCard label="已下载" value={downloadedCount} icon={<ArrowDownToLine className="h-4 w-4" />} />
                    </div>
                    <Card>
                      <CardHeader>
                        <CardTitle>抖音素材流程</CardTitle>
                        <CardDescription>使用当前 Cookie 的公开内容；先拉 metadata，再逐条筛选、下载、转写，最后进入统一选题池。</CardDescription>
                      </CardHeader>
                      <CardContent className="grid gap-3 md:grid-cols-4">
                        <WorkflowMiniStep index="1" title="拉博主" detail="保存作品列表" />
                        <WorkflowMiniStep index="2" title="挑视频" detail="按数据筛兴趣" />
                        <WorkflowMiniStep index="3" title="下载转写" detail="只搬选中条目" />
                        <WorkflowMiniStep index="4" title="进统一选题池" detail="等待生成目标稿" />
                      </CardContent>
                    </Card>
                  </div>
                </div>
              </TabsContent>

              <TabsContent value="authors" className="mt-0">
                <Card>
              <CardHeader className="gap-4">
                <div className="flex flex-col gap-3 xl:flex-row xl:items-start xl:justify-between">
                  <div>
                    <CardTitle>本地博主列表</CardTitle>
                    <CardDescription>这些博主已在本地保存 metadata，可进入视频列表继续筛选和下载。</CardDescription>
                  </div>
                  <div className="grid gap-2 sm:grid-cols-[minmax(240px,320px)_auto]">
                    <div className="relative">
                      <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
                      <Input
                        value={authorQuery}
                        onChange={(event) => setAuthorQuery(event.target.value)}
                        placeholder="搜索昵称、sec_user_id 或来源链接"
                        className="pl-9"
                      />
                    </div>
                    <div className="flex rounded-md border bg-background p-1">
                      <SortButton active={authorSort === "updated"} onClick={() => setAuthorSort("updated")}>
                        更新时间
                      </SortButton>
                      <SortButton active={authorSort === "posts"} onClick={() => setAuthorSort("posts")}>
                        作品
                      </SortButton>
                      <SortButton active={authorSort === "likes"} onClick={() => setAuthorSort("likes")}>
                        点赞
                      </SortButton>
                    </div>
                  </div>
                </div>
                {authors.length ? (
                  <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                    <AuthorSummary label="博主" value={authors.length} />
                    <AuthorSummary label="本地作品" value={authors.reduce((total, author) => total + (author.post_count || 0), 0)} />
                    <AuthorSummary label="已下载" value={authors.reduce((total, author) => total + (author.downloaded_count || 0), 0)} />
                    <AuthorSummary label="点赞" value={authors.reduce((total, author) => total + (author.total_like_count || 0), 0)} />
                  </div>
                ) : null}
              </CardHeader>
              <CardContent>
                {authors.length ? (
                  filteredAuthors.length ? (
                    <div className="grid gap-3">
                      {filteredAuthors.map((author) => (
                        <div
                        key={author.sec_user_id}
                          className={`group rounded-md border bg-background p-4 transition-colors hover:bg-muted/40 ${
                            selectedAuthorId === author.sec_user_id ? "border-primary bg-muted/40" : ""
                          }`}
                      >
                          <div className="grid gap-4 xl:grid-cols-[minmax(260px,1.25fr)_1fr_auto] xl:items-center">
                            <button
                              type="button"
                              onClick={() => selectAuthor(author.sec_user_id)}
                              className="min-w-0 text-left"
                            >
                              <div className="flex min-w-0 items-center gap-3">
                                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md border bg-card text-sm font-semibold">
                                  {(author.nickname || "?")[0]}
                                </div>
                                <div className="min-w-0">
                                  <div className="truncate font-medium">{author.nickname || "未命名博主"}</div>
                                  <div className="mt-1 truncate font-mono text-xs text-muted-foreground">{author.sec_user_id}</div>
                                </div>
                              </div>
                            </button>
                            <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
                              <AuthorStat icon={<ListVideo className="h-3.5 w-3.5" />} label="作品" value={author.post_count || 0} />
                              <AuthorStat icon={<ArrowDownToLine className="h-3.5 w-3.5" />} label="下载" value={author.downloaded_count || 0} />
                              <AuthorStat icon={<TrendingUp className="h-3.5 w-3.5" />} label="点赞" value={author.total_like_count || 0} />
                              <AuthorStat icon={<CalendarDays className="h-3.5 w-3.5" />} label="最新" value={formatDate(author.latest_post_time || undefined)} />
                            </div>
                            <div className="flex flex-wrap items-center gap-2 xl:justify-end">
                              <Badge variant="outline" className="gap-1.5">
                                <Clock3 className="h-3 w-3" />
                                {formatIsoDate(author.updated_at)}
                              </Badge>
                              {author.resolved_url ? (
                                <Button asChild variant="outline" size="sm" className="gap-2">
                                  <a href={author.resolved_url} target="_blank" rel="noreferrer" aria-label={`打开 ${author.nickname || "博主"} 来源链接`}>
                                    <ExternalLink className="h-3.5 w-3.5" />
                                    来源
                                  </a>
                                </Button>
                              ) : null}
                              <Button size="sm" onClick={() => selectAuthor(author.sec_user_id)} className="gap-2">
                                进入
                                <ChevronRight className="h-3.5 w-3.5" />
                              </Button>
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <EmptyState title="没有匹配的博主" description="换昵称、sec_user_id 或来源链接关键词再试。" />
                  )
                ) : (
                  <EmptyState title="暂无本地博主" description="先在首页粘贴名片分享链接拉取 metadata。" />
                )}
              </CardContent>
                </Card>
              </TabsContent>

              <TabsContent value="videos" className="mt-0">
                <Card>
              <CardHeader className="flex-row items-start justify-between gap-4">
                <div>
                  <CardTitle>{currentAuthor?.nickname || "单博主视频列表"}</CardTitle>
                  <CardDescription>{currentAuthor ? `${posts.length} 条本地 metadata` : "先从博主列表选择一个博主。"}</CardDescription>
                </div>
                {currentAuthor ? <Badge variant="outline">{currentAuthor.sec_user_id}</Badge> : null}
              </CardHeader>
              <CardContent>
                {posts.length ? (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead className="w-[44%]">视频</TableHead>
                        <TableHead>日期</TableHead>
                        <TableHead>赞</TableHead>
                        <TableHead>评</TableHead>
                        <TableHead>藏</TableHead>
                        <TableHead>转</TableHead>
                        <TableHead className="text-right">操作</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {posts.map((post) => (
                        <TableRow
                          key={post.aweme_id}
                          className={selectedPost?.aweme_id === post.aweme_id ? "bg-muted/60" : ""}
                        >
                          <TableCell>
                            <button
                              className="line-clamp-2 text-left font-medium hover:underline"
                              onClick={() => {
                                setSelectedPostState(post)
                                setDouyinView("detail")
                                syncDouyinHash("detail", currentAuthor?.sec_user_id || selectedAuthorId, post.aweme_id)
                              }}
                            >
                              {post.desc || post.aweme_id}
                            </button>
                            <div className="mt-1 text-xs text-muted-foreground">{post.aweme_id}</div>
                          </TableCell>
                          <TableCell>{formatDate(post.create_time)}</TableCell>
                          <TableCell>{formatNumber(post.statistics?.digg_count)}</TableCell>
                          <TableCell>{formatNumber(post.statistics?.comment_count)}</TableCell>
                          <TableCell>{formatNumber(post.statistics?.collect_count)}</TableCell>
                          <TableCell>{formatNumber(post.statistics?.share_count)}</TableCell>
                          <TableCell className="text-right">
                            <Button
                              variant={post.downloaded ? "secondary" : "outline"}
                              size="sm"
                              className="gap-2"
                              disabled={post.downloaded || busy === `download:${post.aweme_id}`}
                              onClick={() => download(post)}
                            >
                              {busy === `download:${post.aweme_id}` ? (
                                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                              ) : post.downloaded ? (
                                <Check className="h-3.5 w-3.5" />
                              ) : (
                                <ArrowDownToLine className="h-3.5 w-3.5" />
                              )}
                              {post.downloaded ? "已下载" : "下载"}
                            </Button>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                ) : (
                  <EmptyState title="暂无视频列表" description="从首页采集博主，或从博主列表选择已有数据。" />
                )}
              </CardContent>
                </Card>
              </TabsContent>

              <TabsContent value="detail" className="mt-0">
                {selectedPost ? (
                  <VideoDetail
                    post={selectedPost}
                    authorId={currentAuthor?.sec_user_id || selectedAuthorId}
                    onDownload={() => download(selectedPost)}
                    busy={busy === `download:${selectedPost.aweme_id}`}
                  />
                ) : (
                  <EmptyState title="未选择视频" description="在视频列表里点击视频标题查看详情。" />
                )}
              </TabsContent>
              </Tabs>
            </div>
          </TabsContent>

          <TabsContent value="topics">
            <TopicsPage />
          </TabsContent>

          <TabsContent value="douyin-loop">
            <DouyinLoopPage />
          </TabsContent>

          <TabsContent value="wechat-loop">
            <WechatLoopPage />
          </TabsContent>

          <TabsContent value="wechat">
            <WechatCollectPage />
          </TabsContent>

          <TabsContent value="ai-settings">
            <SettingsPage />
          </TabsContent>
        </Tabs>
      </main>
    </div>
  )
}

function MetricCard({ label, value, icon }: { label: string; value: number; icon: React.ReactNode }) {
  return (
    <Card>
      <CardContent className="flex items-center justify-between p-5">
        <div>
          <div className="text-sm text-muted-foreground">{label}</div>
          <div className="mt-1 text-2xl font-semibold">{formatNumber(value)}</div>
        </div>
        <div className="flex h-9 w-9 items-center justify-center rounded-md border bg-background text-muted-foreground">{icon}</div>
      </CardContent>
    </Card>
  )
}

function SortButton({
  active,
  onClick,
  children,
}: {
  active: boolean
  onClick: () => void
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`inline-flex h-8 items-center gap-1.5 rounded-sm px-3 text-xs font-medium transition-colors ${
        active ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground"
      }`}
    >
      <ArrowUpDown className="h-3 w-3" />
      {children}
    </button>
  )
}

function AuthorSummary({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-md border bg-background px-3 py-2">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="mt-1 text-lg font-semibold">{formatNumber(value)}</div>
    </div>
  )
}

function AuthorStat({ icon, label, value }: { icon: React.ReactNode; label: string; value: React.ReactNode }) {
  return (
    <div className="min-w-0 rounded-md border bg-card px-3 py-2">
      <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
        {icon}
        {label}
      </div>
      <div className="mt-1 truncate font-medium">{typeof value === "number" ? formatNumber(value) : value}</div>
    </div>
  )
}

function WorkflowMiniStep({ index, title, detail }: { index: string; title: string; detail: string }) {
  return (
    <div className="rounded-md border bg-background p-3">
      <div className="flex items-center gap-2">
        <span className="flex h-7 w-7 items-center justify-center rounded-md bg-primary text-xs font-semibold text-primary-foreground">
          {index}
        </span>
        <span className="font-medium">{title}</span>
      </div>
      <div className="mt-2 text-sm text-muted-foreground">{detail}</div>
    </div>
  )
}

function EmptyState({ title, description }: { title: string; description: string }) {
  return (
    <div className="flex min-h-[240px] flex-col items-center justify-center rounded-lg border border-dashed bg-muted/20 p-8 text-center">
      <div className="text-sm font-medium">{title}</div>
      <div className="mt-1 max-w-md text-sm text-muted-foreground">{description}</div>
    </div>
  )
}

function VideoDetail({
  post,
  authorId,
  onDownload,
  busy,
}: {
  post: Post
  authorId?: string
  onDownload: () => void
  busy: boolean
}) {
  const [detail, setDetail] = useState<PostDetail | null>(null)
  const [detailError, setDetailError] = useState("")
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [copied, setCopied] = useState(false)
  const [transcribeJob, setTranscribeJob] = useState<TranscribeJob | null>(null)
  const [startingTranscribe, setStartingTranscribe] = useState(false)
  const [movingToLab, setMovingToLab] = useState("")
  const [labMessage, setLabMessage] = useState("")
  const stats = post.statistics || {}
  const copyText = detail?.copy.text || ""
  const mediaUrl = detail?.media.url || null
  const audioUrl = detail?.media.audio_url || null
  const transcriptStatus = transcribeJob || detail?.transcript.status
  const transcribing = isActiveTranscribe(transcriptStatus?.state)
  const hasTranscript = Boolean(detail?.transcript.exists && copyText)
  const canTranscribe = Boolean(authorId && detail?.media.exists && !transcribing && !startingTranscribe)

  async function loadPostDetail(cancelled?: () => boolean) {
    if (!authorId || !post.aweme_id) {
      setDetail(null)
      return
    }
    setLoadingDetail(true)
    setDetailError("")
    setCopied(false)
    try {
      const data = await api<PostDetail>(`/api/authors/${encodeURIComponent(authorId)}/posts/${encodeURIComponent(post.aweme_id)}`)
      if (cancelled?.()) return
      setDetail(data)
      setTranscribeJob(isActiveTranscribe(data.transcript.status?.state) ? data.transcript.status : null)
    } catch (error) {
      if (cancelled?.()) return
      setDetail(null)
      setDetailError(error instanceof Error ? error.message : String(error))
    } finally {
      if (!cancelled?.()) setLoadingDetail(false)
    }
  }

  useEffect(() => {
    let cancelled = false
    setTranscribeJob(null)
    loadPostDetail(() => cancelled)
    return () => {
      cancelled = true
    }
  }, [authorId, post.aweme_id])

  useEffect(() => {
    const jobId = transcriptStatus?.job_id
    if (!jobId || !isActiveTranscribe(transcriptStatus?.state)) return

    let cancelled = false
    const poll = async () => {
      try {
        const job = await api<TranscribeJob>(`/api/transcribe/${encodeURIComponent(jobId)}`)
        if (cancelled) return
        setTranscribeJob(job)
        if (!isActiveTranscribe(job.state)) {
          await loadPostDetail(() => cancelled)
        }
      } catch (error) {
        if (!cancelled) {
          setTranscribeJob({
            job_id: jobId,
            state: "failed",
            message: "转写状态查询失败。",
            error: error instanceof Error ? error.message : String(error),
          })
        }
      }
    }
    const interval = window.setInterval(poll, 2000)
    poll()
    return () => {
      cancelled = true
      window.clearInterval(interval)
    }
  }, [transcriptStatus?.job_id, transcriptStatus?.state, authorId, post.aweme_id])

  async function copyPostText() {
    if (!copyText) return
    await navigator.clipboard.writeText(copyText)
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1400)
  }

  async function startTranscribe(overwrite = false) {
    if (!authorId || !post.aweme_id || !canTranscribe) return
    setStartingTranscribe(true)
    setDetailError("")
    try {
      const job = await api<TranscribeJob>("/api/transcribe", {
        method: "POST",
        body: JSON.stringify({
          sec_user_id: authorId,
          aweme_id: post.aweme_id,
          overwrite,
        }),
      })
      setTranscribeJob(job)
    } catch (error) {
      setTranscribeJob({
        state: "failed",
        message: "转写任务启动失败。",
        error: error instanceof Error ? error.message : String(error),
      })
    } finally {
      setStartingTranscribe(false)
    }
  }

  async function moveToLab(target: "candidate") {
    if (!authorId || !post.aweme_id) return
    setMovingToLab(target)
    setLabMessage("")
    try {
      const result = await api<{ path?: string; material?: { has_transcript?: boolean } }>(
        `/api/authors/${encodeURIComponent(authorId)}/posts/${encodeURIComponent(post.aweme_id)}/${target}`,
        { method: "POST", body: JSON.stringify({}) },
      )
      const targetName = "统一选题池"
      const suffix = result.material?.has_transcript ? "，已包含口播转写。" : "，当前只包含 metadata，转写后可再次加入。"
      setLabMessage(`已搬?{targetName}?{result.path || ""}${suffix}`)
    } catch (error) {
      setLabMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setMovingToLab("")
    }
  }

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(380px,520px)_1fr]">
      <div className="grid gap-5 content-start">
        <Card>
          <CardHeader>
            <div className="flex items-start justify-between gap-4">
              <div>
                <CardTitle>单视频详情</CardTitle>
                <CardDescription>{post.aweme_id}</CardDescription>
              </div>
              {post.downloaded ? <Badge variant="secondary">已下载</Badge> : <Badge variant="outline">未下载</Badge>}
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            {loadingDetail ? (
              <div className="flex aspect-video w-full items-center justify-center gap-2 rounded-md border bg-background text-sm text-muted-foreground">
                <Loader2 className="h-4 w-4 animate-spin" />
                正在读取本地视频
              </div>
            ) : mediaUrl ? (
              <div className="rounded-md border bg-background p-2">
                <video controls preload="metadata" poster={post.cover || undefined} src={mediaUrl} className="aspect-video w-full rounded bg-black object-contain">
                  当前浏览器不支持视频播放。
                </video>
                <div className="mt-2 break-all px-1 text-xs text-muted-foreground">{detail?.media.path}</div>
              </div>
            ) : post.cover ? (
              <img src={post.cover} alt="" className="aspect-video w-full rounded-md border object-cover" />
            ) : (
              <div className="flex aspect-video w-full items-center justify-center rounded-md border border-dashed bg-muted/20 text-sm text-muted-foreground">
                暂无本地视频，下载后可在这里播放。
              </div>
            )}
            <div>
              <h2 className="text-base font-semibold leading-6">{post.desc}</h2>
              <div className="mt-2 flex flex-wrap gap-2">
                {(post.hashtags || []).slice(0, 8).map((tag) => (
                  <Badge key={`${post.aweme_id}-${tag.hashtag_id || tag.hashtag_name}`} variant="outline">
                    #{tag.hashtag_name}
                  </Badge>
                ))}
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button asChild variant="outline" size="sm" className="gap-2">
                <a href={post.url} target="_blank" rel="noreferrer">
                  <ExternalLink className="h-3.5 w-3.5" />
                  打开抖音
                </a>
              </Button>
              <Button onClick={onDownload} disabled={post.downloaded || busy} size="sm" className="gap-2">
                {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ArrowDownToLine className="h-3.5 w-3.5" />}
                {post.downloaded ? "已下载" : "下载视频"}
              </Button>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex-row items-start justify-between gap-4">
            <div>
                <CardTitle>单音频播放</CardTitle>
              <CardDescription>
                {detail?.media.exists ? "直接播放本地视频里的音轨，不打开画面。" : "下载后可在这里播放本地音轨。"}
              </CardDescription>
            </div>
            <Headphones className="mt-1 h-4 w-4 text-muted-foreground" />
          </CardHeader>
          <CardContent className="space-y-3">
            {loadingDetail ? (
              <div className="flex min-h-[74px] items-center gap-2 rounded-md border bg-background px-3 text-sm text-muted-foreground">
                <Loader2 className="h-4 w-4 animate-spin" />
                正在读取本地媒体
              </div>
            ) : audioUrl ? (
              <div className="rounded-md border bg-background p-3">
                <audio controls preload="metadata" src={audioUrl} className="w-full">
                  当前浏器不攌音撔?                </audio>
                <div className="mt-2 break-all text-xs text-muted-foreground">{detail?.media.path}</div>
              </div>
            ) : (
              <div className="flex flex-col gap-3 rounded-md border bg-muted/20 p-4 text-sm text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
                <span>{detailError || "当前视频还没有本地媒体文件。"}</span>
                <Button onClick={onDownload} disabled={post.downloaded || busy} size="sm" className="gap-2">
                  {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ArrowDownToLine className="h-3.5 w-3.5" />}
                  {post.downloaded ? "已下载" : "下载视频"}
                </Button>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-5 content-start">
        <Card>
          <CardHeader>
            <CardTitle>表现数据</CardTitle>
            <CardDescription>接口返回的公开统计字段。</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard label="点赞" value={stats.digg_count || 0} icon={<BarChart3 className="h-4 w-4" />} />
            <MetricCard label="评论" value={stats.comment_count || 0} icon={<BarChart3 className="h-4 w-4" />} />
            <MetricCard label="收藏" value={stats.collect_count || 0} icon={<BarChart3 className="h-4 w-4" />} />
            <MetricCard label="转发" value={stats.share_count || 0} icon={<BarChart3 className="h-4 w-4" />} />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>研究指标</CardTitle>
            <CardDescription>用于快速判断选题价值的派生指标。</CardDescription>
          </CardHeader>
          <CardContent>
            <Table>
              <TableBody>
                <TableRow>
                  <TableCell className="text-muted-foreground">发布时间</TableCell>
                  <TableCell>{formatDate(post.create_time)}</TableCell>
                </TableRow>
                <TableRow>
                  <TableCell className="text-muted-foreground">时长</TableCell>
                  <TableCell>{formatDuration(post.duration_sec)}</TableCell>
                </TableRow>
                <TableRow>
                  <TableCell className="text-muted-foreground">收藏/点赞</TableCell>
                  <TableCell>{ratio(stats.collect_count, stats.digg_count)}</TableCell>
                </TableRow>
                <TableRow>
                  <TableCell className="text-muted-foreground">评/点赞</TableCell>
                  <TableCell>{ratio(stats.comment_count, stats.digg_count)}</TableCell>
                </TableRow>
                <TableRow>
                  <TableCell className="text-muted-foreground">本地文件</TableCell>
                  <TableCell>{post.download_path || "-"}</TableCell>
                </TableRow>
              </TableBody>
            </Table>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex-row items-start justify-between gap-4">
            <div>
              <CardTitle>音频转文字</CardTitle>
              <CardDescription>
                {detail?.copy.source ? `固定产物：${detail.copy.source}` : "生成并展示 transcript.md / transcript.json。"}
              </CardDescription>
            </div>
            <div className="flex flex-wrap justify-end gap-2">
              {hasTranscript ? (
                <Button variant="outline" size="sm" onClick={copyPostText} disabled={!copyText} className="gap-2">
                  {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                  {copied ? "已复制" : "复制"}
                </Button>
              ) : null}
              {detail?.media.exists ? (
                <Button
                  variant={hasTranscript ? "outline" : "default"}
                  size="sm"
                  onClick={() => startTranscribe(hasTranscript)}
                  disabled={!canTranscribe}
                  className="gap-2"
                >
                  {transcribing || startingTranscribe ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : hasTranscript ? (
                    <RefreshCw className="h-3.5 w-3.5" />
                  ) : (
                    <Headphones className="h-3.5 w-3.5" />
                  )}
                  {transcribing ? transcribeStateLabel(transcriptStatus?.state) : hasTranscript ? "重新转写" : "开始转写"}
                </Button>
              ) : null}
              <Button
                variant="outline"
                size="sm"
                onClick={() => moveToLab("candidate")}
                disabled={!authorId || movingToLab === "candidate"}
                className="gap-2"
              >
                {movingToLab === "candidate" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Target className="h-3.5 w-3.5" />}
                加入选
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            {labMessage ? <div className="rounded-md border bg-background p-3 text-sm text-muted-foreground">{labMessage}</div> : null}
            {transcriptStatus?.state && transcriptStatus.state !== "not_started" ? (
              <div className="flex flex-col gap-2 rounded-md border bg-background p-3 text-sm sm:flex-row sm:items-center sm:justify-between">
                <div className="flex min-w-0 items-center gap-2">
                  {transcribing ? <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" /> : null}
                  <span className="font-medium">{transcribeStateLabel(transcriptStatus.state)}</span>
                  <span className="min-w-0 truncate text-muted-foreground">
                    {transcriptStatus.error || transcriptStatus.message || ""}
                  </span>
                </div>
                {transcriptStatus.updated_at ? (
                  <span className="shrink-0 text-xs text-muted-foreground">
                    {new Date(transcriptStatus.updated_at).toLocaleString("zh-CN")}
                  </span>
                ) : null}
              </div>
            ) : null}
            {copyText ? (
              <div className="max-h-[420px] overflow-auto whitespace-pre-wrap rounded-md border bg-background p-4 text-sm leading-7">
                {copyText}
              </div>
            ) : loadingDetail ? (
              <div className="flex min-h-[120px] items-center gap-2 rounded-md border bg-background px-4 text-sm text-muted-foreground">
                <Loader2 className="h-4 w-4 animate-spin" />
                正在读取转写结果
              </div>
            ) : transcribing ? (
              <div className="rounded-md border bg-muted/20 p-4 text-sm text-muted-foreground">
                转写任务正在后台运行，完成后这里会自动显示 transcript.md。
              </div>
            ) : detail?.media.exists ? (
              <div className="rounded-md border border-dashed bg-muted/20 p-4 text-sm text-muted-foreground">
                暂无音频转文字结果。点击“开始转写”后会固定保存为 transcript.md、transcript.json 和 transcript_status.json。
              </div>
            ) : (
              <div className="rounded-md border border-dashed bg-muted/20 p-4 text-sm text-muted-foreground">
                暂无本地视频，下载后可开始转写。
                <div className="mt-3">
                  <Button onClick={onDownload} disabled={post.downloaded || busy} size="sm" className="gap-2">
                    {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ArrowDownToLine className="h-3.5 w-3.5" />}
                    {post.downloaded ? "已下载" : "下载视频"}
                  </Button>
                </div>
              </div>
            )}
            {detail?.copy.path ? <div className="mt-2 break-all text-xs text-muted-foreground">{detail.copy.path}</div> : null}
            {detail?.transcript.json_path ? (
              <div className="break-all text-xs text-muted-foreground">结构化文件：{detail.transcript.json_path}</div>
            ) : null}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}




