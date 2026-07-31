import { useEffect, useMemo, useState } from "react"
import { AlertTriangle, BarChart3, Check, History, LockKeyhole, Loader2, Save, ShieldCheck, Sparkles, Undo2 } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { StatusNotice } from "@/components/ui/status-notice"
import { Textarea } from "@/components/ui/textarea"
import { friendlyError, messageTone } from "@/lib/errors"
import { type ScoreRun } from "@/features/content/ScoreHistoryPanel"

type TargetForm = "douyin_speech" | "wechat_article"
type LlmProfile = { id: string; name: string; configured: boolean; model: string }
type Profile = { bucket_labels: string[] }
type Probability = { label: string; value: number }
type PredictionDraft = {
  title: string
  bucket: string
  probabilities: Probability[]
  reason: string
  factors: string
  anchors: string
  counterfactuals: string
  hypothesis: string
}
type Calibration = { sample_count: number; confidence: string; minimum_for_full_anchors: number; mode: "cold_start" | "calibrated"; cold_start: boolean }
type FormalVersion = {
  id: string
  version_number: number
  content_id: string
  draft_identity: { version_id: string; script_path: string }
  draft_snapshot: { title: string; hash: string; char_count: number }
  score_evidence: { score_run_id: string; rubric_version: string; ai_composite: number; effective_composite: number; user_override_applied: boolean }
  reviewed_prediction: PredictionDraft
  calibration: Calibration
  prediction_basis: string
  blind_status: string
  created_at: string
  immutable: true
}
type FormalPrediction = {
  id: string
  content_id: string
  target_form: TargetForm
  created_at: string
  updated_at: string
  voided_at?: string | null
  void_reason?: string | null
  version_records: FormalVersion[]
  is_voided: boolean
  immutable: true
  truth_source: "formal_prediction_json"
}

async function predictionApi<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init })
  const data = await response.json().catch(() => ({}))
  if (!response.ok || data.error) throw new Error(friendlyError(data.error || `HTTP ${response.status}`, "正式预测请求没有完成"))
  return data as T
}

function formatTime(value?: string) {
  if (!value) return ""
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("zh-CN", { hour12: false })
}

function copyDraft(value: PredictionDraft): PredictionDraft {
  return { ...value, probabilities: value.probabilities.map((item) => ({ ...item })) }
}

