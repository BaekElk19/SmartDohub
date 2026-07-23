import { useEffect, useState } from "react"
import type { ReactNode } from "react"
import {
  ArrowDownToLine,
  BarChart3,
  Check,
  CheckCircle2,
  ChevronRight,
  ExternalLink,
  Link2,
  ListVideo,
  Loader2,
  Newspaper,
  Power,
  RefreshCw,
  Rss,
  Search,
  Target,
} from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"

type WechatEngineStatus = {
  installed: boolean
  running: boolean
  managed?: boolean
  status: "missing" | "installed" | "running" | "error" | string
  message: string
  log_path: string
  health_ok?: boolean
  health_error?: string
  log_tail?: string
}

type WechatStatus = {
  ok: boolean
  managed: boolean
  message: string
  engine?: WechatEngineStatus
  checked_at: string
  checks: Array<Record<string, unknown>>
}

type WechatAccount = {
  fakeid: string
  nickname: string
  alias?: string
  signature?: string
  round_head_img?: string
  source?: string
  article_count?: number
  content_fetched_count?: number
  metrics_fetched_count?: number
  latest_publish_time?: string | number | null
  updated_at?: string
}

type WechatArticleMetrics = {
  msgid?: string
  read_user?: number | null
  read_count?: number | null
  share_user?: number | null
  share_count?: number | null
  read_subscribe_user?: number | null
  finish_read_rate?: number | null
  avg_article_read_time?: number | null
  like_count?: number | null
  zaikan_count?: number | null
  comment_count?: number | null
  collection_user?: number | null
  listen_count?: number | null
  listen_user?: number | null
  praise_money_fen?: number | null
  interaction_rate?: number | null
  subs_transform?: {
    send_user?: number | null
    read_count?: number | null
    fans_share_count?: number | null
    share_count?: number | null
    share_scene_read_count?: number | null
  }
  read_channels?: Array<{ ref_date?: string; scene?: number | null; scene_label?: string; read_user?: number | null; share_user?: number | null }>
  audience_ages?: Array<{ label: string; read_user?: number | null }>
  audience_genders?: Array<{ label: string; read_user?: number | null }>
  audience_regions?: Array<{ label: string; read_user?: number | null }>
  jump_stats?: Array<{ position?: number | null; position_label?: string; jump_user?: number | null; total_user?: number | null; jump_rate?: number | null }>
  detail_source?: string
  source?: string
  fetched_at?: string
}

type WechatArticle = {
  article_id: string
  title: string
  url: string
  digest?: string
  author?: string
  cover?: string
  publish_time?: string | number | null
  content_fetched?: boolean
  plain_content_path?: string | null
  metrics?: WechatArticleMetrics | null
  source?: string
  candidate_id?: string
  candidate_path?: string
  candidate_saved_at?: string
  retro_path?: string
  retro_saved_at?: string
}

type WechatAccountDetail = {
  account: WechatAccount
  articles: WechatArticle[]
  run_state?: Record<string, unknown>
}

type WechatArticleDetail = {
  account: WechatAccount
  article: WechatArticle
  plain_text: string
  detail?: Record<string, unknown> | null
}

type WechatUrlImportResult = {
  account: WechatAccount
  articles: WechatArticle[]
  article: WechatArticle
  plain_text: string
  path?: string
  existing?: boolean
}

type WechatScanResponse = {
  base_resp?: { ret?: number; err_msg?: string }
  status?: number
  acct_size?: number
  error?: string
}

