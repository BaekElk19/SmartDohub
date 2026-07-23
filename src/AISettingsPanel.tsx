import { useEffect, useState } from "react"
import { BookOpen, FilePlus2, Loader2, RefreshCw, Save, Sparkles } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"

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

async function settingsApi<T>(path: string, init?: RequestInit): Promise<T> {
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

export function AISettingsPanel() {
  const [llmConfig, setLlmConfig] = useState<LlmConfig | null>(null)
  const [llmProfiles, setLlmProfiles] = useState<LlmProfileDraft[]>([])
  const [defaultLlmProfileId, setDefaultLlmProfileId] = useState("default")
  const [docs, setDocs] = useState<DashboardDocs | null>(null)
  const [llmBusy, setLlmBusy] = useState("")
  const [docsBusy, setDocsBusy] = useState(false)
  const [message, setMessage] = useState("")
  const [docsMessage, setDocsMessage] = useState("")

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
    setLlmProfiles(profiles.map(profileDraftFromConfig))
    setDefaultLlmProfileId(config.default_profile_id || profiles[0]?.id || "default")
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
      setMessage(configuredCount ? `AI 已配置 ${configuredCount} 个模型预设。` : "AI 尚未配置 API key。")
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
  }

  function removeLlmProfile(profileId: string) {
    setLlmProfiles((current) => {
      if (current.length <= 1) {
        setMessage("至少保留一个模型预设。")
        return current
      }
      const next = current.filter((profile) => profile.id !== profileId)
      if (defaultLlmProfileId === profileId) {
        setDefaultLlmProfileId(next[0]?.id || "default")
      }
      return next
    })
  }

  useEffect(() => {
    loadLlmConfig()
    loadDocs()
  }, [])

  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(420px,560px)_1fr]">
      <Card>
        <CardHeader>
          <CardTitle>AI设置</CardTitle>
          <CardDescription>这是当前唯一的一级全局设置，维护所有模型预设与默认模型。</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {message ? <div className="rounded-md border bg-background px-4 py-3 text-sm text-muted-foreground">{message}</div> : null}

          <div className="rounded-md border bg-background p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={llmConfig?.configured ? "secondary" : "outline"}>
                {llmProfiles.filter((profile) => profile.configured || profile.api_key).length ? "已配置" : "未配置"}
              </Badge>
              <span className="text-muted-foreground">
                当前默认：{llmProfiles.find((profile) => profile.id === defaultLlmProfileId)?.name || "未设置"}
              </span>
            </div>
            <div className="mt-2 break-all font-mono text-xs text-muted-foreground">{llmConfig?.config_path}</div>
          </div>

          <div className="grid gap-3">
            {llmProfiles.map((profile, index) => (
              <div key={profile.id} className="rounded-md border bg-background p-4">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant={profile.id === defaultLlmProfileId ? "secondary" : "outline"}>{profile.id === defaultLlmProfileId ? "默认" : `模型 ${index + 1}`}</Badge>
                    {profile.configured || profile.api_key ? <Badge variant="outline">key {profile.api_key_masked || "本次新填"}</Badge> : <Badge variant="secondary">缺 key</Badge>}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button variant="outline" size="sm" onClick={() => setDefaultLlmProfileId(profile.id)} disabled={profile.id === defaultLlmProfileId}>
                      设为默认
                    </Button>
                    <Button variant="outline" size="sm" onClick={() => removeLlmProfile(profile.id)} disabled={llmProfiles.length <= 1}>
                      删除
                    </Button>
                  </div>
                </div>
                <div className="grid gap-3 md:grid-cols-2">
                  <label className="grid gap-1 text-sm">
                    <span className="font-medium">预设名</span>
                    <Input value={profile.name} onChange={(event) => updateLlmProfile(profile.id, { name: event.target.value })} placeholder="DeepSeek 写作" />
                  </label>
                  <label className="grid gap-1 text-sm">
                    <span className="font-medium">模型</span>
                    <Input value={profile.model} onChange={(event) => updateLlmProfile(profile.id, { model: event.target.value })} placeholder="deepseek-chat" />
                  </label>
                  <label className="grid gap-1 text-sm md:col-span-2">
                    <span className="font-medium">Base URL</span>
                    <Input value={profile.base_url} onChange={(event) => updateLlmProfile(profile.id, { base_url: event.target.value })} placeholder="https://api.deepseek.com/v1" />
                  </label>
                  <label className="grid gap-1 text-sm">
                    <span className="font-medium">API key</span>
                    <Input
                      type="password"
                      value={profile.api_key || ""}
                      onChange={(event) => updateLlmProfile(profile.id, { api_key: event.target.value, clear_api_key: false })}
                      placeholder={profile.configured ? "留空则保留现有 key" : "sk-..."}
                      autoComplete="off"
                    />
                  </label>
                  <label className="grid gap-1 text-sm">
                    <span className="font-medium">Timeout 秒</span>
                    <Input type="number" min={5} max={300} value={profile.timeout} onChange={(event) => updateLlmProfile(profile.id, { timeout: Number(event.target.value) })} />
                  </label>
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button variant="outline" size="sm" onClick={() => updateLlmProfile(profile.id, { api_key: "", clear_api_key: true, configured: false, api_key_masked: null })}>
                    清除这个 key
                  </Button>
                </div>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap gap-2">
            <Button variant="outline" onClick={addLlmProfile} className="gap-2">
              <FilePlus2 className="h-4 w-4" />
              添加模型
            </Button>
            <Button onClick={saveLlmConfig} disabled={llmBusy === "llm-save"} className="gap-2">
              {llmBusy === "llm-save" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
              保存模型预设
            </Button>
            <Button variant="outline" onClick={testLlmConfig} disabled={llmBusy === "llm-test" || llmBusy === "llm-load"} className="gap-2">
              {llmBusy === "llm-test" || llmBusy === "llm-load" ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
              读取状态
            </Button>
          </div>
        </CardContent>
      </Card>

      <div className="grid gap-5">
        <Card>
          <CardHeader>
            <CardTitle>使用边界</CardTitle>
            <CardDescription>AI设置是全局模型基础设施，不承担具体页面流程。</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-sm text-muted-foreground">
            <div className="rounded-md border bg-background p-4">
              <div className="flex items-center gap-2 font-medium text-foreground">
                <Sparkles className="h-4 w-4" />
                SmartDohub AI
              </div>
              <div className="mt-1">适合日常快速产出：整篇打分、预测草稿、按弱项补稿、按段落润色都走这里配置的模型预设。</div>
            </div>
            <div className="rounded-md border bg-background p-4">
              <div className="font-medium text-foreground">全局共享</div>
              <div className="mt-1">所有闭环工作台和统一选题池共用这些模型预设。不要再在局部工作台里单独维护一份 AI设置。</div>
            </div>
            <div className="rounded-md border bg-muted/20 p-4">
              API key 会明文保存在本机配置文件里，只用于本机 SmartDohub 服务发起模型请求。不要把 `SmartDohub/data` 提交到公开仓库。
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-start justify-between gap-3 space-y-0">
            <div>
              <CardTitle>全局文档</CardTitle>
              <CardDescription>统一查看运行状态、评分基准和工作流说明，不再分散到各个闭环页。</CardDescription>
            </div>
            <Button variant="outline" size="sm" onClick={() => loadDocs(true)} disabled={docsBusy} className="gap-2">
              {docsBusy ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
              刷新文档
            </Button>
          </CardHeader>
          <CardContent className="space-y-4">
            {docsMessage ? <div className="rounded-md border bg-background px-4 py-3 text-sm text-muted-foreground">{docsMessage}</div> : null}
            <div className="grid gap-4 xl:grid-cols-2">
              <DocCard title="STATUS.md" text={docs?.status_text} />
              <DocCard title="benchmark.md" text={docs?.benchmark_text} />
              <DocCard title="WORKFLOW.md" text={docs?.workflow_text} />
            </div>
            <div className="rounded-md border bg-muted/20 p-4 text-sm text-muted-foreground">
              <div className="flex items-center gap-2 font-medium text-foreground">
                <BookOpen className="h-4 w-4" />
                文档归属
              </div>
              <div className="mt-1">这些文档是全局参考资料，不属于选题页、抖音闭环或微信闭环内部步骤。</div>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

function DocCard({ title, text }: { title: string; text?: string }) {
  return (
    <Card className="bg-background">
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
      </CardHeader>
      <CardContent>
        <pre className="max-h-[420px] overflow-auto whitespace-pre-wrap break-words rounded-md border bg-muted/20 p-3 text-xs text-muted-foreground">
          {text?.trim() || "暂无内容"}
        </pre>
      </CardContent>
    </Card>
  )
}
