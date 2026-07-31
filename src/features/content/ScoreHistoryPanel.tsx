import { useEffect, useMemo, useState } from "react"
import { ArrowRight, BarChart3, GitCompare, History, Loader2, Save, Trash2 } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { StatusNotice } from "@/components/ui/status-notice"
import { Textarea } from "@/components/ui/textarea"
import { friendlyError } from "@/lib/errors"

type TargetForm = "douyin_speech" | "wechat_article"
type Profile = { dimensions: Record<string, { label: string; weakness_threshold: number }> }

export type ScoreRun = {
  id: string
  content_id: string
  version_id: string
  content_form: TargetForm
  target_form: TargetForm
  rubric_version: string
  model: { profile_id: string; profile_name: string; model: string; provider: string }
  source: { kind: "original" | "revision"; script_path?: string | null; parent_run_id?: string | null }
  ai_result: {
    dimensions: Record<string, { score: number; confidence: "high" | "medium" | "low"; reason: string }>
    composite: number
    summary: string
    revision_notes: string[]
  }
  overrides: Array<{ id: string; dimension_id: string; score: number; reason?: string | null; created_at: string }>
  effective_scores: Record<string, number>
  effective_composite: number
  has_overrides: boolean
  is_voided: boolean
  voided_at?: string | null
  void_reason?: string | null
  prediction_link?: { prediction_id: string; prediction_version_id: string; version_number: number; linked_at: string } | null
  audit: { created_at: string; updated_at: string }
  snapshot?: { title: string; char_count: number }
  draft_snapshot?: { title: string; content: string }
}

type InsightItem = { dimension_id: string; label: string; count?: number; average?: number }
type Insights = {
  sample_count: number
  minimum_samples: number
  weaknesses: { status: string; items: InsightItem[] }
  averages: { status: string; items: InsightItem[] }
  corrections: { status: string; items: InsightItem[] }
  model_divergence: { status: string; items: Array<{ content_id: string; models: string[]; composite_gap: number; max_dimension_gap: number }> }
}

async function historyApi<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init })
  const data = await response.json().catch(() => ({}))
  if (!response.ok || data.error) throw new Error(friendlyError(data.error || `HTTP ${response.status}`, "评分历史请求没有完成"))
  return data as T
}

function formatTime(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("zh-CN", { hour12: false })
}

function latestOverrides(run: ScoreRun) {
  const latest: Record<string, ScoreRun["overrides"][number]> = {}
  run.overrides.forEach((item) => { latest[item.dimension_id] = item })
  return latest
}

function runGroupLabel(run: ScoreRun, groupBy: "time" | "content" | "model" | "rubric") {
  if (groupBy === "content") return run.snapshot?.title || run.content_id
  if (groupBy === "model") return run.model.model
  if (groupBy === "rubric") return run.rubric_version
  return new Date(run.audit.created_at).toLocaleDateString("zh-CN")
}

