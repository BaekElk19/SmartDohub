import { useEffect, useMemo, useState } from "react"
import {
  ArrowRight,
  Check,
  ClipboardPaste,
  FileText,
  Loader2,
  RotateCcw,
  Save,
  ShieldCheck,
  Sparkles,
} from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { StatusNotice } from "@/components/ui/status-notice"
import { Textarea } from "@/components/ui/textarea"
import { friendlyError, messageTone } from "@/lib/errors"
import { ScoreHistoryPanel, type ScoreRun } from "@/features/content/ScoreHistoryPanel"

type TargetForm = "douyin_speech" | "wechat_article"
type Confidence = "high" | "medium" | "low"

type ScriptSummary = {
  path: string
  name: string
  title: string
  target_form?: string
}

type ScriptDetail = ScriptSummary & { content: string; front_matter?: Record<string, string> }

type Profile = {
  id: string
  label: string
  dimensions: Record<string, { label: string; description: string; weakness_threshold: number }>
}

type LlmProfile = {
  id: string
  name: string
  configured: boolean
  model: string
}

type DimensionResult = {
  score: number
  confidence: Confidence
  reason: string
}

type BlindScoreResult = {
  preview_id: string
  target_form: TargetForm
  rubric_version: string
  draft_hash: string
  dimensions: Record<string, DimensionResult>
  scores: Record<string, number>
  composite: number
  weakest_dimensions: string[]
  summary: string
  revision_notes: string[]
  llm?: { model?: string; profile_name?: string; base_url?: string }
  persistence: { saved: false; kind: "temporary_preview" }
  assessment_scope: "content_structure_quality_only"
}

type RevisionResult = {
  title?: string
  target_dimensions: string[]
  change_plan: string[]
  risk_notes: string[]
  revised_markdown: string
  llm?: { model?: string }
}

const targetLabels: Record<TargetForm, string> = {
  douyin_speech: "抖音口播",
  wechat_article: "微信公众号文章",
}

const confidenceLabels: Record<Confidence, string> = {
  high: "高置信",
  medium: "中置信",
  low: "低置信",
}

async function scoringApi<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  })
  const data = await response.json().catch(() => ({}))
  if (!response.ok || data.error) {
    throw new Error(friendlyError(data.error || `HTTP ${response.status}`, "可信评分请求没有完成"))
  }
  return data as T
}

function confidenceVariant(confidence: Confidence) {
  return confidence === "low" ? "outline" : confidence === "high" ? "default" : "secondary"
}

function changedScoreRows(before: BlindScoreResult | null, after: BlindScoreResult | null) {
  if (!before || !after) return []
  return Object.keys(after.dimensions).map((dimension) => ({
    dimension,
    before: before.dimensions[dimension]?.score ?? 0,
    after: after.dimensions[dimension]?.score ?? 0,
  }))
}

