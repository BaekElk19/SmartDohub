import { useEffect, useMemo, useState } from "react"
import { AlertTriangle, CalendarClock, Camera, Check, ClipboardCheck, Database, ExternalLink, FileCheck2, Loader2, RefreshCw, Rocket, Save, ShieldCheck, Sparkles } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { StatusNotice } from "@/components/ui/status-notice"
import { Textarea } from "@/components/ui/textarea"
import { friendlyError, messageTone } from "@/lib/errors"

type TargetForm = "douyin_speech" | "wechat_article"
type LlmProfile = { id: string; name: string; configured: boolean; model: string }
type PredictionDraft = { title: string; bucket: string; probabilities: Record<string, number> | Array<{ label: string; value: number }>; reason: string; factors: string; anchors: string; counterfactuals: string; hypothesis: string }
type FormalVersion = { id: string; version_number: number; draft_snapshot: { title: string; content: string; hash: string }; score_evidence: { effective_composite: number; effective_scores: Record<string, number>; rubric_version: string }; reviewed_prediction: PredictionDraft; bucket: string; probabilities: Record<string, number>; reason: string; factors: string; anchors: string; counterfactuals: string; hypothesis: string; blind_status: string; created_at: string }
type FormalPrediction = { id: string; content_id: string; target_form: TargetForm; is_voided: boolean; void_reason?: string; version_records: FormalVersion[] }
type ProductionEvent = { id: string; prediction_id: string; prediction_version_id: string; event_type: "shoot" | "publication_copy_confirmation"; occurred_at: string; final_title: string; final_content: string; final_hash: string; source: string; diff: { changed_ratio: number; threshold: number; material_change: boolean; strategy: string }; requires_prediction_redo: boolean; supersedes_event_id?: string | null; correction_reason?: string | null; created_at: string }
type PublishEvent = { id: string; prediction_id: string; prediction_version_id: string; production_event_id: string; platform: string; url: string; external_content_id?: string | null; published_at: string; due_at: string; retro_window_days: number; source: string; status: "waiting" | "due" | "overdue" | "retrospected"; supersedes_event_id?: string | null; correction_reason?: string | null; created_at: string }
type Snapshot = { id: string; prediction_id: string; prediction_version_id: string; publish_event_id: string; metrics: Record<string, number | null>; snapshot_at: string; t_plus_days: number; source: string; evidence_ref: string; availability: string; missing_fields: string[]; data_quality: string; created_at: string }
type RetroReview = { actual_bucket: string; outcome: string; verified: string; disproved: string; key_deviations: string; audience_reception: string; new_observations: string; review_notes: string }
type Retro = { id: string; publish_event_id: string; prediction_version_id: string; snapshot_ids: string[]; primary_snapshot_id: string; reviewed_retro: RetroReview; eligibility: { calibration_eligible: boolean; weight: number; reasons: string[] }; early_retro: boolean; supersedes_retro_id?: string | null; correction_reason?: string | null; created_at: string }
type LifecycleProfile = { platform: string; retro_window_days: number; retro_fields: Array<{ id: string; label: string }>; bucket_labels: string[] }
type LifecycleData = { predictions: FormalPrediction[]; production_events: ProductionEvent[]; publish_events: PublishEvent[]; performance_snapshots: Snapshot[]; retros: Retro[]; queue: PublishEvent[]; status_counts: Record<string, number>; profiles: Record<TargetForm, LifecycleProfile>; legacy: { count: number } }

const emptyReview: RetroReview = { actual_bucket: "", outcome: "", verified: "", disproved: "", key_deviations: "", audience_reception: "", new_observations: "", review_notes: "" }

async function lifecycleApi<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init })
  const data = await response.json().catch(() => ({}))
  if (!response.ok || data.error) throw new Error(friendlyError(data.error || `HTTP ${response.status}`, "发布复盘请求没有完成"))
  return data as T
}

function localInputTime(offsetDays = 0) {
  const date = new Date(Date.now() + offsetDays * 86400000 - new Date().getTimezoneOffset() * 60000)
  return date.toISOString().slice(0, 16)
}

function isoFromInput(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) throw new Error("时间格式无效")
  return date.toISOString()
}

function inputTimeFromIso(value?: string) {
  if (!value) return localInputTime()
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return localInputTime()
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}

function formatTime(value?: string) {
  if (!value) return "-"
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("zh-CN", { hour12: false })
}

function statusLabel(value: PublishEvent["status"]) {
  return ({ waiting: "等待 T+N", due: "今天到期", overdue: "已逾期", retrospected: "已复盘" } as const)[value]
}

function probabilityText(value: PredictionDraft["probabilities"] | undefined) {
  if (!value) return "-"
  const entries = Array.isArray(value) ? value.map((item) => [item.label, item.value] as const) : Object.entries(value)
  return entries.map(([label, number]) => `${label} ${number}%`).join(" · ")
}

