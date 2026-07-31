import { useEffect, useMemo, useState } from "react"
import { AlertTriangle, Check, CircleStop, FileClock, Loader2, LockKeyhole, Play, Plus, RefreshCw, Save, ShieldCheck, Trash2, X } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { StatusNotice } from "@/components/ui/status-notice"
import { Textarea } from "@/components/ui/textarea"

type TargetForm = "douyin_speech" | "wechat_article"
type LlmProfile = { id: string; name: string; model: string; base_url: string; configured?: boolean }
type Dimension = { id?: string; label: string; description: string; min: number; max: number; weakness_threshold: number; weight: number }
type Candidate = { guidance: string; dimensions: Record<string, Dimension>; formula: { type: "weighted_mean_scaled"; scale: number }; buckets: string[] }
type Observation = { id: string; text: string; eligible_for_future_bump: boolean; workspace_status: string; created_at: string }
type Sample = { sample_key: string; title: string; old_composite: number; actual_value: number; actual_bucket: string; weight: number; early_retro: boolean; data_quality: string }
type Job = { id: string; status: string; progress: { total: number; succeeded: number; failed: number; remaining: number }; model_intent: { model: string; profile_name: string }; cost_notice: { calls: number; estimated_input_tokens: number; pricing: string; risk: string }; error?: string }
type RankRow = Sample & { old_rank: number; new_composite: number; new_rank: number; actual_rank: number; delta: number; eligible_weight: number }
type Validation = { passed: boolean; spearman: number | null; rank_consistency: number; pairwise_regressions: Array<{ first: string; second: string; reason: string }>; rows: RankRow[]; reasons: string[]; thresholds: { rank_consistency: number; spearman: number; delta_tolerance: number } }
type Audit = { verdict: "pass" | "reject" | "revise"; rationale: string; objections: string[]; channel_c_identity: { model?: string; profile_name?: string; base_url?: string }; independent: boolean }
type Proposal = { id: string; profile: TargetForm; revision: number; status: string; hypothesis: string; trigger_observation_ids: string[]; readiness_at_creation: { required: number; eligible: number }; candidate_definition?: Candidate; active_rescore_job_id?: string | null; rescore_job?: Job; rank_validation?: Validation; cross_model_audit?: Audit; rejection_reason?: string | null }
type Dashboard = { profile: TargetForm; current_rubric: Candidate & { rubric_version: string; rubric_hash: string }; readiness: { required: number; eligible: number; remaining: number; ready: boolean; weight_total: number }; eligible_samples: Sample[]; excluded_samples: Array<{ retro_id: string; reasons: string[] }>; observations: Observation[]; proposals: Proposal[]; thresholds: { rank_consistency: number; spearman: number; rank_delta_tolerance: number; editable: false } }

async function evolutionApi<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { ...init, headers: { "Content-Type": "application/json", ...(init?.headers || {}) } })
  const payload = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(payload.error || payload.message || "规则进化请求失败")
  return payload as T
}

const statusLabels: Record<string, string> = {
  draft_insufficient_samples: "样本不足草稿", ready_to_rescore: "可全量重打", rescore_queued: "等待重打", rescore_running: "全量重打中", rescore_paused: "重打已暂停",
  rank_rejected: "排序门禁拒绝", waiting_external_audit: "等待外部审核", audit_rejected: "外审拒绝", audit_revision_required: "外审要求修改", ready_to_activate: "等待最终确认", activated: "已激活", rejected_by_user: "用户拒绝",
}

function editableCandidate(source: Dashboard["current_rubric"]): Candidate {
  return {
    guidance: source.guidance || "",
    dimensions: Object.fromEntries(Object.entries(source.dimensions || {}).map(([id, dim]) => [id, { label: dim.label, description: dim.description, min: 0, max: 5, weakness_threshold: Number(dim.weakness_threshold ?? 3), weight: Number(dim.weight ?? 1) }])),
    formula: { type: "weighted_mean_scaled", scale: Number(source.formula?.scale || 2) },
    buckets: [...(source.buckets || [])],
  }
}

