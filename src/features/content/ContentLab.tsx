import { useEffect, useMemo, useState } from "react"
import {
  ArrowRight,
  BarChart3,
  BookOpen,
  CheckCircle2,
  CircleAlert,
  ClipboardList,
  FilePlus2,
  Flame,
  Gauge,
  Lightbulb,
  Loader2,
  PenLine,
  RefreshCw,
  Save,
  ScrollText,
  Sparkles,
  Target,
  Trash2,
} from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { StatusNotice } from "@/components/ui/status-notice"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Textarea } from "@/components/ui/textarea"
import { friendlyError, messageTone } from "@/lib/errors"

type CheatScript = {
  path: string
  name: string
  title: string
  char_count: number
  target_form?: string
  rubric_profile?: string
  rubric_version?: string | null
  score_cache?: ScriptScoreCache | null
  score_caches?: Record<string, ScriptScoreCache | null>
  updated_at: string
}

type CheatScriptDetail = CheatScript & {
  content: string
}

type ScriptScoreCache = {
  scores?: Scores
  composite?: number
  reasons?: Record<string, string>
  summary?: string
  revision_notes?: string[]
  llm?: { model?: string; base_url?: string; profile_name?: string }
  updated_at?: string
}

type Candidate = {
  id?: string
  tier?: string
  title: string
  source?: string
  category?: string
  snapshot_text?: string
  composite_score?: number | null
  dimension_scores?: Record<string, number>
  scores_by_profile?: Record<string, { rubric_version?: string; composite?: number; scores?: Record<string, number> }>
  predicted_bucket?: string | null
  note?: string
  body?: string
}

type Prediction = {
  path: string
  name: string
  title: string
  bucket?: string | null
  composite?: number | null
  script_path?: string | null
  target_form?: string
  rubric_profile?: string
  rubric_version?: string | null
  has_retro: boolean
  reconstructed?: boolean
  updated_at: string
}

type WechatMetricSample = {
  fakeid: string
  account_nickname: string
  article_id: string
  title: string
  url?: string
  publish_time?: string | number | null
  content_fetched?: boolean
  updated_at?: string
  metrics: {
    read_user?: number | null
    read_count?: number | null
    share_user?: number | null
    share_count?: number | null
    read_subscribe_user?: number | null
    finish_read_rate?: number | null
    avg_article_read_time?: number | null
    like_count?: number | null
    comment_count?: number | null
    collection_user?: number | null
  }
}

type AiScoreResult = {
  scores: Scores
  composite: number
  reasons?: Record<string, string>
  summary?: string
  revision_notes?: string[]
  llm?: { model?: string; base_url?: string }
}

type AiPredictionResult = {
  title?: string
  bucket: string
  probabilities: Array<{ label: string; value: number }>
  reason: string
  factors: string
  anchors: string
  counterfactuals: string
  hypothesis: string
  llm?: { model?: string; base_url?: string }
}

type AiRevisionResult = {
  title?: string
  target_dimensions?: string[]
  change_plan?: string[]
  dimension_targets?: Record<string, string>
  risk_notes?: string[]
  revised_markdown: string
  source_path?: string
  llm?: { model?: string; base_url?: string }
}

type ComposeScriptResult = {
  script?: CheatScript
  path?: string
  title?: string
  angle?: string
  llm?: { model?: string; base_url?: string }
}

type BatchCandidateScoreResult = {
  success_count: number
  failure_count: number
  results: Array<{
    candidate_id: string
    title?: string
    composite?: number
  }>
  failures: Array<{
    candidate_id: string
    error: string
  }>
}

type Dashboard = {
  state: Record<string, unknown>
  status_text: string
  rubric_text: string
  rubrics?: Record<string, string>
  workflow_text: string
  benchmark_text: string
  candidates: Candidate[]
  scripts: CheatScript[]
  predictions: Prediction[]
  profiles?: Record<string, ContentProfile>
  wechat_samples: WechatMetricSample[]
  metrics: {
    mode: string
    content_form: string
    rubric_version: string
    calibration_samples: number
    historical_sample_count: number
    confidence: string
    candidate_count: number
    script_count: number
    prediction_count: number
    pending_retro_count: number
    wechat_sample_count: number
    buffer_count: number
    benchmark_status: string
    profiles?: Record<string, {
      rubric_version: string
      calibration_samples: number
      historical_sample_count: number
      confidence: string
      prediction_count: number
      pending_retro_count: number
      benchmark_status: string
    }>
  }
}

type ContentProfile = {
  id: string
  label: string
  platform: string
  dimensions: Record<string, { id: string; label: string; description: string; min: number; max: number; weakness_threshold: number }>
  revision_actions: Array<{ label: string; targets: string[]; description: string }>
  bucket_labels: string[]
  retro_fields: Array<{ id: string; label: string }>
}

type LlmConfig = {
  configured: boolean
  api_key_source: "profile" | "web" | "env" | "missing"
  api_key_masked?: string | null
  model: string
  base_url: string
  timeout: number
  default_profile_id?: string
  profiles?: LlmProfile[]
  config_path: string
}

type LlmProfile = {
  id: string
  name: string
  configured: boolean
  api_key_source: "profile" | "web" | "env" | "missing"
  api_key_masked?: string | null
  model: string
  base_url: string
  timeout: number
}

type LlmRunSelection = {
  profile_id: string
}

type PendingAiRun = {
  title: string
  description: string
  run: (selection: LlmRunSelection) => void
}

type TargetForm = "douyin_speech" | "wechat_article"
type Dimension = string
type Scores = Record<Dimension, number>
type ContentLabTab = "candidates" | "today" | "prediction" | "retro" | "rubric"

const candidateCategoryLabels: Record<string, string> = {
  wechat: "微信公众号",
  douyin: "抖音",
  markdown: "Markdown",
}

async function cheatApi<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  })
  const data = await response.json().catch(() => ({}))
  if (!response.ok || data.error) {
    throw new Error(friendlyError(data.error || `HTTP ${response.status}`, "内容工作台请求没有完成"))
  }
  return data as T
}

function formatDate(value?: string) {
  if (!value) return "-"
  return new Date(value).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  })
}

function clampScore(value: number) {
  return Math.max(0, Math.min(5, Number.isFinite(value) ? value : 0))
}

function calcComposite(scores: Scores) {
  const keys = Object.keys(scores)
  if (!keys.length) return 0
  const total = keys.reduce((sum, dim) => sum + clampScore(scores[dim]), 0)
  return Number(((total / keys.length) * 2).toFixed(2))
}

function scoreLine(scores: Scores) {
  const keys = Object.keys(scores)
  if (!keys.length) return "-"
  return keys.map((dim) => `${dim}${scores[dim]}`).join(" / ")
}

function weakDimensionsFromScores(scores: Scores) {
  const keys = Object.keys(scores)
  if (!keys.length) return []
  const low = keys.filter((dim) => clampScore(scores[dim]) <= 3)
  if (low.length) return low
  return [...keys].sort((left, right) => clampScore(scores[left]) - clampScore(scores[right])).slice(0, 2)
}

function formatMetricNumber(value?: number | null) {
  if (value === null || value === undefined) return "-"
  return value.toLocaleString("zh-CN")
}

function formatMetricPercent(value?: number | null) {
  if (value === null || value === undefined || Number.isNaN(value)) return "-"
  return `${(value * 100).toFixed(1)}%`
}

function formatCandidateCategory(value?: string) {
  if (!value) return ""
  return candidateCategoryLabels[value] || value
}

function formatSystemState(value?: string | number | null) {
  const text = String(value ?? "-")
  const labels: Record<string, string> = {
    "cold-start": "初始校准",
    calibrated: "已校准",
    imported: "已导入",
    ready: "已就绪",
    pending: "待处理",
    high: "高",
    medium: "中",
    low: "低",
  }
  return labels[text.toLowerCase()] || text.replace(/_/g, " ")
}

function fallbackProfile(targetForm: "douyin_speech" | "wechat_article"): ContentProfile {
  if (targetForm === "wechat_article") {
    return {
      id: "wechat_article",
      label: "微信文章",
      platform: "wechat",
      dimensions: {
        title_promise: { id: "title_promise", label: "标题承诺", description: "", min: 0, max: 5, weakness_threshold: 3 },
        opening_ease: { id: "opening_ease", label: "开头进入", description: "", min: 0, max: 5, weakness_threshold: 3 },
        readability: { id: "readability", label: "耐读性", description: "", min: 0, max: 5, weakness_threshold: 3 },
        structure: { id: "structure", label: "论证结构", description: "", min: 0, max: 5, weakness_threshold: 3 },
        evidence: { id: "evidence", label: "证据可信度", description: "", min: 0, max: 5, weakness_threshold: 3 },
        insight: { id: "insight", label: "信息增量", description: "", min: 0, max: 5, weakness_threshold: 3 },
        finish_value: { id: "finish_value", label: "读完价值", description: "", min: 0, max: 5, weakness_threshold: 3 },
      },
      revision_actions: [],
      bucket_labels: ["底部", "基础盘", "命中", "小爆", "大爆"],
      retro_fields: [
        { id: "views", label: "阅读" },
        { id: "likes", label: "点赞/在看" },
        { id: "shares", label: "分享" },
        { id: "collects", label: "收藏" },
        { id: "avg_article_read_time", label: "平均阅读时长" },
        { id: "read_subscribe_user", label: "关注转化" },
        { id: "finish_read_rate", label: "读完率" },
      ],
    }
  }
  return {
    id: "douyin_speech",
    label: "抖音口播",
    platform: "douyin",
    dimensions: {
      hook: { id: "hook", label: "前 3 秒锁定", description: "", min: 0, max: 5, weakness_threshold: 3 },
      oral_flow: { id: "oral_flow", label: "口语顺滑", description: "", min: 0, max: 5, weakness_threshold: 3 },
      retention_beats: { id: "retention_beats", label: "留存节奏", description: "", min: 0, max: 5, weakness_threshold: 3 },
      emotional_charge: { id: "emotional_charge", label: "情绪代入", description: "", min: 0, max: 5, weakness_threshold: 3 },
      social_naming: { id: "social_naming", label: "现象命名", description: "", min: 0, max: 5, weakness_threshold: 3 },
      quotability: { id: "quotability", label: "可复述金句", description: "", min: 0, max: 5, weakness_threshold: 3 },
      shootability: { id: "shootability", label: "可拍性", description: "", min: 0, max: 5, weakness_threshold: 3 },
    },
    revision_actions: [],
    bucket_labels: ["底部", "基础盘", "命中", "小爆", "大爆"],
    retro_fields: [
      { id: "views", label: "播放" },
      { id: "likes", label: "点赞" },
      { id: "comments", label: "评论" },
      { id: "collects", label: "收藏" },
      { id: "shares", label: "转发" },
      { id: "completion_rate", label: "完播率" },
    ],
  }
}

function extractCandidateReadableBody(candidate: Candidate) {
  const body = String(candidate.body || "").replace(/\r\n/g, "\n")
  if (!body.trim()) {
    return candidate.snapshot_text || ""
  }

  const lines = body.split("\n")
  const output: string[] = []
  let started = false

  for (const rawLine of lines) {
    const line = rawLine ?? ""
    if (!started) {
      if (/^\s*-\s+\*\*[^*]+\*\*:/.test(line)) continue
      if (/^\s*>\s?/.test(line)) continue
      if (!line.trim()) continue
      started = true
    }
    output.push(line)
  }

  const cleaned = output.join("\n").trim()
  return cleaned || candidate.snapshot_text || ""
}

function pickMarkdownFile(): Promise<File | null> {
  return new Promise((resolve) => {
    const input = document.createElement("input")
    input.type = "file"
    input.accept = ".md,text/markdown"
    input.style.display = "none"
    input.onchange = () => {
      const file = input.files?.[0] ?? null
      input.remove()
      resolve(file)
    }
    input.oncancel = () => {
      input.remove()
      resolve(null)
    }
    document.body.appendChild(input)
    input.click()
  })
}

const LOOP_FOCUS_KEY = "smartdohub:loop-focus"

function rememberLoopFocus(targetForm: TargetForm, scriptPath: string, tab: "prediction" | "retro" = "prediction") {
  if (typeof window === "undefined") return
  window.sessionStorage.setItem(
    LOOP_FOCUS_KEY,
    JSON.stringify({
      target_form: targetForm,
      script_path: scriptPath,
      tab,
    }),
  )
}

function takeLoopFocus(targetForm: TargetForm): { script_path?: string; tab?: string } | null {
  if (typeof window === "undefined") return null
  const raw = window.sessionStorage.getItem(LOOP_FOCUS_KEY)
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw) as { target_form?: TargetForm; script_path?: string; tab?: string }
    if (parsed.target_form !== targetForm) return null
    window.sessionStorage.removeItem(LOOP_FOCUS_KEY)
    return parsed
  } catch {
    window.sessionStorage.removeItem(LOOP_FOCUS_KEY)
    return null
  }
}

function splitParagraphBlocks(text: string) {
  return text
    .split(/\n\s*\n+/)
    .map((block) => block.trim())
    .filter(Boolean)
}

