import { useEffect, useState } from "react"
import packageJson from "../package.json"
import {
  BarChart3,
  Columns2,
  Database,
  Newspaper,
  Search,
  Settings2,
  Target,
} from "lucide-react"
import { DouyinCollectPage } from "@/pages/DouyinCollectPage"
import { TopicsPage } from "@/pages/TopicsPage"
import { DouyinLoopPage } from "@/pages/DouyinLoopPage"
import { WechatLoopPage } from "@/pages/WechatLoopPage"
import { WechatCollectPage } from "@/pages/WechatCollectPage"
import { SettingsPage } from "@/pages/SettingsPage"
import { WechatFormatPage } from "@/pages/WechatFormatPage"
import { Tabs, TabsContent } from "@/components/ui/tabs"

type TabValue = "douyin" | "wechat" | "topics" | "douyin-loop" | "wechat-loop" | "wechat-format" | "ai-settings"
type Stage = "collect" | "topics" | "loop" | "format" | "settings"
type Channel = "douyin" | "wechat"

const STAGES = [
  {
    value: "collect" as const,
    label: "采集",
    shortLabel: "采集",
    description: "素材、账号与正文",
    icon: Search,
  },
  {
    value: "topics" as const,
    label: "统一选题池",
    shortLabel: "选题",
    description: "汇总、判断与分流",
    icon: Target,
  },
  {
    value: "loop" as const,
    label: "闭环工作台",
    shortLabel: "闭环",
    description: "最终稿、预测与复盘",
    icon: BarChart3,
  },
]

