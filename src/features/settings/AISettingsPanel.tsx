import { useEffect, useMemo, useState } from "react"
import { BookOpen, Check, FilePlus2, Loader2, RefreshCw, Save, Sparkles, Trash2 } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { StatusNotice } from "@/components/ui/status-notice"
import { friendlyError, messageTone } from "@/lib/errors"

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

type LlmProfileDraft = {
  id: string
  name: string
  model: string
  base_url: string
  timeout: number
  api_key?: string
  clear_api_key?: boolean
  configured?: boolean
  api_key_masked?: string | null
}

type DashboardDocs = {
  status_text: string
  workflow_text: string
  benchmark_text: string
}

function profileDraftFromConfig(profile: LlmProfile): LlmProfileDraft {
  return {
    id: profile.id,
    name: profile.name,
    model: profile.model,
    base_url: profile.base_url,
    timeout: Number(profile.timeout || 60),
    api_key: "",
    clear_api_key: false,
    configured: profile.configured,
    api_key_masked: profile.api_key_masked,
  }
}

function newProfileDraft(): LlmProfileDraft {
  const suffix = Date.now().toString(36)
  return {
    id: `model-${suffix}`,
    name: "新模型",
    model: "",
    base_url: "https://api.openai.com/v1",
    timeout: 60,
    api_key: "",
    clear_api_key: false,
    configured: false,
    api_key_masked: null,
  }
}

function configSignature(profiles: LlmProfileDraft[], defaultProfileId: string) {
  return JSON.stringify({
    defaultProfileId,
    profiles: profiles.map(({ id, name, model, base_url, timeout, api_key, clear_api_key }) => ({
      id,
      name,
      model,
      base_url,
      timeout,
      api_key: api_key || "",
      clear_api_key: Boolean(clear_api_key),
    })),
  })
}

async function settingsApi<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  })
  const data = await response.json().catch(() => ({}))
  if (!response.ok || data.error) {
    throw new Error(friendlyError(data.error || `HTTP ${response.status}`, "设置请求没有完成"))
  }
  return data as T
}