export function PublishRetroWorkspace({ targetForm, llmProfiles, defaultLlmProfileId }: { targetForm: TargetForm; llmProfiles: LlmProfile[]; defaultLlmProfileId: string }) {
  const [data, setData] = useState<LifecycleData | null>(null)
  const [selectedPredictionId, setSelectedPredictionId] = useState("")
  const [busy, setBusy] = useState("")
  const [message, setMessage] = useState("")
  const [finalTitle, setFinalTitle] = useState("")
  const [finalContent, setFinalContent] = useState("")
  const [productionAt, setProductionAt] = useState(localInputTime())
  const [productionCorrection, setProductionCorrection] = useState(false)
  const [productionReason, setProductionReason] = useState("")
  const [publishUrl, setPublishUrl] = useState("")
  const [externalId, setExternalId] = useState("")
  const [publishedAt, setPublishedAt] = useState(localInputTime())
  const [publishCorrection, setPublishCorrection] = useState(false)
  const [publishReason, setPublishReason] = useState("")
  const [snapshotAt, setSnapshotAt] = useState(localInputTime())
  const [metricValues, setMetricValues] = useState<Record<string, string>>({})
  const [evidenceRef, setEvidenceRef] = useState("")
  const [quality, setQuality] = useState("high")
  const [wechatFakeid, setWechatFakeid] = useState("")
  const [wechatArticleId, setWechatArticleId] = useState("")
  const [douyinSecUserId, setDouyinSecUserId] = useState("")
  const [douyinAwemeId, setDouyinAwemeId] = useState("")
  const [selectedSnapshotIds, setSelectedSnapshotIds] = useState<string[]>([])
  const [snapshotBasis, setSnapshotBasis] = useState("latest_available")
  const [topComments, setTopComments] = useState("")
  const [audienceNotes, setAudienceNotes] = useState("")
  const [review, setReview] = useState<RetroReview>(emptyReview)
  const [retroDraftId, setRetroDraftId] = useState("")
  const [reviewConfirmed, setReviewConfirmed] = useState(false)
  const [earlyConfirmed, setEarlyConfirmed] = useState(false)
  const [llmProfileId, setLlmProfileId] = useState(defaultLlmProfileId)

  async function loadData() {
    setBusy("load")
    try {
      const result = await lifecycleApi<LifecycleData>(`/api/cheat/lifecycle?target_form=${targetForm}`)
      setData(result)
      const active = result.predictions.find((item) => !item.is_voided)
      setSelectedPredictionId((current) => result.predictions.some((item) => item.id === current && !item.is_voided) ? current : active?.id || "")
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  useEffect(() => { void loadData() }, [targetForm])
  useEffect(() => {
    if (llmProfiles.some((item) => item.id === llmProfileId)) return
    setLlmProfileId(llmProfiles.find((item) => item.id === defaultLlmProfileId)?.id || llmProfiles[0]?.id || "")
  }, [defaultLlmProfileId, llmProfileId, llmProfiles])

  const profile = data?.profiles[targetForm]
  const prediction = data?.predictions.find((item) => item.id === selectedPredictionId) || null
  const version = prediction?.version_records[prediction.version_records.length - 1] || null
  const productionHistory = useMemo(() => (data?.production_events || []).filter((item) => item.prediction_id === prediction?.id && item.prediction_version_id === version?.id), [data, prediction, version])
  const supersededProductionIds = new Set(productionHistory.map((item) => item.supersedes_event_id).filter(Boolean))
  const production = [...productionHistory].reverse().find((item) => !supersededProductionIds.has(item.id)) || null
  const publishHistory = useMemo(() => (data?.publish_events || []).filter((item) => item.prediction_id === prediction?.id && item.prediction_version_id === version?.id), [data, prediction, version])
  const supersededPublishIds = new Set(publishHistory.map((item) => item.supersedes_event_id).filter(Boolean))
  const publish = [...publishHistory].reverse().find((item) => !supersededPublishIds.has(item.id)) || null
  const snapshots = useMemo(() => (data?.performance_snapshots || []).filter((item) => item.publish_event_id === publish?.id), [data, publish])
  const retros = useMemo(() => (data?.retros || []).filter((item) => item.publish_event_id === publish?.id), [data, publish])
  const isEarly = Boolean(publish && new Date() < new Date(publish.due_at))
  const step = !prediction ? 0 : !production ? 1 : production.requires_prediction_redo ? 1 : !publish ? 2 : !snapshots.length ? 3 : !retros.length ? 4 : 5

  useEffect(() => {
    if (!version) return
    setFinalTitle(version.draft_snapshot.title || version.reviewed_prediction?.title || "")
    setFinalContent(version.draft_snapshot.content || "")
    setProductionCorrection(false)
    setPublishCorrection(false)
    setProductionAt(localInputTime())
    setPublishedAt(localInputTime())
    setPublishUrl("")
    setExternalId("")
    setProductionReason("")
    setPublishReason("")
    setRetroDraftId("")
    setReview(emptyReview)
  }, [version?.id])

  useEffect(() => {
    if (!production) return
    setProductionAt(inputTimeFromIso(production.occurred_at))
    setFinalTitle(production.final_title)
    setFinalContent(production.final_content)
    setProductionReason("")
  }, [production?.id])

  useEffect(() => {
    if (!publish) return
    setPublishUrl(publish.url)
    setExternalId(publish.external_content_id || "")
    setPublishedAt(inputTimeFromIso(publish.published_at))
    setPublishReason("")
  }, [publish?.id])

  useEffect(() => {
    if (!profile) return
    setMetricValues((current) => Object.fromEntries(profile.retro_fields.map((field) => [field.id, current[field.id] || ""])))
  }, [profile])

  useEffect(() => {
    if (!snapshots.length) return
    setSelectedSnapshotIds((current) => current.some((id) => snapshots.some((item) => item.id === id)) ? current : [snapshots[snapshots.length - 1].id])
  }, [snapshots])

  useEffect(() => {
    if (!publish || !snapshots.length || snapshotBasis === "selected_by_user") return
    const candidates = snapshotBasis === "latest_at_or_after_due"
      ? snapshots.filter((item) => new Date(item.snapshot_at) >= new Date(publish.due_at))
      : snapshots
    setSelectedSnapshotIds(candidates.length ? [candidates[candidates.length - 1].id] : [])
  }, [publish?.id, publish?.due_at, snapshotBasis, snapshots])

  async function registerProduction() {
    if (!prediction || !version) return
    setBusy("production")
    try {
      const result = await lifecycleApi<{ event: ProductionEvent }>("/api/cheat/production-events", { method: "POST", body: JSON.stringify({ prediction_id: prediction.id, prediction_version_id: version.id, occurred_at: isoFromInput(productionAt), final_title: finalTitle, final_content: finalContent, source: "manual_ui", supersedes_event_id: productionCorrection ? production?.id || null : null, correction_reason: productionCorrection ? productionReason : null }) })
      setMessage(result.event.requires_prediction_redo ? `改稿比例 ${(result.event.diff.changed_ratio * 100).toFixed(1)}%，达到 ${(result.event.diff.threshold * 100).toFixed(0)}% 阈值。发布已阻断，请重新评分并追加 prediction v2。` : `${targetForm === "douyin_speech" ? "拍摄" : "发布成稿确认"}已登记；当前稿件可继续发布。`)
      await loadData()
    } catch (error) { setMessage(error instanceof Error ? error.message : String(error)) } finally { setBusy("") }
  }

  async function registerPublish() {
    if (!prediction || !version || !production || !profile) return
    setBusy("publish")
    try {
      const result = await lifecycleApi<{ event: PublishEvent; idempotent: boolean }>("/api/cheat/publish-events", { method: "POST", body: JSON.stringify({ prediction_id: prediction.id, prediction_version_id: version.id, production_event_id: production.id, platform: profile.platform, url: publishUrl, external_content_id: externalId || null, published_at: isoFromInput(publishedAt), source: "manual_ui", supersedes_event_id: publishCorrection ? publish?.id || null : null, correction_reason: publishCorrection ? publishReason : null }) })
      setMessage(result.idempotent ? "相同发布登记已存在，本次幂等返回原事件。" : `发布已登记，计划在 ${formatTime(result.event.due_at)} 进入复盘窗口。`)
      await loadData()
    } catch (error) { setMessage(error instanceof Error ? error.message : String(error)) } finally { setBusy("") }
  }

  async function saveManualSnapshot() {
    if (!prediction || !version || !publish || !profile) return
    setBusy("snapshot")
    try {
      const metrics = Object.fromEntries(profile.retro_fields.map((field) => [field.id, Number(metricValues[field.id])]))
      await lifecycleApi("/api/cheat/performance-snapshots/manual", { method: "POST", body: JSON.stringify({ prediction_id: prediction.id, prediction_version_id: version.id, publish_event_id: publish.id, snapshot_at: isoFromInput(snapshotAt), metrics, evidence_ref: evidenceRef, data_quality: quality }) })
      setMessage("手工实绩已保存为不可变 PerformanceSnapshot，可继续追加后续 T+N 快照。")
      await loadData()
    } catch (error) { setMessage(error instanceof Error ? error.message : String(error)) } finally { setBusy("") }
  }

  async function collectSnapshot(source: "wechat" | "douyin") {
    if (!prediction || !version || !publish) return
    setBusy(`collect:${source}`)
    try {
      const identity = source === "wechat" ? { fakeid: wechatFakeid, article_id: wechatArticleId } : { sec_user_id: douyinSecUserId, aweme_id: douyinAwemeId }
      await lifecycleApi(`/api/cheat/performance-snapshots/${source}`, { method: "POST", body: JSON.stringify({ prediction_id: prediction.id, prediction_version_id: version.id, publish_event_id: publish.id, snapshot_at: isoFromInput(snapshotAt), ...identity }) })
      setMessage(source === "wechat" ? "已从准确匹配的 owned account 后台指标写入 snapshot。" : "已从本地抖音 collector 的准确作品身份写入可用指标；缺失字段已保留为 partial。")
      await loadData()
    } catch (error) { setMessage(error instanceof Error ? error.message : String(error)) } finally { setBusy("") }
  }

  async function generateRetro() {
    if (!prediction || !version || !publish) return
    setBusy("ai-retro")
    try {
      const result = await lifecycleApi<{ draft_id: string; draft: RetroReview }>("/api/cheat/ai-retro", { method: "POST", body: JSON.stringify({ prediction_id: prediction.id, prediction_version_id: version.id, publish_event_id: publish.id, snapshot_ids: selectedSnapshotIds, snapshot_basis: snapshotBasis, top_comments: topComments, audience_notes: audienceNotes, llm: { profile_id: llmProfileId } }) })
      setReview(result.draft)
      setRetroDraftId(result.draft_id)
      setReviewConfirmed(false)
      setMessage("AI 复盘草稿已生成。请逐项检查后再保存；原 PredictionVersion 不会被修改。")
    } catch (error) { setMessage(error instanceof Error ? error.message : String(error)) } finally { setBusy("") }
  }

  async function saveRetro() {
    if (!prediction || !version || !publish) return
    setBusy("save-retro")
    try {
      const activeRetro = retros[retros.length - 1]
      const result = await lifecycleApi<{ retro: Retro }>("/api/cheat/formal-retros", { method: "POST", body: JSON.stringify({ prediction_id: prediction.id, prediction_version_id: version.id, publish_event_id: publish.id, snapshot_ids: selectedSnapshotIds, snapshot_basis: snapshotBasis, draft_id: retroDraftId || null, top_comments: topComments, audience_notes: audienceNotes, early_retro_confirmed: earlyConfirmed, user_review_confirmed: reviewConfirmed, reviewed_retro: review, supersedes_retro_id: activeRetro?.id || null, correction_reason: activeRetro ? "用户 review 后追加修正版复盘" : null }) })
      setMessage(`复盘已保存。calibration ${result.retro.eligibility.calibration_eligible ? `合格，权重 ${result.retro.eligibility.weight}` : `不合格：${result.retro.eligibility.reasons.join("、")}` }。观察只进入独立候选池。`)
      await loadData()
    } catch (error) { setMessage(error instanceof Error ? error.message : String(error)) } finally { setBusy("") }
  }

  return (
    <section className="space-y-5" aria-labelledby="publish-retro-title">
      <div className="rounded-md border bg-background">
        <div className="flex flex-col gap-3 border-b bg-muted/20 px-4 py-4 sm:flex-row sm:items-start sm:justify-between sm:px-5">
          <div><div className="mb-2 flex flex-wrap gap-2"><Badge className="gap-1"><Rocket className="h-3 w-3" />发布闭环</Badge><Badge variant="outline">append-only</Badge><Badge variant="outline">T+{profile?.retro_window_days || 3}</Badge></div><h2 id="publish-retro-title" className="text-lg font-semibold">制作、发布、实绩与复盘</h2><p className="mt-1 text-sm leading-6 text-muted-foreground">从只读正式预测继续推进。每一步保存独立事件；更正会追加 superseding 记录，绝不覆盖预测或历史。</p></div>
          <Button variant="outline" size="sm" onClick={loadData} disabled={busy === "load"} className="gap-2"><RefreshCw className={`h-4 w-4 ${busy === "load" ? "animate-spin" : ""}`} />刷新状态</Button>
        </div>
        <div className="grid gap-px bg-border sm:grid-cols-5">
          {["确认最终成稿", "登记发布", "等待/回收 T+N", "检查复盘", "闭环完成"].map((label, index) => <div key={label} className={`min-w-0 bg-background px-3 py-3 text-sm ${step === index + 1 ? "font-semibold text-primary" : step > index + 1 ? "text-foreground" : "text-muted-foreground"}`}><span className="mr-2 font-mono text-xs">{index + 1}</span>{label}{step > index + 1 ? <Check className="ml-2 inline h-3.5 w-3.5" /> : null}</div>)}
        </div>
        {message ? <div className="border-t px-4 py-3 sm:px-5"><StatusNotice tone={messageTone(message)} message={message} /></div> : null}
      </div>

      <div className="rounded-md border bg-background">
        <div className="border-b px-4 py-4 sm:px-5"><div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between"><div><h3 className="font-semibold">1. 选择只读正式预测</h3><p className="mt-1 text-sm text-muted-foreground">只有 active prediction 的最新版本可继续推进。</p></div><select value={selectedPredictionId} onChange={(event) => setSelectedPredictionId(event.target.value)} className="h-10 min-w-0 rounded-md border bg-background px-3 text-sm sm:max-w-md"><option value="">选择正式预测</option>{data?.predictions.filter((item) => !item.is_voided).map((item) => { const latest = item.version_records[item.version_records.length - 1]; return <option key={item.id} value={item.id}>{latest?.reviewed_prediction?.title || item.content_id} · v{latest?.version_number}</option> })}</select></div></div>
        {version ? <div className="grid gap-0 lg:grid-cols-[0.72fr_1.28fr]"><div className="space-y-3 border-b p-4 sm:p-5 lg:border-b-0 lg:border-r"><div className="flex flex-wrap gap-2"><Badge variant="secondary">v{version.version_number}</Badge><Badge variant="outline">composite {version.score_evidence.effective_composite?.toFixed(2)}</Badge><Badge variant="outline">{version.bucket}</Badge><Badge variant="outline"><ShieldCheck className="mr-1 h-3 w-3" />{version.blind_status}</Badge></div><div className="text-sm"><div className="font-medium">{version.reviewed_prediction?.title}</div><div className="mt-2 text-muted-foreground">{probabilityText(version.probabilities || version.reviewed_prediction?.probabilities)}</div><div className="mt-3 leading-6">{version.reason}</div></div></div><dl className="grid gap-3 p-4 text-sm sm:grid-cols-2 sm:p-5"><ReadOnly label="Anchors" value={version.anchors} /><ReadOnly label="Counterfactuals" value={version.counterfactuals} /><ReadOnly label="Hypothesis" value={version.hypothesis} /><ReadOnly label="Prediction hash" value={version.draft_snapshot.hash} mono /></dl></div> : <div className="p-8 text-center text-sm text-muted-foreground">没有可推进的 active 正式预测。先在“最终稿与预测”完成 ScoreRun 绑定和正式保存。</div>}
      </div>

      {version && prediction ? <>
        <div className="rounded-md border bg-background">
          <div className="border-b px-4 py-4 sm:px-5"><div className="flex flex-wrap items-center justify-between gap-3"><div><h3 className="flex items-center gap-2 font-semibold">{targetForm === "douyin_speech" ? <Camera className="h-4 w-4" /> : <FileCheck2 className="h-4 w-4" />}{targetForm === "douyin_speech" ? "2. 登记拍摄与最终拍摄稿" : "2. 确认公众号发布成稿"}</h3><p className="mt-1 text-sm text-muted-foreground">服务端按规范化字符序列计算 diff；变化达到 30% 会阻断发布并要求新预测版本。</p></div>{production ? <Button variant="outline" size="sm" onClick={() => setProductionCorrection((value) => !value)}>{productionCorrection ? "取消更正" : "追加更正"}</Button> : null}</div></div>
          <div className="grid gap-4 p-4 sm:p-5 lg:grid-cols-[320px_minmax(0,1fr)]"><div className="space-y-3"><label className="grid gap-1 text-sm"><span className="font-medium">{targetForm === "douyin_speech" ? "拍摄时间" : "成稿确认时间"}</span><Input type="datetime-local" value={productionAt} onChange={(event) => setProductionAt(event.target.value)} disabled={Boolean(production && !productionCorrection)} /></label><label className="grid gap-1 text-sm"><span className="font-medium">最终标题</span><Input value={finalTitle} onChange={(event) => setFinalTitle(event.target.value)} disabled={Boolean(production && !productionCorrection)} /></label>{productionCorrection ? <label className="grid gap-1 text-sm"><span className="font-medium">更正原因</span><Input value={productionReason} onChange={(event) => setProductionReason(event.target.value)} /></label> : null}<Button onClick={registerProduction} disabled={busy === "production" || (!productionCorrection && Boolean(production))} className="w-full gap-2">{busy === "production" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}{productionCorrection ? "保存 superseding 事件" : targetForm === "douyin_speech" ? "登记拍摄" : "确认发布成稿"}</Button>{production ? <div className="rounded-md border bg-muted/10 p-3 text-xs leading-5"><div className="font-medium">有效事件 {production.id}</div><div className={production.requires_prediction_redo ? "text-destructive" : "text-muted-foreground"}>稿件变化 {(production.diff.changed_ratio * 100).toFixed(1)}% · 阈值 {(production.diff.threshold * 100).toFixed(0)}% · {production.requires_prediction_redo ? "必须 redo" : "可继续发布"}</div></div> : null}</div><label className="grid min-w-0 gap-1 text-sm"><span className="font-medium">{targetForm === "douyin_speech" ? "最终拍摄稿快照" : "最终发布正文快照"}</span><Textarea value={finalContent} onChange={(event) => setFinalContent(event.target.value)} disabled={Boolean(production && !productionCorrection)} className="min-h-[240px] resize-y font-mono text-xs leading-6" /></label></div>
          {productionHistory.length ? <EventHistory title={targetForm === "douyin_speech" ? "拍摄审计" : "发布成稿确认审计"} items={productionHistory.map((item) => ({ id: item.id, created_at: item.created_at, source: item.source, supersedes: item.supersedes_event_id, reason: item.correction_reason }))} /> : null}
        </div>

        <div className="rounded-md border bg-background">
          <div className="border-b px-4 py-4 sm:px-5"><div className="flex flex-wrap items-center justify-between gap-3"><div><h3 className="flex items-center gap-2 font-semibold"><ExternalLink className="h-4 w-4" />3. 登记发布</h3><p className="mt-1 text-sm text-muted-foreground">重复提交相同信息会幂等返回；不同信息必须追加带原因的 supersede。</p></div>{publish ? <Button variant="outline" size="sm" onClick={() => setPublishCorrection((value) => !value)}>{publishCorrection ? "取消更正" : "更正发布信息"}</Button> : null}</div></div>
          <div className="grid gap-3 p-4 sm:grid-cols-2 sm:p-5 lg:grid-cols-4"><label className="grid gap-1 text-sm lg:col-span-2"><span className="font-medium">发布 URL</span><Input value={publishUrl} onChange={(event) => setPublishUrl(event.target.value)} disabled={Boolean(publish && !publishCorrection)} placeholder={targetForm === "douyin_speech" ? "https://www.douyin.com/video/..." : "https://mp.weixin.qq.com/s/..."} /></label><label className="grid gap-1 text-sm"><span className="font-medium">External content ID（可选）</span><Input value={externalId} onChange={(event) => setExternalId(event.target.value)} disabled={Boolean(publish && !publishCorrection)} placeholder={targetForm === "douyin_speech" ? "aweme_id" : "article_id"} /></label><label className="grid gap-1 text-sm"><span className="font-medium">发布时间</span><Input type="datetime-local" value={publishedAt} onChange={(event) => setPublishedAt(event.target.value)} disabled={Boolean(publish && !publishCorrection)} /></label>{publishCorrection ? <label className="grid gap-1 text-sm sm:col-span-2 lg:col-span-3"><span className="font-medium">更正原因</span><Input value={publishReason} onChange={(event) => setPublishReason(event.target.value)} /></label> : null}<Button onClick={registerPublish} disabled={busy === "publish" || !production || production.requires_prediction_redo || (!publishCorrection && Boolean(publish))} className="gap-2 lg:self-end">{busy === "publish" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Rocket className="h-4 w-4" />}{publishCorrection ? "追加发布更正" : "登记发布"}</Button></div>
          {publish ? <><div className="grid gap-px border-t bg-border text-sm sm:grid-cols-2 lg:grid-cols-6"><AuditCell label="Event ID" value={publish.id} /><AuditCell label="状态" value={statusLabel(publish.status)} /><AuditCell label="来源" value={publish.source} /><AuditCell label="External ID" value={publish.external_content_id || "-"} /><AuditCell label="发布时间" value={formatTime(publish.published_at)} /><AuditCell label={`T+${publish.retro_window_days} 到期`} value={formatTime(publish.due_at)} /></div><EventHistory title="发布审计" items={publishHistory.map((item) => ({ id: item.id, created_at: item.created_at, source: item.source, supersedes: item.supersedes_event_id, reason: item.correction_reason }))} /></> : null}
        </div>

        {publish && profile ? <div className="rounded-md border bg-background">
          <div className="border-b px-4 py-4 sm:px-5"><h3 className="flex items-center gap-2 font-semibold"><Database className="h-4 w-4" />4. 回收或手工录入实绩</h3><p className="mt-1 text-sm text-muted-foreground">可保存多个 T+N snapshot。自动回收只接受准确身份；失败时如实降级为手工录入。</p></div>
          <div className="grid gap-0 xl:grid-cols-[0.8fr_1.2fr]"><div className="space-y-4 border-b p-4 sm:p-5 xl:border-b-0 xl:border-r"><div className="grid gap-3 sm:grid-cols-2"><label className="grid gap-1 text-sm"><span className="font-medium">快照时间</span><Input type="datetime-local" value={snapshotAt} onChange={(event) => setSnapshotAt(event.target.value)} /></label><label className="grid gap-1 text-sm"><span className="font-medium">数据质量</span><select value={quality} onChange={(event) => setQuality(event.target.value)} className="h-10 rounded-md border bg-background px-3 text-sm"><option value="high">高 · 后台截图/导出</option><option value="medium">中 · 可核对页面</option><option value="low">低 · 口述/不完整</option></select></label></div><div className="grid gap-3 sm:grid-cols-2">{profile.retro_fields.map((field) => <label key={field.id} className="grid gap-1 text-sm"><span className="font-medium">{field.label}{field.id.includes("rate") ? "（0-1）" : ""}</span><Input type="number" min="0" step={field.id.includes("rate") ? "0.01" : "1"} value={metricValues[field.id] || ""} onChange={(event) => setMetricValues((current) => ({ ...current, [field.id]: event.target.value }))} /></label>)}</div><label className="grid gap-1 text-sm"><span className="font-medium">原始证据引用</span><Input value={evidenceRef} onChange={(event) => setEvidenceRef(event.target.value)} placeholder="后台截图文件名、导出批次或可核验说明" /></label><Button onClick={saveManualSnapshot} disabled={busy === "snapshot"} className="w-full gap-2">{busy === "snapshot" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}保存手工 snapshot</Button></div>
            <div className="space-y-4 p-4 sm:p-5"><div className="rounded-md border bg-muted/10 p-3"><div className="text-sm font-medium">{targetForm === "wechat_article" ? "微信 owned account 后台匹配" : "抖音本地 collector 匹配"}</div><p className="mt-1 text-xs leading-5 text-muted-foreground">{targetForm === "wechat_article" ? "fakeid、登录账号和发布 external ID 必须全部准确匹配；不做标题猜测。" : "当前只复用本地已采集作品指标，不声称具备后台自动刷新或自动发布。"}</p><div className="mt-3 grid gap-2 sm:grid-cols-2">{targetForm === "wechat_article" ? <><Input value={wechatFakeid} onChange={(event) => setWechatFakeid(event.target.value)} placeholder="owned fakeid" /><Input value={wechatArticleId} onChange={(event) => setWechatArticleId(event.target.value)} placeholder="article_id（应等于发布登记）" /></> : <><Input value={douyinSecUserId} onChange={(event) => setDouyinSecUserId(event.target.value)} placeholder="sec_user_id" /><Input value={douyinAwemeId} onChange={(event) => setDouyinAwemeId(event.target.value)} placeholder="aweme_id（应等于发布登记）" /></>}<Button variant="outline" onClick={() => collectSnapshot(targetForm === "wechat_article" ? "wechat" : "douyin")} disabled={busy.startsWith("collect:")} className="gap-2 sm:col-span-2">{busy.startsWith("collect:") ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}按准确身份回收</Button></div></div><div><div className="mb-2 flex items-center justify-between text-sm font-medium"><span>已保存 snapshots</span><Badge variant="outline">{snapshots.length}</Badge></div>{snapshots.length ? <div className="divide-y rounded-md border">{snapshots.map((item) => <label key={item.id} className="flex min-w-0 items-start gap-3 p-3 text-sm"><input type="checkbox" checked={selectedSnapshotIds.includes(item.id)} disabled={snapshotBasis !== "selected_by_user"} onChange={(event) => setSelectedSnapshotIds((current) => event.target.checked ? [...current, item.id] : current.filter((id) => id !== item.id))} className="mt-1" /><span className="min-w-0 flex-1"><span className="flex flex-wrap gap-2"><Badge variant="secondary">T+{item.t_plus_days}</Badge><Badge variant="outline">{item.source}</Badge><Badge variant="outline">{item.data_quality}/{item.availability}</Badge></span><span className="mt-2 block break-all text-xs text-muted-foreground">{item.id} · {formatTime(item.snapshot_at)} · {item.evidence_ref}</span></span></label>)}</div> : <div className="rounded-md border border-dashed p-6 text-center text-sm text-muted-foreground">尚无真实表现快照。</div>}</div></div></div>
        </div> : null}

        {publish && version && snapshots.length ? <div className="rounded-md border bg-background">
          <div className="border-b px-4 py-4 sm:px-5"><h3 className="flex items-center gap-2 font-semibold"><ClipboardCheck className="h-4 w-4" />5. 生成、检查并保存复盘</h3><p className="mt-1 text-sm text-muted-foreground">预测只读并与实绩并列。AI 只能生成草稿；保存需要用户 review。</p></div>
          <div className="grid gap-0 xl:grid-cols-[0.72fr_1.28fr]"><div className="space-y-4 border-b p-4 sm:p-5 xl:border-b-0 xl:border-r"><div className="rounded-md border bg-muted/10 p-3 text-sm"><div className="font-medium">原正式预测</div><div className="mt-2">composite {version.score_evidence.effective_composite?.toFixed(2)} · {version.bucket}</div><div className="mt-1 text-xs text-muted-foreground">{probabilityText(version.probabilities)}</div><div className="mt-3 leading-6">{version.reason}</div></div><label className="grid gap-1 text-sm"><span className="font-medium">Snapshot 选择依据</span><select value={snapshotBasis} onChange={(event) => setSnapshotBasis(event.target.value)} className="h-10 rounded-md border bg-background px-3 text-sm"><option value="latest_available">最新可用 snapshot</option><option value="latest_at_or_after_due">到期后最新 snapshot</option><option value="selected_by_user">用户明确选择</option></select></label><Textarea value={topComments} onChange={(event) => setTopComments(event.target.value)} placeholder="Top 评论（可含点赞数）" className="min-h-[110px]" /><Textarea value={audienceNotes} onChange={(event) => setAudienceNotes(event.target.value)} placeholder="其他受众接收点" className="min-h-[90px]" /><label className="grid gap-1 text-sm"><span className="font-medium">复盘模型</span><select value={llmProfileId} onChange={(event) => setLlmProfileId(event.target.value)} className="h-10 rounded-md border bg-background px-3 text-sm">{llmProfiles.map((item) => <option key={item.id} value={item.id} disabled={!item.configured}>{item.name} · {item.model}{item.configured ? "" : "（未配置）"}</option>)}</select></label><Button variant="outline" onClick={generateRetro} disabled={busy === "ai-retro" || !selectedSnapshotIds.length} className="w-full gap-2">{busy === "ai-retro" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}生成 AI 复盘草稿</Button>{isEarly ? <label className="flex items-start gap-2 rounded-md border border-amber-500/30 bg-amber-500/5 p-3 text-sm"><input type="checkbox" checked={earlyConfirmed} onChange={(event) => setEarlyConfirmed(event.target.checked)} className="mt-1" /><span><strong>提前复盘二次确认</strong><br /><span className="text-xs text-muted-foreground">尚未到 {formatTime(publish.due_at)}；保存后标 early_retro，校准权重下降。</span></span></label> : null}</div>
            <div className="space-y-3 p-4 sm:p-5"><div className="grid gap-3 sm:grid-cols-2"><label className="grid gap-1 text-sm"><span className="font-medium">实际表现档位</span><select value={review.actual_bucket} onChange={(event) => setReview((current) => ({ ...current, actual_bucket: event.target.value }))} className="h-10 rounded-md border bg-background px-3 text-sm"><option value="">选择实际档位</option>{profile?.bucket_labels.map((label) => <option key={label} value={label}>{label}</option>)}</select></label><ReviewField label="实际结果" value={review.outcome} onChange={(value) => setReview((current) => ({ ...current, outcome: value }))} compact /></div><div className="grid gap-3 lg:grid-cols-2"><ReviewField label="哪些预测被验证" value={review.verified} onChange={(value) => setReview((current) => ({ ...current, verified: value }))} /><ReviewField label="哪些预测被推翻" value={review.disproved} onChange={(value) => setReview((current) => ({ ...current, disproved: value }))} /><ReviewField label="关键偏差" value={review.key_deviations} onChange={(value) => setReview((current) => ({ ...current, key_deviations: value }))} /><ReviewField label="Top 评论 / 受众接收点" value={review.audience_reception} onChange={(value) => setReview((current) => ({ ...current, audience_reception: value }))} /><ReviewField label="观察池候选（不会改 rubric）" value={review.new_observations} onChange={(value) => setReview((current) => ({ ...current, new_observations: value }))} /><ReviewField label="用户 review 结论" value={review.review_notes} onChange={(value) => setReview((current) => ({ ...current, review_notes: value }))} /></div><label className="flex items-start gap-2 rounded-md border bg-muted/10 p-3 text-sm"><input type="checkbox" checked={reviewConfirmed} onChange={(event) => setReviewConfirmed(event.target.checked)} className="mt-1" /><span>我已对照不可变预测和所选 snapshot 检查这份复盘，确认保存。保存不会修改 PredictionVersion，也不会自动 bump rubric。</span></label><Button onClick={saveRetro} disabled={busy === "save-retro" || !reviewConfirmed || !selectedSnapshotIds.length || (isEarly && !earlyConfirmed)} className="w-full gap-2">{busy === "save-retro" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}{retros.length ? "追加复盘修正版" : "保存复盘"}</Button></div></div>
          {retros.length ? <div className="border-t p-4 sm:p-5"><div className="mb-3 flex items-center justify-between"><h4 className="font-medium">闭环结果与资格</h4><Badge variant="outline">{retros.length} 个版本</Badge></div><div className="divide-y rounded-md border">{retros.map((item) => <div key={item.id} className="grid gap-3 p-3 text-sm sm:grid-cols-[1fr_auto]"><div className="min-w-0"><div className="font-medium">{item.reviewed_retro.actual_bucket} · {item.reviewed_retro.outcome}</div><div className="mt-1 break-all text-xs text-muted-foreground">{item.id} · {formatTime(item.created_at)} · primary {item.primary_snapshot_id}</div>{item.supersedes_retro_id ? <div className="mt-1 text-xs text-muted-foreground">更正 {item.supersedes_retro_id} · {item.correction_reason}</div> : null}</div><div className="flex flex-wrap items-center gap-2"><Badge variant={item.eligibility.calibration_eligible ? "secondary" : "destructive"}>{item.eligibility.calibration_eligible ? `calibration 合格 ×${item.eligibility.weight}` : `calibration 不合格${item.eligibility.reasons.length ? ` · ${item.eligibility.reasons.join("、")}` : ""}`}</Badge>{item.early_retro ? <Badge variant="outline">early</Badge> : null}</div></div>)}</div></div> : null}
        </div> : null}
      </> : null}

      <div className="rounded-md border bg-background">
        <div className="flex items-center justify-between gap-3 border-b px-4 py-3 sm:px-5"><div><h3 className="font-semibold">T+N 队列</h3><p className="mt-1 text-xs text-muted-foreground">主动作优先级：逾期、今天到期、等待、已复盘。</p></div><div className="flex flex-wrap gap-2">{(["waiting", "due", "overdue", "retrospected"] as const).map((status) => <Badge key={status} variant="outline">{statusLabel(status)} {data?.status_counts[status] || 0}</Badge>)}</div></div>
        {data?.queue.length ? <div className="divide-y">{data.queue.map((item) => <button key={item.id} type="button" onClick={() => setSelectedPredictionId(item.prediction_id)} className="grid w-full gap-2 px-4 py-3 text-left text-sm hover:bg-muted/30 sm:grid-cols-[minmax(0,1fr)_auto_auto] sm:items-center sm:px-5"><span className="min-w-0"><span className="block truncate font-medium">{item.prediction_id} · {item.prediction_version_id}</span><span className="mt-1 block text-xs text-muted-foreground">{item.platform} · due {formatTime(item.due_at)}</span></span><Badge variant={item.status === "overdue" ? "destructive" : item.status === "retrospected" ? "secondary" : "outline"}>{statusLabel(item.status)}</Badge><span className="text-xs text-muted-foreground">{item.status === "waiting" ? "等待到期" : item.status === "retrospected" ? "查看结果" : "回收实绩"}</span></button>)}</div> : <div className="p-6 text-center text-sm text-muted-foreground">尚无发布事件。旧 Markdown {data?.legacy.count || 0} 条保持只读兼容，不在此重复计数。</div>}
      </div>
    </section>
  )
}

function ReadOnly({ label, value, mono = false }: { label: string; value?: string; mono?: boolean }) { return <div className="min-w-0"><dt className="text-xs font-medium text-muted-foreground">{label}</dt><dd className={`mt-1 whitespace-pre-wrap break-words leading-6 ${mono ? "font-mono text-xs" : ""}`}>{value || "-"}</dd></div> }
function AuditCell({ label, value }: { label: string; value: string }) { return <div className="min-w-0 bg-background px-4 py-3"><div className="text-xs text-muted-foreground">{label}</div><div className="mt-1 break-all font-medium">{value}</div></div> }
function EventHistory({ title, items }: { title: string; items: Array<{ id: string; created_at: string; source: string; supersedes?: string | null; reason?: string | null }> }) {
  return <div className="border-t px-4 py-3 sm:px-5"><div className="text-xs font-medium text-muted-foreground">{title}</div><div className="mt-2 grid gap-2">{items.map((item) => <div key={item.id} className="break-all text-xs leading-5"><span className="font-mono">{item.id}</span>{" · "}{formatTime(item.created_at)}{" · "}{item.source}{item.supersedes ? ` · 更正 ${item.supersedes}` : ""}{item.reason ? ` · ${item.reason}` : ""}</div>)}</div></div>
}
function ReviewField({ label, value, onChange, compact = false }: { label: string; value: string; onChange: (value: string) => void; compact?: boolean }) { return <label className="grid gap-1 text-sm"><span className="font-medium">{label}</span>{compact ? <Input value={value} onChange={(event) => onChange(event.target.value)} /> : <Textarea value={value} onChange={(event) => onChange(event.target.value)} className="min-h-[110px]" />}</label> }