function parseHashState() {
  if (typeof window === "undefined") {
    return { tab: "douyin" as TabValue, params: new URLSearchParams() }
  }
  const raw = window.location.hash.replace(/^#/, "")
  const [path = "", query = ""] = raw.split("?")
  return { tab: path as TabValue, params: new URLSearchParams(query) }
}

function tabFromHash(): TabValue {
  const value = parseHashState().tab
  if (["douyin", "wechat", "topics", "douyin-loop", "wechat-loop", "wechat-format", "ai-settings"].includes(value)) {
    return value as TabValue
  }
  return "douyin"
}

function stageFromTab(tab: TabValue): Stage {
  if (tab === "topics") return "topics"
  if (tab === "douyin-loop" || tab === "wechat-loop") return "loop"
  if (tab === "wechat-format") return "format"
  if (tab === "ai-settings") return "settings"
  return "collect"
}

function channelFromTab(tab: TabValue): Channel | null {
  if (tab === "douyin" || tab === "douyin-loop") return "douyin"
  if (tab === "wechat" || tab === "wechat-loop") return "wechat"
  return null
}

function tabForStage(stage: Exclude<Stage, "settings">, channel: Channel): TabValue {
  if (stage === "topics") return "topics"
  if (stage === "loop") return channel === "douyin" ? "douyin-loop" : "wechat-loop"
  return channel
}

function buildHash(tab: TabValue, params: URLSearchParams) {
  const query = params.toString()
  return `#${tab}${query ? `?${query}` : ""}`
}

function filteredHashParamsForTab(tab: TabValue, source: URLSearchParams) {
  const next = new URLSearchParams()
  const keysByTab: Record<TabValue, string[]> = {
    douyin: ["douyinView", "author", "post"],
    wechat: [],
    topics: ["topicsTab", "topicTargetForm"],
    "douyin-loop": ["douyinLoopTab"],
    "wechat-loop": ["wechatLoopTab"],
    "wechat-format": [],
    "ai-settings": [],
  }
  for (const key of keysByTab[tab]) {
    const value = source.get(key)
    if (value) next.set(key, value)
  }
  return next
}

function pageMeta(stage: Stage, channel: Channel) {
  const channelLabel = channel === "douyin" ? "抖音" : "微信公众号"
  if (stage === "collect") {
    return {
      title: `${channelLabel} · 素材采集`,
      description: "完成采集准备、账号管理、内容查看与正文沉淀。",
    }
  }
  if (stage === "topics") {
    return {
      title: "统一选题池",
      description: "把双渠道素材汇总到同一处，再决定进入哪条创作闭环。",
    }
  }
  if (stage === "loop") {
    return {
      title: `${channelLabel} · 闭环工作台`,
      description: "推进最终稿、发布前预测和发布后复盘，持续校准评分标准。",
    }
  }
  if (stage === "format") {
    return {
      title: "公众号排版",
      description: "把 Markdown 转成适配微信公众号编辑器的固定格式富文本。",
    }
  }
  return {
    title: "AI 与系统设置",
    description: "管理全局模型预设，并按需查看运行诊断与参考文档。",
  }
}

export default function App() {
  const initialTab = tabFromHash()
  const [tab, setTab] = useState<TabValue>(initialTab)
  const [channel, setChannel] = useState<Channel>(() => channelFromTab(initialTab) ?? "douyin")

  useEffect(() => {
    const onHashChange = () => {
      const nextTab = tabFromHash()
      setTab(nextTab)
      const nextChannel = channelFromTab(nextTab)
      if (nextChannel) setChannel(nextChannel)
    }
    window.addEventListener("hashchange", onHashChange)
    return () => window.removeEventListener("hashchange", onHashChange)
  }, [])

  function setAppTab(value: TabValue) {
    setTab(value)
    const nextChannel = channelFromTab(value)
    if (nextChannel) setChannel(nextChannel)
    const current = parseHashState().params
    const next = filteredHashParamsForTab(value, current)
    const hash = buildHash(value, next)
    if (window.location.hash !== hash) {
      window.history.pushState(null, "", hash)
    }
  }

  const activeStage = stageFromTab(tab)
  const meta = pageMeta(activeStage, channel)
  const showChannel = activeStage === "collect" || activeStage === "loop"

  function selectStage(stage: Exclude<Stage, "settings">) {
    setAppTab(tabForStage(stage, channel))
  }

  function selectChannel(nextChannel: Channel) {
    setChannel(nextChannel)
    if (activeStage === "collect" || activeStage === "loop") {
      setAppTab(tabForStage(activeStage, nextChannel))
    }
  }

  useEffect(() => {
    const handleShortcut = (event: KeyboardEvent) => {
      if (!event.altKey || event.ctrlKey || event.metaKey) return
      const stageByKey: Record<string, Exclude<Stage, "settings"> | undefined> = { "1": "collect", "2": "topics", "3": "loop" }
      const nextStage = stageByKey[event.key]
      if (nextStage) {
        event.preventDefault()
        selectStage(nextStage)
      } else if (event.key === ",") {
        event.preventDefault()
        setAppTab("ai-settings")
      } else if ((activeStage === "collect" || activeStage === "loop") && event.key.toLowerCase() === "d") {
        event.preventDefault()
        selectChannel("douyin")
      } else if ((activeStage === "collect" || activeStage === "loop") && event.key.toLowerCase() === "w") {
        event.preventDefault()
        selectChannel("wechat")
      }
    }
    window.addEventListener("keydown", handleShortcut)
    return () => window.removeEventListener("keydown", handleShortcut)
  }, [activeStage, channel])

  return (
    <div className="min-h-screen overflow-x-hidden bg-background text-foreground lg:grid lg:grid-cols-[240px_minmax(0,1fr)]">
      <a href="#main-content" className="sr-only z-[60] rounded-md bg-background px-4 py-2 text-sm font-medium focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:ring-2 focus:ring-ring">跳到主要内容</a>
      <aside className="border-b bg-muted/25 lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col lg:border-b-0 lg:border-r">
        <div className="border-b px-4 py-4 lg:px-5 lg:py-5">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border bg-background text-foreground shadow-sm">
              <Database className="h-4 w-4" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <div className="font-semibold tracking-tight">SmartDohub</div>
              <div className="mt-0.5 flex items-center gap-2 text-xs text-muted-foreground">
                <span>Creator OS</span>
                <span aria-label={`版本 ${packageJson.version}`} className="font-mono">v{packageJson.version}</span>
              </div>
            </div>
          </div>
        </div>

        <nav aria-label="内容工作流" className="p-3 lg:flex-1">
          <div className="grid grid-cols-3 gap-2 lg:block lg:space-y-1">
            {STAGES.map((item, index) => {
            const Icon = item.icon
            const active = activeStage === item.value
            return (
              <button
                key={item.value}
                type="button"
                aria-current={active ? "page" : undefined}
                aria-keyshortcuts={`Alt+${index + 1}`}
                title={`${item.label}（Alt+${index + 1}）`}
                onClick={() => selectStage(item.value)}
                className={`group flex min-w-0 items-center justify-center gap-2 rounded-lg border px-2 py-2.5 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 lg:w-full lg:justify-start lg:gap-3 lg:px-3 ${
                  active
                    ? "border-border bg-background text-foreground shadow-sm"
                    : "border-transparent text-muted-foreground hover:bg-background/70 hover:text-foreground"
                }`}
              >
                <span
                  className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-xs font-semibold ${
                    active ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground group-hover:text-foreground"
                  }`}
                >
                  {index + 1}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-2 text-sm font-medium">
                    <Icon className="hidden h-3.5 w-3.5 lg:block" aria-hidden="true" />
                    <span className="lg:hidden">{item.shortLabel}</span>
                    <span className="hidden lg:inline">{item.label}</span>
                  </span>
                  <span className="mt-0.5 hidden text-xs text-muted-foreground lg:block">{item.description}</span>
                </span>
              </button>
            )
            })}
          </div>

          <div className="mt-3 border-t pt-3">
            <div className="mb-2 hidden px-3 text-xs font-medium text-muted-foreground lg:block">工具</div>
            <button
              type="button"
              aria-current={activeStage === "format" ? "page" : undefined}
              onClick={() => setAppTab("wechat-format")}
              className={`group flex w-full min-w-0 items-center justify-center gap-2 rounded-lg border px-3 py-2.5 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 lg:justify-start lg:gap-3 ${
                activeStage === "format"
                  ? "border-border bg-background text-foreground shadow-sm"
                  : "border-transparent text-muted-foreground hover:bg-background/70 hover:text-foreground"
              }`}
            >
              <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-md ${activeStage === "format" ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground group-hover:text-foreground"}`}>
                <Columns2 className="h-3.5 w-3.5" aria-hidden="true" />
              </span>
              <span className="min-w-0">
                <span className="block text-sm font-medium">公众号排版</span>
                <span className="mt-0.5 hidden text-xs text-muted-foreground lg:block">Markdown 转富文本</span>
              </span>
            </button>
          </div>
        </nav>

        <div className="border-t p-3">
          <button
            type="button"
            aria-current={activeStage === "settings" ? "page" : undefined}
            aria-keyshortcuts="Alt+,"
            title="AI 与系统设置（Alt+,）"
            onClick={() => setAppTab("ai-settings")}
            className={`flex w-full items-center gap-3 rounded-lg border px-3 py-2.5 text-left text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 ${
              activeStage === "settings"
                ? "border-border bg-background text-foreground shadow-sm"
                : "border-transparent text-muted-foreground hover:bg-background/70 hover:text-foreground"
            }`}
          >
            <span className="flex h-7 w-7 items-center justify-center rounded-md bg-muted">
              <Settings2 className="h-3.5 w-3.5" aria-hidden="true" />
            </span>
            AI 与系统设置
          </button>
        </div>
      </aside>

      <div className="min-w-0">
        <header className="border-b bg-background px-5 py-5 md:px-8">
          <div className="mx-auto flex w-full max-w-[1600px] flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h1 className="text-xl font-semibold tracking-tight">{meta.title}</h1>
              <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{meta.description}</p>
            </div>

            {showChannel ? (
              <div className="inline-flex w-fit shrink-0 rounded-lg border bg-muted/60 p-1" role="group" aria-label="内容渠道">
                <button
                  type="button"
                  aria-pressed={channel === "douyin"}
                  aria-keyshortcuts="Alt+D"
                  title="切换到抖音（Alt+D）"
                  onClick={() => selectChannel("douyin")}
                  className={`inline-flex min-h-11 items-center gap-2 rounded-md px-3 py-1.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    channel === "douyin" ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <Search className="h-3.5 w-3.5" aria-hidden="true" />
                  抖音
                </button>
                <button
                  type="button"
                  aria-pressed={channel === "wechat"}
                  aria-keyshortcuts="Alt+W"
                  title="切换到微信（Alt+W）"
                  onClick={() => selectChannel("wechat")}
                  className={`inline-flex min-h-11 items-center gap-2 rounded-md px-3 py-1.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    channel === "wechat" ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <Newspaper className="h-3.5 w-3.5" aria-hidden="true" />
                  微信
                </button>
              </div>
            ) : null}
          </div>
        </header>

        <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-[1600px] px-5 py-5 md:px-8 md:py-6">
          <Tabs value={tab} className="w-full">
            <TabsContent value="douyin" className="mt-0">
              <DouyinCollectPage />
            </TabsContent>
            <TabsContent value="topics" className="mt-0">
              <TopicsPage />
            </TabsContent>
            <TabsContent value="douyin-loop" className="mt-0">
              <DouyinLoopPage />
            </TabsContent>
            <TabsContent value="wechat-loop" className="mt-0">
              <WechatLoopPage />
            </TabsContent>
            <TabsContent value="wechat" className="mt-0">
              <WechatCollectPage />
            </TabsContent>
            <TabsContent value="wechat-format" className="mt-0">
              <WechatFormatPage />
            </TabsContent>
            <TabsContent value="ai-settings" className="mt-0">
              <SettingsPage />
            </TabsContent>
          </Tabs>
        </main>
      </div>
    </div>
  )
}