export function ScoreHistoryPanel({ targetForm, profile, refreshKey, focusRunId }: {
  targetForm: TargetForm
  profile: Profile
  refreshKey: number
  focusRunId?: string
}) {
  const [view, setView] = useState<"history" | "insights">("history")
  const [runs, setRuns] = useState<ScoreRun[]>([])
  const [insights, setInsights] = useState<Insights | null>(null)
  const [selected, setSelected] = useState<ScoreRun | null>(null)
  const [compareIds, setCompareIds] = useState<[string, string]>(["", ""])
  const [contentFilter, setContentFilter] = useState("")
  const [versionFilter, setVersionFilter] = useState("")
  const [modelFilter, setModelFilter] = useState("")
  const [rubricFilter, setRubricFilter] = useState("")
  const [groupBy, setGroupBy] = useState<"time" | "content" | "model" | "rubric">("time")
  const [showVoided, setShowVoided] = useState(false)
  const [overrideDimension, setOverrideDimension] = useState("")
  const [overrideScore, setOverrideScore] = useState(3)
  const [overrideReason, setOverrideReason] = useState("")
  const [busy, setBusy] = useState("")
  const [message, setMessage] = useState("")

  async function loadData(preferredRunId?: string) {
    setBusy("load")
    try {
      const [historyResult, insightResult] = await Promise.all([
        historyApi<{ runs: ScoreRun[] }>(`/api/cheat/score-runs?content_form=${targetForm}&include_voided=true`),
        historyApi<Insights>(`/api/cheat/score-insights?content_form=${targetForm}`),
      ])
      setRuns(historyResult.runs)
      setInsights(insightResult)
      const nextId = preferredRunId || selected?.id
      if (nextId) {
        const summary = historyResult.runs.find((item) => item.id === nextId)
        if (summary) {
          const detail = await historyApi<ScoreRun>(`/api/cheat/score-runs/${summary.id}`)
          setSelected(detail)
          setOverrideDimension((current) => current || Object.keys(detail.ai_result.dimensions)[0] || "")
        }
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  useEffect(() => { void loadData(focusRunId) }, [targetForm, refreshKey, focusRunId])

  const filteredRuns = useMemo(() => {
    const filtered = runs.filter((run) =>
      (showVoided || !run.is_voided)
      && (!contentFilter || run.content_id === contentFilter)
      && (!versionFilter || run.version_id === versionFilter)
      && (!modelFilter || run.model.model === modelFilter)
      && (!rubricFilter || run.rubric_version === rubricFilter))
    if (groupBy === "content") return [...filtered].sort((a, b) => a.content_id.localeCompare(b.content_id) || b.audit.created_at.localeCompare(a.audit.created_at))
    if (groupBy === "model") return [...filtered].sort((a, b) => a.model.model.localeCompare(b.model.model) || b.audit.created_at.localeCompare(a.audit.created_at))
    if (groupBy === "rubric") return [...filtered].sort((a, b) => a.rubric_version.localeCompare(b.rubric_version) || b.audit.created_at.localeCompare(a.audit.created_at))
    return filtered
  }, [runs, showVoided, contentFilter, versionFilter, modelFilter, rubricFilter, groupBy])

  const compareA = runs.find((run) => run.id === compareIds[0])
  const compareB = runs.find((run) => run.id === compareIds[1])
  const latest = selected ? latestOverrides(selected) : {}

  async function openRun(runId: string) {
    setBusy(`open:${runId}`)
    try {
      const detail = await historyApi<ScoreRun>(`/api/cheat/score-runs/${runId}`)
      setSelected(detail)
      setOverrideDimension(Object.keys(detail.ai_result.dimensions)[0] || "")
      setMessage("")
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function submitOverride() {
    if (!selected || !overrideDimension) return
    setBusy("override")
    try {
      const result = await historyApi<{ run: ScoreRun }>(`/api/cheat/score-runs/${selected.id}/overrides`, {
        method: "POST",
        body: JSON.stringify({ dimension_id: overrideDimension, score: overrideScore, reason: overrideReason }),
      })
      setSelected(result.run)
      setOverrideReason("")
      setMessage("纠偏已追加。AI 原始分与理由保持不变。")
      await loadData(result.run.id)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  async function voidRun() {
    if (!selected || !window.confirm("确认作废这条评分记录？记录和审计事件会保留，但默认不再进入历史与洞察。")) return
    setBusy("void")
    try {
      await historyApi(`/api/cheat/score-runs/${selected.id}/void`, { method: "POST", body: JSON.stringify({ confirm: true, reason: "用户在评分工作台作废" }) })
      setSelected(null)
      setMessage("评分记录已作废并保留审计。")
      await loadData()
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy("")
    }
  }

  const optionLabel = (run: ScoreRun) => `${run.snapshot?.title || run.content_id} · ${run.model.model} · ${run.rubric_version}`

  return (
    <section className="border-t" aria-labelledby="score-history-title">
      <div className="flex flex-col gap-3 border-b bg-muted/10 px-4 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-5">
        <div>
          <h3 id="score-history-title" className="font-semibold">评分历史与个人纠偏</h3>
          <p className="mt-1 text-sm text-muted-foreground">只统计明确保存的评分；这些数据不会送入 blind scorer。</p>
        </div>
        <div className="grid grid-cols-2 rounded-md border bg-background p-1">
          <button type="button" onClick={() => setView("history")} className={`flex min-h-9 items-center justify-center gap-2 px-3 text-sm ${view === "history" ? "bg-muted font-medium" : "hover:bg-muted/50"}`}><History className="h-4 w-4" />历史</button>
          <button type="button" onClick={() => setView("insights")} className={`flex min-h-9 items-center justify-center gap-2 px-3 text-sm ${view === "insights" ? "bg-muted font-medium" : "hover:bg-muted/50"}`}><BarChart3 className="h-4 w-4" />洞察</button>
        </div>
      </div>
      {message ? <div className="px-4 pt-4 sm:px-5"><StatusNotice tone={message.includes("没有完成") ? "error" : "info"} message={message} /></div> : null}

      {view === "insights" ? (
        <div className="p-4 sm:p-5">
          {!insights || insights.sample_count < insights.minimum_samples ? (
            <div className="rounded-md border border-dashed p-6 text-sm text-muted-foreground">
              样本不足：当前 {insights?.sample_count || 0} 条已保存评分，至少需要 {insights?.minimum_samples || 3} 条才展示弱项、均值和纠偏趋势。系统不会补造趋势或流量预测。
            </div>
          ) : (
            <div className="divide-y rounded-md border">
              <InsightRow title="最常见弱项" text={insights.weaknesses.items.slice(0, 4).map((item) => `${item.label} ${item.count} 次`).join(" · ") || "暂无"} />
              <InsightRow title="维度均值（由低到高）" text={insights.averages.items.slice(0, 5).map((item) => `${item.label} ${item.average}`).join(" · ") || "暂无"} />
              <InsightRow title="最常纠正 AI" text={insights.corrections.items.slice(0, 4).map((item) => `${item.label} ${item.count} 次`).join(" · ") || "尚无纠偏"} />
              <InsightRow title="模型明显分歧" text={insights.model_divergence.items.length ? insights.model_divergence.items.map((item) => `${item.models.join(" / ")}：综合差 ${item.composite_gap}，最大维度差 ${item.max_dimension_gap}`).join("；") : "样本不足：需要同一版本、同一 rubric 的至少两个模型评分。"} />
            </div>
          )}
        </div>
      ) : (
        <div className="grid min-w-0 xl:grid-cols-[minmax(360px,0.85fr)_minmax(520px,1.15fr)]">
          <div className="min-w-0 border-b p-4 sm:p-5 xl:border-b-0 xl:border-r">
            <div className="grid gap-2 sm:grid-cols-2">
              <FilterSelect label="稿件" value={contentFilter} onChange={setContentFilter} options={[...new Map(runs.map((run) => [run.content_id, run.snapshot?.title || run.content_id])).entries()]} />
              <FilterSelect label="版本" value={versionFilter} onChange={setVersionFilter} options={[...new Set(runs.map((run) => run.version_id))].map((value) => [value, value.slice(-8)])} />
              <FilterSelect label="模型" value={modelFilter} onChange={setModelFilter} options={[...new Set(runs.map((run) => run.model.model))].map((value) => [value, value])} />
              <FilterSelect label="rubric" value={rubricFilter} onChange={setRubricFilter} options={[...new Set(runs.map((run) => run.rubric_version))].map((value) => [value, value])} />
            </div>
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
              <label className="flex items-center gap-2 text-xs text-muted-foreground"><input type="checkbox" checked={showVoided} onChange={(event) => setShowVoided(event.target.checked)} />显示已作废</label>
              <label className="flex items-center gap-2 text-xs"><span className="text-muted-foreground">分组</span><select value={groupBy} onChange={(event) => setGroupBy(event.target.value as typeof groupBy)} className="h-8 rounded-md border bg-background px-2"><option value="time">时间</option><option value="content">稿件</option><option value="model">模型</option><option value="rubric">rubric</option></select></label>
            </div>
            <div className="mt-4 divide-y rounded-md border">
              {busy === "load" && !runs.length ? <div className="flex items-center gap-2 p-4 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" />读取评分历史</div> : null}
              {!busy && !filteredRuns.length ? <div className="p-6 text-center text-sm text-muted-foreground">没有符合筛选条件的已保存评分。</div> : null}
              {filteredRuns.map((run, index) => {
                const groupLabel = runGroupLabel(run, groupBy)
                const previousLabel = index ? runGroupLabel(filteredRuns[index - 1], groupBy) : ""
                return <div key={run.id}>{groupLabel !== previousLabel ? <div className="border-b bg-muted/20 px-3 py-1.5 text-xs font-medium text-muted-foreground">{groupLabel}</div> : null}<button type="button" onClick={() => openRun(run.id)} className={`w-full p-3 text-left hover:bg-muted/30 ${selected?.id === run.id ? "bg-primary/5" : ""}`}>
                  <div className="flex flex-wrap items-center gap-2"><span className="min-w-0 flex-1 truncate text-sm font-medium">{run.snapshot?.title || "未命名稿件"}</span><span className="font-mono text-sm">{run.ai_result.composite.toFixed(2)}</span>{run.has_overrides ? <ArrowRight className="h-3 w-3" /> : null}{run.has_overrides ? <span className="font-mono text-sm text-primary">{run.effective_composite.toFixed(2)}</span> : null}</div>
                  <div className="mt-2 flex flex-wrap gap-1.5"><Badge variant={run.source.kind === "revision" ? "secondary" : "outline"}>{run.source.kind === "revision" ? "修订稿重评" : "原稿"}</Badge><Badge variant="outline">{run.model.model}</Badge><Badge variant="outline">{run.rubric_version}</Badge>{run.prediction_link ? <Badge>已进入正式预测 v{run.prediction_link.version_number}</Badge> : null}{run.is_voided ? <Badge variant="destructive">已作废</Badge> : null}</div>
                  <div className="mt-2 text-xs text-muted-foreground">{formatTime(run.audit.created_at)} · {run.version_id.slice(-8)}</div>
                </button></div>
              })}
            </div>
          </div>

          <div className="min-w-0 space-y-5 p-4 sm:p-5">
            <div>
              <div className="mb-2 flex items-center gap-2 text-sm font-semibold"><GitCompare className="h-4 w-4" />比较两次记录</div>
              <div className="grid gap-2 sm:grid-cols-2">
                {[0, 1].map((index) => <select key={index} value={compareIds[index]} onChange={(event) => setCompareIds(index === 0 ? [event.target.value, compareIds[1]] : [compareIds[0], event.target.value])} className="h-10 min-w-0 rounded-md border bg-background px-3 text-sm"><option value="">选择记录 {index + 1}</option>{runs.filter((run) => !run.is_voided).map((run) => <option key={run.id} value={run.id}>{optionLabel(run)}</option>)}</select>)}
              </div>
              {compareA && compareB ? <ComparisonTable first={compareA} second={compareB} profile={profile} /> : <div className="mt-2 text-xs text-muted-foreground">可跨版本、模型或 rubric 比较，逐维显示 AI 原始分变化。</div>}
            </div>

            {!selected ? <div className="grid min-h-[280px] place-items-center rounded-md border border-dashed p-6 text-center text-sm text-muted-foreground">从左侧打开一条评分，查看原始理由并提交单维纠偏。</div> : (
              <div className="space-y-4 border-t pt-4">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0"><h4 className="truncate font-semibold">{selected.draft_snapshot?.title || "未命名稿件"}</h4><div className="mt-1 text-xs text-muted-foreground">{selected.model.profile_name} · {selected.model.provider} · {selected.rubric_version}</div></div>
                  <div className="flex items-end gap-2"><div><div className="text-xs text-muted-foreground">AI 原始</div><div className="font-mono text-xl font-semibold">{selected.ai_result.composite.toFixed(2)}</div></div>{selected.has_overrides ? <><ArrowRight className="mb-1 h-4 w-4" /><div><div className="text-xs text-muted-foreground">纠偏后</div><div className="font-mono text-xl font-semibold text-primary">{selected.effective_composite.toFixed(2)}</div></div></> : null}</div>
                </div>
                <div className="divide-y rounded-md border">
                  {Object.entries(selected.ai_result.dimensions).map(([dimension, item]) => (
                    <div key={dimension} className="grid gap-2 p-3 sm:grid-cols-[150px_1fr]">
                      <div><div className="text-sm font-medium">{profile.dimensions[dimension]?.label || dimension}</div><div className="mt-1 flex items-center gap-2 font-mono text-sm"><span>AI {item.score}</span>{latest[dimension] ? <><ArrowRight className="h-3 w-3" /><span className="text-primary">你 {latest[dimension].score}</span></> : null}</div></div>
                      <div className="text-sm leading-6 text-muted-foreground"><div>{item.reason}</div>{latest[dimension] ? <div className="mt-1 text-foreground">纠偏理由：{latest[dimension].reason || "未填写"} · {formatTime(latest[dimension].created_at)}</div> : null}</div>
                    </div>
                  ))}
                </div>
                {!selected.is_voided && !selected.prediction_link ? <div className="rounded-md border bg-muted/10 p-3"><div className="text-sm font-semibold">追加单维纠偏</div><div className="mt-3 grid gap-2 sm:grid-cols-[1fr_90px]"><select value={overrideDimension} onChange={(event) => setOverrideDimension(event.target.value)} className="h-10 rounded-md border bg-background px-3 text-sm">{Object.keys(selected.ai_result.dimensions).map((dimension) => <option key={dimension} value={dimension}>{profile.dimensions[dimension]?.label || dimension}</option>)}</select><Input type="number" min={0} max={5} value={overrideScore} onChange={(event) => setOverrideScore(Math.max(0, Math.min(5, Number(event.target.value))))} /></div><Textarea value={overrideReason} onChange={(event) => setOverrideReason(event.target.value)} placeholder="可选：为什么要改这个维度" className="mt-2 min-h-[72px]" /><div className="mt-2 flex flex-wrap justify-end gap-2"><Button variant="outline" size="sm" onClick={voidRun} disabled={busy === "void"} className="gap-2"><Trash2 className="h-4 w-4" />作废记录</Button><Button size="sm" onClick={submitOverride} disabled={busy === "override" || !overrideDimension} className="gap-2">{busy === "override" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}保存纠偏</Button></div></div> : selected.prediction_link ? <StatusNotice tone="info" message={`已绑定正式预测 ${selected.prediction_link.prediction_id} v${selected.prediction_link.version_number}。评分与纠偏依据已冻结；如需调整，请重新评分并创建新的预测版本。`} /> : <StatusNotice tone="warning" message={`此记录已作废：${selected.void_reason || "未填写原因"}`} />}
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  )
}

function FilterSelect({ label, value, onChange, options }: { label: string; value: string; onChange: (value: string) => void; options: Array<[string, string]> }) {
  return <label className="grid gap-1 text-xs"><span className="text-muted-foreground">{label}</span><select value={value} onChange={(event) => onChange(event.target.value)} className="h-9 min-w-0 rounded-md border bg-background px-2 text-sm"><option value="">全部</option>{options.map(([id, text]) => <option key={id} value={id}>{text}</option>)}</select></label>
}

function ComparisonTable({ first, second, profile }: { first: ScoreRun; second: ScoreRun; profile: Profile }) {
  return <div className="mt-3 overflow-x-auto rounded-md border"><table className="w-full min-w-[480px] text-sm"><thead className="bg-muted/30 text-left"><tr><th className="p-2 font-medium">维度</th><th className="p-2 font-medium">记录 1</th><th className="p-2 font-medium">记录 2</th><th className="p-2 font-medium">变化</th></tr></thead><tbody className="divide-y">{Object.keys(first.ai_result.dimensions).map((dimension) => { const before = first.ai_result.dimensions[dimension]?.score ?? 0; const after = second.ai_result.dimensions[dimension]?.score ?? 0; const delta = after - before; return <tr key={dimension}><td className="p-2">{profile.dimensions[dimension]?.label || dimension}</td><td className="p-2 font-mono">{before}</td><td className="p-2 font-mono">{after}</td><td className={`p-2 font-mono ${delta > 0 ? "text-primary" : delta < 0 ? "text-destructive" : "text-muted-foreground"}`}>{delta > 0 ? `+${delta}` : delta}</td></tr> })}</tbody></table></div>
}

function InsightRow({ title, text }: { title: string; text: string }) {
  return <div className="grid gap-1 p-4 sm:grid-cols-[180px_1fr]"><div className="text-sm font-medium">{title}</div><div className="text-sm leading-6 text-muted-foreground">{text}</div></div>
}
