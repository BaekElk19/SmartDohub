import { useEffect, useState } from "react"
import {
  BarChart3,
  Database,
  Newspaper,
  Search,
  Sparkles,
  Target,
} from "lucide-react"
import { DouyinCollectPage } from "@/pages/DouyinCollectPage"
import { TopicsPage } from "@/pages/TopicsPage"
import { DouyinLoopPage } from "@/pages/DouyinLoopPage"
import { WechatLoopPage } from "@/pages/WechatLoopPage"
import { WechatCollectPage } from "@/pages/WechatCollectPage"
import { SettingsPage } from "@/pages/SettingsPage"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"

type TabValue = "douyin" | "wechat" | "topics" | "douyin-loop" | "wechat-loop" | "ai-settings"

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
  if (["douyin", "wechat", "topics", "douyin-loop", "wechat-loop", "ai-settings"].includes(value)) {
    return value as TabValue
  }
  return "douyin"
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
    "ai-settings": [],
  }
  for (const key of keysByTab[tab]) {
    const value = source.get(key)
    if (value) next.set(key, value)
  }
  return next
}

export default function App() {
  const [tab, setTab] = useState<TabValue>(() => tabFromHash())

  useEffect(() => {
    const onHashChange = () => setTab(tabFromHash())
    window.addEventListener("hashchange", onHashChange)
    return () => window.removeEventListener("hashchange", onHashChange)
  }, [])

  function setAppTab(value: TabValue) {
    setTab(value)
    const current = parseHashState().params
    const next = filteredHashParamsForTab(value, current)
    const hash = buildHash(value, next)
    if (window.location.hash !== hash) {
      window.history.pushState(null, "", hash)
    }
  }

  return (
    <div className="min-h-screen bg-background text-foreground">
      <div className="border-b bg-card">
        <div className="mx-auto flex max-w-[1500px] items-center justify-between px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-md border bg-background">
              <Database className="h-4 w-4" />
            </div>
            <div>
              <h1 className="text-lg font-semibold tracking-normal">SmartDohub</h1>
              <p className="text-xs text-muted-foreground">抖音 / 公众号采集 {"->"} 统一选题池 {"->"} 双闭环工作台</p>
            </div>
          </div>
        </div>
      </div>

      <main className="mx-auto max-w-[1500px] px-6 py-5">
        <Tabs value={tab} onValueChange={(value) => setAppTab(value as TabValue)} className="space-y-5">
          <div className="grid gap-2">
            <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-muted-foreground">
              <span>主流程：采集 {"->"} 统一选题池 {"->"} 对应闭环页</span>
              <span>全局：AI设置</span>
            </div>
            <TabsList className="flex h-auto w-full flex-wrap items-center justify-between gap-3 bg-transparent p-0">
              <div className="flex flex-1 flex-wrap gap-2">
                <TabsTrigger value="douyin" className="gap-2">
                  <Search className="h-3.5 w-3.5" />
                  抖音
                </TabsTrigger>
                <TabsTrigger value="wechat" className="gap-2">
                  <Newspaper className="h-3.5 w-3.5" />
                  微信公众号
                </TabsTrigger>
                <TabsTrigger value="topics" className="gap-2">
                  <Target className="h-3.5 w-3.5" />
                  统一选题池
                </TabsTrigger>
                <TabsTrigger value="douyin-loop" className="gap-2">
                  <BarChart3 className="h-3.5 w-3.5" />
                  抖音闭环工作台
                </TabsTrigger>
                <TabsTrigger value="wechat-loop" className="gap-2">
                  <Newspaper className="h-3.5 w-3.5" />
                  微信闭环工作台
                </TabsTrigger>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <TabsTrigger value="ai-settings" className="gap-2">
                  <Sparkles className="h-3.5 w-3.5" />
                  AI设置
                </TabsTrigger>
              </div>
            </TabsList>
          </div>

          <TabsContent value="douyin">
            <DouyinCollectPage />
          </TabsContent>
          <TabsContent value="topics">
            <TopicsPage />
          </TabsContent>
          <TabsContent value="douyin-loop">
            <DouyinLoopPage />
          </TabsContent>
          <TabsContent value="wechat-loop">
            <WechatLoopPage />
          </TabsContent>
          <TabsContent value="wechat">
            <WechatCollectPage />
          </TabsContent>
          <TabsContent value="ai-settings">
            <SettingsPage />
          </TabsContent>
        </Tabs>
      </main>
    </div>
  )
}