export function BlindScoringWorkspace({
  initialTargetForm,
  scripts,
  profiles,
  rubrics,
  llmProfiles,
  defaultLlmProfileId,
  onScriptSaved,
}: {
  initialTargetForm: TargetForm
  scripts: ScriptSummary[]
  profiles: Record<string, Profile>
  rubrics?: Record<string, string>
  llmProfiles: LlmProfile[]
  defaultLlmProfileId: string
  onScriptSaved?: (path: string) => Promise<void> | void
}) {
  const [targetForm, setTargetForm] = useState<TargetForm>(initialTargetForm)
  const [sourceMode, setSourceMode] = useState<"paste" | "existing">("paste")
  const [selectedPath, setSelectedPath] = useState("")
  const [title, setTitle] = useState("")
  const [draftText, setDraftText] = useState("")
  const [baselineText, setBaselineText] = useState("")
  const [scoredText, setScoredText] = useState("")
  const [baselineScore, setBaselineScore] = useState<BlindScoreResult | null>(null)
  const [score, setScore] = useState<BlindScoreResult | null>(null)
  const [selectedWeakDimensions, setSelectedWeakDimensions] = useState<string[]>([])
  const [llmProfileId, setLlmProfileId] = useState(defaultLlmProfileId)
  const [busy, setBusy] = useState<"" | "load" | "score" | "revise" | "save" | "save-score">("")
  const [message, setMessage] = useState("")
  const [revisionPlan, setRevisionPlan] = useState<string[]>([])
  const [contentIdentity, setContentIdentity] = useState(() => `paste-${crypto.randomUUID()}`)
  const [savedRun, setSavedRun] = useState<ScoreRun | null>(null)
  const [baselineSavedRun, setBaselineSavedRun] = useState<ScoreRun | null>(null)
  const [historyRefreshKey, setHistoryRefreshKey] = useState(0)

  const profile = profiles[targetForm]
  const availableScripts = useMemo(
    () => scripts.filter((script) => (script.target_form || "douyin_speech") === targetForm),
    [scripts, targetForm],
  )
  const selectedModel = llmProfiles.find((item) => item.id === llmProfileId)
  const hasUnscoredChanges = Boolean(score && draftText.trim() !== scoredText.trim())
  const hasComparison = Boolean(baselineText && draftText.trim() !== baselineText.trim())
  const comparisonRows = changedScoreRows(baselineScore, hasUnscoredChanges ? null : score)

  useEffect(() => {
    if (llmProfiles.some((item) => item.id === llmProfileId)) return
    const configuredDefault = llmProfiles.find((item) => item.id === defaultLlmProfileId)
    setLlmProfileId(configuredDefault?.id || llmProfiles[0]?.id || "")
  }, [defaultLlmProfileId, llmProfileId, llmProfiles])

  function resetAssessment(nextForm = targetForm) {
    setBaselineText("")
    setScoredText("")
    setBaselineScore(null)
    setScore(null)
    setSelectedWeakDimensions([])
    setRevisionPlan([])
    setSavedRun(null)
    setBaselineSavedRun(null)
    setMessage("")
    if (nextForm !== targetForm) {
      setSelectedPath("")
      setTitle("")
      setDraftText("")
    }
  }

  function switchTargetForm(nextForm: TargetForm) {
    resetAssessment(nextForm)
    setTargetForm(nextForm)
  }

  async function loadExistingScript(path: string) {
    setSelectedPath(path)
    setContentIdentity(path ? `script-${path}` : `paste-${crypto.randomUUID()}`)
    resetAssessment()
    if (!path) return
    setBusy("load")
    try {
      const detail = await scoringApi<ScriptDetail>(`/api/cheat/scripts/${encodeURIComponent(path)}`)
      setTitle(detail.title || detail.name)
      setContentIdentity(detail.front_matter?.score_content_id || `script-${path}`)
      setDraftText(detail.content)
      setMessage("已载入稿件快照。评分请求只会发送标题和正文，不会发送历史评分或发布数据。")
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function runScore() {
    const content = draftText.trim()
    if (!content) {
      setMessage("请先粘贴正文或选择已有稿件。")
      return
    }
    if (!llmProfileId || !selectedModel?.configured) {
      setMessage("请先选择一个已配置 API key 的模型预设。")
      return
    }
    setBusy("score")
    setMessage("正在执行隔离盲评分。本次结果仅保存在当前页面。")
    try {
      const result = await scoringApi<BlindScoreResult>("/api/cheat/blind-score", {
        method: "POST",
        body: JSON.stringify({
          draft_snapshot: { title: title.trim(), content },
          content_form: targetForm,
          target_form: targetForm,
          llm: { profile_id: llmProfileId },
        }),
      })
      if (!baselineText) {
        setBaselineText(content)
        setBaselineScore(result)
      } else if (content === baselineText.trim()) {
        setBaselineScore(result)
      }
      setScore(result)
      setSavedRun(null)
      setScoredText(content)
      setSelectedWeakDimensions(result.weakest_dimensions)
      setMessage(`评分完成：${result.rubric_version}，${result.llm?.model || selectedModel.model}。结果未写入预测、复盘或 rubric。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function saveCurrentScore() {
    if (!score || hasUnscoredChanges) {
      setMessage("请先完成当前稿件评分，再保存这次结果。")
      return
    }
    setBusy("save-score")
    try {
      const result = await scoringApi<{ created: boolean; run: ScoreRun }>("/api/cheat/score-runs", {
        method: "POST",
        body: JSON.stringify({
          preview_id: score.preview_id,
          draft_snapshot: { title: title.trim(), content: scoredText.trim() },
          content_identity: { content_id: contentIdentity, script_path: selectedPath || null },
          source: { kind: hasComparison ? "revision" : "original", parent_run_id: hasComparison ? baselineSavedRun?.id || null : null },
          score_result: {
            target_form: score.target_form,
            rubric_version: score.rubric_version,
            draft_hash: score.draft_hash,
            dimensions: score.dimensions,
            composite: score.composite,
            summary: score.summary,
            revision_notes: score.revision_notes,
            llm: score.llm || {},
          },
          llm_profile_id: llmProfileId,
        }),
      })
      setSavedRun(result.run)
      if (scoredText.trim() === baselineText.trim()) setBaselineSavedRun(result.run)
      setHistoryRefreshKey((value) => value + 1)
      setMessage(result.created ? "评分已明确保存。现在可以纠偏、查看详情或与历史记录比较。" : "这次评分已保存过，没有生成重复记录。")
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function reviseWeakDimensions() {
    if (!score || !selectedWeakDimensions.length) {
      setMessage("请先完成评分，并至少选择一个弱项。")
      return
    }
    setBusy("revise")
    setMessage("正在生成修改稿。原稿不会被覆盖。")
    try {
      const result = await scoringApi<RevisionResult>("/api/cheat/blind-revision", {
        method: "POST",
        body: JSON.stringify({
          draft_snapshot: { title: title.trim(), content: draftText.trim() },
          target_form: targetForm,
          target_dimensions: selectedWeakDimensions,
          scores: score.scores,
          score_reasons: Object.fromEntries(Object.entries(score.dimensions).map(([dim, item]) => [dim, item.reason])),
          llm: { profile_id: llmProfileId },
        }),
      })
      setTitle(result.title || title)
      setDraftText(result.revised_markdown)
      setRevisionPlan([...result.change_plan, ...result.risk_notes.map((item) => `注意：${item}`)])
      setMessage("修改稿已进入编辑区。检查并手动调整后，点击“重新评分”查看前后变化。")
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function saveRevision() {
    if (!hasComparison || !draftText.trim()) {
      setMessage("当前没有需要另存的修改稿。")
      return
    }
    setBusy("save")
    try {
      const result = await scoringApi<{ path: string }>("/api/cheat/scripts", {
        method: "POST",
        body: JSON.stringify({
          title: title.trim() || "可信评分修订稿",
          content: draftText.trim(),
          target_form: targetForm,
          score_content_id: baselineSavedRun?.content_id || savedRun?.content_id || contentIdentity,
          score_parent_run_id: baselineSavedRun?.id || savedRun?.id || "",
        }),
      })
      await onScriptSaved?.(result.path)
      setMessage(`修改稿已由你确认另存：${result.path}。临时评分结果仍未持久化。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  function restoreOriginal() {
    if (!baselineText) return
    setDraftText(baselineText)
    setScore(baselineScore)
    setScoredText(baselineText)
    setSelectedWeakDimensions(baselineScore?.weakest_dimensions || [])
    setRevisionPlan([])
    setMessage("已恢复到本轮原稿。")
  }

  return (
    <section aria-labelledby="trusted-scoring-title" className="overflow-hidden rounded-md border bg-background">
      <div className="border-b bg-muted/20 px-4 py-4 sm:px-5">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
          <div className="min-w-0">
            <div className="mb-2 flex flex-wrap items-center gap-2">
              <Badge className="gap-1"><ShieldCheck className="h-3 w-3" />原生隔离评分</Badge>
              <Badge variant="outline">临时结果，不写入闭环</Badge>
            </div>
            <h2 id="trusted-scoring-title" className="text-lg font-semibold">可信评分工作台</h2>
            <p className="mt-1 max-w-3xl text-sm leading-6 text-muted-foreground">
              只判断当前稿件的内容结构质量。这里不做流量预测，也不宣称“会爆”；正式发布前预测是另一条需要确认保存的流程。
            </p>
          </div>
          <div className="flex w-full rounded-md border bg-background p-1 lg:w-auto" aria-label="内容形态">
            {(Object.keys(targetLabels) as TargetForm[]).map((form) => (
              <button
                key={form}
                type="button"
                aria-pressed={targetForm === form}
                onClick={() => switchTargetForm(form)}
                className={`min-h-9 flex-1 px-3 text-sm font-medium transition-colors lg:flex-none ${targetForm === form ? "bg-primary text-primary-foreground" : "hover:bg-muted"}`}
              >
                {targetLabels[form]}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="grid gap-0 xl:grid-cols-[minmax(360px,0.9fr)_minmax(520px,1.1fr)]">
        <div className="space-y-4 border-b p-4 sm:p-5 xl:border-b-0 xl:border-r">
          <div className="grid grid-cols-2 rounded-md border p-1" aria-label="稿件来源">
            <button
              type="button"
              aria-pressed={sourceMode === "paste"}
              onClick={() => {
                setSourceMode("paste")
                setSelectedPath("")
                setContentIdentity(`paste-${crypto.randomUUID()}`)
                resetAssessment()
              }}
              className={`flex min-h-9 items-center justify-center gap-2 px-3 text-sm font-medium ${sourceMode === "paste" ? "bg-muted" : "hover:bg-muted/50"}`}
            >
              <ClipboardPaste className="h-4 w-4" />粘贴新稿
            </button>
            <button
              type="button"
              aria-pressed={sourceMode === "existing"}
              onClick={() => setSourceMode("existing")}
              className={`flex min-h-9 items-center justify-center gap-2 px-3 text-sm font-medium ${sourceMode === "existing" ? "bg-muted" : "hover:bg-muted/50"}`}
            >
              <FileText className="h-4 w-4" />选择已有稿件
            </button>
          </div>

          {sourceMode === "existing" ? (
            <label className="grid gap-1.5 text-sm">
              <span className="font-medium">已有稿件</span>
              <select
                value={selectedPath}
                onChange={(event) => loadExistingScript(event.target.value)}
                className="h-10 w-full min-w-0 rounded-md border bg-background px-3 text-sm"
              >
                <option value="">选择一篇稿件</option>
                {availableScripts.map((script) => <option key={script.path} value={script.path}>{script.name}</option>)}
              </select>
            </label>
          ) : null}

          <label className="grid gap-1.5 text-sm">
            <span className="font-medium">标题</span>
            <Input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="可选，用于帮助判断标题或开头" />
          </label>
          <label className="grid gap-1.5 text-sm">
            <span className="flex items-center justify-between gap-3 font-medium">
              <span>{baselineText ? "当前修改稿" : "稿件正文"}</span>
              <span className="font-normal text-muted-foreground">{draftText.length} 字</span>
            </span>
            <Textarea
              value={draftText}
              onChange={(event) => setDraftText(event.target.value)}
              placeholder={targetForm === "douyin_speech" ? "粘贴可直接朗读的口播稿" : "粘贴微信公众号文章正文"}
              className="min-h-[360px] font-mono text-sm leading-6"
            />
          </label>

          <div className="grid gap-3 sm:grid-cols-[1fr_auto]">
            <label className="grid min-w-0 gap-1.5 text-sm">
              <span className="font-medium">本次模型</span>
              <select
                value={llmProfileId}
                onChange={(event) => setLlmProfileId(event.target.value)}
                className="h-10 w-full min-w-0 rounded-md border bg-background px-3 text-sm"
              >
                {llmProfiles.map((item) => (
                  <option key={item.id} value={item.id} disabled={!item.configured}>
                    {item.name} · {item.model}{item.configured ? "" : "（未配置）"}
                  </option>
                ))}
              </select>
            </label>
            <Button onClick={runScore} disabled={busy === "score" || busy === "load" || !draftText.trim()} className="mt-auto gap-2">
              {busy === "score" ? <Loader2 className="h-4 w-4 animate-spin" /> : hasUnscoredChanges ? <RotateCcw className="h-4 w-4" /> : <ShieldCheck className="h-4 w-4" />}
              {hasUnscoredChanges ? "重新评分" : "开始评分"}
            </Button>
          </div>
          {message ? <StatusNotice tone={messageTone(message)} message={message} /> : null}
        </div>

        <div className="min-w-0 space-y-5 p-4 sm:p-5">
          {!score ? (
            <div className="grid min-h-[420px] place-items-center border border-dashed p-6 text-center">
              <div className="max-w-sm">
                <ShieldCheck className="mx-auto h-9 w-9 text-muted-foreground" />
                <h3 className="mt-3 text-base font-semibold">等待稿件评分</h3>
                <p className="mt-2 text-sm leading-6 text-muted-foreground">评分后会在这里看到完整维度、逐维置信度、具体理由、最弱项和可执行建议。</p>
              </div>
            </div>
          ) : (
            <>
              <div className="flex flex-col gap-3 border-b pb-4 sm:flex-row sm:items-end sm:justify-between">
                <div>
                  <div className="text-sm text-muted-foreground">综合结构分</div>
                  <div className="mt-1 flex items-end gap-2">
                    <span className="text-4xl font-semibold tabular-nums">{score.composite.toFixed(2)}</span>
                    <span className="pb-1 text-sm text-muted-foreground">/ 10</span>
                  </div>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Badge variant="outline">rubric {score.rubric_version}</Badge>
                  <Badge variant="outline">快照 {score.draft_hash}</Badge>
                  <Badge variant="secondary">仅结构质量</Badge>
                  {savedRun ? <Badge>已保存</Badge> : <Badge variant="outline">未保存预览</Badge>}
                </div>
              </div>

              {hasUnscoredChanges ? (
                <StatusNotice tone="warning" message="正文已修改，当前分数仍对应上一次快照。重新评分后才会计算前后变化。" />
              ) : null}

              <div className="space-y-2">
                {Object.entries(score.dimensions).map(([dimension, item]) => {
                  const isWeak = score.weakest_dimensions.includes(dimension)
                  const selected = selectedWeakDimensions.includes(dimension)
                  return (
                    <button
                      key={dimension}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => setSelectedWeakDimensions((current) => current.includes(dimension) ? current.filter((item) => item !== dimension) : [...current, dimension])}
                      className={`grid w-full gap-3 rounded-md border p-3 text-left transition-colors sm:grid-cols-[minmax(150px,0.42fr)_minmax(260px,1fr)] ${selected ? "border-primary bg-primary/5" : "hover:bg-muted/30"}`}
                    >
                      <span className="flex min-w-0 items-center gap-3">
                        <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-md border text-base font-semibold tabular-nums ${isWeak ? "border-destructive/40 text-destructive" : ""}`}>{item.score}</span>
                        <span className="min-w-0">
                          <span className="block truncate text-sm font-medium">{profile?.dimensions[dimension]?.label || dimension}</span>
                          <span className="mt-1 flex flex-wrap gap-1.5">
                            <Badge variant={confidenceVariant(item.confidence)}>{confidenceLabels[item.confidence]}</Badge>
                            {isWeak ? <Badge variant="outline">优先修改</Badge> : null}
                          </span>
                        </span>
                      </span>
                      <span className="text-sm leading-6 text-muted-foreground">{item.reason}</span>
                    </button>
                  )
                })}
              </div>

              <div className="grid gap-4 border-t pt-4 lg:grid-cols-2">
                <div>
                  <h3 className="text-sm font-semibold">总体判断</h3>
                  <p className="mt-2 text-sm leading-6 text-muted-foreground">{score.summary}</p>
                </div>
                <div>
                  <h3 className="text-sm font-semibold">可执行修改建议</h3>
                  <ol className="mt-2 space-y-2 text-sm leading-6 text-muted-foreground">
                    {score.revision_notes.map((note, index) => <li key={`${index}-${note}`} className="flex gap-2"><span className="font-mono text-foreground">{index + 1}.</span><span>{note}</span></li>)}
                  </ol>
                </div>
              </div>

              <div className="flex flex-col gap-3 border-t pt-4 sm:flex-row sm:items-center sm:justify-between">
                <div className="text-sm text-muted-foreground">
                  已选 {selectedWeakDimensions.length} 项：{selectedWeakDimensions.map((dim) => profile?.dimensions[dim]?.label || dim).join(" / ") || "未选择"}
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button variant="outline" onClick={saveCurrentScore} disabled={busy === "save-score" || hasUnscoredChanges} className="gap-2">
                    {busy === "save-score" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                    {savedRun ? "已保存评分" : "保存评分"}
                  </Button>
                  <Button onClick={reviseWeakDimensions} disabled={busy === "revise" || !selectedWeakDimensions.length || hasUnscoredChanges} className="gap-2">
                    {busy === "revise" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                    按选中弱项生成修改稿
                  </Button>
                </div>
              </div>
            </>
          )}
        </div>
      </div>

      {hasComparison ? (
        <div className="border-t bg-muted/10 p-4 sm:p-5">
          <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h3 className="font-semibold">原稿 / 修改稿对比</h3>
              <p className="mt-1 text-sm text-muted-foreground">修改稿保持可编辑；只有点击另存才会创建新稿件，评分结果不会一起保存。</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" size="sm" onClick={restoreOriginal} className="gap-2"><RotateCcw className="h-4 w-4" />恢复原稿</Button>
              <Button variant="outline" size="sm" onClick={saveRevision} disabled={busy === "save"} className="gap-2">
                {busy === "save" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}另存修改稿
              </Button>
            </div>
          </div>
          {revisionPlan.length ? (
            <div className="mb-4 flex flex-wrap gap-2">{revisionPlan.map((item) => <Badge key={item} variant="outline" className="whitespace-normal py-1">{item}</Badge>)}</div>
          ) : null}
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="min-w-0">
              <div className="mb-2 flex items-center gap-2 text-sm font-medium"><FileText className="h-4 w-4" />原稿</div>
              <div className="max-h-[420px] overflow-auto whitespace-pre-wrap rounded-md border bg-background p-4 text-sm leading-7">{baselineText}</div>
            </div>
            <div className="min-w-0">
              <div className="mb-2 flex items-center gap-2 text-sm font-medium"><ArrowRight className="h-4 w-4" />修改稿</div>
              <div className="max-h-[420px] overflow-auto whitespace-pre-wrap rounded-md border bg-background p-4 text-sm leading-7">{draftText}</div>
            </div>
          </div>
          {comparisonRows.length ? (
            <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
              {comparisonRows.map((row) => {
                const delta = row.after - row.before
                return (
                  <div key={row.dimension} className="flex items-center justify-between gap-3 rounded-md border bg-background px-3 py-2 text-sm">
                    <span className="truncate">{profile?.dimensions[row.dimension]?.label || row.dimension}</span>
                    <span className="flex shrink-0 items-center gap-1 font-mono tabular-nums">
                      {row.before}<ArrowRight className="h-3 w-3" />{row.after}
                      {delta > 0 ? <span className="text-primary">+{delta}</span> : delta === 0 ? <Check className="h-3 w-3 text-muted-foreground" /> : <span className="text-destructive">{delta}</span>}
                    </span>
                  </div>
                )
              })}
            </div>
          ) : null}
        </div>
      ) : null}
      <ScoreHistoryPanel targetForm={targetForm} profile={profile} refreshKey={historyRefreshKey} focusRunId={savedRun?.id} />
      <details className="border-t bg-background">
        <summary className="cursor-pointer px-4 py-3 text-sm font-medium sm:px-5">查看当前 {targetLabels[targetForm]} rubric 定义</summary>
        <div className="border-t p-4 sm:p-5">
          <pre className="max-h-[480px] overflow-auto whitespace-pre-wrap text-xs leading-6 text-muted-foreground">
            {rubrics?.[targetForm] || "尚未读取到当前评分标准。"}
          </pre>
        </div>
      </details>
    </section>
  )
}