function formatNumber(value: number) {
  return new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 }).format(value)
}

export function RubricEvolutionWorkspace({ targetForm, llmProfiles, defaultLlmProfileId }: { targetForm: TargetForm; llmProfiles: LlmProfile[]; defaultLlmProfileId: string }) {
  const [dashboard, setDashboard] = useState<Dashboard | null>(null)
  const [selectedProposal, setSelectedProposal] = useState<Proposal | null>(null)
  const [candidate, setCandidate] = useState<Candidate | null>(null)
  const [selectedObservations, setSelectedObservations] = useState<string[]>([])
  const [hypothesis, setHypothesis] = useState("")
  const [channelBModel, setChannelBModel] = useState(defaultLlmProfileId)
  const [channelCModel, setChannelCModel] = useState("")
  const [busy, setBusy] = useState("")
  const [message, setMessage] = useState("")
  const [error, setError] = useState("")

  const load = async (proposalId?: string) => {
    const data = await evolutionApi<Dashboard>(`/api/cheat/rubric-evolution?target_form=${targetForm}`)
    setDashboard(data)
    setCandidate((current) => current || editableCandidate(data.current_rubric))
    const id = proposalId || selectedProposal?.id || data.proposals[0]?.id
    if (id) {
      const detail = await evolutionApi<{ proposal: Proposal }>(`/api/cheat/rubric-evolution/proposals/${id}`)
      setSelectedProposal(detail.proposal)
      if (proposalId && detail.proposal.candidate_definition) setCandidate(detail.proposal.candidate_definition)
    } else {
      setSelectedProposal(null)
    }
  }

  useEffect(() => {
    setDashboard(null); setSelectedProposal(null); setCandidate(null); setSelectedObservations([]); setHypothesis(""); setError(""); setMessage("")
    void load().catch((reason) => setError(reason instanceof Error ? reason.message : String(reason)))
  }, [targetForm])

  useEffect(() => {
    const status = selectedProposal?.rescore_job?.status
    if (!selectedProposal?.id || !["queued", "running"].includes(status || "")) return
    const timer = window.setInterval(() => void load(selectedProposal.id).catch(() => undefined), 1500)
    return () => window.clearInterval(timer)
  }, [selectedProposal?.id, selectedProposal?.rescore_job?.status])

  useEffect(() => {
    const effectiveChannelB = llmProfiles.some((profile) => profile.id === channelBModel) ? channelBModel : defaultLlmProfileId
    setChannelBModel(effectiveChannelB)
    const b = llmProfiles.find((profile) => profile.id === effectiveChannelB)
    const independent = llmProfiles.find((profile) => profile.configured && profile.model !== b?.model && profile.base_url.replace(/\/$/, "") !== b?.base_url.replace(/\/$/, ""))
    setChannelCModel((current) => current && current !== b?.id ? current : independent?.id || "")
  }, [defaultLlmProfileId, llmProfiles, channelBModel])

  const readyObservations = useMemo(() => dashboard?.observations.filter((item) => item.eligible_for_future_bump && item.workspace_status === "candidate") || [], [dashboard])
  const job = selectedProposal?.rescore_job
  const validation = selectedProposal?.rank_validation
  const audit = selectedProposal?.cross_model_audit
  const run = async (key: string, action: () => Promise<unknown>, success: string, proposalId?: string) => {
    setBusy(key); setError(""); setMessage("")
    try { await action(); setMessage(success); await load(proposalId || selectedProposal?.id) }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
    finally { setBusy("") }
  }

  const createProposal = () => {
    if (!candidate || !dashboard) return
    void (async () => {
      setBusy("create"); setError(""); setMessage("")
      try {
        const result = await evolutionApi<{ proposal: Proposal }>("/api/cheat/rubric-evolution/proposals", { method: "POST", body: JSON.stringify({ target_form: targetForm, observation_ids: selectedObservations, hypothesis, candidate_definition: candidate, created_by: "local_user" }) })
        setMessage(dashboard.readiness.ready ? "提案已保存，可确认成本后开始全量重打。" : "候选草稿已保存；样本达到门槛前不会调用模型。")
        await load(result.proposal.id)
      } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
      finally { setBusy("") }
    })()
  }

  const updateDimension = (id: string, patch: Partial<Dimension>) => setCandidate((current) => current ? ({ ...current, dimensions: { ...current.dimensions, [id]: { ...current.dimensions[id], ...patch } } }) : current)
  const renameDimension = (id: string, nextId: string) => setCandidate((current) => {
    const clean = nextId.toLowerCase().replace(/[^a-z0-9_]/g, "").slice(0, 40)
    if (!current || !clean || clean === id || current.dimensions[clean]) return current
    const entries = Object.entries(current.dimensions).map(([key, value]) => key === id ? [clean, value] : [key, value])
    return { ...current, dimensions: Object.fromEntries(entries) }
  })
  const addDimension = () => setCandidate((current) => {
    if (!current) return current
    let index = Object.keys(current.dimensions).length + 1
    while (current.dimensions[`new_dimension_${index}`]) index += 1
    const id = `new_dimension_${index}`
    return { ...current, dimensions: { ...current.dimensions, [id]: { label: "新维度", description: "用通用语言定义可从发布前内容判断的信号。", min: 0, max: 5, weakness_threshold: 3, weight: 1 } } }
  })
  const removeDimension = (id: string) => setCandidate((current) => current && Object.keys(current.dimensions).length > 2 ? ({ ...current, dimensions: Object.fromEntries(Object.entries(current.dimensions).filter(([key]) => key !== id)) }) : current)
  const reviseProposal = () => {
    if (!selectedProposal || !candidate) return
    void run("revise", () => evolutionApi(`/api/cheat/rubric-evolution/proposals/${selectedProposal.id}/revise`, { method: "POST", body: JSON.stringify({ candidate_definition: candidate, hypothesis, reason: "用户调整候选通用规则" }) }), `revision ${selectedProposal.revision + 1} 已保存；旧重打与外审证据已失效。`, selectedProposal.id)
  }
  const independentAuditAvailable = Boolean(channelCModel)
  if (!dashboard || !candidate) return <div className="grid min-h-48 place-items-center border-y"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>

  return (
    <section className="overflow-hidden border-y bg-background" aria-labelledby="rubric-evolution-title">
      <header className="flex flex-col gap-3 border-b px-4 py-5 sm:px-5 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2"><Badge variant="outline">阶段 5</Badge><Badge variant="secondary">rubric {dashboard.current_rubric.rubric_version}</Badge><Badge variant="outline"><LockKeyhole className="mr-1 h-3 w-3" />固定门禁</Badge></div>
          <h3 id="rubric-evolution-title" className="mt-2 text-lg font-semibold">规则进化</h3>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground"><span>合格样本 {dashboard.readiness.eligible}/{dashboard.readiness.required}</span><span>资格权重 {dashboard.readiness.weight_total}</span><span>Spearman ≥ {dashboard.thresholds.spearman}</span><span>排序一致 ≥ {dashboard.thresholds.rank_consistency}</span></div>
        </div>
        <Button variant="outline" size="sm" onClick={() => void load()} disabled={busy !== ""} className="gap-2"><RefreshCw className="h-3.5 w-3.5" />刷新证据</Button>
      </header>

      <div className="grid gap-0 xl:grid-cols-[minmax(0,0.78fr)_minmax(0,1.22fr)]">
        <div className="min-w-0 border-b xl:border-b-0 xl:border-r">
          <section className="border-b p-4 sm:p-5">
            <div className="flex items-center justify-between gap-3"><h4 className="font-medium">门槛与观察</h4><Badge variant={dashboard.readiness.ready ? "default" : "secondary"}>{dashboard.readiness.ready ? "已达到" : `还差 ${dashboard.readiness.remaining}`}</Badge></div>
            <div className="mt-3 h-2 overflow-hidden rounded-full bg-muted"><div className="h-full bg-primary" style={{ width: `${Math.min(100, dashboard.readiness.eligible / dashboard.readiness.required * 100)}%` }} /></div>
            <div className="mt-4 space-y-2">
              {readyObservations.length ? readyObservations.map((item) => <label key={item.id} className="flex min-w-0 cursor-pointer items-start gap-3 border-t py-3 first:border-t-0"><input type="checkbox" className="mt-1 h-4 w-4" checked={selectedObservations.includes(item.id)} onChange={(event) => setSelectedObservations((current) => event.target.checked ? [...current, item.id] : current.filter((id) => id !== item.id))} /><span className="min-w-0"><span className="block break-words text-sm">{item.text}</span><span className="mt-1 block font-mono text-[11px] text-muted-foreground">{item.id}</span></span></label>) : <div className="border border-dashed p-4 text-sm text-muted-foreground">暂无可用于提案的合格观察。</div>}
            </div>
            {dashboard.excluded_samples.length ? <details className="mt-3 text-xs text-muted-foreground"><summary className="cursor-pointer">{dashboard.excluded_samples.length} 条样本未进入校准池</summary><div className="mt-2 space-y-1">{dashboard.excluded_samples.map((item) => <div key={item.retro_id} className="break-all">{item.retro_id}: {item.reasons.join(" / ")}</div>)}</div></details> : null}
          </section>

          <section className="p-4 sm:p-5">
            <h4 className="font-medium">候选变更草稿</h4>
            <label className="mt-3 grid gap-1.5 text-sm"><span className="font-medium">假设</span><Textarea value={hypothesis} onChange={(event) => setHypothesis(event.target.value)} className="min-h-24" placeholder="说明哪条通用规则应改善排序" /></label>
            <label className="mt-3 grid gap-1.5 text-sm"><span className="font-medium">通用定义</span><Textarea value={candidate.guidance} onChange={(event) => setCandidate({ ...candidate, guidance: event.target.value })} className="min-h-32" /></label>
            <div className="mt-4 overflow-x-auto border-y [contain:paint]">
              <table className="w-full min-w-[720px] text-left text-xs">
                <thead className="bg-muted/40 text-muted-foreground"><tr><th className="px-2 py-2">维度 ID / 名称</th><th className="px-2 py-2">定义</th><th className="w-24 px-2 py-2">权重</th><th className="w-24 px-2 py-2">弱项线</th><th className="w-12 px-2 py-2"><span className="sr-only">操作</span></th></tr></thead>
                <tbody>{Object.entries(candidate.dimensions).map(([id, dim]) => <tr key={id} className="border-t"><td className="px-2 py-2"><Input defaultValue={id} onBlur={(event) => renameDimension(id, event.target.value)} className="h-8 min-w-36 font-mono" aria-label={`${id} 维度 ID`} /><Input value={dim.label} onChange={(event) => updateDimension(id, { label: event.target.value })} className="mt-1 h-8 min-w-36" aria-label={`${id} 维度名称`} /></td><td className="px-2 py-2"><Input value={dim.description} onChange={(event) => updateDimension(id, { description: event.target.value })} className="h-8 min-w-72" /></td><td className="px-2 py-2"><Input type="number" min={0.05} max={10} step={0.05} value={dim.weight} onChange={(event) => updateDimension(id, { weight: Number(event.target.value) })} className="h-8" /></td><td className="px-2 py-2"><Input type="number" min={0} max={5} value={dim.weakness_threshold} onChange={(event) => updateDimension(id, { weakness_threshold: Number(event.target.value) })} className="h-8" /></td><td className="px-2 py-2"><Button type="button" variant="ghost" size="icon" onClick={() => removeDimension(id)} disabled={Object.keys(candidate.dimensions).length <= 2} aria-label={`删除 ${id} 维度`} title="删除维度"><Trash2 className="h-4 w-4" /></Button></td></tr>)}</tbody>
              </table>
            </div>
            <div className="mt-3 flex flex-wrap gap-2"><Button type="button" variant="outline" size="sm" onClick={addDimension} className="gap-2"><Plus className="h-3.5 w-3.5" />增加维度</Button><Button onClick={createProposal} disabled={busy === "create" || !selectedObservations.length || !hypothesis.trim()} className="gap-2">{busy === "create" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}{dashboard.readiness.ready ? "保存提案" : "保存候选草稿"}</Button>{selectedProposal && selectedProposal.status !== "activated" ? <Button type="button" variant="outline" onClick={reviseProposal} disabled={busy === "revise" || !hypothesis.trim()} className="gap-2"><RefreshCw className="h-4 w-4" />保存为 revision {selectedProposal.revision + 1}</Button> : null}</div>
          </section>
        </div>

        <div className="min-w-0">
          <section className="border-b p-4 sm:p-5">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"><div><h4 className="font-medium">门禁轨迹</h4><div className="mt-1 text-xs text-muted-foreground">{selectedProposal ? `${selectedProposal.id} · revision ${selectedProposal.revision}` : "尚未选择提案"}</div></div>{dashboard.proposals.length ? <select className="h-9 max-w-full rounded-md border bg-background px-2 text-sm" value={selectedProposal?.id || ""} onChange={(event) => void load(event.target.value)}>{dashboard.proposals.map((item) => <option key={item.id} value={item.id}>{statusLabels[item.status] || item.status} · {item.id.slice(-8)}</option>)}</select> : null}</div>
            {selectedProposal ? <div className="mt-4 grid grid-cols-2 gap-px overflow-hidden border bg-border sm:grid-cols-4"><Gate label="全量重打" state={job?.status === "completed" ? "pass" : job?.status?.includes("paused") ? "fail" : job ? "active" : "wait"} /><Gate label="排序门禁" state={validation?.passed ? "pass" : validation ? "fail" : "wait"} /><Gate label="独立外审" state={audit?.verdict === "pass" ? "pass" : audit ? "fail" : "wait"} /><Gate label="用户激活" state={selectedProposal.status === "activated" ? "pass" : selectedProposal.status === "ready_to_activate" ? "active" : "wait"} /></div> : <div className="mt-4 border border-dashed p-6 text-center text-sm text-muted-foreground">保存候选提案后，门禁证据会出现在这里。</div>}
          </section>

          {selectedProposal && dashboard.readiness.ready && !job ? <section className="border-b p-4 sm:p-5"><div className="grid gap-3 md:grid-cols-[1fr_auto] md:items-end"><label className="grid gap-1.5 text-sm"><span className="font-medium">Channel B 模型</span><select className="h-10 rounded-md border bg-background px-3" value={channelBModel} onChange={(event) => setChannelBModel(event.target.value)}>{llmProfiles.map((profile) => <option key={profile.id} value={profile.id}>{profile.name} · {profile.model}</option>)}</select></label><Button onClick={() => void run("rescore", () => evolutionApi(`/api/cheat/rubric-evolution/proposals/${selectedProposal.id}/rescore`, { method: "POST", body: JSON.stringify({ llm_profile_id: channelBModel, confirm_cost: true }) }), "全量重打已进入持久化队列。", selectedProposal.id)} disabled={busy === "rescore"} className="gap-2"><Play className="h-4 w-4" />确认成本并开始</Button></div><div className="mt-3 text-xs leading-5 text-muted-foreground">预计 {dashboard.readiness.eligible} 次全文调用；定价取决于提供商。任一样本失败都会暂停，不会排除后继续。</div></section> : null}

          {job ? <section className="border-b p-4 sm:p-5"><div className="flex flex-wrap items-center justify-between gap-3"><div><div className="font-medium">全量重打 {job.progress.succeeded}/{job.progress.total}</div><div className="mt-1 text-xs text-muted-foreground">{job.model_intent.profile_name} · {job.model_intent.model} · 约 {formatNumber(job.cost_notice.estimated_input_tokens)} 输入 token</div></div><div className="flex gap-2">{["queued", "running"].includes(job.status) ? <Button variant="outline" size="sm" onClick={() => void run("cancel", () => evolutionApi(`/api/cheat/rubric-evolution/rescore-jobs/${job.id}/cancel`, { method: "POST", body: "{}" }), "已请求取消。", selectedProposal?.id)} className="gap-2"><CircleStop className="h-3.5 w-3.5" />取消</Button> : null}{["paused_recoverable_failure", "cancelled"].includes(job.status) ? <Button size="sm" onClick={() => void run("resume", () => evolutionApi(`/api/cheat/rubric-evolution/rescore-jobs/${job.id}/resume`, { method: "POST", body: "{}" }), "已从成功样本之后续跑。", selectedProposal?.id)} className="gap-2"><Play className="h-3.5 w-3.5" />续跑</Button> : null}</div></div><div className="mt-3 h-2 overflow-hidden rounded-full bg-muted"><div className="h-full bg-primary" style={{ width: `${job.progress.total ? job.progress.succeeded / job.progress.total * 100 : 0}%` }} /></div>{job.error ? <StatusNotice tone="error" message={job.error} className="mt-3" /> : null}</section> : null}

          {validation ? <section className="border-b p-4 sm:p-5"><div className="flex flex-wrap items-center gap-2"><h4 className="mr-auto font-medium">排序对照</h4><Badge variant={validation.passed ? "default" : "destructive"}>Spearman {validation.spearman ?? "不可判定"}</Badge><Badge variant={validation.passed ? "secondary" : "destructive"}>一致率 {Math.round(validation.rank_consistency * 100)}%</Badge><Badge variant={validation.pairwise_regressions.length ? "destructive" : "outline"}>pairwise {validation.pairwise_regressions.length}</Badge></div><div className="mt-3 max-w-full overflow-x-auto border-y [contain:paint]"><table className="w-full min-w-[760px] text-left text-xs"><thead className="bg-muted/40"><tr><th className="px-2 py-2">样本</th><th className="px-2 py-2">旧分 / rank</th><th className="px-2 py-2">新分 / rank</th><th className="px-2 py-2">actual / rank</th><th className="px-2 py-2">delta</th><th className="px-2 py-2">权重</th></tr></thead><tbody>{validation.rows.map((row) => <tr key={row.sample_key} className="border-t"><td className="max-w-48 truncate px-2 py-2" title={row.title}>{row.title}</td><td className="px-2 py-2">{row.old_composite} / {row.old_rank}</td><td className="px-2 py-2">{row.new_composite} / {row.new_rank}</td><td className="px-2 py-2">{formatNumber(row.actual_value)} / {row.actual_rank}</td><td className="px-2 py-2">{row.delta}</td><td className="px-2 py-2">{row.eligible_weight}</td></tr>)}</tbody></table></div>{!validation.passed ? <StatusNotice tone="error" message={`本地拒绝：${validation.reasons.join(" / ")}`} className="mt-3" /> : null}</section> : null}

          {validation?.passed && !audit && selectedProposal ? <section className="border-b p-4 sm:p-5"><div className="grid gap-3 md:grid-cols-[1fr_auto] md:items-end"><label className="grid gap-1.5 text-sm"><span className="font-medium">Channel C 独立模型</span><select className="h-10 rounded-md border bg-background px-3" value={channelCModel} onChange={(event) => setChannelCModel(event.target.value)}><option value="">等待配置不同模型与提供商</option>{llmProfiles.filter((profile) => profile.id !== channelBModel).map((profile) => <option key={profile.id} value={profile.id}>{profile.name} · {profile.model}</option>)}</select></label><Button onClick={() => void run("audit", () => evolutionApi(`/api/cheat/rubric-evolution/proposals/${selectedProposal.id}/audit`, { method: "POST", body: JSON.stringify({ llm_profile_id: channelCModel }) }), "独立审核已留存。", selectedProposal.id)} disabled={!independentAuditAvailable || busy === "audit"} className="gap-2"><ShieldCheck className="h-4 w-4" />发起外审</Button></div>{!independentAuditAvailable ? <StatusNotice tone="warning" message="没有同时不同模型和不同提供商的预设；提案保持等待外部审核。" className="mt-3" /> : null}</section> : null}

          {audit ? <section className="border-b p-4 sm:p-5"><div className="flex flex-wrap items-center gap-2"><h4 className="font-medium">Channel C</h4><Badge variant={audit.verdict === "pass" ? "default" : "destructive"}>{audit.verdict.toUpperCase()}</Badge><Badge variant="outline">{audit.channel_c_identity.profile_name || audit.channel_c_identity.model}</Badge></div><p className="mt-3 text-sm leading-6">{audit.rationale}</p>{audit.objections.length ? <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-muted-foreground">{audit.objections.map((item) => <li key={item}>{item}</li>)}</ul> : null}</section> : null}

          {selectedProposal?.status === "ready_to_activate" ? <section className="p-4 sm:p-5"><div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"><div><h4 className="font-medium">最终确认</h4><div className="mt-1 text-xs text-muted-foreground">将激活 revision {selectedProposal.revision}；旧版本与全部历史绑定保持不变。</div></div><Button onClick={() => void run("activate", () => evolutionApi(`/api/cheat/rubric-evolution/proposals/${selectedProposal.id}/activate`, { method: "POST", body: JSON.stringify({ user_confirmed: true, expected_revision: selectedProposal.revision, observation_dispositions: selectedProposal.trigger_observation_ids.map((id) => ({ observation_id: id, disposition: "absorbed", reason: "已被正式 RubricVersion 吸收" })) }) }), "新 RubricVersion 已事务性激活。", selectedProposal.id)} disabled={busy === "activate"} className="gap-2"><Check className="h-4 w-4" />确认激活</Button></div></section> : null}
          {selectedProposal && !["activated", "rejected_by_user"].includes(selectedProposal.status) ? <div className="flex justify-end border-t p-4"><Button variant="outline" size="sm" onClick={() => void run("reject", () => evolutionApi(`/api/cheat/rubric-evolution/proposals/${selectedProposal.id}/reject`, { method: "POST", body: JSON.stringify({ reason: "用户在规则进化工作台拒绝提案" }) }), "提案已拒绝，证据仍保留。", selectedProposal.id)} className="gap-2"><X className="h-3.5 w-3.5" />拒绝并留痕</Button></div> : null}
        </div>
      </div>
      {message ? <div className="border-t p-4"><StatusNotice tone="success" message={message} /></div> : null}
      {error ? <div className="border-t p-4"><StatusNotice tone="error" message={error} /></div> : null}
    </section>
  )
}

function Gate({ label, state }: { label: string; state: "wait" | "active" | "pass" | "fail" }) {
  const icon = state === "pass" ? <Check className="h-4 w-4" /> : state === "fail" ? <AlertTriangle className="h-4 w-4" /> : state === "active" ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileClock className="h-4 w-4" />
  return <div className={`flex min-h-20 flex-col justify-between bg-background p-3 ${state === "fail" ? "text-destructive" : state === "pass" ? "text-emerald-700" : "text-muted-foreground"}`}><span>{icon}</span><span className="mt-2 text-xs font-medium">{label}</span></div>
}