export function AISettingsPanel() {
  const [llmConfig, setLlmConfig] = useState<LlmConfig | null>(null)
  const [llmProfiles, setLlmProfiles] = useState<LlmProfileDraft[]>([])
  const [defaultLlmProfileId, setDefaultLlmProfileId] = useState("default")
  const [docs, setDocs] = useState<DashboardDocs | null>(null)
  const [llmBusy, setLlmBusy] = useState("")
  const [docsBusy, setDocsBusy] = useState(false)
  const [message, setMessage] = useState("")
  const [docsMessage, setDocsMessage] = useState("")
  const [selectedProfileId, setSelectedProfileId] = useState("")
  const [savedSignature, setSavedSignature] = useState("")
  const [showDocs, setShowDocs] = useState(false)

  const selectedProfile = llmProfiles.find((profile) => profile.id === selectedProfileId) || llmProfiles[0]
  const currentSignature = useMemo(() => configSignature(llmProfiles, defaultLlmProfileId), [llmProfiles, defaultLlmProfileId])
  const isDirty = Boolean(savedSignature && currentSignature !== savedSignature)

  function applyLlmConfig(config: LlmConfig) {
    setLlmConfig(config)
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
    const drafts = profiles.map(profileDraftFromConfig)
    const defaultProfileId = config.default_profile_id || profiles[0]?.id || "default"
    setLlmProfiles(drafts)
    setDefaultLlmProfileId(defaultProfileId)
    setSelectedProfileId((current) => drafts.some((profile) => profile.id === current) ? current : defaultProfileId)
    setSavedSignature(configSignature(drafts, defaultProfileId))
  }

  async function loadLlmConfig() {
    setLlmBusy("llm-load")
    setMessage("")
    try {
      const config = await settingsApi<LlmConfig>("/api/cheat/llm-config")
      applyLlmConfig(config)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setLlmBusy("")
    }
  }

  async function saveLlmConfig() {
    setLlmBusy("llm-save")
    setMessage("")
    try {
      const config = await settingsApi<LlmConfig>("/api/cheat/llm-config", {
        method: "POST",
        body: JSON.stringify({
          default_profile_id: defaultLlmProfileId,
          profiles: llmProfiles.map((profile) => ({
            id: profile.id,
            name: profile.name,
            model: profile.model,
            base_url: profile.base_url,
            timeout: profile.timeout,
            api_key: profile.api_key || "",
            clear_api_key: Boolean(profile.clear_api_key),
          })),
        }),
      })
      applyLlmConfig(config)
      setMessage("模型预设已保存。")
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setLlmBusy("")
    }
  }

  async function testLlmConfig() {
    setLlmBusy("llm-test")
    setMessage("")
    try {
      const config = await settingsApi<LlmConfig>("/api/cheat/llm-config")
      applyLlmConfig(config)
      const configuredCount = config.profiles?.filter((profile) => profile.configured).length || 0
      setMessage(configuredCount ? `AI 已配置 ${configuredCount} 个模型预设。` : "AI 尚未配置 API 密钥。")
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setLlmBusy("")
    }
  }

  async function loadDocs(showSuccess = false) {
    setDocsBusy(true)
    if (!showSuccess) {
      setDocsMessage("")
    }
    try {
      const dashboard = await settingsApi<DashboardDocs>("/api/cheat/dashboard")
      setDocs({
        status_text: dashboard.status_text || "",
        workflow_text: dashboard.workflow_text || "",
        benchmark_text: dashboard.benchmark_text || "",
      })
      if (showSuccess) {
        setDocsMessage("全局文档已刷新。")
      }
    } catch (error) {
      setDocsMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setDocsBusy(false)
    }
  }

  function updateLlmProfile(profileId: string, patch: Partial<LlmProfileDraft>) {
    setLlmProfiles((current) => current.map((profile) => (profile.id === profileId ? { ...profile, ...patch } : profile)))
  }

  function addLlmProfile() {
    const profile = newProfileDraft()
    setLlmProfiles((current) => [...current, profile])
    setDefaultLlmProfileId((current) => current || profile.id)
    setSelectedProfileId(profile.id)
  }

  function removeLlmProfile(profileId: string) {
    const profile = llmProfiles.find((item) => item.id === profileId)
    if (!window.confirm(`删除“${profile?.name || "这个模型"}”？保存设置后才会正式生效。`)) return
    setLlmProfiles((current) => {
      if (current.length <= 1) {
        setMessage("至少保留一个模型预设。")
        return current
      }
      const next = current.filter((profile) => profile.id !== profileId)
      if (defaultLlmProfileId === profileId) {
        setDefaultLlmProfileId(next[0]?.id || "default")
      }
      if (selectedProfileId === profileId) {
        setSelectedProfileId(next[0]?.id || "")
      }
      return next
    })
  }

  useEffect(() => {
    loadLlmConfig()
    loadDocs()
  }, [])

  useEffect(() => {
    if (!isDirty) return
    const warnBeforeLeave = (event: BeforeUnloadEvent) => {
      event.preventDefault()
      event.returnValue = ""
    }
    window.addEventListener("beforeunload", warnBeforeLeave)
    return () => window.removeEventListener("beforeunload", warnBeforeLeave)
  }, [isDirty])

  return (
    <div className="grid gap-5">
      {message ? (
        <StatusNotice
          message={message}
          tone={messageTone(message)}
          onDismiss={() => setMessage("")}
          action={messageTone(message) === "error" ? <Button variant="outline" size="sm" onClick={loadLlmConfig}>重新加载</Button> : undefined}
        />
      ) : null}

      <div className="grid gap-5 xl:grid-cols-[280px_minmax(0,1fr)]">
        <Card>
          <CardHeader>
            <CardTitle>模型预设</CardTitle>
            <CardDescription>选择一个预设进行编辑。</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="grid gap-2" role="list" aria-label="模型预设">
              {llmProfiles.map((profile) => {
                const selected = profile.id === selectedProfile?.id
                return (
                  <button
                    key={profile.id}
                    type="button"
                    role="listitem"
                    onClick={() => setSelectedProfileId(profile.id)}
                    className={`flex min-h-12 w-full items-center justify-between gap-3 rounded-md border px-3 py-2 text-left transition-colors ${selected ? "border-primary bg-primary/5" : "bg-background hover:bg-muted/50"}`}
                  >
                    <span className="min-w-0">
                      <span className="block truncate text-sm font-medium">{profile.name || "未命名模型"}</span>
                      <span className="block truncate text-xs text-muted-foreground">{profile.model || "尚未选择模型"}</span>
                    </span>
                    <span className="flex shrink-0 items-center gap-1">
                      {profile.id === defaultLlmProfileId ? <Badge variant="secondary">默认</Badge> : null}
                      {profile.configured || profile.api_key ? <Check className="h-4 w-4 text-emerald-600" aria-label="已配置密钥" /> : null}
                    </span>
                  </button>
                )
              })}
            </div>
            <Button variant="outline" onClick={addLlmProfile} className="w-full gap-2">
              <FilePlus2 className="h-4 w-4" />
              添加模型
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-start justify-between gap-3 space-y-0">
            <div>
              <CardTitle>AI 设置</CardTitle>
              <CardDescription>统一选题池和两个闭环工作台共用这里的默认模型。</CardDescription>
            </div>
            <Badge variant={isDirty ? "secondary" : "outline"} className="shrink-0 whitespace-nowrap">
              {isDirty ? "有未保存更改" : "已保存"}
            </Badge>
          </CardHeader>
          <CardContent className="space-y-5">
            {selectedProfile ? (
              <>
                <div className="grid gap-4 md:grid-cols-2">
                  <label className="grid gap-1.5 text-sm">
                    <span className="font-medium">预设名称</span>
                    <Input value={selectedProfile.name} onChange={(event) => updateLlmProfile(selectedProfile.id, { name: event.target.value })} placeholder="日常写作" />
                  </label>
                  <label className="grid gap-1.5 text-sm">
                    <span className="font-medium">模型名称</span>
                    <Input value={selectedProfile.model} onChange={(event) => updateLlmProfile(selectedProfile.id, { model: event.target.value })} placeholder="deepseek-chat" />
                  </label>
                </div>

                <div className="flex flex-wrap gap-2">
                  <Button variant="outline" onClick={() => setDefaultLlmProfileId(selectedProfile.id)} disabled={selectedProfile.id === defaultLlmProfileId}>
                    {selectedProfile.id === defaultLlmProfileId ? "当前默认模型" : "设为默认模型"}
                  </Button>
                  <Button variant="outline" onClick={() => removeLlmProfile(selectedProfile.id)} disabled={llmProfiles.length <= 1} className="gap-2 text-destructive">
                    <Trash2 className="h-4 w-4" />
                    删除预设
                  </Button>
                </div>

                <details className="group rounded-md border bg-background">
                  <summary className="cursor-pointer px-4 py-3 text-sm font-medium">连接与密钥</summary>
                  <div className="grid gap-4 border-t p-4 md:grid-cols-2">
                    <label className="grid gap-1.5 text-sm md:col-span-2">
                      <span className="font-medium">接口地址</span>
                      <Input value={selectedProfile.base_url} onChange={(event) => updateLlmProfile(selectedProfile.id, { base_url: event.target.value })} placeholder="https://api.deepseek.com/v1" />
                    </label>
                    <label className="grid gap-1.5 text-sm">
                      <span className="font-medium">API 密钥</span>
                      <Input
                        type="password"
                        value={selectedProfile.api_key || ""}
                        onChange={(event) => updateLlmProfile(selectedProfile.id, { api_key: event.target.value, clear_api_key: false })}
                        placeholder={selectedProfile.configured ? "留空则保留现有密钥" : "请输入密钥"}
                        autoComplete="off"
                      />
                    </label>
                    <label className="grid gap-1.5 text-sm">
                      <span className="font-medium">最长等待时间（秒）</span>
                      <Input type="number" min={5} max={300} value={selectedProfile.timeout} onChange={(event) => updateLlmProfile(selectedProfile.id, { timeout: Number(event.target.value) })} />
                    </label>
                    <div className="md:col-span-2">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => {
                          if (!window.confirm("清除这个模型保存的 API 密钥？保存设置后才会正式生效。")) return
                          updateLlmProfile(selectedProfile.id, { api_key: "", clear_api_key: true, configured: false, api_key_masked: null })
                        }}
                        disabled={!selectedProfile.configured && !selectedProfile.api_key}
                        className="text-destructive"
                      >
                        清除已保存密钥
                      </Button>
                    </div>
                  </div>
                </details>

                <div className="flex flex-wrap items-center gap-2 border-t pt-4">
                  <Button onClick={saveLlmConfig} disabled={llmBusy === "llm-save" || !isDirty} className="gap-2">
                    {llmBusy === "llm-save" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                    保存更改
                  </Button>
                  <Button
                    variant="outline"
                    onClick={() => {
                      if (isDirty && !window.confirm("放弃尚未保存的更改并重新读取设置？")) return
                      testLlmConfig()
                    }}
                    disabled={llmBusy === "llm-test" || llmBusy === "llm-load"}
                    className="gap-2"
                  >
                    {llmBusy === "llm-test" || llmBusy === "llm-load" ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
                    重新读取
                  </Button>
                </div>
              </>
            ) : <div className="py-10 text-center text-sm text-muted-foreground">正在读取模型设置…</div>}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-3 space-y-0">
          <div>
            <CardTitle>参考与诊断</CardTitle>
            <CardDescription>日常使用不需要展开；排查配置或查看工作流说明时再打开。</CardDescription>
          </div>
          <Button variant="outline" size="sm" onClick={() => setShowDocs((current) => !current)}>{showDocs ? "收起" : "展开"}</Button>
        </CardHeader>
        {showDocs ? (
          <CardContent className="space-y-4">
            <div className="grid gap-3 text-sm text-muted-foreground md:grid-cols-2">
              <div className="flex gap-2 rounded-md bg-muted/30 p-3">
                <Sparkles className="mt-0.5 h-4 w-4 shrink-0" />
                <span>模型预设全局共享，用于打分、生成草稿和按弱项补稿。</span>
              </div>
              <div className="flex gap-2 rounded-md bg-amber-50 p-3 text-amber-900">
                <BookOpen className="mt-0.5 h-4 w-4 shrink-0" />
                <span>密钥保存在本机，仅供 SmartDohub 发起模型请求。请勿公开项目数据目录。</span>
              </div>
            </div>
            <details className="rounded-md border bg-background">
              <summary className="cursor-pointer px-4 py-3 text-sm font-medium">技术信息</summary>
              <div className="border-t p-4 text-sm text-muted-foreground">
                配置文件：<span className="break-all font-mono text-xs">{llmConfig?.config_path || "正在读取"}</span>
              </div>
            </details>
            <div className="flex items-center justify-between gap-3">
              <h3 className="text-sm font-semibold">全局文档</h3>
              <Button variant="outline" size="sm" onClick={() => loadDocs(true)} disabled={docsBusy} className="gap-2">
                {docsBusy ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
                刷新
              </Button>
            </div>
            {docsMessage ? <StatusNotice message={docsMessage} tone={messageTone(docsMessage)} onDismiss={() => setDocsMessage("")} /> : null}
            <div className="grid gap-3">
              <DocCard title="运行状态" text={docs?.status_text} />
              <DocCard title="评分基准" text={docs?.benchmark_text} />
              <DocCard title="工作流说明" text={docs?.workflow_text} />
            </div>
          </CardContent>
        ) : null}
      </Card>
    </div>
  )
}

function DocCard({ title, text }: { title: string; text?: string }) {
  return (
    <details className="rounded-md border bg-background">
      <summary className="cursor-pointer px-4 py-3 text-sm font-medium">{title}</summary>
      <div className="border-t p-3">
        <pre className="max-h-[360px] overflow-auto whitespace-pre-wrap break-words text-xs text-muted-foreground">
          {text?.trim() || "暂无内容"}
        </pre>
      </div>
    </details>
  )
}
