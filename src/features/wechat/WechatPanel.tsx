import { useEffect, useMemo, useState } from "react"
import type { ReactNode } from "react"
import {
  ArrowDownToLine,
  ArrowUpDown,
  BarChart3,
  CheckCircle2,
  ChevronRight,
  ExternalLink,
  Link2,
  ListVideo,
  Loader2,
  Newspaper,
  RefreshCw,
  Rss,
  Search,
  Target,
} from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { StatusNotice } from "@/components/ui/status-notice"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { friendlyError, messageTone } from "@/lib/errors"

type WechatView = "collect" | "accounts" | "articles" | "detail"
type WechatAccountSort = "updated" | "articles" | "content"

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
  availability?: "available" | "unknown" | "privacy_restricted" | "deleted" | "violated" | "verification_required" | "parse_failed" | "network_failed" | string
  availability_checked_at?: string
  content_fetched?: boolean
  plain_content_path?: string | null
  metrics?: WechatArticleMetrics | null
  source?: string
  candidate_id?: string
  candidate_path?: string
  candidate_saved_at?: string
  retro_path?: string
  retro_saved_at?: string
  content_html?: string
  content_type?: string
  images?: string[]
  audios?: Array<{ name?: string; url?: string; duration?: number }>
  media?: Array<{ type?: "image" | "audio"; name?: string; url?: string; duration?: number }>
  biz?: string
  mid?: string
  idx?: string
  sn?: string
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
  detail?: (Record<string, unknown> & {
    content?: string
    content_html?: string
    content_type?: string
    images?: string[]
    audios?: Array<{ name?: string; url?: string; duration?: number }>
    media?: Array<{ type?: "image" | "audio"; name?: string; url?: string; duration?: number }>
  }) | null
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
    const messages: Record<string, string> = {
      WECHAT_AUTH_REQUIRED: "公众号后台登录已过期，请重新扫码登录。",
      WECHAT_VERIFICATION_REQUIRED: "微信要求完成安全验证，当前采集已暂停。完成验证后请重新登录。",
      WECHAT_PRIVACY_RESTRICTED: "文章受作者隐私设置限制；只有当前账号自己的文章可使用鉴权模式读取。",
      WECHAT_PERMANENT_UNAVAILABLE: "文章已删除或因违规永久不可用，不会继续自动重试。",
      WECHAT_RATE_LIMITED: `微信请求过于频繁，请在 ${data.detail?.retry_after ?? "稍后"} 秒后重试。`,
      WECHAT_UPSTREAM_TIMEOUT: "微信上游响应超时，可以稍后重试。",
      WECHAT_NETWORK_UNAVAILABLE: "暂时无法连接微信，请检查网络或代理后重试。",
      WECHAT_INVALID_ACCOUNT: "公众号标识已失效，请重新搜索并选择公众号。",
      WECHAT_PARSE_FAILED: "页面已返回，但没有识别到可用正文。",
    }
    throw new Error(messages[data.code] || friendlyError(data.error || `HTTP ${response.status}`, "公众号请求没有完成"))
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
  const compactDate = String(value).match(/^(\d{4})(\d{2})(\d{2})$/)
  if (compactDate) {
    return new Date(Number(compactDate[1]), Number(compactDate[2]) - 1, Number(compactDate[3])).toLocaleDateString("zh-CN")
  }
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

const permanentlyUnavailableWechatStates = new Set(["deleted", "violated", "privacy_restricted"])

function wechatAvailabilityStatus(article: WechatArticle): {
  label: string
  description: string
  variant: "default" | "secondary" | "destructive" | "outline"
} {
  switch (article.availability) {
    case "available":
      return { label: "可查看", description: "微信文章当前可正常访问", variant: "outline" }
    case "deleted":
      return { label: "无法查看", description: "微信后台标记该文章已不可查看", variant: "destructive" }
    case "violated":
      return { label: "违规受限", description: "微信后台标记该文章因违规受限", variant: "destructive" }
    case "privacy_restricted":
      return { label: "隐私限制", description: "文章受作者隐私设置限制", variant: "destructive" }
    case "verification_required":
      return { label: "需要验证", description: "需要完成微信安全验证后重新确认", variant: "secondary" }
    case "parse_failed":
    case "network_failed":
      return { label: "待确认", description: "上次检查未能确认文章状态", variant: "secondary" }
    default:
      return { label: "待同步", description: "重新同步公众号历史后确认文章是否可查看", variant: "secondary" }
  }
}