type WechatBizLoginResponse = {
  success?: boolean
  error?: string
  message?: string
  data?: { nickname?: string; fakeid?: string; expire_time?: number }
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

function formatSeconds(value?: number | null) {
  if (value === null || value === undefined) return "-"
  if (value < 60) return `${value} 秒`
  return `${Math.floor(value / 60)} 分 ${Math.round(value % 60)} 秒`
}

function MetricCard({ label, value, icon }: { label: string; value: number; icon: ReactNode }) {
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

export function WechatPanel() {
  const [engine, setEngine] = useState<WechatEngineStatus | null>(null)
  const [status, setStatus] = useState<WechatStatus | null>(null)
  const [accounts, setAccounts] = useState<WechatAccount[]>([])
  const [searchQuery, setSearchQuery] = useState("")
  const [searchResults, setSearchResults] = useState<WechatAccount[]>([])
  const [selectedAccount, setSelectedAccount] = useState<WechatAccountDetail | null>(null)
  const [selectedArticle, setSelectedArticle] = useState<WechatArticle | null>(null)
  const [articleDetail, setArticleDetail] = useState<WechatArticleDetail | null>(null)
  const [collectCount, setCollectCount] = useState(20)
  const [articleKeyword, setArticleKeyword] = useState("")
  const [referenceUrl, setReferenceUrl] = useState("")
  const [loginSessionId, setLoginSessionId] = useState("")
  const [qrNonce, setQrNonce] = useState("")
  const [loginStatusText, setLoginStatusText] = useState("尚未加载二维码。")
  const [pollingLogin, setPollingLogin] = useState(false)
  const [busy, setBusy] = useState("")
  const [message, setMessage] = useState("")

  const articles = selectedAccount?.articles ?? []
  const engineRunning = Boolean(engine?.running)
  const selectedAccountIsReference = selectedAccount?.account.source === "wechat-fixture-account-8c919904d20c"
  const selectedArticleIsCandidate = Boolean(selectedArticle?.candidate_id || selectedArticle?.candidate_saved_at)
  const selectedArticleIsRetro = Boolean(selectedArticle?.retro_path || selectedArticle?.retro_saved_at)

  async function loadWechatAccounts() {
    const data = await api<{ accounts: WechatAccount[] }>("/api/wechat/accounts")
    setAccounts(data.accounts ?? [])
  }

  async function loadWechatEngine() {
    const data = await api<WechatEngineStatus>("/api/wechat/engine/status")
    setEngine(data)
  }

  async function startWechatEngine() {
    setBusy("wechat-engine")
    setMessage("")
    try {
      const data = await api<WechatEngineStatus>("/api/wechat/engine/start", {
        method: "POST",
        body: JSON.stringify({}),
      })
      setEngine(data)
      setMessage(data.message)
      if (data.running) {
        await checkWechatStatus()
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function stopWechatEngine() {
    setBusy("wechat-engine-stop")
    setMessage("")
    try {
      const data = await api<WechatEngineStatus>("/api/wechat/engine/stop", {
        method: "POST",
        body: JSON.stringify({}),
      })
      setEngine(data)
      setStatus(null)
      setPollingLogin(false)
      setLoginStatusText("公众号引擎已停止。")
      setMessage(data.message)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function checkWechatStatus() {
    setBusy("wechat-status")
    setMessage("")
    try {
      await loadWechatEngine()
      const data = await api<WechatStatus>("/api/wechat/status")
      setStatus(data)
      if (data.engine) setEngine(data.engine)
      setMessage(data.message)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function startWechatLogin() {
    if (!engineRunning) {
      setLoginStatusText("请先启动公众号引擎。")
      return
    }
    const sessionId = `${Date.now()}${Math.floor(Math.random() * 1000)}`
    setBusy("wechat-login")
    setMessage("")
    setLoginStatusText("正在初始化微信公众平台登录会话。")
    setPollingLogin(false)
    try {
      await api<Record<string, unknown>>(`/api/wechat/login/session/${encodeURIComponent(sessionId)}`, {
        method: "POST",
        body: JSON.stringify({}),
      })
      setLoginSessionId(sessionId)
      setQrNonce(`${Date.now()}`)
      setPollingLogin(true)
      setLoginStatusText("请用公众号管理员微信扫码。")
    } catch (error) {
      setLoginStatusText(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function completeWechatLogin() {
    const data = await api<WechatBizLoginResponse>("/api/wechat/login/bizlogin", {
      method: "POST",
      body: JSON.stringify({}),
    })
    if (!data.success) {
      throw new Error(data.error || data.message || "登录失败。")
    }
    setLoginStatusText(`登录成功：${data.data?.nickname || "公众号"}`)
    setPollingLogin(false)
    await checkWechatStatus()
  }

  async function refreshWechatQrcode() {
    if (!engineRunning) {
      setLoginStatusText("请先启动公众号引擎。")
      return
    }
    if (!loginSessionId) {
      await startWechatLogin()
      return
    }
    setQrNonce(`${Date.now()}`)
    setPollingLogin(true)
    setLoginStatusText("二维码已刷新，请用公众号管理员微信扫码。")
  }

  async function searchWechatAccounts() {
    if (!engineRunning) {
      setMessage("请先启动公众号引擎。")
      return
    }
    if (!searchQuery.trim()) {
      setMessage("请输入公众号名称关键词。")
      return
    }
    setBusy("wechat-search")
    setMessage("")
    try {
      const data = await api<{ accounts: WechatAccount[] }>(`/api/wechat/search?query=${encodeURIComponent(searchQuery.trim())}`)
      setSearchResults(data.accounts ?? [])
      setMessage(`找到 ${data.accounts?.length || 0} 个公众号。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function collectWechatArticles(account: WechatAccount) {
    if (!engineRunning) {
      setMessage("请先启动公众号引擎。")
      return
    }
    setBusy(`wechat-collect:${account.fakeid}`)
    setMessage("")
    try {
      const data = await api<WechatAccountDetail>("/api/wechat/accounts/collect", {
        method: "POST",
        body: JSON.stringify({
          fakeid: account.fakeid,
          nickname: account.nickname,
          alias: account.alias,
          count: collectCount,
          keyword: articleKeyword,
        }),
      })
      await loadWechatAccounts()
      setSelectedAccount(data)
      setSelectedArticle(data.articles[0] ?? null)
      setArticleDetail(null)
      setMessage(`已保存 ${data.articles.length} 篇文章索引。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function importWechatReferenceUrl() {
    const url = referenceUrl.trim()
    if (!engineRunning) {
      setMessage("请先启动公众号引擎。")
      return
    }
    if (!url) {
      setMessage("请粘贴微信公众号文章链接。")
      return
    }
    setBusy("wechat-import-url")
    setMessage("")
    try {
      const data = await api<WechatUrlImportResult>("/api/wechat/articles/import-url", {
        method: "POST",
        body: JSON.stringify({ url }),
      })
      await loadWechatAccounts()
      setSelectedAccount({ account: data.account, articles: data.articles ?? [data.article] })
      setSelectedArticle(data.article)
      setArticleDetail({
        account: data.account,
        article: data.article,
        plain_text: data.plain_text,
      })
      setReferenceUrl("")
      setMessage(`${data.existing ? "已更新本地参考" : "已保存到本地参考"}：${data.article.title}${data.path ? `（${data.path}）` : ""}`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function selectWechatAccount(fakeid: string) {
    setBusy(`wechat-account:${fakeid}`)
    setMessage("")
    try {
      const data = await api<WechatAccountDetail>(`/api/wechat/accounts/${encodeURIComponent(fakeid)}`)
      setSelectedAccount(data)
      setSelectedArticle(data.articles[0] ?? null)
      setArticleDetail(null)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function loadWechatArticle(article: WechatArticle) {
    if (!selectedAccount?.account.fakeid) return
    setSelectedArticle(article)
    setBusy(`wechat-article:${article.article_id}`)
    setMessage("")
    try {
      const data = await api<WechatArticleDetail>(
        `/api/wechat/accounts/${encodeURIComponent(selectedAccount.account.fakeid)}/articles/${encodeURIComponent(article.article_id)}`,
      )
      setArticleDetail(data)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function fetchWechatContent(article: WechatArticle) {
    if (!engineRunning) {
      setMessage("请先启动公众号引擎。")
      return
    }
    if (!selectedAccount?.account.fakeid) return
    setBusy(`wechat-fetch:${article.article_id}`)
    setMessage("")
    try {
      const data = await api<{ article: WechatArticle; plain_text: string }>(
        `/api/wechat/accounts/${encodeURIComponent(selectedAccount.account.fakeid)}/articles/${encodeURIComponent(article.article_id)}/fetch`,
        { method: "POST", body: JSON.stringify({}) },
      )
      const refreshed = await api<WechatAccountDetail>(`/api/wechat/accounts/${encodeURIComponent(selectedAccount.account.fakeid)}`)
      setSelectedAccount(refreshed)
      setSelectedArticle(data.article)
      setArticleDetail({
        account: refreshed.account,
        article: data.article,
        plain_text: data.plain_text,
      })
      await loadWechatAccounts()
      setMessage("全文已保存到本地。")
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function refreshWechatMetrics() {
    if (!engineRunning) {
      setMessage("请先启动公众号引擎。")
      return
    }
    if (!selectedAccount?.account.fakeid) {
      setMessage("请先选择自己的公众号。")
      return
    }
    setBusy("wechat-metrics")
    setMessage("")
    try {
      const data = await api<WechatAccountDetail & { run_state?: Record<string, unknown> }>(
        `/api/wechat/accounts/${encodeURIComponent(selectedAccount.account.fakeid)}/metrics/refresh`,
        { method: "POST", body: JSON.stringify({}) },
      )
      setSelectedAccount(data)
      if (selectedArticle) {
        setSelectedArticle(data.articles.find((item) => item.article_id === selectedArticle.article_id) ?? selectedArticle)
      }
      await loadWechatAccounts()
      const matched = Number(data.run_state?.metrics_matched_count ?? 0)
      const available = Number(data.run_state?.metrics_available_count ?? 0)
      const added = Number(data.run_state?.metrics_added_count ?? 0)
      const imported = Number(data.run_state?.metrics_imported_count ?? matched + added)
      setMessage(`已刷新我的文章表现数据：后台返回 ${available} 篇，已导入 ${imported} 篇，其中新增 ${added} 篇。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function moveWechatArticle(target: "candidate" | "retro") {
    if (!selectedAccount?.account.fakeid || !selectedArticle) return
    setBusy(`wechat-${target}`)
    setMessage("")
    try {
      const actionPath = target === "candidate" ? "candidate" : "retro"
      const result = await api<{
        path?: string
        prediction?: { path?: string }
        material?: { has_content?: boolean }
        existing?: boolean
        updated?: boolean
        candidate_id?: string
        article?: WechatArticle
      }>(
        `/api/wechat/accounts/${encodeURIComponent(selectedAccount.account.fakeid)}/articles/${encodeURIComponent(selectedArticle.article_id)}/${actionPath}`,
        { method: "POST", body: JSON.stringify({}) },
      )
      if (target === "candidate") {
        if (result.article) {
          setSelectedArticle(result.article)
          setSelectedAccount((current) =>
            current
              ? {
                  ...current,
                  articles: current.articles.map((item) => (item.article_id === result.article?.article_id ? result.article : item)),
                }
              : current,
          )
          setArticleDetail((current) => (current ? { ...current, article: result.article as WechatArticle } : current))
        }
        const suffix = result.material?.has_content ? "，已包含全文。" : "，当前只有摘要，建议先获取全文。"
        setMessage(`${result.existing ? "已存在统一选题池素材" : "已存为统一选题池素材"}：${result.candidate_id || result.path || ""}${suffix}`)
      } else {
        if (result.article) {
          setSelectedArticle(result.article)
          setSelectedAccount((current) =>
            current
              ? {
                  ...current,
                  articles: current.articles.map((item) => (item.article_id === result.article?.article_id ? result.article : item)),
                }
              : current,
          )
          setArticleDetail((current) => (current ? { ...current, article: result.article as WechatArticle } : current))
        }
        const actionLabel = result.updated ? "已刷新历史复盘样本" : result.existing ? "已存在历史复盘样本" : "已加入历史复盘样本"
        setMessage(`${actionLabel}：${result.path || result.prediction?.path || ""}`)
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  useEffect(() => {
    loadWechatEngine().catch((error) => setMessage(error instanceof Error ? error.message : String(error)))
    loadWechatAccounts().catch((error) => setMessage(error instanceof Error ? error.message : String(error)))
  }, [])

  useEffect(() => {
    if (!pollingLogin || !loginSessionId) return
    let cancelled = false
    let timer: number | undefined

    const poll = async () => {
      try {
        const data = await api<WechatScanResponse>("/api/wechat/login/scan")
        if (cancelled) return
        if (data.base_resp && data.base_resp.ret && data.base_resp.ret !== 0) {
          setLoginStatusText(data.base_resp.err_msg || "扫码状态检查失败。")
          timer = window.setTimeout(poll, 3000)
          return
        }
        const scanStatus = Number(data.status || 0)
        if (scanStatus === 1) {
          setLoginStatusText("扫码确认成功，正在完成登录。")
          await completeWechatLogin()
          return
        }
        if (scanStatus === 4 || scanStatus === 6) {
          setLoginStatusText((data.acct_size || 0) > 1 ? "已扫码，请在手机上选择公众号账号。" : "已扫码，请在手机上确认登录。")
          timer = window.setTimeout(poll, 1500)
          return
        }
        if (scanStatus === 2) {
          setLoginStatusText("二维码已过期，请刷新二维码。")
          setPollingLogin(false)
          return
        }
        if (scanStatus === 3) {
          setLoginStatusText("扫码失败，请刷新二维码重试。")
          setPollingLogin(false)
          return
        }
        timer = window.setTimeout(poll, 3000)
      } catch (error) {
        if (!cancelled) {
          setLoginStatusText(error instanceof Error ? error.message : String(error))
          timer = window.setTimeout(poll, 3000)
        }
      }
    }

    timer = window.setTimeout(poll, 1200)
    return () => {
      cancelled = true
      if (timer) window.clearTimeout(timer)
    }
  }, [pollingLogin, loginSessionId])

  return (
    <div className="grid gap-5 xl:grid-cols-[420px_1fr]">
      <div className="grid gap-5 content-start">
        <Card>
          <CardHeader className="flex-row items-start justify-between gap-4">
            <div>
              <CardTitle>公众号引擎</CardTitle>
              <CardDescription>由 SmartDohub 托管采集引擎，并在这里完成扫码、状态检查和文章采集。</CardDescription>
            </div>
            <Badge variant={engineRunning ? "secondary" : "outline"}>{engineRunning ? "运行中" : engine?.installed ? "已停止" : "未安装"}</Badge>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="rounded-md border bg-background p-3">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <div className="text-sm font-medium">{engine?.message || "正在读取公众号引擎状态。"}</div>
                  <div className="mt-1 text-xs text-muted-foreground">
                    {engineRunning ? "可以扫码登录、搜索公众号和获取文章全文。" : "启动后会自动准备本地依赖，首次启动可能需要一些时间。"}
                  </div>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button onClick={startWechatEngine} disabled={busy === "wechat-engine" || engineRunning} className="gap-2">
                    {busy === "wechat-engine" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Power className="h-4 w-4" />}
                    启动引擎
                  </Button>
                  <Button variant="outline" onClick={stopWechatEngine} disabled={busy === "wechat-engine-stop" || !engineRunning} className="gap-2">
                    {busy === "wechat-engine-stop" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Power className="h-4 w-4" />}
                    停止
                  </Button>
                  <Button variant="outline" size="icon" onClick={loadWechatEngine} aria-label="刷新公众号引擎状态">
                    <RefreshCw className="h-4 w-4" />
                  </Button>
                </div>
              </div>
              {engine?.log_tail ? <pre className="mt-3 max-h-40 overflow-auto rounded bg-muted/40 p-3 text-xs">{engine.log_tail}</pre> : null}
              {engine?.health_error && !engineRunning ? <div className="mt-2 text-xs text-amber-700">{engine.health_error}</div> : null}
              {engine?.log_path ? <div className="mt-2 break-all text-xs text-muted-foreground">日志：{engine.log_path}</div> : null}
            </div>
            <Button onClick={checkWechatStatus} disabled={busy === "wechat-status" || !engineRunning} className="w-full gap-2">
              {busy === "wechat-status" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Rss className="h-4 w-4" />}
              检查登录状态
            </Button>
            {status ? (
              <div className="rounded-md border bg-background p-3 text-sm">
                <div className={status.ok ? "text-emerald-700" : "text-amber-700"}>{status.message}</div>
                <div className="mt-2 grid gap-1 text-xs text-muted-foreground">
                  {status.checks.map((item, index) => (
                    <div key={index}>{String(item.name || "check")}：{item.ok ? "通过" : String(item.error || "未通过")}</div>
                  ))}
                </div>
              </div>
            ) : null}
            <div className="rounded-md border bg-background p-3">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <div className="text-sm font-medium">扫码登录</div>
                  <div className="mt-1 text-xs text-muted-foreground">使用公众号管理员微信扫描二维码。</div>
                </div>
                <Button size="sm" onClick={startWechatLogin} disabled={busy === "wechat-login" || !engineRunning} className="gap-2">
                  {busy === "wechat-login" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
                  获取二维码
                </Button>
              </div>
              <div className="mt-3 flex min-h-[212px] items-center justify-center rounded-md border bg-muted/20 p-3">
                {loginSessionId && qrNonce && engineRunning ? (
                  <img
                    src={`/api/wechat/login/qrcode?rnd=${encodeURIComponent(qrNonce)}`}
                    alt="微信扫码登录二维码"
                    className="h-[190px] w-[190px] rounded bg-white object-contain"
                    onError={() => setLoginStatusText("二维码加载失败，请确认公众号引擎已启动。")}
                  />
                ) : (
                  <div className="text-center text-sm text-muted-foreground">{engineRunning ? "点击“获取二维码”开始登录。" : "先启动公众号引擎，再获取二维码。"}</div>
                )}
              </div>
              <div className="mt-3 flex flex-col gap-2 text-sm sm:flex-row sm:items-center sm:justify-between">
                <div className={pollingLogin ? "text-primary" : "text-muted-foreground"}>{loginStatusText}</div>
                <div className="flex gap-2">
                  <Button variant="outline" size="sm" onClick={refreshWechatQrcode} disabled={!engineRunning} className="gap-2">
                    <RefreshCw className="h-3.5 w-3.5" />
                    刷新二维码
                  </Button>
                  {pollingLogin ? (
                    <Button variant="outline" size="sm" onClick={() => setPollingLogin(false)}>
                      停止轮询
                    </Button>
                  ) : null}
                </div>
              </div>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>保存文章链接</CardTitle>
            <CardDescription>直接把公众号文章保存成本地参考。</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="grid gap-2 sm:grid-cols-[1fr_auto]">
              <Input
                value={referenceUrl}
                onChange={(event) => setReferenceUrl(event.target.value)}
                placeholder="https://mp.weixin.qq.com/s/..."
                onKeyDown={(event) => {
                  if (event.key === "Enter") importWechatReferenceUrl()
                }}
              />
              <Button onClick={importWechatReferenceUrl} disabled={busy === "wechat-import-url" || !engineRunning} className="gap-2">
                {busy === "wechat-import-url" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Link2 className="h-4 w-4" />}
                保存文章链接
              </Button>
            </div>
            <div className="text-xs text-muted-foreground">保存后会自动出现在本地参考，并可继续存为统一选题池素材。</div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>搜索公众号</CardTitle>
            <CardDescription>用名称搜索 fakeid，再采集文章索引。</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="grid gap-2 sm:grid-cols-[1fr_auto]">
              <Input value={searchQuery} onChange={(event) => setSearchQuery(event.target.value)} placeholder="公众号名称" />
              <Button onClick={searchWechatAccounts} disabled={busy === "wechat-search" || !engineRunning} className="gap-2">
                {busy === "wechat-search" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
                搜索
              </Button>
            </div>
            <div className="grid gap-2 sm:grid-cols-[120px_1fr]">
              <Input type="number" min={1} max={100} value={collectCount} onChange={(event) => setCollectCount(Number(event.target.value))} />
              <Input value={articleKeyword} onChange={(event) => setArticleKeyword(event.target.value)} placeholder="文章关键词，可留空" />
            </div>
            <div className="grid gap-2">
              {searchResults.map((account) => (
                <button
                  key={account.fakeid}
                  type="button"
                  onClick={() => collectWechatArticles(account)}
                  className="rounded-md border bg-background p-3 text-left transition-colors hover:bg-muted/40"
                  disabled={busy === `wechat-collect:${account.fakeid}` || !engineRunning}
                >
                  <div className="flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <div className="truncate font-medium">{account.nickname || account.fakeid}</div>
                      <div className="mt-1 truncate text-xs text-muted-foreground">{account.alias || account.fakeid}</div>
                    </div>
                    {busy === `wechat-collect:${account.fakeid}` ? <Loader2 className="h-4 w-4 animate-spin" /> : <ChevronRight className="h-4 w-4" />}
                  </div>
                </button>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>本地公众号</CardTitle>
            <CardDescription>已保存文章索引的账号。</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-2">
            {accounts.length ? (
              accounts.map((account) => (
                <button
                  key={account.fakeid}
                  type="button"
                  onClick={() => selectWechatAccount(account.fakeid)}
                  className={`rounded-md border p-3 text-left transition-colors hover:bg-muted/40 ${
                    selectedAccount?.account.fakeid === account.fakeid ? "border-primary bg-primary/5" : "bg-background"
                  }`}
                >
                  <div className="font-medium">{account.nickname || account.fakeid}</div>
                  <div className="mt-2 flex flex-wrap gap-2 text-xs text-muted-foreground">
                    <Badge variant="outline">{account.article_count || 0} 篇</Badge>
                    <Badge variant="outline">{account.content_fetched_count || 0} 全文</Badge>
                    <Badge variant="outline">{account.metrics_fetched_count || 0} 表现</Badge>
                    <span>{formatIsoDate(account.updated_at)}</span>
                  </div>
                </button>
              ))
            ) : (
              <div className="rounded-md border border-dashed bg-muted/20 p-4 text-sm text-muted-foreground">暂无本地公众号。</div>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-5 content-start">
        {message ? <div className="rounded-md border bg-card px-4 py-3 text-sm text-muted-foreground">{message}</div> : null}

        <div className="grid gap-5 md:grid-cols-4">
          <MetricCard label="本地公众号" value={accounts.length} icon={<Newspaper className="h-4 w-4" />} />
          <MetricCard label="当前文章" value={articles.length} icon={<ListVideo className="h-4 w-4" />} />
          <MetricCard label="已取全文" value={articles.filter((item) => item.content_fetched).length} icon={<Check className="h-4 w-4" />} />
          <MetricCard label="已取表现" value={articles.filter((item) => item.metrics).length} icon={<BarChart3 className="h-4 w-4" />} />
        </div>

        <Card>
          <CardHeader className="flex-row items-start justify-between gap-4">
            <div>
              <CardTitle>{selectedAccount?.account.nickname || "文章列表"}</CardTitle>
              <CardDescription>{selectedAccount ? `${articles.length} 篇本地文章索引` : "先搜索或选择一个公众号。"}</CardDescription>
            </div>
            {selectedAccount ? (
              <div className="flex flex-wrap justify-end gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={refreshWechatMetrics}
                  disabled={busy === "wechat-metrics" || !engineRunning || selectedAccountIsReference}
                  className="gap-2"
                >
                  {busy === "wechat-metrics" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <BarChart3 className="h-3.5 w-3.5" />}
                    刷新我的文章表现
                </Button>
                <Badge variant="outline">{selectedAccount.account.alias || selectedAccount.account.fakeid}</Badge>
              </div>
            ) : null}
          </CardHeader>
          <CardContent>
            {articles.length ? (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-[40%]">文章</TableHead>
                    <TableHead>日期</TableHead>
                    <TableHead>阅读</TableHead>
                    <TableHead>分享</TableHead>
                    <TableHead>完成率</TableHead>
                    <TableHead>状态</TableHead>
                    <TableHead className="text-right">操作</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {articles.map((article) => (
                    <TableRow key={article.article_id} className={selectedArticle?.article_id === article.article_id ? "bg-muted/60" : ""}>
                      <TableCell>
                        <button className="line-clamp-2 text-left font-medium hover:underline" onClick={() => loadWechatArticle(article)}>
                          {article.title}
                        </button>
                        <div className="mt-1 line-clamp-1 text-xs text-muted-foreground">{article.digest || article.url}</div>
                      </TableCell>
                      <TableCell>{formatMixedDate(article.publish_time)}</TableCell>
                      <TableCell>{formatNumber(article.metrics?.read_count ?? article.metrics?.read_user ?? undefined)}</TableCell>
                      <TableCell>{formatNumber(article.metrics?.share_count ?? article.metrics?.share_user ?? undefined)}</TableCell>
                      <TableCell>{formatPercent(article.metrics?.finish_read_rate)}</TableCell>
                      <TableCell>
                        <Badge variant={article.content_fetched ? "secondary" : article.metrics ? "default" : "outline"}>
                          {article.content_fetched ? "全文" : article.metrics ? "表现" : "索引"}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-right">
                        <div className="flex justify-end gap-2">
                          <Button variant="outline" size="sm" onClick={() => loadWechatArticle(article)}>
                            查看
                          </Button>
                          <Button
                            size="sm"
                            onClick={() => fetchWechatContent(article)}
                            disabled={busy === `wechat-fetch:${article.article_id}` || !engineRunning || !article.url}
                            className="gap-2"
                          >
                            {busy === `wechat-fetch:${article.article_id}` ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ArrowDownToLine className="h-3.5 w-3.5" />}
                            {article.url ? "获取全文" : "无原文"}
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            ) : (
              <EmptyState title="暂无文章" description="搜索公众号后采集文章索引，或从左侧选择已有公众号。" />
            )}
          </CardContent>
        </Card>

        {selectedArticle ? (
          <Card>
            <CardHeader className="flex-row items-start justify-between gap-4">
              <div>
                <CardTitle>{selectedArticle.title}</CardTitle>
                <CardDescription>{selectedArticle.url || selectedArticle.article_id}</CardDescription>
              </div>
              <div className="flex flex-wrap justify-end gap-2">
                {selectedArticle.url ? (
                  <Button asChild variant="outline" size="sm" className="gap-2">
                    <a href={selectedArticle.url} target="_blank" rel="noreferrer">
                      <ExternalLink className="h-3.5 w-3.5" />
                      原文
                    </a>
                  </Button>
                ) : null}
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => moveWechatArticle("candidate")}
                  disabled={busy === "wechat-candidate" || selectedArticleIsCandidate}
                  className="gap-2"
                >
                  {busy === "wechat-candidate" ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : selectedArticleIsCandidate ? (
                    <CheckCircle2 className="h-3.5 w-3.5" />
                  ) : (
                    <Target className="h-3.5 w-3.5" />
                  )}
                  {selectedArticleIsCandidate ? "已存为统一选题池素材" : "存为统一选题池素材"}
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => moveWechatArticle("retro")}
                  disabled={busy === "wechat-retro" || !selectedArticle.metrics || selectedArticleIsRetro}
                  className="gap-2"
                >
                  {busy === "wechat-retro" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
                  {selectedArticleIsRetro ? "已加入历史复盘" : "加入历史复盘"}
                </Button>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {selectedArticle.metrics ? (
                <div className="space-y-3 rounded-md border bg-background p-3 text-sm">
                  <div className="grid gap-3 md:grid-cols-6">
                    <div>
                      <div className="text-xs text-muted-foreground">阅读次数/人数</div>
                      <div className="mt-1 font-semibold">{formatNumber(selectedArticle.metrics.read_count ?? selectedArticle.metrics.read_user ?? undefined)}</div>
                    </div>
                    <div>
                      <div className="text-xs text-muted-foreground">分享次数/人数</div>
                      <div className="mt-1 font-semibold">{formatNumber(selectedArticle.metrics.share_count ?? selectedArticle.metrics.share_user ?? undefined)}</div>
                    </div>
                    <div>
                      <div className="text-xs text-muted-foreground">读后关注</div>
                      <div className="mt-1 font-semibold">{formatNumber(selectedArticle.metrics.read_subscribe_user ?? undefined)}</div>
                    </div>
                    <div>
                      <div className="text-xs text-muted-foreground">阅读完成率</div>
                      <div className="mt-1 font-semibold">{formatPercent(selectedArticle.metrics.finish_read_rate)}</div>
                    </div>
                    <div>
                      <div className="text-xs text-muted-foreground">平均阅读时长</div>
                      <div className="mt-1 font-semibold">{formatSeconds(selectedArticle.metrics.avg_article_read_time)}</div>
                    </div>
                    <div>
                      <div className="text-xs text-muted-foreground">点赞/收藏/评论</div>
                      <div className="mt-1 font-semibold">
                        {formatNumber(selectedArticle.metrics.like_count ?? undefined)} / {formatNumber(selectedArticle.metrics.collection_user ?? undefined)} /{" "}
                        {formatNumber(selectedArticle.metrics.comment_count ?? undefined)}
                      </div>
                    </div>
                  </div>
                  {selectedArticle.metrics.read_channels?.length ? (
                    <div className="grid gap-3 border-t pt-3 md:grid-cols-3">
                      <div>
                        <div className="text-xs text-muted-foreground">阅读来源</div>
                        <div className="mt-1 space-y-1">
                          {selectedArticle.metrics.read_channels
                            .filter((item) => item.scene !== 9999)
                            .slice(0, 4)
                            .map((item) => (
                              <div key={`${item.scene}-${item.scene_label}`} className="flex justify-between gap-3">
                                <span className="truncate">{item.scene_label}</span>
                                <span className="font-medium">{formatNumber(item.read_user ?? undefined)}</span>
                              </div>
                            ))}
                        </div>
                      </div>
                      <div>
                        <div className="text-xs text-muted-foreground">读者画像</div>
                        <div className="mt-1 space-y-1">
                          {(selectedArticle.metrics.audience_genders || []).slice(0, 3).map((item) => (
                            <div key={item.label} className="flex justify-between gap-3">
                              <span className="truncate">{item.label}</span>
                              <span className="font-medium">{formatNumber(item.read_user ?? undefined)}</span>
                            </div>
                          ))}
                          {(selectedArticle.metrics.audience_regions || []).slice(0, 3).map((item) => (
                            <div key={item.label} className="flex justify-between gap-3">
                              <span className="truncate">{item.label}</span>
                              <span className="font-medium">{formatNumber(item.read_user ?? undefined)}</span>
                            </div>
                          ))}
                        </div>
                      </div>
                      <div>
                        <div className="text-xs text-muted-foreground">互动与听读</div>
                        <div className="mt-1 space-y-1">
                          <div className="flex justify-between gap-3">
                            <span>在看</span>
                            <span className="font-medium">{formatNumber(selectedArticle.metrics.zaikan_count ?? undefined)}</span>
                          </div>
                          <div className="flex justify-between gap-3">
                            <span>听读人数/次数</span>
                            <span className="font-medium">
                              {formatNumber(selectedArticle.metrics.listen_user ?? undefined)} / {formatNumber(selectedArticle.metrics.listen_count ?? undefined)}
                            </span>
                          </div>
                          <div className="flex justify-between gap-3">
                            <span>分享场景阅读</span>
                            <span className="font-medium">{formatNumber(selectedArticle.metrics.subs_transform?.share_scene_read_count ?? undefined)}</span>
                          </div>
                        </div>
                      </div>
                    </div>
                  ) : null}
                </div>
              ) : null}
              {!selectedArticle.content_fetched ? (
                <div className="flex flex-col gap-3 rounded-md border bg-muted/20 p-4 text-sm text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
                  <span>当前只有文章索引和摘要。</span>
                  <Button onClick={() => fetchWechatContent(selectedArticle)} disabled={busy === `wechat-fetch:${selectedArticle.article_id}` || !engineRunning} className="gap-2">
                    {busy === `wechat-fetch:${selectedArticle.article_id}` ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowDownToLine className="h-4 w-4" />}
                    获取全文
                  </Button>
                </div>
              ) : null}
              <div className="rounded-md border bg-background p-4 text-sm leading-7">
                {articleDetail?.plain_text ? (
                  <div className="max-h-[520px] overflow-auto whitespace-pre-wrap">{articleDetail.plain_text}</div>
                ) : (
                  <div className="text-muted-foreground">{selectedArticle.digest || "点击“查看”读取本地详情，或点击“获取全文”保存正文。"}</div>
                )}
              </div>
              {selectedArticle.plain_content_path ? <div className="break-all text-xs text-muted-foreground">{selectedArticle.plain_content_path}</div> : null}
            </CardContent>
          </Card>
        ) : null}
      </div>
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