function readHashParams() {
  if (typeof window === "undefined") return new URLSearchParams()
  const raw = window.location.hash.replace(/^#/, "")
  const [, query = ""] = raw.split("?")
  return new URLSearchParams(query)
}

function currentHashTab() {
  if (typeof window === "undefined") return ""
  return window.location.hash.replace(/^#/, "").split("?")[0] || ""
}

function expectedContentLabHashTab(surface: "full" | "topics" | "loop", targetForm: TargetForm) {
  if (surface === "topics") return "topics"
  if (surface === "loop") return targetForm === "wechat_article" ? "wechat-loop" : "douyin-loop"
  return ""
}

function contentLabHashTabKey(surface: "full" | "topics" | "loop", targetForm: TargetForm) {
  if (surface === "topics") return "topicsTab"
  return targetForm === "wechat_article" ? "wechatLoopTab" : "douyinLoopTab"
}

function validContentLabTabs(surface: "full" | "topics" | "loop"): ContentLabTab[] {
  return surface === "topics" ? ["candidates"] : ["today", "prediction", "retro", "rubric"]
}

function readContentLabTabFromHash(surface: "full" | "topics" | "loop", targetForm: TargetForm) {
  const value = readHashParams().get(contentLabHashTabKey(surface, targetForm)) || ""
  return validContentLabTabs(surface).includes(value as ContentLabTab) ? (value as ContentLabTab) : null
}

function readTopicTargetFormFromHash() {
  const value = readHashParams().get("topicTargetForm") || ""
  return value === "douyin_speech" || value === "wechat_article" ? (value as TargetForm) : null
}

function writeContentLabHashState(surface: "full" | "topics" | "loop", targetForm: TargetForm, tab: ContentLabTab, topicTargetForm?: TargetForm) {
  if (typeof window === "undefined") return
  const expectedTab = expectedContentLabHashTab(surface, targetForm)
  if (!expectedTab || currentHashTab() !== expectedTab) return
  const params = readHashParams()
  params.set(contentLabHashTabKey(surface, targetForm), tab)
  if (surface === "topics" && topicTargetForm) {
    params.set("topicTargetForm", topicTargetForm)
  }
  const query = params.toString()
  const nextHash = `#${expectedTab}${query ? `?${query}` : ""}`
  if (window.location.hash !== nextHash) {
    window.history.replaceState(null, "", nextHash)
  }
}

export function ContentLab({ targetForm = "douyin_speech", surface = "full" }: { targetForm?: "douyin_speech" | "wechat_article"; surface?: "full" | "topics" | "loop" }) {
  const [topicTargetForm, setTopicTargetForm] = useState<TargetForm>(() => readTopicTargetFormFromHash() || targetForm)
  const [dashboard, setDashboard] = useState<Dashboard | null>(null)
  const [profiles, setProfiles] = useState<Record<string, ContentProfile>>({})
  const [tab, setTab] = useState<ContentLabTab>(() => readContentLabTabFromHash(surface, targetForm) || (surface === "topics" ? "candidates" : "today"))
  const [busy, setBusy] = useState("")
  const [message, setMessage] = useState("")
  const activeTargetForm: TargetForm = surface === "topics" ? topicTargetForm : targetForm
  const [draftTitle, setDraftTitle] = useState("")
  const [draftContent, setDraftContent] = useState("")
  const [candidateTitle, setCandidateTitle] = useState("")
  const [candidateSnapshot, setCandidateSnapshot] = useState("")
  const [candidateImportName, setCandidateImportName] = useState("")
  const [scriptImportName, setScriptImportName] = useState("")
  const [scriptPreview, setScriptPreview] = useState<CheatScriptDetail | null>(null)
  const [revisionTitle, setRevisionTitle] = useState("")
  const [revisionContent, setRevisionContent] = useState("")
  const [revisionSourcePath, setRevisionSourcePath] = useState("")
  const [sourceScriptContent, setSourceScriptContent] = useState("")
  const [selectedRevisionParagraph, setSelectedRevisionParagraph] = useState(0)
  const [selectedWeakDimensions, setSelectedWeakDimensions] = useState<Dimension[]>([])
  const [revisionPlan, setRevisionPlan] = useState("")
  const [selectedCandidateIds, setSelectedCandidateIds] = useState<string[]>([])
  const [expandedCandidateIds, setExpandedCandidateIds] = useState<string[]>([])
  const [composeTitle, setComposeTitle] = useState("")
  const [composeGoal, setComposeGoal] = useState("")
  const [selectedScript, setSelectedScript] = useState("")
  const [predictionTitle, setPredictionTitle] = useState("")
  const [bucket, setBucket] = useState("基础盘")
  const [reason, setReason] = useState("")
  const [factors, setFactors] = useState("")
  const [anchors, setAnchors] = useState("")
  const [counterfactuals, setCounterfactuals] = useState("")
  const [hypothesis, setHypothesis] = useState("")
  const [blindConfirmed, setBlindConfirmed] = useState(false)
  const [probabilities, setProbabilities] = useState<Array<{ label: string; value: number }>>([])
  const [retroPrediction, setRetroPrediction] = useState("")
  const [retroActual, setRetroActual] = useState<Record<string, string>>({})
  const [publishUrl, setPublishUrl] = useState("")
  const [topComments, setTopComments] = useState("")
  const [verified, setVerified] = useState("")
  const [disproved, setDisproved] = useState("")
  const [newObservations, setNewObservations] = useState("")
  const [llmProfiles, setLlmProfiles] = useState<LlmProfile[]>([])
  const [defaultLlmProfileId, setDefaultLlmProfileId] = useState("default")
  const [pendingAiRun, setPendingAiRun] = useState<PendingAiRun | null>(null)
  const [scoringCandidateId, setScoringCandidateId] = useState("")
  const [scores, setScores] = useState<Scores>({})
  const [candidateScores, setCandidateScores] = useState<Scores>({})
  const [candidateScoreNotes, setCandidateScoreNotes] = useState("")

  const defaultProfile = useMemo(() => fallbackProfile(activeTargetForm), [activeTargetForm])
  const activeProfile = profiles[activeTargetForm] || dashboard?.profiles?.[activeTargetForm] || defaultProfile
  const activeRubricText = useMemo(() => {
    if (dashboard?.rubrics?.[targetForm]) return dashboard.rubrics[targetForm]
    if (targetForm === "douyin_speech") return dashboard?.rubric_text || ""
    return ""
  }, [dashboard, targetForm])
  const dimensions = useMemo(() => Object.keys(activeProfile.dimensions), [activeProfile])
  const activeDimensionLabels = useMemo(
    () => Object.fromEntries(Object.entries(activeProfile.dimensions).map(([key, value]) => [key, value.label])) as Record<string, string>,
    [activeProfile],
  )
  const emptyProfileScores = useMemo(
    () => Object.fromEntries(dimensions.map((dim) => [dim, 3])) as Scores,
    [dimensions],
  )
  const composite = useMemo(() => calcComposite(scores), [scores])
  const probabilityTotal = useMemo(() => probabilities.reduce((sum, item) => sum + Number(item.value || 0), 0), [probabilities])
  const weakDimensions = useMemo(() => {
    const low = dimensions.filter((dim) => clampScore(scores[dim]) <= (activeProfile.dimensions[dim]?.weakness_threshold ?? 3))
    if (low.length) return low
    return [...dimensions].sort((left, right) => clampScore(scores[left]) - clampScore(scores[right])).slice(0, 2)
  }, [activeProfile, dimensions, scores])
  const topicProfiles: TargetForm[] = ["douyin_speech", "wechat_article"]
  const showCandidatesTab = surface === "topics"
  const candidatePool = useMemo(
    () => {
      const scoreFor = (candidate: Candidate) =>
        candidate.scores_by_profile?.[activeTargetForm]?.composite ?? (activeTargetForm === targetForm ? candidate.composite_score : null) ?? -1
      return [...(dashboard?.candidates ?? [])]
        .filter((item) => !["skip", "done"].includes(item.tier || ""))
        .sort((left, right) => scoreFor(right) - scoreFor(left))
    },
    [activeTargetForm, dashboard, targetForm],
  )
  const selectedCandidates = useMemo(
    () => candidatePool.filter((item) => item.id && selectedCandidateIds.includes(item.id)),
    [candidatePool, selectedCandidateIds],
  )
  const profileScripts = useMemo(() => (dashboard?.scripts ?? []).filter((item) => (item.target_form || "douyin_speech") === targetForm), [dashboard, targetForm])
  const selectedScriptRecord = useMemo(() => profileScripts.find((item) => item.path === selectedScript) || null, [profileScripts, selectedScript])
  const pendingRetros = useMemo(() => (dashboard?.predictions ?? []).filter((item) => (item.target_form || "douyin_speech") === targetForm && !item.has_retro && !item.reconstructed), [dashboard, targetForm])
  const predictionRecords = useMemo(() => (dashboard?.predictions ?? []).filter((item) => (item.target_form || "douyin_speech") === targetForm), [dashboard, targetForm])
  const publishedPredictionRecords = useMemo(() => predictionRecords.filter((item) => !item.reconstructed), [predictionRecords])
  const retroRecords = useMemo(() => predictionRecords.filter((item) => item.reconstructed || item.has_retro), [predictionRecords])
  const historicalRetroRecords = useMemo(() => predictionRecords.filter((item) => item.reconstructed), [predictionRecords])
  const realPredictionCount = publishedPredictionRecords.length
  const historicalPredictionCount = historicalRetroRecords.length
  const revisionParagraphBlocks = useMemo(() => splitParagraphBlocks(revisionContent), [revisionContent])
  const selectedRetro = useMemo(
    () => (dashboard?.predictions ?? []).find((item) => item.path === retroPrediction) ?? null,
    [dashboard, retroPrediction],
  )

  function openPredictionRecord(prediction: Prediction) {
    setRetroPrediction(prediction.path)
    setTab("retro")
  }

  function applyScriptScoreCache(scriptPath: string, sourceDashboard = dashboard) {
    const script = sourceDashboard?.scripts.find((item) => item.path === scriptPath)
    const cache = script?.score_caches?.[targetForm] || ((script?.target_form || "douyin_speech") === targetForm ? script?.score_cache : null)
    if (!cache?.scores) {
      setScores(emptyProfileScores)
      setFactors("")
      setReason("")
      return
    }
    const nextScores = { ...emptyProfileScores }
    dimensions.forEach((dim) => {
      nextScores[dim] = clampScore(Number(cache.scores?.[dim] ?? emptyProfileScores[dim]))
    })
    setScores(nextScores)
    setSelectedWeakDimensions(dimensions.filter((dim) => clampScore(nextScores[dim]) <= (activeProfile.dimensions[dim]?.weakness_threshold ?? 3)))
    const reasonLines = dimensions
      .map((dim) => {
        const reasonText = cache.reasons?.[dim]
        return reasonText ? `${dim}: ${reasonText}` : ""
      })
      .filter(Boolean)
    setFactors(reasonLines.join("\n"))
    if (cache.summary) {
      setReason(cache.summary)
    }
  }

  async function deletePredictionRecord(prediction: Prediction) {
    const label = prediction.reconstructed ? "历史复盘样本" : prediction.has_retro ? "复盘记录" : "发布前预测"
    if (!window.confirm(`确认删除${label}“${prediction.title || prediction.name}”吗？`)) {
      return
    }
    setBusy(`prediction-delete:${prediction.path}`)
    setMessage("")
    try {
      await cheatApi(`/api/cheat/predictions/${encodeURIComponent(prediction.path)}`, { method: "DELETE" })
      if (retroPrediction === prediction.path) {
        setRetroPrediction("")
      }
      await loadDashboard()
      setMessage(`已删除记录：${prediction.title || prediction.name}`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  function applyLlmConfig(config: LlmConfig) {
    const profiles = config.profiles?.length
      ? config.profiles
      : [
          {
            id: "default",
            name: "默认模型",
            configured: config.configured,
            api_key_source: config.api_key_source === "web" ? "profile" : config.api_key_source,
            api_key_masked: config.api_key_masked,
            model: config.model,
            base_url: config.base_url,
            timeout: config.timeout,
          } as LlmProfile,
        ]
    setLlmProfiles(profiles)
    setDefaultLlmProfileId(config.default_profile_id || profiles[0]?.id || "default")
  }

  async function loadProfiles() {
    const data = await cheatApi<{ profiles: Record<string, ContentProfile> }>("/api/cheat/profiles")
    setProfiles(data.profiles || {})
  }

  async function loadLlmConfig() {
    const config = await cheatApi<LlmConfig>("/api/cheat/llm-config")
    applyLlmConfig(config)
  }

  async function loadDashboard(preferredScriptPath?: string) {
    setBusy("load")
    setMessage("")
    try {
      const data = await cheatApi<Dashboard>("/api/cheat/dashboard")
      setDashboard(data)
      await loadProfiles()
      const dataScripts = data.scripts.filter((item) => (item.target_form || "douyin_speech") === targetForm)
      const dataPredictions = data.predictions.filter((item) => (item.target_form || "douyin_speech") === targetForm)
      const nextSelectedScript =
        preferredScriptPath ||
        (selectedScript && dataScripts.some((item) => item.path === selectedScript) ? selectedScript : "") ||
        dataScripts[0]?.path ||
        ""
      const nextScript = dataScripts.find((item) => item.path === nextSelectedScript)
      setSelectedScript(nextSelectedScript)
      setPredictionTitle((current) => (preferredScriptPath ? nextScript?.title || "" : current || nextScript?.title || ""))
      if (nextSelectedScript) {
        applyScriptScoreCache(nextSelectedScript, data)
      }
      if (preferredScriptPath && nextSelectedScript) {
        const detail = await cheatApi<CheatScriptDetail>(`/api/cheat/scripts/${encodeURIComponent(nextSelectedScript)}`)
        setRevisionTitle(detail.title)
        setSourceScriptContent(detail.content)
        setRevisionContent(detail.content)
        setRevisionSourcePath(detail.path)
        setSelectedRevisionParagraph(0)
      }
      setRetroPrediction(
        (current) =>
          current ||
          dataPredictions.find((item) => !item.reconstructed && !item.has_retro)?.path ||
          dataPredictions.find((item) => !item.reconstructed)?.path ||
          dataPredictions[0]?.path ||
          "",
      )
      await loadLlmConfig()
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  useEffect(() => {
    const validIds = new Set((dashboard?.candidates ?? []).map((item) => item.id).filter(Boolean) as string[])
    setSelectedCandidateIds((current) => {
      const next = current.filter((id) => validIds.has(id))
      return next.length === current.length ? current : next
    })
    setExpandedCandidateIds((current) => {
      const next = current.filter((id) => validIds.has(id))
      return next.length === current.length ? current : next
    })
  }, [dashboard])

  useEffect(() => {
    setScores((current) => {
      const next = { ...emptyProfileScores }
      dimensions.forEach((dim) => {
        next[dim] = clampScore(Number(current[dim] ?? next[dim]))
      })
      return next
    })
    setCandidateScores(emptyProfileScores)
    setSelectedWeakDimensions(dimensions.filter((dim) => clampScore(emptyProfileScores[dim]) <= (activeProfile.dimensions[dim]?.weakness_threshold ?? 3)))
    setProbabilities(activeProfile.bucket_labels.map((label, index) => ({ label, value: index === 0 ? 100 : 0 })))
    setRetroActual(Object.fromEntries(activeProfile.retro_fields.map((field) => [field.id, ""])))
  }, [activeProfile, dimensions, emptyProfileScores])

  function openAiModelPicker(title: string, description: string, run: (selection: LlmRunSelection) => void) {
    if (!llmProfiles.length) {
      setMessage("请先在 AI 设置里添加模型预设。")
      if (typeof window !== "undefined") {
        window.location.hash = "ai-settings"
      }
      return
    }
    setPendingAiRun({ title, description, run })
  }

  function resetPredictionDraftForScript(title: string) {
    setPredictionTitle(title)
    setBucket("基础盘")
    setReason("")
    setFactors("")
    setAnchors("")
    setCounterfactuals("")
    setHypothesis("")
    setBlindConfirmed(false)
    setProbabilities(activeProfile.bucket_labels.map((label, index) => ({ label, value: index === 0 ? 100 : 0 })))
    setSelectedWeakDimensions(dimensions.filter((dim) => clampScore(emptyProfileScores[dim]) <= (activeProfile.dimensions[dim]?.weakness_threshold ?? 3)))
    setRevisionPlan("")
  }

  function toggleWeakDimension(dim: Dimension) {
    setSelectedWeakDimensions((current) =>
      current.includes(dim) ? current.filter((item) => item !== dim) : [...current, dim],
    )
  }

  async function createScript() {
    if (!draftContent.trim()) {
      setMessage("稿子内容不能为空。")
      return
    }
    setBusy("script")
    setMessage("")
    try {
      const result = await cheatApi<{ path: string }>("/api/cheat/scripts", {
        method: "POST",
        body: JSON.stringify({ title: draftTitle || "未命名稿子", content: draftContent, target_form: targetForm }),
      })
      setDraftTitle("")
      setDraftContent("")
      setSelectedScript(result.path)
      await loadDashboard(result.path)
      setMessage(`已保存最终稿：${result.path}`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function importScriptMarkdown() {
    const file = await pickMarkdownFile()
    if (!file) {
      return
    }
    setBusy("script-import")
    setMessage("")
    try {
      const content = await file.text()
      const result = await cheatApi<{ path: string; script?: CheatScript | null; existing?: boolean }>("/api/cheat/scripts/import-md", {
        method: "POST",
        body: JSON.stringify({ filename: file.name, content, target_form: targetForm }),
      })
      setScriptImportName(file.name)
      setSelectedScript(result.path)
      setPredictionTitle(result.script?.title || "")
      await loadDashboard(result.path)
      setMessage(`${result.existing ? "已选择已有稿子" : "已导入 Markdown 稿子"}：${file.name}`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function addCandidate() {
    if (!candidateTitle.trim()) {
      setMessage("选题标题不能为空。")
      return
    }
    setBusy("candidate")
    setMessage("")
    try {
      await cheatApi("/api/cheat/candidates", {
        method: "POST",
        body: JSON.stringify({
          title: candidateTitle,
          snapshot_text: candidateSnapshot || candidateTitle,
          tier: "tier2",
          source: "manual:smartdohub",
        }),
      })
      setCandidateTitle("")
      setCandidateSnapshot("")
      await loadDashboard()
      setMessage("已保存到统一选题池。")
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function importCandidateMarkdown() {
    const file = await pickMarkdownFile()
    if (!file) {
      return
    }
    setBusy("candidate-import")
    setMessage("")
    try {
      const content = await file.text()
      const result = await cheatApi<{ candidate_id?: string; candidate?: Candidate | null }>("/api/cheat/candidates/import-md", {
        method: "POST",
        body: JSON.stringify({ filename: file.name, content }),
      })
      setCandidateImportName(file.name)
      await loadDashboard()
      setMessage(`已导入选题 Markdown：${result.candidate?.title || result.candidate_id || file.name}`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function deleteCandidate(candidate: Candidate) {
    if (!candidate.id) {
      setMessage("这个选题缺少 id，无法删除。")
      return
    }
    if (!window.confirm(`确认删除选题“${candidate.title}”吗？`)) {
      return
    }
    setBusy(`candidate-delete:${candidate.id}`)
    setMessage("")
    try {
      await cheatApi(`/api/cheat/candidates/${encodeURIComponent(candidate.id)}`, { method: "DELETE" })
      if (scoringCandidateId === candidate.id) {
        setScoringCandidateId("")
        setCandidateScoreNotes("")
      }
      await loadDashboard()
      setMessage(`已删除选题：${candidate.title}`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function deleteScript(script: CheatScript) {
    if (!window.confirm(`确认删除最终稿“${script.title}”吗？`)) {
      return
    }
    setBusy(`script-delete:${script.path}`)
    setMessage("")
    try {
      await cheatApi(`/api/cheat/scripts/${encodeURIComponent(script.path)}`, { method: "DELETE" })
      if (selectedScript === script.path) {
        setSelectedScript("")
        setPredictionTitle("")
      }
      await loadDashboard()
      setMessage(`已删除最终稿：${script.title}`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function viewScript(script: CheatScript) {
    setBusy(`script-view:${script.path}`)
    setMessage("")
    try {
      const detail = await cheatApi<CheatScriptDetail>(`/api/cheat/scripts/${encodeURIComponent(script.path)}`)
      setScriptPreview(detail)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function loadScriptForRevision(scriptPath = selectedScript) {
    if (!scriptPath) {
      setMessage("请先选择一篇最终稿。")
      return
    }
    setBusy(`revision-load:${scriptPath}`)
    setMessage("")
    try {
      const detail = await cheatApi<CheatScriptDetail>(`/api/cheat/scripts/${encodeURIComponent(scriptPath)}`)
      setSelectedScript(detail.path)
      setRevisionTitle(detail.title)
      setSourceScriptContent(detail.content)
      setRevisionContent(detail.content)
      setSelectedRevisionParagraph(0)
      setRevisionSourcePath(detail.path)
      setRevisionPlan("")
      setPredictionTitle(detail.title || "")
      applyScriptScoreCache(detail.path)
      setMessage(`已载入修订区：${detail.name}`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function saveRevisionScript() {
    if (!revisionContent.trim()) {
      setMessage("修订稿内容不能为空。")
      return
    }
    setBusy("revision-save")
    setMessage("")
    try {
      const result = await cheatApi<{ path: string; script?: CheatScript }>("/api/cheat/scripts", {
        method: "POST",
        body: JSON.stringify({
          title: revisionTitle || predictionTitle || "未命名修订稿",
          content: revisionContent,
          target_form: targetForm,
        }),
      })
      const nextTitle = result.script?.title || revisionTitle || predictionTitle || ""
      setSelectedScript(result.path)
      setSelectedRevisionParagraph(0)
      setRevisionSourcePath(result.path)
      setSourceScriptContent(revisionContent)
      setRevisionPlan("")
      resetPredictionDraftForScript(nextTitle)
      await loadDashboard(result.path)
      setMessage(`修订版已保存并选中：${result.path}。现在可以重新打分、重新生成预测。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function runAiDimensionRevision(llm?: LlmRunSelection) {
    if (!selectedScript) {
      setMessage("请先选择一篇最终稿。")
      return
    }
    if (!selectedWeakDimensions.length) {
      setMessage("请至少选择一个需要补足的指标。")
      return
    }
    setBusy("ai-revision")
    setMessage("正在按低分指标补稿，结果会先放到修订区，不会自动保存。")
    try {
      const scriptForScore = dashboard?.scripts.find((item) => item.path === selectedScript)
      const scoreCache = scriptForScore?.score_caches?.[targetForm] || scriptForScore?.score_cache
      const result = await cheatApi<AiRevisionResult>("/api/cheat/ai-revision", {
        method: "POST",
        body: JSON.stringify({
          script_path: selectedScript,
          title: revisionTitle || predictionTitle || profileScripts.find((item) => item.path === selectedScript)?.title || "",
          script_text: revisionContent.trim() ? revisionContent : undefined,
          scores,
          target_dimensions: selectedWeakDimensions,
          target_form: targetForm,
          score_reasons: scoreCache?.reasons || {},
          llm,
        }),
      })
      setRevisionTitle(result.title || revisionTitle || predictionTitle)
      setRevisionContent(result.revised_markdown)
      setRevisionSourcePath(result.source_path || selectedScript)
      const dimensionLines = result.dimension_targets
        ? Object.entries(result.dimension_targets).map(([dim, text]) => `${dim}: ${text}`)
        : []
      const planText = [
        result.target_dimensions?.length ? `目标指标：${result.target_dimensions.join(" / ")}` : "",
        result.change_plan?.length ? `改动计划：\n${result.change_plan.map((item) => `- ${item}`).join("\n")}` : "",
        dimensionLines.length ? `指标补足：\n${dimensionLines.map((item) => `- ${item}`).join("\n")}` : "",
        result.risk_notes?.length ? `可能副作用：\n${result.risk_notes.map((item) => `- ${item}`).join("\n")}` : "",
      ]
        .filter(Boolean)
        .join("\n\n")
      setRevisionPlan(planText)
      setMessage(`AI 已按 ${selectedWeakDimensions.join(" / ")} 补稿。请检查修订区后另存新版本。模型：${result.llm?.model || "unknown"}。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function runAiParagraphRevision(llm?: LlmRunSelection) {
    if (!selectedScript) {
      setMessage("请先选择一篇最终稿。")
      return
    }
    if (!selectedWeakDimensions.length) {
      setMessage("请至少选择一个需要补足的指标。")
      return
    }
    const paragraph = revisionParagraphBlocks[selectedRevisionParagraph]
    if (!paragraph) {
      setMessage("请先在修订区选择一个段落。")
      return
    }
    setBusy("ai-paragraph-revision")
    setMessage("正在按低分指标润色当前段落，结果会直接写入修订区。")
    try {
      const scriptForScore = dashboard?.scripts.find((item) => item.path === selectedScript)
      const scoreCache = scriptForScore?.score_caches?.[targetForm] || scriptForScore?.score_cache
      const result = await cheatApi<AiRevisionResult>("/api/cheat/ai-revision", {
        method: "POST",
        body: JSON.stringify({
          script_path: selectedScript,
          title: revisionTitle || predictionTitle || profileScripts.find((item) => item.path === selectedScript)?.title || "",
          script_text: paragraph,
          scores,
          target_dimensions: selectedWeakDimensions,
          target_form: targetForm,
          score_reasons: scoreCache?.reasons || {},
          llm,
        }),
      })
      const revisedParagraph = result.revised_markdown.trim()
      const nextBlocks = [...revisionParagraphBlocks]
      nextBlocks[selectedRevisionParagraph] = revisedParagraph || paragraph
      setRevisionContent(nextBlocks.join("\n\n"))
      const planText = [
        `已润色第 ${selectedRevisionParagraph + 1} 段`,
        result.target_dimensions?.length ? `目标指标：${result.target_dimensions.join(" / ")}` : "",
        result.change_plan?.length ? `改动计划：\n${result.change_plan.map((item) => `- ${item}`).join("\n")}` : "",
      ]
        .filter(Boolean)
        .join("\n\n")
      setRevisionPlan(planText)
      setMessage(`AI 已按 ${selectedWeakDimensions.join(" / ")} 润色第 ${selectedRevisionParagraph + 1} 段。请检查修订区后另存新版本。模型：${result.llm?.model || "unknown"}。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  function editCandidateScore(candidate: Candidate) {
    const existingScores =
      candidate.scores_by_profile?.[activeTargetForm]?.scores ||
      (activeTargetForm === targetForm ? candidate.dimension_scores : undefined) ||
      {}
    const nextScores = { ...emptyProfileScores }
    dimensions.forEach((dim) => {
      nextScores[dim] = clampScore(Number(existingScores?.[dim] ?? emptyProfileScores[dim]))
    })
    setScoringCandidateId(candidate.id || "")
    setCandidateScores(nextScores)
    setCandidateScoreNotes("")
  }

  async function runAiCandidateScore(candidate: Candidate, llm?: LlmRunSelection) {
    if (!candidate.id) {
      setMessage("这个选题缺少 id，无法请求 AI 打分。")
      return
    }
    setBusy(`candidate-ai-score:${candidate.id}`)
    setMessage("")
    try {
      const result = await cheatApi<AiScoreResult & { candidate_id?: string }>(`/api/cheat/candidates/${encodeURIComponent(candidate.id)}/ai-score`, {
        method: "POST",
        body: JSON.stringify({ target_form: activeTargetForm, llm }),
      })
      setScoringCandidateId(candidate.id)
      setCandidateScores(result.scores)
      const reasonLines = dimensions
        .map((dim) => {
          const reasonText = result.reasons?.[dim]
          return reasonText ? `${dim}: ${reasonText}` : ""
        })
        .filter(Boolean)
      const notes = [
        result.summary ? `Summary: ${result.summary}` : "",
        reasonLines.join("\n"),
        result.revision_notes?.length ? `Revision:\n${result.revision_notes.map((item) => `- ${item}`).join("\n")}` : "",
      ]
        .filter(Boolean)
        .join("\n\n")
      setCandidateScoreNotes(notes)
      setMessage(`AI 已给出选题打分建议：${candidate.title}，综合分 ${result.composite}。确认后点“保存打分”。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function saveCandidateScore(candidate: Candidate) {
    if (!candidate.id) {
      setMessage("这个选题缺少 id，无法保存打分。")
      return
    }
    setBusy(`candidate-score:${candidate.id}`)
    setMessage("")
    try {
      const result = await cheatApi<{ composite: number }>(`/api/cheat/candidates/${encodeURIComponent(candidate.id)}/score`, {
        method: "POST",
        body: JSON.stringify({ target_form: activeTargetForm, scores: candidateScores }),
      })
      await loadDashboard()
      setScoringCandidateId("")
      setMessage(`选题打分已保存：${candidate.title}，${activeProfile.label}综合分 ${result.composite}。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function runBatchAiCandidateScore(llm?: LlmRunSelection) {
    if (!selectedCandidateIds.length) {
      setMessage("请先选中至少 1 篇素材。")
      return
    }
    setBusy("candidate-batch-score")
    setMessage("")
    try {
      const result = await cheatApi<BatchCandidateScoreResult>("/api/cheat/candidates/ai-score-batch", {
        method: "POST",
        body: JSON.stringify({ target_form: activeTargetForm, candidate_ids: selectedCandidateIds, llm }),
      })
      await loadDashboard()
      const failureText = result.failure_count
        ? `；失败 ${result.failure_count} 篇：${result.failures.map((item) => item.candidate_id).join("、")}`
        : ""
      setMessage(`并行 AI 打分已完成：成功 ${result.success_count} 篇${failureText}。已自动保存。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  function toggleCandidateSelection(candidate: Candidate) {
    if (!candidate.id) {
      return
    }
    setSelectedCandidateIds((current) =>
      current.includes(candidate.id!)
        ? current.filter((id) => id !== candidate.id)
        : [...current, candidate.id!],
    )
  }

  function toggleCandidateExpanded(candidate: Candidate) {
    if (!candidate.id) {
      return
    }
    setExpandedCandidateIds((current) =>
      current.includes(candidate.id!)
        ? current.filter((id) => id !== candidate.id)
        : [...current, candidate.id!],
    )
  }

  async function composeScriptFromCandidates(llm?: LlmRunSelection, targetOverride: "douyin_speech" | "wechat_article" = targetForm) {
    if (selectedCandidateIds.length < 2) {
      setMessage("至少选 2 篇素材，建议 3 到 4 篇。")
      return
    }
    if (selectedCandidateIds.length > 4) {
      setMessage("一次最多综合 4 篇素材。")
      return
    }
    setBusy("candidate-compose")
    setMessage("正在综合生成初稿，通常需要几十秒。")
    try {
      const result = await cheatApi<ComposeScriptResult>("/api/cheat/candidates/compose-script", {
        method: "POST",
        body: JSON.stringify({
          candidate_ids: selectedCandidateIds,
          title: composeTitle,
          goal: composeGoal,
          target_form: targetOverride,
          llm,
        }),
      })
      const nextScriptPath = result.script?.path || result.path || ""
      const nextTitle = result.script?.title || result.title || composeTitle || ""
      if (nextScriptPath) {
        setSelectedScript(nextScriptPath)
      }
      if (nextTitle) {
        setPredictionTitle(nextTitle)
      }
      setSelectedCandidateIds([])
      setComposeTitle("")
      setComposeGoal("")
      if (surface === "topics" && nextScriptPath) {
        rememberLoopFocus(targetOverride, nextScriptPath, "prediction")
        if (typeof window !== "undefined") {
          window.location.hash = targetOverride === "wechat_article" ? "wechat-loop" : "douyin-loop"
        }
        return
      }
      if (surface !== "topics") {
        setTab("prediction")
      }
      await loadDashboard(nextScriptPath || undefined)
      setMessage(`已根据 ${selectedCandidates.length} 篇素材生成${targetOverride === "wechat_article" ? "微信文章" : "抖音口播"}：${nextTitle || nextScriptPath}${result.angle ? `。中心角度：${result.angle}` : ""}`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function savePrediction() {
    if (!selectedScript) {
      setMessage("请先选择一篇最终稿。")
      return
    }
    if (probabilityTotal !== 100) {
      setMessage("概率分布必须合计 100%。")
      return
    }
    setBusy("prediction")
    setMessage("")
    try {
      const result = await cheatApi<{ prediction: Prediction }>("/api/cheat/predictions", {
        method: "POST",
        body: JSON.stringify({
          script_path: selectedScript,
          target_form: targetForm,
          title: predictionTitle || profileScripts.find((item) => item.path === selectedScript)?.title || "未命名预测",
          scores,
          bucket,
          probabilities,
          reason,
          factors,
          anchors,
          counterfactuals,
          hypothesis,
          blind_confirmed: blindConfirmed,
        }),
      })
      await loadDashboard()
      setRetroPrediction(result.prediction.path)
      setMessage(`发布前预测已保存：${result.prediction.path}`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function runAiScore(llm?: LlmRunSelection) {
    if (!selectedScript) {
      setMessage("请先选择一篇最终稿。")
      return
    }
    setBusy("ai-score")
    setMessage("")
    try {
      const result = await cheatApi<AiScoreResult>("/api/cheat/ai-score", {
        method: "POST",
        body: JSON.stringify({ script_path: selectedScript, target_form: targetForm, llm }),
      })
      setScores(result.scores)
      setSelectedWeakDimensions(dimensions.filter((dim) => clampScore(result.scores[dim]) <= (activeProfile.dimensions[dim]?.weakness_threshold ?? 3)))
      const reasonLines = dimensions
        .map((dim) => {
          const reasonText = result.reasons?.[dim]
          return reasonText ? `${dim}: ${reasonText}` : ""
        })
        .filter(Boolean)
      setFactors(reasonLines.join("\n"))
      setReason(result.summary || reason)
      setDashboard((current) =>
        current
          ? {
              ...current,
              scripts: current.scripts.map((script) =>
                script.path === selectedScript
                  ? {
                      ...script,
                      score_cache: {
                        scores: result.scores,
                        composite: result.composite,
                        reasons: result.reasons,
                        summary: result.summary,
                        revision_notes: result.revision_notes,
                        llm: result.llm,
                        updated_at: new Date().toISOString(),
                      },
                      score_caches: {
                        ...(script.score_caches || {}),
                        [targetForm]: {
                          scores: result.scores,
                          composite: result.composite,
                          reasons: result.reasons,
                          summary: result.summary,
                          revision_notes: result.revision_notes,
                          llm: result.llm,
                          updated_at: new Date().toISOString(),
                        },
                      },
                    }
                  : script,
              ),
            }
          : current,
      )
      setMessage(`AI 已给最终稿打分，综合分 ${result.composite}。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function runAiPrediction(llm?: LlmRunSelection) {
    if (!selectedScript) {
      setMessage("请先选择一篇最终稿。")
      return
    }
    setBusy("ai-prediction")
    setMessage("")
    try {
      const result = await cheatApi<AiPredictionResult>("/api/cheat/ai-prediction", {
        method: "POST",
        body: JSON.stringify({ script_path: selectedScript, target_form: targetForm, scores, llm }),
      })
      setPredictionTitle((current) => current || result.title || "")
      setBucket(result.bucket)
      setProbabilities(result.probabilities)
      setReason(result.reason)
      setFactors(result.factors)
      setAnchors(result.anchors)
      setCounterfactuals(result.counterfactuals)
      setHypothesis(result.hypothesis)
      setMessage(`AI 已生成发布前预测草稿。检查分数、档位和理由后，勾选确认并保存。模型：${result.llm?.model || "unknown"}。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function saveRetro() {
    if (!retroPrediction) {
      setMessage("请先选择一条发布前预测。")
      return
    }
    setBusy("retro")
    setMessage("")
    try {
      await cheatApi("/api/cheat/retro", {
        method: "POST",
        body: JSON.stringify({
          prediction_path: retroPrediction,
          target_form: targetForm,
          publish_url: publishUrl,
          actual: retroActual,
          top_comments: topComments,
          verified,
          disproved,
          new_observations: newObservations,
          data_source: "manual:smartdohub",
        }),
      })
      await loadDashboard()
      setMessage("复盘结果已保存。")
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  useEffect(() => {
    const loopFocus = surface === "loop" ? takeLoopFocus(targetForm) : null
    if (loopFocus?.tab) {
      setTab(loopFocus.tab as ContentLabTab)
    }
    loadDashboard(loopFocus?.script_path)
  }, [])

  useEffect(() => {
    const onHashChange = () => {
      const nextTab = readContentLabTabFromHash(surface, targetForm)
      if (nextTab && nextTab !== tab) {
        setTab(nextTab)
      }
      if (surface === "topics") {
        const nextTopicTargetForm = readTopicTargetFormFromHash()
        if (nextTopicTargetForm && nextTopicTargetForm !== topicTargetForm) {
          setTopicTargetForm(nextTopicTargetForm)
        }
      }
    }
    window.addEventListener("hashchange", onHashChange)
    return () => window.removeEventListener("hashchange", onHashChange)
  }, [surface, targetForm, tab, topicTargetForm])

  useEffect(() => {
    writeContentLabHashState(surface, targetForm, tab, surface === "topics" ? topicTargetForm : undefined)
  }, [surface, targetForm, tab, topicTargetForm])

  useEffect(() => {
    if (!pendingAiRun && !scriptPreview) return
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    const activeDialog = document.querySelector<HTMLElement>('[role="dialog"][aria-modal="true"]')
    activeDialog?.querySelector<HTMLElement>('button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])')?.focus()
    const handleDialogKeys = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setPendingAiRun(null)
        setScriptPreview(null)
        return
      }
      if (event.key !== "Tab") return
      const dialog = document.querySelector<HTMLElement>('[role="dialog"][aria-modal="true"]')
      if (!dialog) return
      const focusable = Array.from(dialog.querySelectorAll<HTMLElement>('button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'))
      if (!focusable.length) return
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (event.shiftKey && (document.activeElement === first || !dialog.contains(document.activeElement))) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && (document.activeElement === last || !dialog.contains(document.activeElement))) {
        event.preventDefault()
        first.focus()
      }
    }
    window.addEventListener("keydown", handleDialogKeys)
    return () => {
      window.removeEventListener("keydown", handleDialogKeys)
      previousFocus?.focus()
    }
  }, [pendingAiRun, scriptPreview])

  useEffect(() => {
    if (!revisionParagraphBlocks.length) {
      if (selectedRevisionParagraph !== 0) setSelectedRevisionParagraph(0)
      return
    }
    if (selectedRevisionParagraph >= revisionParagraphBlocks.length) {
      setSelectedRevisionParagraph(0)
    }
  }, [revisionParagraphBlocks, selectedRevisionParagraph])

  const baseMetrics = dashboard?.metrics
  const profileMetrics = baseMetrics?.profiles?.[targetForm]
  const metrics = profileMetrics ? { ...baseMetrics, ...profileMetrics } : baseMetrics
  const historicalSampleCount = historicalPredictionCount
  const isTopicPoolSurface = surface === "topics"
  const refreshLabel = isTopicPoolSurface ? "刷新选题池" : "刷新闭环"
  const primaryAction = pendingRetros.length
    ? {
        eyebrow: "现在该做",
        title: "完成发布后复盘",
        detail: `${pendingRetros[0].name} 已有发布前预测，下一步是填实际表现和验证/推翻点。`,
        button: "去发布后复盘",
        target: "retro",
      }
    : profileScripts.length
      ? {
          eyebrow: "现在该做",
          title: "完成发布前预测",
          detail: `${profileScripts[0].title || profileScripts[0].name} 已是最终稿，发布前先把分数、判断和概率保存下来。`,
          button: "去最终稿与预测",
          target: "prediction",
        }
      : historicalSampleCount
          ? {
              eyebrow: "现在该做",
              title: "准备下一篇最终稿",
              detail: `当前已有 ${historicalSampleCount} 条历史复盘样本，可作为当前闭环的参考基线。下一步准备一篇新稿并完成发布前预测。`,
              button: "去最终稿与预测",
              target: "prediction",
            }
          : {
              eyebrow: "现在该做",
              title: "先准备第一篇最终稿",
              detail: "闭环顺序是：最终稿、发布前预测、发布后复盘、升级评分标准。最终稿可来自统一选题池或手动导入。",
              button: "去最终稿与预测",
              target: "prediction",
            }

  return (
    <div className="space-y-5">
      <div className="flex justify-end">
        <Button variant="outline" onClick={() => loadDashboard()} disabled={busy === "load"} className="gap-2">
          {busy === "load" ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
          {refreshLabel}
        </Button>
      </div>

      {message ? (
        <StatusNotice
          message={message}
          tone={messageTone(message)}
          onDismiss={() => setMessage("")}
          action={messageTone(message) === "error" ? (
            <Button variant="outline" size="sm" onClick={() => loadDashboard().catch((error) => setMessage(error instanceof Error ? error.message : String(error)))}>
              重新加载
            </Button>
          ) : undefined}
        />
      ) : null}

      {pendingAiRun ? (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4" onMouseDown={(event) => { if (event.target === event.currentTarget) setPendingAiRun(null) }}>
          <div role="dialog" aria-modal="true" aria-labelledby="ai-model-picker-title" className="w-full max-w-lg rounded-md border bg-background p-5 shadow-xl">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 id="ai-model-picker-title" className="text-lg font-semibold">{pendingAiRun.title}</h2>
                <div className="mt-1 text-sm text-muted-foreground">{pendingAiRun.description}</div>
              </div>
              <Button variant="outline" size="sm" onClick={() => setPendingAiRun(null)}>
                取消
              </Button>
            </div>
            <div className="mt-4 grid gap-2">
              {llmProfiles.map((profile) => (
                <button
                  key={profile.id}
                  type="button"
                  onClick={() => {
                    const run = pendingAiRun.run
                    setPendingAiRun(null)
                    run({ profile_id: profile.id })
                  }}
                  disabled={!profile.configured}
                  className="grid gap-1 rounded-md border bg-card p-4 text-left transition-colors hover:border-primary disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{profile.name || profile.model || profile.id}</span>
                    {profile.id === defaultLlmProfileId ? <Badge variant="secondary">默认</Badge> : null}
                    <Badge variant={profile.configured ? "outline" : "secondary"}>{profile.configured ? "可用" : "缺少密钥"}</Badge>
                  </span>
                  <span className="break-all text-xs text-muted-foreground">{profile.model || "尚未填写模型名称"}</span>
                </button>
              ))}
            </div>
            <div className="mt-4 flex items-center justify-between gap-2 text-xs text-muted-foreground">
              <span>这里只选择模型预设；接口地址和密钥在 AI 设置里维护。</span>
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setPendingAiRun(null)
                  if (typeof window !== "undefined") {
                    window.location.hash = "ai-settings"
                  }
                }}
              >
                去设置
              </Button>
            </div>
          </div>
        </div>
      ) : null}

      {scriptPreview ? (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4" onMouseDown={(event) => { if (event.target === event.currentTarget) setScriptPreview(null) }}>
          <div role="dialog" aria-modal="true" aria-labelledby="script-preview-title" className="flex max-h-[88vh] w-full max-w-4xl flex-col rounded-md border bg-background shadow-xl">
            <div className="flex flex-col gap-3 border-b p-5 md:flex-row md:items-start md:justify-between">
              <div className="min-w-0">
                <h2 id="script-preview-title" className="truncate text-lg font-semibold">{scriptPreview.title}</h2>
                <div className="mt-2 flex flex-wrap gap-2">
                  <Badge variant="outline">{scriptPreview.char_count} 字</Badge>
                  <Badge variant="outline">{formatDate(scriptPreview.updated_at)}</Badge>
                </div>
              </div>
              <Button variant="outline" size="sm" onClick={() => setScriptPreview(null)}>
                关闭
              </Button>
            </div>
            <pre className="min-h-0 flex-1 overflow-auto whitespace-pre-wrap p-5 text-sm leading-7">
              {scriptPreview.content}
            </pre>
          </div>
        </div>
      ) : null}

      <Tabs value={tab} onValueChange={(value) => setTab(value as ContentLabTab)} className="space-y-5">
        {isTopicPoolSurface ? null : (
          <div className="overflow-x-auto border-b">
          <TabsList className="h-auto w-max justify-start gap-3 rounded-none bg-transparent p-0 sm:gap-5">
            <TabsTrigger value="today" className="gap-2 rounded-none border-b border-transparent px-1 pb-3 pt-1 shadow-none data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none">
              <Gauge className="h-3.5 w-3.5" />
              首页
            </TabsTrigger>
            <TabsTrigger value="prediction" className="gap-2 rounded-none border-b border-transparent px-1 pb-3 pt-1 shadow-none data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none">
              <Target className="h-3.5 w-3.5" />
              <span className="sm:hidden">预测</span><span className="hidden sm:inline">最终稿与预测</span>
            </TabsTrigger>
            <TabsTrigger value="retro" className="gap-2 rounded-none border-b border-transparent px-1 pb-3 pt-1 shadow-none data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none">
              <CheckCircle2 className="h-3.5 w-3.5" />
              复盘
            </TabsTrigger>
            <TabsTrigger value="rubric" className="gap-2 rounded-none border-b border-transparent px-1 pb-3 pt-1 shadow-none data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none">
              <BarChart3 className="h-3.5 w-3.5" />
              <span className="sm:hidden">标准</span><span className="hidden sm:inline">评分标准</span>
            </TabsTrigger>
          </TabsList>
          </div>
        )}

        {metrics && !isTopicPoolSurface ? (
            <Card className="border-primary/20">
              <CardContent className="grid gap-5 p-5 xl:grid-cols-[minmax(360px,1fr)_1.4fr] xl:items-center">
                <div>
                  <div className="text-xs font-medium uppercase text-muted-foreground">{primaryAction.eyebrow}</div>
                  <div className="mt-2 text-2xl font-semibold">{primaryAction.title}</div>
                  <div className="mt-2 max-w-xl text-sm text-muted-foreground">{primaryAction.detail}</div>
                  <Button onClick={() => setTab(primaryAction.target as ContentLabTab)} className="mt-4 gap-2">
                    {primaryAction.button}
                    <ArrowRight className="h-4 w-4" />
                  </Button>
                </div>
                <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-md bg-border md:grid-cols-5">
                  <SummaryMetric label="阶段" value={formatSystemState(metrics.mode)} detail={`可信度 ${formatSystemState(metrics.confidence)}`} />
                  <SummaryMetric label="校准样本" value={`${metrics.calibration_samples}/5`} detail={`历史 ${metrics.historical_sample_count}`} />
                  <SummaryMetric label="发布前预测" value={realPredictionCount} detail={`待复盘 ${pendingRetros.length}`} />
                  <SummaryMetric label="历史样本" value={historicalSampleCount} detail="已确认" />
                  <SummaryMetric label="最终稿" value={profileScripts.length} detail={formatSystemState(metrics.benchmark_status)} />
                </dl>
              </CardContent>
            </Card>
        ) : null}

        <TabsContent value="today">
          <div className="grid gap-5 xl:grid-cols-[1fr_420px]">
            <Card>
              <CardHeader>
                <CardTitle>一轮内容实验</CardTitle>
                <CardDescription>闭环工作台只负责最终稿、预测与复盘，不再内嵌统一选题池。</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                <WorkflowStep
                  index="1"
                  title="准备最终稿并打分"
                  detail={`当前综合分 ${composite}/10；选择稿件后可以更新评分。`}
                  active={!pendingRetros.length}
                  done={Boolean(realPredictionCount)}
                  onClick={() => setTab("prediction")}
                />
                <WorkflowStep
                  index="2"
                  title="发布前保存预测"
                  detail={`已保存 ${realPredictionCount} 条发布前预测；历史复盘在第 3 步查看`}
                  active={Boolean(profileScripts.length && !realPredictionCount && !pendingRetros.length)}
                  done={Boolean(realPredictionCount)}
                  onClick={() => setTab("prediction")}
                />
                <WorkflowStep
                  index="3"
                  title="发布后登记实绩并复盘"
                  detail={`${pendingRetros.length} 篇等待复盘；已发布历史样本可直接导入，不用手填`}
                  active={Boolean(pendingRetros.length)}
                  done={Boolean(metrics?.calibration_samples)}
                  onClick={() => setTab("retro")}
                />
                <WorkflowStep
                  index="4"
                  title="满 5 篇后升级评分标准"
                  detail={`还差 ${Math.max(0, 5 - (metrics?.calibration_samples || 0))} 篇复盘`}
                  active={Boolean(metrics?.calibration_samples && metrics.calibration_samples >= 5)}
                  done={Boolean(metrics?.calibration_samples && metrics.calibration_samples >= 5)}
                  onClick={() => setTab("rubric")}
                />
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>当前队列</CardTitle>
                <CardDescription>这些数字决定今天入口，不需要先读文档。</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4 text-sm">
                {pendingRetros.length ? (
                  <ActionLine tone="warn" text={`优先复盘：${pendingRetros[0].name}`} />
                ) : profileScripts.length ? (
                  <ActionLine tone="ok" text={`下一步做发布前预测：${profileScripts[0].title || profileScripts[0].name}`} />
                ) : historicalSampleCount ? (
                  <ActionLine tone="ok" text={`已有 ${historicalSampleCount} 条历史样本；下一步准备一篇新稿并做发布前预测`} />
                ) : (
                  <ActionLine tone="warn" text="没有最终稿，先准备第一篇可发布内容" />
                )}
                <div className="grid gap-3">
                  <QueueItem icon={<PenLine className="h-4 w-4" />} title="最终稿" value={`${profileScripts.length || 0}`} detail="可做发布前预测" />
                  <QueueItem icon={<Flame className="h-4 w-4" />} title="历史样本" value={`${historicalSampleCount || 0}`} detail="手动确认后的最终快照" />
                  <QueueItem
                    icon={<CircleAlert className="h-4 w-4" />}
                    title="待复盘"
                    value={`${pendingRetros.length}`}
                    detail={pendingRetros.length ? "先处理这里" : "当前清空"}
                  />
                  <QueueItem icon={<ClipboardList className="h-4 w-4" />} title="待发布" value={`${metrics?.buffer_count || 0}`} detail="已做预测但未发布" />
                </div>
                {metrics?.calibration_samples && metrics.calibration_samples >= 5 ? (
                  <ActionLine tone="ok" text="已达到第一次升级评分标准的样本门槛" />
                ) : (
                  <ActionLine tone="plain" text={`还差 ${Math.max(0, 5 - (metrics?.calibration_samples || 0))} 篇复盘完成初始校准`} />
                )}
              </CardContent>
            </Card>
          </div>

          {publishedPredictionRecords.length || historicalRetroRecords.length ? (
          <div className="grid gap-5 xl:grid-cols-2">
            {publishedPredictionRecords.length ? <Card>
              <CardHeader>
                <CardTitle>发布前预测</CardTitle>
                <CardDescription>这里仅显示发布前保存的预测；它们发布后会进入复盘。</CardDescription>
              </CardHeader>
              <CardContent>
                <PredictionRecordList
                  predictions={publishedPredictionRecords}
                  onOpen={openPredictionRecord}
                  onDelete={deletePredictionRecord}
                  deletingPath={busy.startsWith("prediction-delete:") ? busy.slice("prediction-delete:".length) : ""}
                  emptyText="还没有保存过发布前预测。"
                />
              </CardContent>
            </Card> : null}
            {historicalRetroRecords.length ? <Card>
              <CardHeader>
                <CardTitle>历史复盘</CardTitle>
                <CardDescription>这里显示已导入的已发布历史样本；它们不计入发布前预测准确率。</CardDescription>
              </CardHeader>
              <CardContent>
                <PredictionRecordList
                  predictions={historicalRetroRecords}
                  onOpen={openPredictionRecord}
                  onDelete={deletePredictionRecord}
                  deletingPath={busy.startsWith("prediction-delete:") ? busy.slice("prediction-delete:".length) : ""}
                  emptyText="还没有历史复盘样本。"
                />
              </CardContent>
            </Card> : null}
          </div>
          ) : null}
        </TabsContent>

        <TabsContent value="rubric">
          <div className="grid gap-5 xl:grid-cols-[440px_1fr]">
            <ScorePanel scores={scores} setScores={setScores} composite={composite} profile={activeProfile} />
            <Card>
              <CardHeader>
                <CardTitle>当前评分标准</CardTitle>
                <CardDescription>{activeProfile.label}当前使用的评分标准；打分动作在“最终稿”页完成。</CardDescription>
              </CardHeader>
              <CardContent>
                <pre className="max-h-[680px] overflow-auto whitespace-pre-wrap rounded-md border bg-background p-4 text-xs leading-6 text-muted-foreground">
                  {activeRubricText || "尚未读取到当前评分标准。"}
                </pre>
              </CardContent>
            </Card>
          </div>
        </TabsContent>

        <TabsContent value="prediction">
          <div className="grid gap-5 xl:grid-cols-[minmax(420px,0.95fr)_minmax(520px,1.05fr)]">
            <div className="space-y-5">
              <Card>
                <CardHeader>
                  <CardTitle>准备最终稿</CardTitle>
                  <CardDescription>已有 Markdown 就直接选文件导入；没有文件再粘贴正文。生成稿自动进入这里，继续做评分驱动微调。</CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="grid gap-2">
                    <Button variant="outline" onClick={importScriptMarkdown} disabled={busy === "script-import"} className="w-full gap-2">
                      {busy === "script-import" ? <Loader2 className="h-4 w-4 animate-spin" /> : <FilePlus2 className="h-4 w-4" />}
                      选择 MD 导入最终稿
                    </Button>
                    {scriptImportName ? <div className="text-xs text-muted-foreground">最近导入：{scriptImportName}</div> : null}
                    <div className="text-xs text-muted-foreground">导入后会保存一份本地副本，避免后续流程改动原文件。</div>
                  </div>
                  <div className="flex items-center gap-3 text-xs text-muted-foreground">
                    <div className="h-px flex-1 bg-border" />
                    <span>或粘贴新稿</span>
                    <div className="h-px flex-1 bg-border" />
                  </div>
                  <Input value={draftTitle} onChange={(event) => setDraftTitle(event.target.value)} placeholder="标题" />
                  <Textarea value={draftContent} onChange={(event) => setDraftContent(event.target.value)} placeholder="粘贴最终稿" className="min-h-[220px]" />
                  <Button onClick={createScript} disabled={busy === "script"} className="w-full gap-2">
                    {busy === "script" ? <Loader2 className="h-4 w-4 animate-spin" /> : <FilePlus2 className="h-4 w-4" />}
                    保存为最终稿
                  </Button>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>当前稿与评分</CardTitle>
                  <CardDescription>左侧始终展示当前成稿、评分和低分项；右侧修订区基于这些信息改稿。</CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_220px]">
                    <label className="grid min-w-0 gap-1 text-sm">
                      <span className="font-medium">当前最终稿</span>
                      <select
                        value={selectedScript}
                        onChange={(event) => {
                          const script = profileScripts.find((item) => item.path === event.target.value)
                          setSelectedScript(event.target.value)
                          setSourceScriptContent("")
                          setPredictionTitle(script?.title || "")
                          applyScriptScoreCache(event.target.value)
                        }}
                        className="h-10 w-full min-w-0 truncate rounded-md border bg-background px-3 text-sm"
                      >
                        {profileScripts.map((script) => (
                          <option key={script.path} value={script.path}>
                            {script.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <Button
                      variant="outline"
                      onClick={() => loadScriptForRevision()}
                      disabled={!selectedScript || busy.startsWith("revision-load")}
                      className="self-end gap-2"
                    >
                      {busy.startsWith("revision-load") ? <Loader2 className="h-4 w-4 animate-spin" /> : <PenLine className="h-4 w-4" />}
                      载入到修订区
                    </Button>
                  </div>
                  {selectedScriptRecord ? (
                    <div className="flex flex-wrap gap-2 text-xs text-muted-foreground">
                      <Badge variant="outline">{selectedScriptRecord.char_count} 字</Badge>
                      <Badge variant="outline">{formatDate(selectedScriptRecord.updated_at)}</Badge>
                      {selectedScriptRecord.score_caches?.[targetForm] || selectedScriptRecord.score_cache ? (
                        <Badge variant="secondary">已缓存打分 {(selectedScriptRecord.score_caches?.[targetForm] || selectedScriptRecord.score_cache)?.composite}</Badge>
                      ) : (
                        <Badge variant="outline">未缓存打分</Badge>
                      )}
                    </div>
                  ) : null}
                  <ScorePanel scores={scores} setScores={setScores} composite={composite} profile={activeProfile} compact />
                  <div className="rounded-md border bg-muted/20 p-3 text-sm text-muted-foreground">
                    当前弱项：{weakDimensions.map((dim) => `${activeDimensionLabels[dim]} ${scores[dim]}/5`).join(" / ")}
                  </div>
                  <div className="max-h-[420px] overflow-auto whitespace-pre-wrap rounded-md border bg-background p-4 text-sm leading-7">
                    {selectedScriptRecord ? (
                      selectedScriptRecord.path === revisionSourcePath && sourceScriptContent.trim()
                        ? sourceScriptContent
                        : scriptPreview?.path === selectedScriptRecord.path
                          ? scriptPreview.content
                          : "点击“载入到修订区”后即可开始对照修改。"
                    ) : (
                      "还没有最终稿。"
                    )}
                  </div>
                  {selectedScriptRecord ? (
                    <Button
                      variant="outline"
                      onClick={() => viewScript(selectedScriptRecord)}
                      disabled={busy === `script-view:${selectedScriptRecord.path}`}
                      className="w-full gap-2"
                    >
                      {busy === `script-view:${selectedScriptRecord.path}` ? <Loader2 className="h-4 w-4 animate-spin" /> : <BookOpen className="h-4 w-4" />}
                      查看当前稿全文
                    </Button>
                  ) : null}
                </CardContent>
              </Card>
            </div>

            <div className="space-y-5">
              <Card>
                <CardHeader>
                  <CardTitle>指标驱动修订区</CardTitle>
                  <CardDescription>右侧负责整篇改稿、段落级 AI 润色和人工微调。完成后另存新版本，再重新打分与预测。</CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  {revisionSourcePath ? <div className="break-all text-xs text-muted-foreground">修订来源：{revisionSourcePath}</div> : null}
                  <Input value={revisionTitle} onChange={(event) => setRevisionTitle(event.target.value)} placeholder="修订稿标题" />
                  <Button
                    variant="outline"
                    onClick={() => setSelectedWeakDimensions(weakDimensions)}
                    className="w-full gap-2"
                  >
                    选中当前弱项
                  </Button>
                  <div className="rounded-md border bg-muted/20 p-3">
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                      <div>
                        <div className="text-sm font-medium">按指标补足</div>
                        <div className="mt-1 text-xs text-muted-foreground">
                          勾选要补的维度；可以整篇补稿，也可以只润色一个段落。
                        </div>
                      </div>
                      <Badge variant="outline">按弱项改，不直接覆写原稿</Badge>
                    </div>
                    <div className="mt-3 grid gap-2 sm:grid-cols-2">
                      {dimensions.map((dim) => {
                        const selected = selectedWeakDimensions.includes(dim)
                        const weak = weakDimensions.includes(dim)
                        return (
                          <button
                            key={dim}
                            type="button"
                            onClick={() => toggleWeakDimension(dim)}
                            className={`rounded-md border p-3 text-left text-sm transition-colors ${
                              selected ? "border-primary bg-primary/5" : "bg-background hover:bg-muted/40"
                            }`}
                          >
                            <span className="flex items-center justify-between gap-2">
                              <span className="font-mono font-medium">{dim}</span>
                              <Badge variant={weak ? "secondary" : "outline"}>{scores[dim]}/5</Badge>
                            </span>
                            <span className="mt-1 block text-xs text-muted-foreground">{activeDimensionLabels[dim]}</span>
                          </button>
                        )
                      })}
                    </div>
                    <div className="mt-3 grid gap-2 md:grid-cols-2">
                      <Button
                        variant="outline"
                        onClick={() => openAiModelPicker("按指标补稿", "选择这次用于针对低分指标修订整篇正文的模型预设。", runAiDimensionRevision)}
                        disabled={busy === "ai-revision" || !selectedScript || !selectedWeakDimensions.length}
                        className="gap-2"
                      >
                        {busy === "ai-revision" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                        整篇按弱项补稿
                      </Button>
                      <Button
                        variant="outline"
                        onClick={() => openAiModelPicker("按段落润色", "选择这次用于润色当前段落的模型预设。", runAiParagraphRevision)}
                        disabled={busy === "ai-paragraph-revision" || !selectedScript || !selectedWeakDimensions.length || !revisionParagraphBlocks.length}
                        className="gap-2"
                      >
                        {busy === "ai-paragraph-revision" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                        按段落 AI 润色
                      </Button>
                    </div>
                  </div>
                  {revisionPlan ? (
                    <pre className="max-h-56 overflow-auto whitespace-pre-wrap rounded-md border bg-background p-3 text-xs leading-5 text-muted-foreground">
                      {revisionPlan}
                    </pre>
                  ) : null}
                  {revisionParagraphBlocks.length ? (
                    <div className="rounded-md border bg-background p-3">
                      <div className="mb-2 text-sm font-medium">段落导航</div>
                      <div className="grid gap-2">
                        {revisionParagraphBlocks.map((block, index) => (
                          <button
                            key={`${index}-${block.slice(0, 12)}`}
                            type="button"
                            onClick={() => setSelectedRevisionParagraph(index)}
                            className={`rounded-md border px-3 py-2 text-left text-sm transition-colors ${
                              selectedRevisionParagraph === index ? "border-primary bg-primary/5" : "hover:bg-muted/40"
                            }`}
                          >
                            <div className="flex items-center justify-between gap-3">
                              <span className="font-medium">第 {index + 1} 段</span>
                              <Badge variant={selectedRevisionParagraph === index ? "secondary" : "outline"}>{block.length} 字</Badge>
                            </div>
                            <div className="mt-1 line-clamp-2 text-xs text-muted-foreground">{block}</div>
                          </button>
                        ))}
                      </div>
                    </div>
                  ) : null}
                  <Textarea
                    value={revisionContent}
                    onChange={(event) => setRevisionContent(event.target.value)}
                    placeholder="载入当前稿后在这里手动微调正文；也可以先选弱项，再让 AI 整篇补稿或按段落润色"
                    className="min-h-[300px] font-mono text-sm leading-6"
                  />
                  <Button onClick={saveRevisionScript} disabled={busy === "revision-save" || !revisionContent.trim()} className="w-full gap-2">
                    {busy === "revision-save" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                    另存修订版，进入再预测
                  </Button>
                  <div className="rounded-md border bg-muted/20 p-3 text-xs text-muted-foreground">
                    保存后会自动选中新版本，并清空上一轮档位、概率、反事实和 blind 确认。
                  </div>
                </CardContent>
              </Card>
              <Card>
                <CardHeader>
                  <div className="flex flex-col gap-3 xl:flex-row xl:items-start xl:justify-between">
                    <div>
                      <CardTitle>发布前预测</CardTitle>
                      <CardDescription>微调完成后，再基于最新版本重新打分、生成预测草稿并保存。</CardDescription>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => openAiModelPicker("给最终稿打分", "选择这次用于评分的模型预设。", runAiScore)}
                        disabled={busy === "ai-score" || !selectedScript}
                        className="gap-2"
                      >
                        {busy === "ai-score" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                        给最终稿打分
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => openAiModelPicker("生成预测草稿", "选择这次用于生成发布前预测的模型预设。", runAiPrediction)}
                        disabled={busy === "ai-prediction" || !selectedScript}
                        className="gap-2"
                      >
                        {busy === "ai-prediction" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                        生成预测草稿
                      </Button>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="space-y-4">
                  <label className="grid min-w-0 gap-1 text-sm">
                    <span className="font-medium">文章标题</span>
                    <Input value={predictionTitle} onChange={(event) => setPredictionTitle(event.target.value)} className="min-w-0" />
                  </label>
                <div className="grid gap-3 md:grid-cols-[220px_1fr]">
                  <label className="grid gap-1 text-sm">
                    <span className="font-medium">表现档位</span>
                    <Input value={bucket} onChange={(event) => setBucket(event.target.value)} />
                  </label>
                  <label className="grid gap-1 text-sm">
                    <span className="font-medium">一句话判断</span>
                    <Input value={reason} onChange={(event) => setReason(event.target.value)} placeholder="为什么判断会落在这个档位" />
                  </label>
                </div>

                <div className="grid gap-2">
                  <div className="flex items-center justify-between">
                    <div className="text-sm font-medium">概率分布</div>
                    <Badge variant={probabilityTotal === 100 ? "secondary" : "outline"}>合计 {probabilityTotal}%</Badge>
                  </div>
                  <div className="grid gap-2 md:grid-cols-5">
                    {probabilities.map((item, index) => (
                      <div key={index} className="grid gap-1 rounded-md border bg-background p-2">
                        <Input
                          value={item.label}
                          onChange={(event) =>
                            setProbabilities((current) =>
                              current.map((entry, itemIndex) => (itemIndex === index ? { ...entry, label: event.target.value } : entry)),
                            )
                          }
                        />
                        <Input
                          type="number"
                          min={0}
                          max={100}
                          value={item.value}
                          onChange={(event) =>
                            setProbabilities((current) =>
                              current.map((entry, itemIndex) => (itemIndex === index ? { ...entry, value: Number(event.target.value) } : entry)),
                            )
                          }
                        />
                      </div>
                    ))}
                  </div>
                </div>

                <div className="grid gap-3 xl:grid-cols-2">
                  <Textarea value={factors} onChange={(event) => setFactors(event.target.value)} placeholder="为什么这么判断：列关键理由" className="min-h-[120px]" />
                  <Textarea value={anchors} onChange={(event) => setAnchors(event.target.value)} placeholder="和哪几篇历史样本类似；没有就写 N/A 原因" className="min-h-[120px]" />
                  <Textarea value={counterfactuals} onChange={(event) => setCounterfactuals(event.target.value)} placeholder="什么情况会让这篇表现超预期或低于预期" className="min-h-[120px]" />
                  <Textarea value={hypothesis} onChange={(event) => setHypothesis(event.target.value)} placeholder="这次最想验证的一个写作假设" className="min-h-[120px]" />
                </div>

                <label className="flex items-start gap-2 rounded-md border bg-background p-3 text-sm">
                  <input type="checkbox" checked={blindConfirmed} onChange={(event) => setBlindConfirmed(event.target.checked)} className="mt-1" />
                  <span>确认写入前没有看过这条内容的实际播放、点赞、评论、转发等后验数据。</span>
                </label>
                <div className="rounded-md border bg-muted/20 p-3 text-sm text-muted-foreground">
                  AI 只负责填草稿，不会自动保存。你检查分数、档位、概率和反事实后，再保存发布前预测。
                </div>
                <Button onClick={savePrediction} disabled={busy === "prediction"} className="gap-2">
                  {busy === "prediction" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                  保存发布前预测
                </Button>
                </CardContent>
              </Card>
            </div>
          </div>
          <Card>
            <CardHeader>
              <CardTitle>当前最终稿</CardTitle>
              <CardDescription>这里只列出已保存的最终稿。已被预测引用的稿子不能直接删除。</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-3">
              {profileScripts.length ? (
                profileScripts.map((script) => (
                  <div key={script.path} className="rounded-md border bg-background p-4">
                    <div className="flex flex-col gap-3 xl:flex-row xl:items-start xl:justify-between">
                      <div className="min-w-0">
                        <div className="font-medium">{script.title}</div>
                        <div className="mt-1 text-sm text-muted-foreground">{script.name}</div>
                        <div className="mt-2 flex flex-wrap gap-2">
                          <Badge variant="outline">{script.char_count} 字</Badge>
                          <Badge variant="outline">{formatDate(script.updated_at)}</Badge>
                          {script.score_caches?.[targetForm] || script.score_cache ? <Badge variant="secondary">已缓存打分 {(script.score_caches?.[targetForm] || script.score_cache)?.composite}</Badge> : <Badge variant="outline">未缓存打分</Badge>}
                        </div>
                        <div className="mt-2 break-all font-mono text-xs text-muted-foreground">{script.path}</div>
                      </div>
                      <div className="flex gap-2">
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => viewScript(script)}
                          disabled={busy === `script-view:${script.path}`}
                          className="gap-2"
                        >
                          {busy === `script-view:${script.path}` ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <BookOpen className="h-3.5 w-3.5" />}
                          查看
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => loadScriptForRevision(script.path)}
                          disabled={busy === `revision-load:${script.path}`}
                          className="gap-2"
                        >
                          {busy === `revision-load:${script.path}` ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <PenLine className="h-3.5 w-3.5" />}
                          修订
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => {
                            setSelectedScript(script.path)
                            setPredictionTitle(script.title || "")
                            applyScriptScoreCache(script.path)
                          }}
                        >
                          选中
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => deleteScript(script)}
                          disabled={busy === `script-delete:${script.path}`}
                          className="gap-2"
                        >
                          {busy === `script-delete:${script.path}` ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Trash2 className="h-3.5 w-3.5" />}
                          删除
                        </Button>
                      </div>
                    </div>
                  </div>
                ))
              ) : (
                <div className="rounded-md border border-dashed bg-muted/20 p-8 text-center text-sm text-muted-foreground">还没有最终稿。</div>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>已保存的发布前预测</CardTitle>
              <CardDescription>这里只显示发布前预测；公众号历史复盘在“复盘”页查看。</CardDescription>
            </CardHeader>
            <CardContent>
              <PredictionRecordList
                predictions={publishedPredictionRecords}
                onOpen={openPredictionRecord}
                onDelete={deletePredictionRecord}
                deletingPath={busy.startsWith("prediction-delete:") ? busy.slice("prediction-delete:".length) : ""}
                emptyText="还没有保存过发布前预测。"
              />
            </CardContent>
          </Card>
        </TabsContent>

        {showCandidatesTab ? (
        <TabsContent value="candidates">
          <div className={`grid gap-5 ${candidatePool.length ? "xl:grid-cols-[420px_1fr]" : "max-w-3xl"}`}>
            <div className="space-y-5">
              <Card>
              <CardHeader>
                <CardTitle>保存选题素材</CardTitle>
                <CardDescription>把文章链接、灵感或角度放进统一选题池；后续可打分、再从几篇素材里综合出一篇新稿。</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                <label className="grid gap-1.5 text-sm">
                  <span className="font-medium">选题标题</span>
                  <Input value={candidateTitle} onChange={(event) => setCandidateTitle(event.target.value)} placeholder="用一句话概括这个选题" />
                </label>
                <label className="grid gap-1.5 text-sm">
                  <span className="font-medium">素材摘要、角度或链接</span>
                  <Textarea value={candidateSnapshot} onChange={(event) => setCandidateSnapshot(event.target.value)} placeholder="记录值得展开的事实、观点和来源" className="min-h-[180px]" />
                </label>
                <div className="grid gap-2">
                  <Button onClick={addCandidate} disabled={busy === "candidate"} className="w-full gap-2">
                    {busy === "candidate" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Lightbulb className="h-4 w-4" />}
                    保存到统一选题池
                  </Button>
                  <Button variant="outline" onClick={importCandidateMarkdown} disabled={busy === "candidate-import"} className="w-full gap-2">
                    {busy === "candidate-import" ? <Loader2 className="h-4 w-4 animate-spin" /> : <FilePlus2 className="h-4 w-4" />}
                    选择 MD 导入选题
                  </Button>
                </div>
                {candidateImportName ? <div className="text-xs text-muted-foreground">最近导入：{candidateImportName}</div> : null}
              </CardContent>
            </Card>

              {candidatePool.length ? (
              <Card>
                <CardHeader>
                  <CardTitle>综合生成最终稿</CardTitle>
                  <CardDescription>先确定当前目标闭环，再从 2 到 4 篇素材里综合出一篇新稿；生成后直接进入对应闭环的“最终稿与预测”。</CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  {surface === "topics" ? (
                    <div className="rounded-md border bg-background p-3 text-sm">
                      <div className="text-xs font-medium text-muted-foreground">当前目标闭环</div>
                      <Tabs value={activeTargetForm} onValueChange={(value) => setTopicTargetForm(value as TargetForm)} className="mt-2">
                        <TabsList className="grid w-full max-w-[280px] grid-cols-2">
                          {topicProfiles.map((profileId) => {
                            const profile = profiles[profileId] || fallbackProfile(profileId)
                            return (
                              <TabsTrigger key={profileId} value={profileId}>
                                {profile.label}
                              </TabsTrigger>
                            )
                          })}
                        </TabsList>
                      </Tabs>
                      <div className="mt-2 text-xs text-muted-foreground">
                        统一选题池会按这个目标闭环的评分标准排序；如果要做“微信素材生成抖音稿”或“抖音素材生成微信稿”，就在这里切换目标。
                      </div>
                    </div>
                  ) : null}
                  <div className="rounded-md border bg-muted/20 p-3 text-sm">
                    当前已选 <span className="font-medium">{selectedCandidates.length}</span> 篇
                  </div>
                  {selectedCandidates.length ? (
                    <div className="flex flex-wrap gap-2">
                      {selectedCandidates.map((item) => (
                        <Badge key={item.id || item.title} variant="secondary">
                          {item.title}
                        </Badge>
                      ))}
                    </div>
                  ) : (
                    <div className="rounded-md border border-dashed bg-muted/20 p-4 text-sm text-muted-foreground">先在右侧勾选 2 到 4 篇素材。</div>
                  )}
                  <label className="grid gap-1.5 text-sm">
                    <span className="font-medium">新稿标题（可选）</span>
                    <Input value={composeTitle} onChange={(event) => setComposeTitle(event.target.value)} placeholder="留空时由 AI 拟定" />
                  </label>
                  <label className="grid gap-1.5 text-sm">
                    <span className="font-medium">希望强化的方向（可选）</span>
                    <Textarea
                      value={composeGoal}
                      onChange={(event) => setComposeGoal(event.target.value)}
                      placeholder="例如目标读者、关键论点或表达风格"
                      className="min-h-[110px]"
                    />
                  </label>
                  <div className="flex flex-wrap gap-2">
                    <Button variant="outline" onClick={() => setSelectedCandidateIds([])} disabled={!selectedCandidateIds.length}>
                      清空已选
                    </Button>
                    <Button
                      variant="outline"
                      onClick={() => openAiModelPicker("并行 AI 打分", "选择这次用于统一选题池批量打分的模型预设。", runBatchAiCandidateScore)}
                      disabled={busy === "candidate-batch-score" || !selectedCandidateIds.length}
                      className="gap-2"
                    >
                      {busy === "candidate-batch-score" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                      并行 AI 打分
                    </Button>
                    <Button
                      onClick={() =>
                        openAiModelPicker(
                          surface === "topics" ? `生成并进入${activeProfile.label}闭环` : "综合生成初稿",
                          surface === "topics"
                            ? `选择这次用于生成${activeProfile.label}稿件的模型预设。`
                            : "选择这次用于写作生成的模型预设。",
                          (llm) => composeScriptFromCandidates(llm, activeTargetForm),
                        )
                      }
                      disabled={busy === "candidate-compose" || selectedCandidateIds.length < 2}
                      className="gap-2"
                    >
                      {busy === "candidate-compose" ? <Loader2 className="h-4 w-4 animate-spin" /> : <PenLine className="h-4 w-4" />}
                      {busy === "candidate-compose" ? "生成中..." : surface === "topics" ? `生成并进入${activeProfile.label}闭环` : `生成${activeProfile.label}`}
                    </Button>
                  </div>
                  <div className="text-xs text-muted-foreground">
                    {surface === "topics" ? `当前会生成${activeProfile.label}稿件，并自动跳到对应一级闭环页的“最终稿与预测”。` : "生成后会自动进入“最终稿与预测”，继续做打分和发布前预测。"}
                  </div>
                </CardContent>
              </Card>
              ) : (
                <div className="rounded-md border border-dashed bg-muted/20 p-5 text-sm text-muted-foreground">
                  <div className="font-medium text-foreground">也可以从采集页加入素材</div>
                  <div className="mt-1">采集抖音作品或公众号文章后，在详情页点“加入统一选题池”。</div>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Button variant="outline" size="sm" onClick={() => { window.location.hash = "douyin" }}>去抖音采集</Button>
                    <Button variant="outline" size="sm" onClick={() => { window.location.hash = "wechat" }}>去微信采集</Button>
                  </div>
                </div>
              )}
            </div>

            {candidatePool.length ? (
            <Card>
              <CardHeader>
                <div className="flex flex-col gap-3 xl:flex-row xl:items-start xl:justify-between">
                  <div>
                    <CardTitle>统一选题池</CardTitle>
                    <CardDescription>按当前目标闭环的评分标准排序。先勾选几篇好素材，再综合生成一篇新稿；打分可以手动填，也可以让 AI 先给建议。</CardDescription>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="grid gap-3">
                {candidatePool.length ? (
                  candidatePool.map((item, index) => {
                    const selected = Boolean(item.id && selectedCandidateIds.includes(item.id))
                    const expanded = Boolean(item.id && expandedCandidateIds.includes(item.id))
                    const readableBody = extractCandidateReadableBody(item)
                    const activeCandidateProfileScore =
                      item.scores_by_profile?.[activeTargetForm] || (activeTargetForm === targetForm
                        ? {
                            composite: item.composite_score ?? undefined,
                            scores: item.dimension_scores,
                          }
                        : undefined)
                    return (
                    <div key={`${item.id || item.title}-${index}`} className={`rounded-md border bg-background p-4 ${selected ? "border-primary" : ""}`}>
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div>
                          <div className="font-medium">{item.title}</div>
                          <div className="mt-1 flex flex-wrap gap-2">
                            <Badge variant="outline">{item.tier || "untiered"}</Badge>
                            {topicProfiles.map((profileId) => {
                              const profile = profiles[profileId] || fallbackProfile(profileId)
                              const score =
                                item.scores_by_profile?.[profileId] ||
                                (profileId === targetForm
                                  ? {
                                      rubric_version: undefined,
                                      composite: item.composite_score ?? undefined,
                                      scores: item.dimension_scores,
                                    }
                                  : undefined)
                              if (!score?.scores || !Object.keys(score.scores).length) {
                                return (
                                  <Badge key={`${item.id || item.title}-${profileId}`} variant="outline">
                                    {profile.label} 未打分
                                  </Badge>
                                )
                              }
                              return (
                                <Badge key={`${item.id || item.title}-${profileId}`} variant={profileId === activeTargetForm ? "secondary" : "outline"}>
                                  {profile.label}综合分 {score.composite ?? calcComposite(score.scores)}
                                </Badge>
                              )
                            })}
                            {item.category ? <Badge variant="outline">{formatCandidateCategory(item.category)}</Badge> : null}
                          </div>
                        </div>
                        <div className="flex items-center gap-3">
                          <label className="flex items-center gap-2 text-xs text-muted-foreground">
                            <input type="checkbox" checked={selected} onChange={() => toggleCandidateSelection(item)} disabled={!item.id} />
                            <span>{selected ? "已选中综合" : "选入综合"}</span>
                          </label>
                          <div className="font-mono text-xs text-muted-foreground">{item.id}</div>
                        </div>
                      </div>
                      {activeCandidateProfileScore?.scores && Object.keys(activeCandidateProfileScore.scores).length ? (
                        <div className="mt-3 text-xs text-muted-foreground">
                          当前视角 {activeProfile.label}：{dimensions.map((dim) => `${activeDimensionLabels[dim]} ${activeCandidateProfileScore.scores?.[dim] ?? "-"}`).join(" · ")}
                        </div>
                      ) : null}
                      {item.note ? <div className="mt-2 text-sm text-muted-foreground">{item.note}</div> : null}
                      {!expanded && item.snapshot_text ? (
                        <div className="mt-2 rounded-md border bg-muted/20 px-3 py-2 text-sm leading-6 text-muted-foreground">
                          {item.snapshot_text}
                        </div>
                      ) : null}
                      {expanded && readableBody ? (
                        <pre className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap rounded-md border bg-background p-3 text-sm leading-6 text-foreground">
                          {readableBody}
                        </pre>
                      ) : null}
                      {scoringCandidateId === item.id ? (
                        <div className="mt-4 rounded-md border bg-muted/20 p-3">
                          <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-4">
                            {dimensions.map((dim) => (
                              <label key={dim} className="grid gap-1 text-xs">
                                <span className="font-mono font-medium">
                                  {activeDimensionLabels[dim]}
                                </span>
                                <Input
                                  type="number"
                                  min={0}
                                  max={5}
                                  value={candidateScores[dim]}
                                  onChange={(event) => setCandidateScores({ ...candidateScores, [dim]: clampScore(Number(event.target.value)) })}
                                  className="h-8"
                                />
                              </label>
                            ))}
                          </div>
                          <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                            <Badge variant="secondary">综合分 {calcComposite(candidateScores)}</Badge>
                            <div className="flex gap-2">
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => openAiModelPicker("AI 建议打分", `选择这次用于按${activeProfile.label}打分“${item.title}”的模型预设。`, (llm) => runAiCandidateScore(item, llm))}
                                disabled={busy === `candidate-ai-score:${item.id}` || !item.id}
                                className="gap-2"
                              >
                                {busy === `candidate-ai-score:${item.id}` ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                                AI 建议打分
                              </Button>
                              <Button variant="outline" size="sm" onClick={() => setScoringCandidateId("")}>
                                取消
                              </Button>
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => deleteCandidate(item)}
                                disabled={busy === `candidate-delete:${item.id}` || !item.id}
                                className="gap-2"
                              >
                                {busy === `candidate-delete:${item.id}` ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Trash2 className="h-3.5 w-3.5" />}
                                删除
                              </Button>
                              <Button size="sm" onClick={() => saveCandidateScore(item)} disabled={busy === `candidate-score:${item.id}`} className="gap-2">
                                {busy === `candidate-score:${item.id}` ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
                                保存打分
                              </Button>
                            </div>
                          </div>
                          {candidateScoreNotes ? (
                            <pre className="mt-3 max-h-48 overflow-auto whitespace-pre-wrap rounded-md border bg-background p-3 text-xs leading-5 text-muted-foreground">
                              {candidateScoreNotes}
                            </pre>
                          ) : null}
                        </div>
                      ) : (
                        <div className="mt-3 flex flex-wrap gap-2">
                          <Button variant="outline" size="sm" onClick={() => toggleCandidateExpanded(item)} disabled={!item.id || !readableBody}>
                            {expanded ? "收起全文" : "查看全文"}
                          </Button>
                          <Button variant="outline" size="sm" onClick={() => editCandidateScore(item)} disabled={!item.id} className="gap-2">
                            <Gauge className="h-3.5 w-3.5" />
                            {activeCandidateProfileScore?.scores && Object.keys(activeCandidateProfileScore.scores).length ? `修改${activeProfile.label}打分` : `给${activeProfile.label}打分`}
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => openAiModelPicker("AI 建议打分", `选择这次用于按${activeProfile.label}打分“${item.title}”的模型预设。`, (llm) => runAiCandidateScore(item, llm))}
                            disabled={busy === `candidate-ai-score:${item.id}` || !item.id}
                            className="gap-2"
                          >
                            {busy === `candidate-ai-score:${item.id}` ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                            AI 建议打分
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => deleteCandidate(item)}
                            disabled={busy === `candidate-delete:${item.id}` || !item.id}
                            className="gap-2"
                          >
                            {busy === `candidate-delete:${item.id}` ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Trash2 className="h-3.5 w-3.5" />}
                            删除
                          </Button>
                        </div>
                      )}
                    </div>
                  )})
                ) : null}
              </CardContent>
            </Card>
            ) : null}
          </div>
        </TabsContent>
        ) : null}

        <TabsContent value="retro">
          <Card>
            <CardHeader>
              <CardTitle>复盘记录</CardTitle>
              <CardDescription>这里显示已复盘内容和历史样本；发布前预测不会混在这里，除非它已经完成复盘。</CardDescription>
            </CardHeader>
            <CardContent>
              <PredictionRecordList
                predictions={retroRecords}
                onOpen={openPredictionRecord}
                onDelete={deletePredictionRecord}
                deletingPath={busy.startsWith("prediction-delete:") ? busy.slice("prediction-delete:".length) : ""}
                emptyText="还没有复盘记录。"
              />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>{selectedRetro?.reconstructed ? "历史复盘样本" : "发布后复盘"}</CardTitle>
              <CardDescription>
                {selectedRetro?.reconstructed ? "历史样本快照已自动保存；这里不用再填表。" : "只记录发布后的真实表现，不会改动发布前预测。"}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {predictionRecords.length ? (
                <label className="grid gap-1 text-sm">
                  <span className="font-medium">发布前预测</span>
                  <select value={retroPrediction} onChange={(event) => setRetroPrediction(event.target.value)} className="h-10 rounded-md border bg-background px-3 text-sm">
                    {predictionRecords.map((prediction) => (
                      <option key={prediction.path} value={prediction.path}>
                        {prediction.reconstructed ? "[历史] " : ""}
                        {prediction.name}
                      </option>
                    ))}
                  </select>
                </label>
              ) : null}

              {selectedRetro?.reconstructed ? (
                <div className="rounded-md border bg-muted/20 p-4 text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="secondary">已自动复盘</Badge>
                    <Badge variant="outline">不计入发布前预测样本</Badge>
                  </div>
                  <div className="mt-3 font-medium">{selectedRetro.title}</div>
                  <div className="mt-2 break-all font-mono text-xs text-muted-foreground">{selectedRetro.path}</div>
                  <div className="mt-3 text-muted-foreground">
                    这类样本是在发布后导入的，系统已经把当时抓到的核心指标、来源和画像写入文件。它适合做历史参照，不需要再填写复盘表。
                  </div>
                </div>
              ) : predictionRecords.length ? (
                <>
                  <div className="grid gap-3 xl:grid-cols-[1fr_320px]">
                    <div className="rounded-md border bg-muted/20 p-3 text-sm text-muted-foreground">
                      只有发布前保存过预测的内容才需要手动补充这些字段。已发布历史样本请直接从采集页导入。
                    </div>
                    <label className="grid gap-1 text-sm">
                      <span className="font-medium">发布链接</span>
                      <Input value={publishUrl} onChange={(event) => setPublishUrl(event.target.value)} placeholder="https://..." />
                    </label>
                  </div>
                  <div className="grid gap-3 md:grid-cols-5">
                    {activeProfile.retro_fields.map((field) => (
                      <label key={field.id} className="grid gap-1 text-sm">
                        <span className="font-medium">{field.label}</span>
                        <Input value={retroActual[field.id] || ""} onChange={(event) => setRetroActual((current) => ({ ...current, [field.id]: event.target.value }))} />
                      </label>
                    ))}
                  </div>
                  <div className="grid gap-3 xl:grid-cols-2">
                    <Textarea value={topComments} onChange={(event) => setTopComments(event.target.value)} placeholder="Top 评论 / 观众接收点" className="min-h-[130px]" />
                    <Textarea value={verified} onChange={(event) => setVerified(event.target.value)} placeholder="哪些预测被验证" className="min-h-[130px]" />
                    <Textarea value={disproved} onChange={(event) => setDisproved(event.target.value)} placeholder="哪些预测被推翻" className="min-h-[130px]" />
                    <Textarea value={newObservations} onChange={(event) => setNewObservations(event.target.value)} placeholder="需要进入评分标准的新观察" className="min-h-[130px]" />
                  </div>
                  <Button onClick={saveRetro} disabled={busy === "retro"} className="gap-2">
                    {busy === "retro" ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}
                    保存复盘结果
                  </Button>
                </>
              ) : (
                <div className="rounded-md border border-dashed bg-muted/20 p-8 text-center text-sm text-muted-foreground">还没有可复盘文件。</div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

      </Tabs>
    </div>
  )
}

function SummaryMetric({ label, value, detail }: { label: string; value: React.ReactNode; detail: string }) {
  return (
    <div className="min-w-0 bg-background p-3">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-1 truncate text-lg font-semibold">{value}</dd>
      <dd className="mt-1 truncate text-xs text-muted-foreground">{detail}</dd>
    </div>
  )
}

function QueueItem({ icon, title, value, detail }: { icon: React.ReactNode; title: string; value: string; detail: string }) {
  return (
    <div className="flex items-center justify-between gap-4 border-b py-3 last:border-b-0">
      <div className="min-w-0">
        <div className="flex items-center gap-2 text-sm font-medium">{icon}{title}</div>
        <div className="mt-1 truncate text-xs text-muted-foreground">{detail}</div>
      </div>
      <div className="text-xl font-semibold">{value}</div>
    </div>
  )
}

function WorkflowStep({
  index,
  title,
  detail,
  active,
  done,
  onClick,
}: {
  index: string
  title: string
  detail: string
  active?: boolean
  done?: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`grid w-full gap-3 rounded-md border p-4 text-left transition-colors md:grid-cols-[44px_1fr_auto] md:items-center ${
        active ? "border-primary bg-primary/5" : "bg-background hover:bg-muted/40"
      }`}
    >
      <span
        className={`flex h-10 w-10 items-center justify-center rounded-md border text-sm font-semibold ${
          done ? "bg-primary text-primary-foreground" : active ? "border-primary text-primary" : "bg-card text-muted-foreground"
        }`}
      >
        {done ? <CheckCircle2 className="h-4 w-4" /> : index}
      </span>
      <span className="min-w-0">
        <span className="block font-medium">{title}</span>
        <span className="mt-1 block text-sm text-muted-foreground">{detail}</span>
      </span>
      <ArrowRight className="hidden h-4 w-4 text-muted-foreground md:block" />
    </button>
  )
}

function ActionLine({ text, tone }: { text: string; tone: "ok" | "warn" | "plain" }) {
  const className =
    tone === "ok"
      ? "border-emerald-200 bg-emerald-50 text-emerald-900"
      : tone === "warn"
        ? "border-amber-200 bg-amber-50 text-amber-900"
        : "border bg-background text-muted-foreground"
  return <div className={`rounded-md px-3 py-2 ${className}`}>{text}</div>
}

function PredictionRecordList({
  predictions,
  onOpen,
  onDelete,
  deletingPath,
  emptyText,
}: {
  predictions: Prediction[]
  onOpen: (prediction: Prediction) => void
  onDelete?: (prediction: Prediction) => void
  deletingPath?: string
  emptyText: string
}) {
  if (!predictions.length) {
    return <div className="rounded-md border border-dashed bg-muted/20 p-8 text-center text-sm text-muted-foreground">{emptyText}</div>
  }
  return (
    <div className="grid gap-3">
      {predictions.map((prediction) => {
        const status = prediction.reconstructed ? "历史复盘" : prediction.has_retro ? "已复盘" : "待复盘"
        const detail = prediction.reconstructed
          ? "已导入的已发布历史样本，不计入发布前预测准确率"
          : prediction.has_retro
            ? "发布前预测已经完成发布后复盘"
            : "发布前预测已保存，发布后需要补真实表现"
        return (
          <div key={prediction.path} className="rounded-md border bg-background p-4">
            <div className="flex flex-col gap-3 xl:flex-row xl:items-start xl:justify-between">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant={prediction.reconstructed ? "secondary" : prediction.has_retro ? "outline" : "default"}>{status}</Badge>
                  {prediction.bucket ? <Badge variant="outline">档位 {prediction.bucket}</Badge> : null}
                  {prediction.composite !== null && prediction.composite !== undefined ? <Badge variant="outline">综合分 {prediction.composite}</Badge> : null}
                  <span className="text-xs text-muted-foreground">{formatDate(prediction.updated_at)}</span>
                </div>
                <div className="mt-2 truncate font-medium">{prediction.title || prediction.name}</div>
                <div className="mt-1 text-sm text-muted-foreground">{detail}</div>
              </div>
              <div className="flex gap-2">
                <Button variant="outline" size="sm" onClick={() => onOpen(prediction)}>
                  {prediction.reconstructed ? "查看样本" : prediction.has_retro ? "查看复盘" : "去复盘"}
                </Button>
                {onDelete ? (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => onDelete(prediction)}
                    disabled={deletingPath === prediction.path}
                    className="gap-2"
                  >
                    {deletingPath === prediction.path ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Trash2 className="h-3.5 w-3.5" />}
                    删除
                  </Button>
                ) : null}
              </div>
            </div>
          </div>
        )
      })}
    </div>
  )
}

function ScorePanel({
  scores,
  setScores,
  composite,
  profile,
  compact,
}: {
  scores: Scores
  setScores: (scores: Scores) => void
  composite: number
  profile: ContentProfile
  compact?: boolean
}) {
  const dimensions = Object.keys(profile.dimensions)
  return (
    <Card>
      <CardHeader>
        <CardTitle>{compact ? "维度分" : "评分台"}</CardTitle>
        <CardDescription>
          已填写 {dimensions.length} 个维度，当前综合分 {composite}/10
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-1">
          {dimensions.map((dim) => (
            <label key={dim} className="grid grid-cols-[86px_1fr_64px] items-center gap-3 rounded-md border bg-background px-3 py-2 text-sm">
              <span className="col-span-2 min-w-0 truncate font-medium">{profile.dimensions[dim]?.label || dim}</span>
              <Input
                type="number"
                min={0}
                max={5}
                value={scores[dim]}
                onChange={(event) => setScores({ ...scores, [dim]: clampScore(Number(event.target.value)) })}
                className="h-8"
              />
            </label>
          ))}
        </div>
        <div className="rounded-md border bg-muted/30 p-4">
          <div className="text-xs text-muted-foreground">当前综合分（满分 10 分）</div>
          <div className="mt-1 text-3xl font-semibold">{composite}</div>
        </div>
      </CardContent>
    </Card>
  )
}