function isWechatArticleUnavailable(article: WechatArticle) {
  return permanentlyUnavailableWechatStates.has(article.availability || "")
}
function formatPercent(value?: number | null) {
  if (value === null || value === undefined || Number.isNaN(value)) return "-"
  return `${(value * 100).toFixed(1)}%`
}

type WechatJob = {
  job_id: string
  kind: "history_sync" | "content_batch"
  account_id: string
  status: string
  processed?: number
  total?: number | null
  pages?: number
  cursor?: number
  last_error?: { code?: string; message?: string } | null
}

function formatSeconds(value?: number | null) {
  if (value === null || value === undefined) return "-"
  if (value < 60) return `${value} 秒`
  return `${Math.floor(value / 60)} 分 ${Math.round(value % 60)} 秒`
}

export function WechatPanel() {
  const [wechatView, setWechatView] = useState<WechatView>("collect")
  const [engine, setEngine] = useState<WechatEngineStatus | null>(null)
  const [status, setStatus] = useState<WechatStatus | null>(null)
  const [accounts, setAccounts] = useState<WechatAccount[]>([])
  const [accountQuery, setAccountQuery] = useState("")
  const [accountSort, setAccountSort] = useState<WechatAccountSort>("updated")
  const [searchQuery, setSearchQuery] = useState("")
  const [searchResults, setSearchResults] = useState<WechatAccount[]>([])
  const [selectedAccount, setSelectedAccount] = useState<WechatAccountDetail | null>(null)
  const [selectedArticle, setSelectedArticle] = useState<WechatArticle | null>(null)
  const [articleDetail, setArticleDetail] = useState<WechatArticleDetail | null>(null)
  const [articleReadMode, setArticleReadMode] = useState<"reading" | "text">("reading")
  const [collectCount, setCollectCount] = useState(20)
  const [articleKeyword, setArticleKeyword] = useState("")
  const [referenceUrl, setReferenceUrl] = useState("")
  const [loginSessionId, setLoginSessionId] = useState("")
  const [qrNonce, setQrNonce] = useState("")
  const [loginStatusText, setLoginStatusText] = useState("尚未加载二维码。")
  const [pollingLogin, setPollingLogin] = useState(false)
  const [busy, setBusy] = useState("")
  const [message, setMessage] = useState("")
  const [wechatJobs, setWechatJobs] = useState<WechatJob[]>([])

  const articles = selectedAccount?.articles ?? []
  const engineRunning = Boolean(engine?.running)
  const selectedAccountIsReference = selectedAccount?.account.source === "wechat-fixture-account-8c919904d20c"
  const selectedArticleIsCandidate = Boolean(selectedArticle?.candidate_id || selectedArticle?.candidate_saved_at)
  const selectedArticleIsRetro = Boolean(selectedArticle?.retro_path || selectedArticle?.retro_saved_at)
  const accountTotals = useMemo(() => ({
    articles: accounts.reduce((total, account) => total + (account.article_count || 0), 0),
    content: accounts.reduce((total, account) => total + (account.content_fetched_count || 0), 0),
    metrics: accounts.reduce((total, account) => total + (account.metrics_fetched_count || 0), 0),
  }), [accounts])
  const filteredAccounts = useMemo(() => {
    const query = accountQuery.trim().toLowerCase()
    return [...accounts]
      .filter((account) => !query || [account.nickname, account.alias, account.fakeid, account.signature].some((value) => String(value || "").toLowerCase().includes(query)))
      .sort((first, second) => {
        if (accountSort === "articles") return (second.article_count || 0) - (first.article_count || 0)
        if (accountSort === "content") return (second.content_fetched_count || 0) - (first.content_fetched_count || 0)
        return (Date.parse(second.updated_at || "") || 0) - (Date.parse(first.updated_at || "") || 0)
      })
  }, [accountQuery, accountSort, accounts])

  async function loadWechatAccounts() {
    const data = await api<{ accounts: WechatAccount[] }>("/api/wechat/accounts")
    setAccounts(data.accounts ?? [])
  }

  async function loadWechatEngine() {
    const data = await api<WechatEngineStatus>("/api/wechat/engine/status")
    setEngine(data)
    return data
  }

  async function loadWechatDiagnostics() {
    setBusy("wechat-diagnostics")
    try {
      const [current, logs] = await Promise.all([
        api<WechatEngineStatus>("/api/wechat/engine/status"),
        api<{ tail?: Array<Record<string, unknown>>; count?: number }>("/api/wechat/engine/logs"),
      ])
      setEngine({ ...current, log_tail: JSON.stringify(logs.tail || [], null, 2) })
      setMessage(`请求诊断已刷新：内联引擎 ${current.health_ok ? "正常" : "待处理"}，记录 ${logs.count ?? 0} 条。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function reloginWechat() {
    setBusy("wechat-relogin")
    try {
      await api("/api/wechat/login/logout", { method: "POST", body: JSON.stringify({}) })
      setStatus(null)
      setLoginSessionId("")
      setQrNonce("")
      await checkWechatStatus()
      setMessage("旧登录态已清理，请重新获取二维码。")
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function checkWechatStatus(announce = true) {
    setBusy("wechat-status")
    if (announce) setMessage("")
    try {
      await loadWechatEngine()
      const data = await api<WechatStatus>("/api/wechat/status")
      setStatus(data)
      if (data.engine) setEngine(data.engine)
      if (announce || !data.ok) setMessage(data.message)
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
      body: JSON.stringify({ session_id: loginSessionId }),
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
      setWechatView("articles")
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
      setWechatView("detail")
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
      setWechatView("articles")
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
      setWechatView("detail")
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function loadWechatJobs(fakeid = selectedAccount?.account.fakeid || "") {
    if (!fakeid) return
    const data = await api<{ jobs: WechatJob[] }>(`/api/wechat/jobs?account_id=${encodeURIComponent(fakeid)}`)
    setWechatJobs(data.jobs)
  }

  async function startWechatJob(kind: "history" | "content") {
    const fakeid = selectedAccount?.account.fakeid
    if (!fakeid) return
    setBusy(`wechat-job:${kind}`)
    setMessage("")
    try {
      await api<WechatJob>(`/api/wechat/jobs/${kind}`, {
        method: "POST",
        body: JSON.stringify({ fakeid }),
      })
      await loadWechatJobs(fakeid)
      setMessage(kind === "history" ? "历史同步任务已启动，可离开当前页面。" : "批量正文任务已启动，可随时取消或恢复。")
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function controlWechatJob(job: WechatJob, action: "cancel" | "resume") {
    setBusy(`wechat-job:${job.job_id}`)
    try {
      await api<WechatJob>(`/api/wechat/jobs/${encodeURIComponent(job.job_id)}/${action}`, { method: "POST", body: JSON.stringify({}) })
      await loadWechatJobs(job.account_id)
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
      const data = await api<{ article: WechatArticle; plain_text: string; detail?: WechatArticleDetail["detail"] }>(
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
        detail: data.detail,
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
    loadWechatEngine()
      .then((data) => (data.running ? checkWechatStatus(false) : undefined))
      .catch((error) => setMessage(error instanceof Error ? error.message : String(error)))
    loadWechatAccounts().catch((error) => setMessage(error instanceof Error ? error.message : String(error)))
  }, [])

  useEffect(() => {
    const fakeid = selectedAccount?.account.fakeid
    if (!fakeid) {
      setWechatJobs([])
      return
    }
    loadWechatJobs(fakeid).catch((error) => setMessage(error instanceof Error ? error.message : String(error)))
    const timer = window.setInterval(() => {
      if (wechatJobs.some((job) => ["queued", "running", "cancelling"].includes(job.status))) {
        loadWechatJobs(fakeid).catch(() => undefined)
      }
    }, 1500)
    return () => window.clearInterval(timer)
  }, [selectedAccount?.account.fakeid, wechatJobs.some((job) => ["queued", "running", "cancelling"].includes(job.status))])

  useEffect(() => {
    if (!pollingLogin || !loginSessionId) return
    let cancelled = false
    let timer: number | undefined

    const poll = async () => {
      try {
        const data = await api<WechatScanResponse>(`/api/wechat/login/scan?session_id=${encodeURIComponent(loginSessionId)}`)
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
    <Tabs value={wechatView} onValueChange={(value) => setWechatView(value as WechatView)} className="space-y-5">
      <div className="overflow-x-auto border-b" aria-label="微信公众号采集功能">
        <TabsList className="h-auto w-max justify-start gap-5 rounded-none bg-transparent p-0">
          <TabsTrigger value="collect" className="gap-2 rounded-none border-b border-transparent px-1 pb-3 pt-1 shadow-none data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none">
            <Search className="h-3.5 w-3.5" />
            采集
          </TabsTrigger>
          <TabsTrigger value="accounts" className="gap-2 rounded-none border-b border-transparent px-1 pb-3 pt-1 shadow-none data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none">
            <Newspaper className="h-3.5 w-3.5" />
            本地公众号
          </TabsTrigger>
          <TabsTrigger value="articles" className="gap-2 rounded-none border-b border-transparent px-1 pb-3 pt-1 shadow-none data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none">
            <ListVideo className="h-3.5 w-3.5" />
            文章列表
          </TabsTrigger>
          <TabsTrigger value="detail" className="gap-2 rounded-none border-b border-transparent px-1 pb-3 pt-1 shadow-none data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none">
            <ExternalLink className="h-3.5 w-3.5" />
            文章详情
          </TabsTrigger>
        </TabsList>
      </div>

      {message ? (
        <StatusNotice
          message={message}
          tone={messageTone(message)}
          onDismiss={() => setMessage("")}
          action={messageTone(message) === "error" ? (
            <Button variant="outline" size="sm" onClick={() => loadWechatEngine().catch((error) => setMessage(error instanceof Error ? error.message : String(error)))}>
              重新检查
            </Button>
          ) : undefined}
        />
      ) : null}

    <div className={`grid gap-5 ${wechatView === "collect" ? "lg:grid-cols-[minmax(420px,620px)_1fr]" : ""}`}>
      <div className="grid gap-5 content-start">
        {wechatView === "collect" ? (
        <Card>
          <CardHeader className="gap-4">
            <div>
              <CardTitle>采集公众号内容</CardTitle>
              <CardDescription>直接保存文章链接，或登录后按公众号名称批量采集。</CardDescription>
            </div>
            <Badge variant={status?.ok ? "secondary" : "outline"}>{status?.ok ? "采集已就绪" : engineRunning ? "需要登录" : "内联异常"}</Badge>
          </CardHeader>
          <CardContent className="space-y-5">
            <details
              aria-label="内联采集器状态"
              open={!status?.ok}
              className={`rounded-md border ${!engineRunning ? "border-amber-200 bg-amber-50 text-amber-950" : "bg-muted/25"}`}
            >
              <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3 text-sm font-medium [&::-webkit-details-marker]:hidden">
                <span className="flex min-w-0 items-center gap-2">
                  <span
                    className={`h-2 w-2 shrink-0 rounded-full ${status?.ok ? "bg-emerald-500" : engineRunning ? "bg-amber-500" : "bg-muted-foreground/50"}`}
                    aria-hidden="true"
                  />
                  <span className="truncate">{status?.ok ? "内联采集器与登录状态正常" : engineRunning ? "内联采集器可用，等待登录" : "内联采集器需要处理"}</span>
                </span>
                <span className="shrink-0 text-xs font-normal text-muted-foreground">检查、重登、诊断</span>
              </summary>
              <div className="space-y-3 border-t p-4">
                <div className={`text-xs ${!engineRunning ? "text-amber-800" : "text-muted-foreground"}`}>
                  {!engineRunning ? "采集器随 SmartDohub 主进程运行，请查看依赖与请求诊断。" : status?.message || engine?.message || "可检查当前登录状态。"}
                </div>
                <div className="grid gap-2 sm:grid-cols-3">
                  <Button variant="outline" size="sm" onClick={() => checkWechatStatus()} disabled={busy === "wechat-status"} className="min-w-0 gap-1.5 px-2">
                    {busy === "wechat-status" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Rss className="h-4 w-4" />}
                    检查登录
                  </Button>
                  <Button variant="outline" size="sm" onClick={reloginWechat} disabled={busy === "wechat-relogin"} className="min-w-0 gap-1.5 px-2">
                    {busy === "wechat-relogin" ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
                    重新登录
                  </Button>
                  <Button variant="outline" size="sm" onClick={loadWechatDiagnostics} disabled={busy === "wechat-diagnostics"} className="min-w-0 gap-1.5 px-2">
                    {busy === "wechat-diagnostics" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ListVideo className="h-4 w-4" />}
                    请求诊断
                  </Button>
                </div>
                {status ? (
                  <div className="flex flex-wrap gap-x-4 gap-y-1 border-t pt-3 text-xs text-muted-foreground">
                    {status.checks.map((item, index) => <span key={index}>{String(item.name || "检查项")}：{item.ok ? "正常" : "待处理"}</span>)}
                  </div>
                ) : null}
                {engine?.health_error && !engineRunning ? <div className="text-xs text-amber-700">{engine.health_error}</div> : null}
                {engine?.log_tail ? <pre className="max-h-40 overflow-auto rounded bg-background/80 p-3 text-xs">{engine.log_tail}</pre> : null}
                {engine?.log_path ? <div className="break-all text-xs text-muted-foreground">日志：{engine.log_path}</div> : null}
              </div>
            </details>

            {engineRunning && !status?.ok ? (
              <div className="rounded-md border bg-background p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="text-sm font-medium">登录微信公众平台</div>
                    <div className="mt-1 text-xs text-muted-foreground">使用公众号管理员微信扫码。完成后会自动更新状态。</div>
                  </div>
                  <Button size="sm" onClick={startWechatLogin} disabled={busy === "wechat-login"} className="gap-2">
                    {busy === "wechat-login" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
                    {loginSessionId ? "刷新二维码" : "获取二维码"}
                  </Button>
                </div>
                {loginSessionId && qrNonce ? (
                  <div className="mt-4 grid justify-items-center gap-3">
                    <img
                      src={`/api/wechat/login/qrcode?rnd=${encodeURIComponent(qrNonce)}&session_id=${encodeURIComponent(loginSessionId)}`}
                      alt="微信扫码登录二维码"
                      className="h-[190px] w-[190px] rounded bg-white object-contain"
                      onError={() => setLoginStatusText("二维码加载失败，请重新获取。")}
                    />
                    <div className={pollingLogin ? "text-sm text-primary" : "text-sm text-muted-foreground"}>{loginStatusText}</div>
                  </div>
                ) : null}
              </div>
            ) : null}

            <div className="grid gap-1.5">
              <label htmlFor="wechat-reference-url" className="text-sm font-medium">保存单篇文章</label>
              <div className="grid gap-2 sm:grid-cols-[1fr_auto]">
                <Input
                  id="wechat-reference-url"
                  value={referenceUrl}
                  onChange={(event) => setReferenceUrl(event.target.value)}
                  placeholder="粘贴 mp.weixin.qq.com 文章链接"
                  onKeyDown={(event) => { if (event.key === "Enter") importWechatReferenceUrl() }}
                />
                <Button onClick={importWechatReferenceUrl} disabled={busy === "wechat-import-url" || !engineRunning || !referenceUrl.trim()} className="gap-2">
                  {busy === "wechat-import-url" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Link2 className="h-4 w-4" />}
                  保存文章
                </Button>
              </div>
              <div className="text-xs text-muted-foreground">保存后可在文章详情中加入统一选题池。</div>
            </div>

            <div className="grid gap-3 border-t pt-5">
              <label htmlFor="wechat-account-query" className="text-sm font-medium">按公众号批量采集</label>
              <div className="grid gap-2 sm:grid-cols-[1fr_auto]">
                <Input id="wechat-account-query" value={searchQuery} onChange={(event) => setSearchQuery(event.target.value)} placeholder="输入公众号名称" />
                <Button onClick={searchWechatAccounts} disabled={busy === "wechat-search" || !engineRunning || !searchQuery.trim()} className="gap-2">
                  {busy === "wechat-search" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
                  搜索公众号
                </Button>
              </div>
              <div className="grid gap-2 sm:grid-cols-[150px_1fr]">
                <label className="grid gap-1.5 text-sm"><span className="text-xs text-muted-foreground">最多采集</span><Input type="number" min={1} max={100} value={collectCount} onChange={(event) => setCollectCount(Number(event.target.value))} /></label>
                <label className="grid gap-1.5 text-sm"><span className="text-xs text-muted-foreground">文章关键词（可选）</span><Input value={articleKeyword} onChange={(event) => setArticleKeyword(event.target.value)} placeholder="例如：AI" /></label>
              </div>
              <div className="grid gap-2">
                {searchResults.map((account) => (
                  <button key={account.fakeid} type="button" onClick={() => collectWechatArticles(account)} className="rounded-md border bg-background p-3 text-left transition-colors hover:bg-muted/40" disabled={busy === `wechat-collect:${account.fakeid}` || !engineRunning}>
                    <div className="flex items-center justify-between gap-3">
                      <div className="min-w-0"><div className="truncate font-medium">{account.nickname || "未命名公众号"}</div><div className="mt-1 truncate text-xs text-muted-foreground">点击采集这个公众号的近期文章</div></div>
                      {busy === `wechat-collect:${account.fakeid}` ? <Loader2 className="h-4 w-4 animate-spin" /> : <ChevronRight className="h-4 w-4" />}
                    </div>
                  </button>
                ))}
              </div>
            </div>

          </CardContent>
        </Card>
        ) : null}

        {wechatView === "accounts" ? (
        <Card>
          <CardHeader className="gap-4">
            <div className="flex flex-col gap-3 xl:flex-row xl:items-start xl:justify-between">
              <div>
                <CardTitle>本地公众号列表</CardTitle>
                <CardDescription>已保存文章索引的账号，进入后继续同步历史和正文。</CardDescription>
              </div>
              <div className="grid gap-2 sm:grid-cols-[minmax(240px,320px)_auto]">
                <label className="relative">
                  <span className="sr-only">搜索本地公众号</span>
                  <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
                  <Input value={accountQuery} onChange={(event) => setAccountQuery(event.target.value)} placeholder="搜索名称、别名或 fakeid" className="pl-9" />
                </label>
                <div className="flex flex-wrap rounded-md border bg-background p-1">
                  <WechatSortButton active={accountSort === "updated"} onClick={() => setAccountSort("updated")}>最近更新</WechatSortButton>
                  <WechatSortButton active={accountSort === "articles"} onClick={() => setAccountSort("articles")}>文章数</WechatSortButton>
                  <WechatSortButton active={accountSort === "content"} onClick={() => setAccountSort("content")}>全文数</WechatSortButton>
                </div>
              </div>
            </div>
            {accounts.length ? (
              <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
                <WechatAccountSummary label="公众号" value={accounts.length} />
                <WechatAccountSummary label="文章索引" value={accountTotals.articles} />
                <WechatAccountSummary label="已有全文" value={accountTotals.content} />
                <WechatAccountSummary label="已有表现" value={accountTotals.metrics} />
              </div>
            ) : null}
          </CardHeader>
          <CardContent>
            {filteredAccounts.length ? (
              <div className="grid gap-3">
                {filteredAccounts.map((account) => (
                  <div
                  key={account.fakeid}
                  className={`rounded-md border bg-background p-4 transition-colors hover:bg-muted/40 ${
                    selectedAccount?.account.fakeid === account.fakeid ? "border-primary bg-primary/5" : "bg-background"
                  }`}
                  >
                    <div className="grid gap-4 xl:grid-cols-[minmax(260px,1.25fr)_1fr_auto] xl:items-center">
                      <button type="button" onClick={() => selectWechatAccount(account.fakeid)} className="min-w-0 text-left">
                        <div className="flex min-w-0 items-center gap-3">
                          {account.round_head_img ? (
                            <img src={account.round_head_img} alt="" className="h-10 w-10 shrink-0 rounded-md border object-cover" />
                          ) : (
                            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md border bg-card text-sm font-semibold">{(account.nickname || "?")[0]}</div>
                          )}
                          <div className="min-w-0">
                            <div className="truncate font-medium">{account.nickname || "未命名公众号"}</div>
                            <div className="mt-1 truncate font-mono text-xs text-muted-foreground">{account.alias || account.fakeid}</div>
                          </div>
                        </div>
                      </button>
                      <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
                        <WechatAccountStat label="文章" value={account.article_count || 0} />
                        <WechatAccountStat label="全文" value={account.content_fetched_count || 0} />
                        <WechatAccountStat label="表现" value={account.metrics_fetched_count || 0} />
                        <WechatAccountStat label="最新" value={formatMixedDate(account.latest_publish_time)} />
                      </div>
                      <div className="flex flex-wrap items-center gap-2 xl:justify-end">
                        <Badge variant="outline">更新 {formatIsoDate(account.updated_at)}</Badge>
                        <Button size="sm" onClick={() => selectWechatAccount(account.fakeid)} className="gap-2">进入 <ChevronRight className="h-3.5 w-3.5" /></Button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            ) : accounts.length ? (
              <EmptyState title="没有匹配的公众号" description="换名称、别名或 fakeid 关键词再试。" />
            ) : (
              <EmptyState title="暂无本地公众号" description="先到“采集”搜索公众号或保存一篇文章。" />
            )}
          </CardContent>
        </Card>
        ) : null}
      </div>

      <div className="grid gap-5 content-start">
        {wechatView === "collect" ? (
          <Card>
            <CardHeader><CardTitle>当前素材库</CardTitle><CardDescription>采集结果会进入本地公众号和文章列表。</CardDescription></CardHeader>
            <CardContent className="space-y-5">
              <dl className="grid grid-cols-3 divide-x rounded-md bg-muted/30 py-4 text-center">
                <div><dt className="text-xs text-muted-foreground">公众号</dt><dd className="mt-1 text-2xl font-semibold">{accounts.length}</dd></div>
                <div><dt className="text-xs text-muted-foreground">当前文章</dt><dd className="mt-1 text-2xl font-semibold">{articles.length}</dd></div>
                <div><dt className="text-xs text-muted-foreground">已有全文</dt><dd className="mt-1 text-2xl font-semibold">{articles.filter((item) => item.content_fetched).length}</dd></div>
              </dl>
              <ol className="grid gap-3 text-sm">
                <WorkflowMiniStep index="1" title="保存或搜索" detail="提供文章链接或公众号名称" />
                <WorkflowMiniStep index="2" title="采集文章" detail="保存近期文章列表" />
                <WorkflowMiniStep index="3" title="获取全文" detail="按需读取文章内容" />
                <WorkflowMiniStep index="4" title="加入选题池" detail="跨平台继续生成内容" />
              </ol>
              {accounts.length ? <Button variant="outline" onClick={() => setWechatView("accounts")} className="w-full">查看本地公众号</Button> : null}
            </CardContent>
          </Card>
        ) : null}

        {wechatView === "articles" ? (
        <Card>
          <CardHeader className="flex-row items-start justify-between gap-4">
            <div>
              <CardTitle>{selectedAccount?.account.nickname || "文章列表"}</CardTitle>
              <CardDescription>{selectedAccount ? `${articles.length} 篇本地文章索引` : "先搜索或选择一个公众号。"}</CardDescription>
            </div>
            {selectedAccount ? (
              <div className="flex flex-wrap justify-end gap-2">
                <Button variant="outline" size="sm" onClick={() => startWechatJob("history")} disabled={busy === "wechat-job:history" || wechatJobs.some((job) => job.kind === "history_sync" && ["queued", "running", "cancelling"].includes(job.status))}>
                  同步全部历史
                </Button>
                <Button variant="outline" size="sm" onClick={() => startWechatJob("content")} disabled={busy === "wechat-job:content" || wechatJobs.some((job) => job.kind === "content_batch" && ["queued", "running", "cancelling"].includes(job.status))}>
                  批量获取正文
                </Button>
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
            {wechatJobs.length ? (
              <div className="mb-4 space-y-2 rounded-md border bg-muted/20 p-3">
                {wechatJobs.slice(0, 3).map((job) => (
                  <div key={job.job_id} className="flex flex-wrap items-center justify-between gap-3 text-sm">
                    <div>
                      <span className="font-medium">{job.kind === "history_sync" ? "历史同步" : "批量正文"}</span>
                      <span className="ml-2 text-muted-foreground">{job.status} · {job.processed ?? 0}/{job.total ?? "?"}</span>
                    </div>
                    <div className="flex gap-2">
                      {["queued", "running", "cancelling"].includes(job.status) ? (
                        <Button variant="outline" size="sm" onClick={() => controlWechatJob(job, "cancel")} disabled={busy === `wechat-job:${job.job_id}`}>取消</Button>
                      ) : null}
                      {["paused", "failed", "cancelled", "completed_with_errors"].includes(job.status) ? (
                        <Button variant="outline" size="sm" onClick={() => controlWechatJob(job, "resume")} disabled={busy === `wechat-job:${job.job_id}`}>恢复</Button>
                      ) : null}
                    </div>
                  </div>
                ))}
              </div>
            ) : null}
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
                  {articles.map((article) => {
                    const availability = wechatAvailabilityStatus(article)
                    const unavailable = isWechatArticleUnavailable(article)
                    return (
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
                        <div className="flex flex-wrap gap-1">
                          <Badge variant={availability.variant} title={availability.description}>{availability.label}</Badge>
                          <Badge variant={article.content_fetched ? "secondary" : article.metrics ? "default" : "outline"}>
                            {article.content_fetched ? "全文" : article.metrics ? "表现" : "索引"}
                          </Badge>
                        </div>
                      </TableCell>
                      <TableCell className="text-right">
                        <div className="flex justify-end gap-2">
                          <Button variant="outline" size="sm" onClick={() => loadWechatArticle(article)}>
                            查看
                          </Button>
                          <Button
                            size="sm"
                            onClick={() => fetchWechatContent(article)}
                            disabled={busy === `wechat-fetch:${article.article_id}` || !engineRunning || !article.url || unavailable}
                            className="gap-2"
                          >
                            {busy === `wechat-fetch:${article.article_id}` ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ArrowDownToLine className="h-3.5 w-3.5" />}
                            {unavailable ? "无法查看" : article.url ? "获取全文" : "无原文"}
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            ) : (
              <EmptyState title="暂无文章" description="搜索公众号后采集文章索引，或从左侧选择已有公众号。" />
            )}
          </CardContent>
        </Card>
        ) : null}

        {wechatView === "detail" && selectedArticle ? (
          <Card>
            <CardHeader className="flex-row items-start justify-between gap-4">
              <div>
                <CardTitle>{selectedArticle.title}</CardTitle>
                <CardDescription>{selectedArticle.url || selectedArticle.article_id}</CardDescription>
                <Badge className="mt-2" variant={wechatAvailabilityStatus(selectedArticle).variant} title={wechatAvailabilityStatus(selectedArticle).description}>
                  {wechatAvailabilityStatus(selectedArticle).label}
                </Badge>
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
              {!selectedArticle.content_fetched && isWechatArticleUnavailable(selectedArticle) ? (
                <div className="rounded-md border border-destructive/40 bg-destructive/5 p-4 text-sm">
                  <div className="font-medium text-destructive">该文章目前无法查看</div>
                  <div className="mt-1 text-muted-foreground">{wechatAvailabilityStatus(selectedArticle).description}，已停止自动获取全文；已有的表现数据仍会保留。</div>
                </div>
              ) : !selectedArticle.content_fetched ? (
                <div className="flex flex-col gap-3 rounded-md border bg-muted/20 p-4 text-sm text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
                  <span>{selectedArticle.url ? "当前只有文章索引和摘要。" : "当前只有后台表现数据；获取全文时会先查找原文链接。"}</span>
                  <Button onClick={() => fetchWechatContent(selectedArticle)} disabled={busy === `wechat-fetch:${selectedArticle.article_id}` || !engineRunning} className="gap-2">
                    {busy === `wechat-fetch:${selectedArticle.article_id}` ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowDownToLine className="h-4 w-4" />}
                    {selectedArticle.url ? "获取全文" : "查找链接并获取全文"}
                  </Button>
                </div>
              ) : null}
              <div className="overflow-hidden rounded-md border bg-background text-sm leading-7">
                <div className="flex items-center justify-between gap-3 border-b bg-muted/20 px-3 py-2">
                  <div className="text-xs text-muted-foreground">{selectedArticle.content_type || articleDetail?.detail?.content_type || "article"}</div>
                  <div className="flex rounded-md border bg-background p-0.5" aria-label="正文查看模式">
                    <Button variant={articleReadMode === "reading" ? "secondary" : "ghost"} size="sm" onClick={() => setArticleReadMode("reading")}>阅读</Button>
                    <Button variant={articleReadMode === "text" ? "secondary" : "ghost"} size="sm" onClick={() => setArticleReadMode("text")}>纯文本</Button>
                  </div>
                </div>
                <div className="p-4">
                  {articleReadMode === "reading" && (articleDetail?.detail?.content_html || articleDetail?.detail?.content || selectedArticle.content_html) ? (
                    <iframe
                      title={`${selectedArticle.title} 阅读模式`}
                      sandbox=""
                      className="h-[520px] w-full rounded bg-white"
                      srcDoc={`<!doctype html><html><head><meta charset="utf-8"><base target="_blank"><style>body{font:16px/1.8 system-ui,sans-serif;color:#222;margin:20px;overflow-wrap:anywhere}img{max-width:100%;height:auto}audio{max-width:100%}</style></head><body>${String(articleDetail?.detail?.content_html || articleDetail?.detail?.content || selectedArticle.content_html || "")}</body></html>`}
                    />
                  ) : articleDetail?.plain_text ? (
                    <div className="max-h-[520px] overflow-auto whitespace-pre-wrap">{articleDetail.plain_text}</div>
                  ) : (
                    <div className="text-muted-foreground">{selectedArticle.digest || "点击“查看”读取本地详情，或点击“获取全文”保存正文。"}</div>
                  )}
                </div>
              </div>
              {selectedArticle.plain_content_path ? <div className="break-all text-xs text-muted-foreground">{selectedArticle.plain_content_path}</div> : null}
            </CardContent>
          </Card>
        ) : wechatView === "detail" ? (
          <EmptyState title="尚未选择文章" description="先从“文章列表”中打开一篇文章，再查看全文、表现和入池操作。" />
        ) : null}
      </div>
    </div>
    </Tabs>
  )
}

function WechatAccountSummary({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-md border bg-background px-3 py-2">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="mt-1 text-lg font-semibold">{formatNumber(value)}</div>
    </div>
  )
}

function WechatAccountStat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="min-w-0 rounded-md border bg-card px-3 py-2">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="mt-1 truncate font-medium">{typeof value === "number" ? formatNumber(value) : value}</div>
    </div>
  )
}

function WechatSortButton({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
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

function EmptyState({ title, description }: { title: string; description: string }) {
  return (
    <div className="flex min-h-[240px] flex-col items-center justify-center rounded-lg border border-dashed bg-muted/20 p-8 text-center">
      <div className="text-sm font-medium">{title}</div>
      <div className="mt-1 max-w-md text-sm text-muted-foreground">{description}</div>
    </div>
  )
}

function WorkflowMiniStep({ index, title, detail }: { index: string; title: string; detail: string }) {
  return (
    <li className="flex items-start gap-3">
      <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary text-xs font-semibold text-primary-foreground">{index}</span>
      <span><span className="block font-medium">{title}</span><span className="text-xs text-muted-foreground">{detail}</span></span>
    </li>
  )
}