export function FormalPredictionWorkspace({
  targetForm,
  profiles,
  llmProfiles,
  defaultLlmProfileId,
}: {
  targetForm: TargetForm
  profiles: Record<string, Profile>
  llmProfiles: LlmProfile[]
  defaultLlmProfileId: string
}) {
  const [scoreRuns, setScoreRuns] = useState<ScoreRun[]>([])
  const [predictions, setPredictions] = useState<FormalPrediction[]>([])
  const [legacyCount, setLegacyCount] = useState(0)
  const [selectedRunId, setSelectedRunId] = useState("")
  const [redoPredictionId, setRedoPredictionId] = useState<string | null>(null)
  const [draft, setDraft] = useState<PredictionDraft | null>(null)
  const [draftId, setDraftId] = useState("")
  const [calibration, setCalibration] = useState<Calibration | null>(null)
  const [blindPublished, setBlindPublished] = useState(false)
  const [blindSeen, setBlindSeen] = useState(false)
  const [blindConfirmed, setBlindConfirmed] = useState(false)
  const [reviewConfirmed, setReviewConfirmed] = useState(false)
  const [llmProfileId, setLlmProfileId] = useState(defaultLlmProfileId)
  const [busy, setBusy] = useState("")
  const [message, setMessage] = useState("")

  const profile = profiles[targetForm] || { bucket_labels: [] }
  const availableRuns = useMemo(
    () => scoreRuns.filter((run) => !run.is_voided && !run.prediction_link && run.target_form === targetForm && Boolean(run.source?.script_path)),
    [scoreRuns, targetForm],
  )
  const selectedRun = availableRuns.find((run) => run.id === selectedRunId) || null
  const selectedModel = llmProfiles.find((item) => item.id === llmProfileId)
  const probabilityTotal = draft?.probabilities.reduce((sum, item) => sum + Number(item.value || 0), 0) || 0
  const canGenerate = Boolean(selectedRun && blindConfirmed && !blindSeen && selectedModel?.configured && !busy)
  const canSave = Boolean(draft && draftId && selectedRun && blindConfirmed && !blindSeen && reviewConfirmed && probabilityTotal === 100 && !busy)

  async function loadData() {
    setBusy("load")
    try {
      const [runsResult, predictionsResult] = await Promise.all([
        predictionApi<{ runs: ScoreRun[] }>(`/api/cheat/score-runs?content_form=${targetForm}&include_voided=true`),
        predictionApi<{ predictions: FormalPrediction[]; legacy_markdown?: { items?: unknown[] } }>(`/api/cheat/formal-predictions?target_form=${targetForm}&include_voided=true`),
      ])
      setScoreRuns(runsResult.runs)
      setPredictions(predictionsResult.predictions)
      setLegacyCount(predictionsResult.legacy_markdown?.items?.length || 0)
      const first = runsResult.runs.find((run) => !run.is_voided && !run.prediction_link && run.target_form === targetForm && Boolean(run.source?.script_path))
      if (!selectedRunId && first) setSelectedRunId(first.id)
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

  function resetDraft() {
    setDraft(null)
    setDraftId("")
    setCalibration(null)
    setReviewConfirmed(false)
    setMessage("")
  }

  async function generateDraft() {
    if (!selectedRun) {
      setMessage("请先选择一条已保存、未作废、尚未绑定预测的 ScoreRun。临时预览不能直接承诺。")
      return
    }
    if (blindSeen) {
      setMessage("已看到目标内容后验数据，拒绝创建 blind prediction；本阶段不实现 reconstructed retro。")
      return
    }
    if (!blindConfirmed) {
      setMessage("请先确认尚未查看目标内容的任何后验数据。")
      return
    }
    setBusy("generate")
    try {
      const result = await predictionApi<{ draft_id: string; draft: PredictionDraft; calibration: Calibration }>("/api/cheat/ai-prediction", {
        method: "POST",
        body: JSON.stringify({
          score_run_id: selectedRun.id,
          prediction_id: redoPredictionId,
          prediction_basis: "pre_shoot",
          blind_confirmation: { confirmed: blindConfirmed, target_published: blindPublished, posterior_data_seen: blindSeen },
          llm: { profile_id: llmProfileId },
        }),
      })
      setDraft(copyDraft(result.draft))
      setDraftId(result.draft_id)
      setCalibration(result.calibration)
      setReviewConfirmed(false)
      setMessage("AI 只生成了预测草稿。请检查完整 anatomy、概率合计和冷启动提示，再显式保存承诺。")
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function savePrediction() {
    if (!draft || !selectedRun) return
    setBusy("save")
    try {
      const result = await predictionApi<{ prediction: FormalPrediction; version: FormalVersion }>("/api/cheat/predictions", {
        method: "POST",
        body: JSON.stringify({
          draft_id: draftId,
          score_run_id: selectedRun.id,
          prediction_id: redoPredictionId,
          prediction_basis: "pre_shoot",
          review_confirmed: reviewConfirmed,
          blind_confirmation: { confirmed: blindConfirmed, target_published: blindPublished, posterior_data_seen: blindSeen },
          reviewed_prediction: draft,
        }),
      })
      setPredictions((current) => [result.prediction, ...current.filter((item) => item.id !== result.prediction.id)])
      setRedoPredictionId(null)
      resetDraft()
      await loadData()
      setMessage(`正式预测已保存：${result.version.id}。它现在是只读承诺；ScoreRun 与 override 依据已冻结。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function voidPrediction(prediction: FormalPrediction) {
    const reason = window.prompt("请填写作废原因（原记录与版本不会删除）：", "内容方向改变，保留原承诺作为审计")?.trim()
    if (!reason) return
    if (!window.confirm("确认作废？这只会追加作废事件，不能恢复为可编辑状态。")) return
    setBusy(`void:${prediction.id}`)
    try {
      const result = await predictionApi<{ prediction: FormalPrediction }>(`/api/cheat/formal-predictions/${prediction.id}/void`, {
        method: "POST",
        body: JSON.stringify({ confirm: true, reason }),
      })
      setPredictions((current) => current.map((item) => item.id === prediction.id ? result.prediction : item))
      setMessage("正式预测已作废，原版本、ScoreRun 证据与审计仍保留。")
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  function updateDraft<K extends keyof PredictionDraft>(key: K, value: PredictionDraft[K]) {
    setDraft((current) => current ? { ...current, [key]: value } : current)
  }

  return (
    <section className="space-y-5" aria-labelledby="formal-prediction-title">
      <div className="rounded-md border bg-background">
        <div className="border-b bg-muted/20 px-4 py-4 sm:px-5">
          <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
            <div className="min-w-0">
              <div className="mb-2 flex flex-wrap items-center gap-2"><Badge className="gap-1"><ShieldCheck className="h-3 w-3" />正式预测</Badge><Badge variant="outline">ScoreRun 绑定</Badge><Badge variant="outline">只读承诺</Badge></div>
              <h2 id="formal-prediction-title" className="text-lg font-semibold">发布前表现预测</h2>
              <p className="mt-1 max-w-3xl text-sm leading-6 text-muted-foreground">内容质量评分和发布前表现预测是两件事：先保存可信 ScoreRun，再生成预测草稿；用户 review 后才形成不可覆盖、不可硬删除的正式承诺。</p>
            </div>
            <div className="flex shrink-0 items-center gap-2 text-xs text-muted-foreground"><LockKeyhole className="h-4 w-4" />后验数据不会进入 blind gate</div>
          </div>
        </div>

        <div className="grid gap-0 xl:grid-cols-[minmax(340px,0.78fr)_minmax(520px,1.22fr)]">
          <div className="space-y-4 border-b p-4 sm:p-5 xl:border-b-0 xl:border-r">
            <div className="rounded-md border bg-muted/10 p-3 text-sm">
              <div className="flex items-center gap-2 font-medium"><History className="h-4 w-4" />选择已保存评分</div>
              <p className="mt-1 leading-6 text-muted-foreground">只列出仍然有效、尚未进入预测、且绑定已保存最终稿的 ScoreRun。临时预览和已作废评分不会出现在这里。</p>
            </div>
            <label className="grid gap-1.5 text-sm"><span className="font-medium">ScoreRun</span><select value={selectedRunId} onChange={(event) => { setSelectedRunId(event.target.value); resetDraft() }} className="h-10 min-w-0 rounded-md border bg-background px-3 text-sm"><option value="">选择已保存评分</option>{availableRuns.map((run) => <option key={run.id} value={run.id}>{run.snapshot?.title || run.content_id} · {run.model.model} · {run.ai_result.composite.toFixed(2)}</option>)}</select></label>
            <label className="grid gap-1.5 text-sm"><span className="font-medium">版本入口</span><select value={redoPredictionId || ""} onChange={(event) => { setRedoPredictionId(event.target.value || null); resetDraft() }} className="h-10 min-w-0 rounded-md border bg-background px-3 text-sm"><option value="">新建 prediction v1</option>{predictions.filter((item) => !item.is_voided).map((item) => <option key={item.id} value={item.id}>追加到 {item.id}（下一个版本 v{(item.version_records[item.version_records.length - 1]?.version_number || 0) + 1}）</option>)}</select><span className="text-xs leading-5 text-muted-foreground">合法重做必须选择同一 content_id 的新 ScoreRun；旧版本永久保留。</span></label>
            {selectedRun ? <div className="space-y-2 rounded-md border bg-background p-3 text-sm"><div className="flex flex-wrap gap-2"><Badge variant="secondary">内容质量 {selectedRun.ai_result.composite.toFixed(2)}</Badge><Badge variant="outline">rubric {selectedRun.rubric_version}</Badge><Badge variant="outline">版本 {selectedRun.version_id.slice(-8)}</Badge></div><div className="break-all text-xs text-muted-foreground">最终稿：{selectedRun.source.script_path}</div><div className="text-xs text-muted-foreground">AI 原始分 {selectedRun.ai_result.composite.toFixed(2)}{selectedRun.has_overrides ? ` · 用户纠偏后 ${selectedRun.effective_composite.toFixed(2)}` : " · 暂无纠偏"}</div></div> : <div className="rounded-md border border-dashed p-5 text-center text-sm text-muted-foreground">先回到可信评分工作台完成评分并点击“保存评分”。</div>}

            <div className="space-y-3 rounded-md border bg-amber-500/5 p-3">
              <div className="flex items-center gap-2 text-sm font-semibold"><ShieldCheck className="h-4 w-4" />Blind gate（保存时后端再次校验）</div>
              <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={blindPublished} onChange={(event) => setBlindPublished(event.target.checked)} className="mt-1" /><span>目标内容已经发布，但我还没有看过任何数据。</span></label>
              <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={blindSeen} onChange={(event) => { setBlindSeen(event.target.checked); if (event.target.checked) setBlindConfirmed(false) }} className="mt-1" /><span className={blindSeen ? "text-destructive" : ""}>我已经看过目标内容的播放、阅读、点赞、评论、分享或后台截图。</span></label>
              <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={blindConfirmed} onChange={(event) => setBlindConfirmed(event.target.checked)} disabled={blindSeen} className="mt-1" /><span>我明确确认：截至现在，没有看过目标内容的任何后验数据。</span></label>
              {blindSeen ? <StatusNotice tone="error" message="后验数据已见，不能创建 blind prediction。本阶段不实现 reconstructed retro。" /> : <div className="text-xs leading-5 text-muted-foreground">历史样本只会以允许的聚合锚点进入预测生成；目标稿件后验数据不会进入请求，也不会回写 ScoreRun。</div>}
            </div>

            <label className="grid gap-1.5 text-sm"><span className="font-medium">预测模型</span><select value={llmProfileId} onChange={(event) => setLlmProfileId(event.target.value)} className="h-10 min-w-0 rounded-md border bg-background px-3 text-sm">{llmProfiles.map((item) => <option key={item.id} value={item.id} disabled={!item.configured}>{item.name} · {item.model}{item.configured ? "" : "（未配置）"}</option>)}</select></label>
            <Button onClick={generateDraft} disabled={!canGenerate} className="w-full gap-2">{busy === "generate" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}生成预测草稿</Button>
            {selectedRun && !selectedRun.prediction_link && selectedRun.source.script_path ? null : <div className="text-xs leading-5 text-muted-foreground">缺少可验证的已保存稿件版本时，后端会阻断正式预测。</div>}
          </div>

          <div className="min-w-0 space-y-4 p-4 sm:p-5">
            {!draft ? <div className="grid min-h-[420px] place-items-center rounded-md border border-dashed p-6 text-center"><div className="max-w-md"><BarChart3 className="mx-auto h-9 w-9 text-muted-foreground" /><h3 className="mt-3 font-semibold">等待预测草稿</h3><p className="mt-2 text-sm leading-6 text-muted-foreground">生成后会显示档位、完整概率、reason、factors、anchors、counterfactuals 和 hypothesis。AI 不会自动保存。</p></div></div> : (
              <div className="space-y-4">
                <div className="flex flex-col gap-3 border-b pb-4 sm:flex-row sm:items-start sm:justify-between"><div><div className="flex flex-wrap items-center gap-2"><Badge variant="secondary">AI 生成草稿</Badge>{calibration?.cold_start ? <Badge variant="outline">cold-start · 低置信</Badge> : <Badge variant="outline">校准模式</Badge>}</div><h3 className="mt-2 font-semibold">检查后再保存承诺</h3><p className="mt-1 text-sm text-muted-foreground">AI 草稿可编辑；正式保存后所有字段与稿件快照都会锁定。</p></div><div className="text-right text-xs text-muted-foreground">概率合计 <span className={probabilityTotal === 100 ? "font-semibold text-foreground" : "font-semibold text-destructive"}>{probabilityTotal}%</span></div></div>
                {calibration?.cold_start ? <StatusNotice tone="warning" message={`当前只有 ${calibration.sample_count} 条校准样本（完整锚点门槛 ${calibration.minimum_for_full_anchors}）。不输出精确流量数字；请把这次当作方向性 bet，概率会更平，confidence：${calibration.confidence}。`} /> : <StatusNotice tone="info" message={`当前 ${calibration?.sample_count || 0} 条校准样本已达到历史锚点门槛；仍需在保存前确认 blind。`} />}
                <div className="grid gap-3 md:grid-cols-[minmax(180px,0.42fr)_minmax(0,1fr)]"><label className="grid gap-1 text-sm"><span className="font-medium">标题</span><Input value={draft.title} onChange={(event) => updateDraft("title", event.target.value)} /></label><label className="grid gap-1 text-sm"><span className="font-medium">headline bucket</span><select value={draft.bucket} onChange={(event) => updateDraft("bucket", event.target.value)} className="h-10 rounded-md border bg-background px-3 text-sm">{profile.bucket_labels.map((label) => <option key={label} value={label}>{label}</option>)}</select></label></div>
                <div className="grid gap-2"><div className="flex items-center justify-between text-sm font-medium"><span>完整概率分布</span><Badge variant={probabilityTotal === 100 ? "secondary" : "destructive"}>合计 {probabilityTotal}%</Badge></div><div className="grid gap-2 sm:grid-cols-5">{draft.probabilities.map((item, index) => <label key={item.label} className="grid gap-1 rounded-md border bg-background p-2 text-xs"><span className="truncate text-muted-foreground">{item.label}</span><Input type="number" min={0} max={100} value={item.value} onChange={(event) => updateDraft("probabilities", draft.probabilities.map((entry, itemIndex) => itemIndex === index ? { ...entry, value: Math.max(0, Math.min(100, Number(event.target.value) || 0)) } : entry))} className="h-9 font-mono" /></label>)}</div></div>
                <div className="grid gap-3 xl:grid-cols-2"><Field label="一句话 reason" value={draft.reason} onChange={(value) => updateDraft("reason", value)} /><Field label="推理因素 factors" value={draft.factors} onChange={(value) => updateDraft("factors", value)} /><Field label="历史锚点 anchors" value={draft.anchors} onChange={(value) => updateDraft("anchors", value)} /><Field label="反事实 counterfactuals" value={draft.counterfactuals} onChange={(value) => updateDraft("counterfactuals", value)} /><Field label="关键校准假设 hypothesis" value={draft.hypothesis} onChange={(value) => updateDraft("hypothesis", value)} wide /></div>
                <label className="flex items-start gap-2 rounded-md border bg-muted/10 p-3 text-sm"><input type="checkbox" checked={reviewConfirmed} onChange={(event) => setReviewConfirmed(event.target.checked)} className="mt-1" /><span>我已逐项检查这份 AI 草稿，接受当前档位、概率、理由、锚点、反事实和 hypothesis，并确认保存为不可变正式承诺。</span></label>
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between"><Button variant="outline" onClick={resetDraft} disabled={busy === "save"} className="gap-2"><Undo2 className="h-4 w-4" />丢弃草稿</Button><Button onClick={savePrediction} disabled={!canSave} className="gap-2">{busy === "save" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}确认并保存正式承诺</Button></div>
              </div>
            )}
          </div>
        </div>
        {message ? <div className="border-t px-4 py-3 sm:px-5"><StatusNotice tone={messageTone(message)} message={message} /></div> : null}
      </div>

      <div className="rounded-md border bg-background">
        <div className="flex flex-col gap-2 border-b bg-muted/10 px-4 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-5"><div><h3 className="font-semibold">正式预测历史</h3><p className="mt-1 text-sm text-muted-foreground">JSON Prediction/Version 是唯一可变真相源；版本内容只读，作废只追加原因。</p></div><Badge variant="outline">{predictions.length} 条承诺</Badge></div>
        <div className="divide-y">{!predictions.length ? <div className="p-6 text-center text-sm text-muted-foreground">还没有正式预测。先完成一条已保存 ScoreRun。</div> : predictions.map((prediction) => { const latest = prediction.version_records[prediction.version_records.length - 1]; return <article key={prediction.id} className="space-y-3 p-4 sm:p-5"><div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between"><div className="min-w-0"><div className="flex flex-wrap items-center gap-2"><Badge variant={prediction.is_voided ? "destructive" : "default"}>{prediction.is_voided ? "已作废" : "不可变"}</Badge><Badge variant="outline">{prediction.id}</Badge>{latest ? <Badge variant="outline">v{latest.version_number}</Badge> : null}</div><h4 className="mt-2 truncate font-medium">{latest?.reviewed_prediction.title || prediction.content_id}</h4><div className="mt-1 break-all text-xs text-muted-foreground">{latest?.draft_identity.script_path} · {formatTime(prediction.updated_at)}</div></div><div className="flex flex-wrap gap-2">{latest ? <Badge variant="secondary">档位 {latest.reviewed_prediction.bucket}</Badge> : null}<Button variant="outline" size="sm" onClick={() => voidPrediction(prediction)} disabled={prediction.is_voided || busy === `void:${prediction.id}`} className="gap-2"><AlertTriangle className="h-3.5 w-3.5" />{prediction.is_voided ? "已作废" : "作废并留痕"}</Button></div></div>{latest ? <div className="grid gap-2 rounded-md border bg-muted/5 p-3 text-sm sm:grid-cols-3"><div><div className="text-xs text-muted-foreground">稿件 hash</div><div className="mt-1 font-mono text-xs">{latest.draft_snapshot.hash}</div></div><div><div className="text-xs text-muted-foreground">评分依据</div><div className="mt-1">{latest.score_evidence.score_run_id} · {latest.score_evidence.effective_composite.toFixed(2)}</div></div><div><div className="text-xs text-muted-foreground">blind 状态</div><div className="mt-1">{latest.blind_status}</div></div></div> : null}<div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">{latest?.reviewed_prediction.probabilities.map((item) => <div key={item.label} className="rounded-md border px-3 py-2 text-xs"><div className="flex justify-between gap-2"><span>{item.label}</span><span className="font-mono">{item.value}%</span></div><div className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted"><div className="h-full bg-primary" style={{ width: `${item.value}%` }} /></div></div>)}</div>{prediction.is_voided ? <StatusNotice tone="warning" message={`作废原因：${prediction.void_reason || "未填写"}。原版本仍保留，不能改写或硬删除。`} /> : null}<details className="rounded-md border"><summary className="cursor-pointer px-3 py-2 text-sm font-medium">查看只读版本与审计</summary><div className="space-y-2 border-t p-3 text-xs text-muted-foreground">{prediction.version_records.map((version) => <div key={version.id} className="rounded-md border p-3"><div className="flex flex-wrap items-center gap-2"><Badge variant="outline">v{version.version_number}</Badge><span className="font-mono">{version.id}</span><span>{formatTime(version.created_at)}</span></div><div className="mt-2">ScoreRun {version.score_evidence.score_run_id} · {version.score_evidence.user_override_applied ? "含用户纠偏快照" : "无用户纠偏"} · {version.prediction_basis}</div></div>)}</div></details></article> })}</div>
        {legacyCount ? <div className="border-t bg-muted/10 px-4 py-3 text-xs leading-5 text-muted-foreground sm:px-5">兼容提示：当前还有 {legacyCount} 条旧 Markdown predictions。它们仅只读展示，不会被迁移覆盖，也不是正式 JSON 预测的可变真相源。</div> : null}
      </div>
    </section>
  )
}

function Field({ label, value, onChange, wide = false }: { label: string; value: string; onChange: (value: string) => void; wide?: boolean }) {
  return <label className={`grid gap-1 text-sm ${wide ? "xl:col-span-2" : ""}`}><span className="font-medium">{label}</span><Textarea value={value} onChange={(event) => onChange(event.target.value)} className="min-h-[112px] text-sm leading-6" /></label>
}
