---
status: approved-plan
plan_version: 1
baseline_version: "1.0.1"
target_unattended_version: "2.0.0-rc.1"
target_release_version: "2.0.0"
execution_mode: unattended
current_phase: -1
last_completed_phase: -1
progress_file: "docs/COLLECTOR_INLINE_PROGRESS.md"
---

# SmartDohub 双采集引擎内联改造 Runbook

> 本文是抖音与微信公众号采集能力内联改造的唯一主执行计划。执行 GPT 必须按阶段推进、测试、记录和提交，不得把方向性讨论替代为完成结果。

## 1. 任务目标

把当前两种采集集成方式统一改造成 SmartDohub 主仓库、主进程内的正式采集模块：

```text
当前
  抖音：tracked vendor 源码 + sys.path 注入 + 主进程调用
  微信：运行时下载源码 + 独立 venv/Uvicorn/端口 + HTTP 代理

目标
  SmartDohub UI
      -> 现有 SmartDohub HTTP API
      -> Collector Registry / 统一契约
      -> DouyinCollector / WechatCollector
      -> 进程内 Python 调用
      -> SmartDohub 统一原始快照与标准化素材存储
```

完成后必须满足：

1. 安装 SmartDohub 即包含抖音和微信采集源码，不再运行时克隆、下载或安装第三方采集项目。
2. 微信不再启动独立 Uvicorn、占用独立端口、维护独立 venv 或通过 localhost HTTP 代理。
3. 抖音不再依赖 `sys.path.insert()` 暴露仓库根 `vendor/` 包。
4. 两个采集器都实现统一的内部契约，并保持当前前端所用 SmartDohub API 路径和主要响应字段兼容。
5. 采集器的上游来源、许可证、基线 commit 或快照哈希、SmartDohub 本地修改都有可追踪记录。
6. 所有无人值守必跑测试通过后版本最高提升到 `2.0.0-rc.1`。
7. 真实微信扫码、真实抖音 Cookie 和在线平台采集由用户执行验收；通过后才允许发布正式 `2.0.0`。

## 2. 当前基线事实

执行者开始前必须重新验证，不能只信本文记录：

- 主服务是 `ThreadingHTTPServer + BaseHTTPRequestHandler`，不是 FastAPI 主应用。
- 抖音源码当前位于 `vendor/Douyin_TikTok_Download_API-main/`，许可证为 Apache-2.0。
- 抖音运行时通过 `server/parts/01_core.py` 修改 `sys.path` 后 import `crawlers.*`。
- 微信源码当前运行时位于 `data/wechat_sidecar/wechat-download-api/`，许可证为 AGPL-3.0-only。
- 微信由 SmartDohub 下载、建 venv、启动 Uvicorn，再通过 `server/parts/03_wechat.py` 调用独立 HTTP API。
- 微信上游运行时副本可能没有 `.git` 元数据，不能把下载日期或 ZIP 文件名冒充上游 commit。
- 当前对外采集 API 列于 `server/ROUTES.md`；迁移默认不改变这些路径。
- 当前产品版本真源是 `package.json`。

## 3. 许可证决策

用户已明确接受开源许可证要求。执行时采用以下不可回退决策：

1. SmartDohub 根许可证改为 `AGPL-3.0-only`。
2. 保留微信上游每个源文件已有的版权和 SPDX 头，不删除或替换原作者信息。
3. 保留抖音上游 Apache-2.0 `LICENSE`、版权与 NOTICE 要求。
4. 根 `NOTICE.md` 记录两个上游项目、来源 URL、导入基线、修改范围和许可证。
5. 源码发布、构建包和应用内“关于/许可证”入口都必须能找到完整许可证文本。
6. 不在无人值守执行中对外发布、push 或部署网络服务；只完成本地代码、提交和构建验证。

## 4. 目标目录与责任边界

建议目标结构如下；允许执行者在不改变责任边界的前提下微调文件名：

```text
server/
  collectors/
    __init__.py
    contracts.py             # 类型、异常、能力与结果契约
    registry.py              # douyin/wechat 注册和能力发现
    storage.py               # 原始快照、规范化数据、原子写
    douyin/
      __init__.py
      collector.py           # SmartDohub facade
      normalizer.py
      auth.py
      upstream/              # 纳入主仓库的上游必要源码
      UPSTREAM.md
    wechat/
      __init__.py
      collector.py           # SmartDohub facade
      normalizer.py
      auth.py
      upstream/              # 纳入主仓库的上游必要源码
      UPSTREAM.md

third_party/
  upstream-lock.json         # 两个上游的机器可读来源锁
  licenses/
    douyin-APACHE-2.0.txt
    wechat-AGPL-3.0-only.txt

tests/
  fixtures/collectors/       # 脱敏、确定性的响应样本
  test_collector_contracts.py
  test_douyin_collector.py
  test_wechat_collector.py

data/
  collectors/                # gitignored 运行时凭证、缓存、快照和状态
```

### 4.1 必须统一的内部能力

统一契约至少覆盖：

```python
class Collector:
    channel: str

    def health(self) -> CollectorHealth: ...
    def auth_status(self) -> AuthStatus: ...
    async def search_accounts(self, query: str) -> list[Account]: ...
    async def collect_account(self, account_id: str, limit: int) -> CollectionResult: ...
    async def fetch_content(self, item: SourceItem) -> SourceItem: ...
    async def refresh_metrics(self, account_id: str) -> MetricsResult: ...
```

渠道不支持的能力必须返回结构化 `UNSUPPORTED_CAPABILITY`，不能用空字典或字符串错误伪装成功。

### 4.2 统一素材模型

至少包含：

```text
channel, external_id, account_id, author, title, source_url,
published_at, content_text, content_html, metrics,
collected_at, raw_snapshot_path, collector_version
```

原始响应必须先保存，再执行标准化。转换器失败时能够用本地 raw snapshot 重放，不要求重新登录或重新联网。

### 4.3 明确不内联的上游产品功能

“内联采集项目”不等于无条件保留上游所有功能。以下能力若不是 SmartDohub 当前用户路径所需，默认不迁移：

- 微信上游独立管理后台和静态页面
- 独立 FastAPI/Uvicorn 应用壳与 API 文档页
- RSS 服务、OPML、Webhook、分类和黑名单管理
- 上游独立部署、Docker、Procfile、演示页面和截图
- 抖音上游独立 Web UI、部署脚本和与当前采集无关的平台支持

如果删除某项会破坏 SmartDohub 已有 API 或 UI，先保留并记录理由，不得凭目录名称自行判断。

### 4.4 上游源码的 Git 导入机制

版本记录必须同时具备“可读记录”和“可继续同步的 Git 引用”，不能只在 Markdown 写一个 SHA：

1. 添加只读 remote：`upstream-douyin`、`upstream-wechat`，不得向这两个 remote push。
2. 为每个上游维护本地 integration branch：`integration/douyin-upstream`、`integration/wechat-upstream`。
3. integration branch 从已确认的上游 commit 起步，只承载 SmartDohub 所需裁剪、包路径修复和必要兼容 patch。
4. 主迁移分支通过 `git subtree` 把 integration branch 导入对应 `server/collectors/<channel>/upstream/` 前缀；不得复制 ZIP 后丢失历史关系。
5. SmartDohub facade、normalizer、storage 和 API shim 放在 `upstream/` 外，尽量减少下次 subtree 合并冲突。
6. 必须修改上游算法文件时，在 `UPSTREAM.md` 的 `local_patches` 中逐项记录文件、原因和对应 SmartDohub commit。
7. `third_party/upstream-lock.json` 至少记录：`url`、`license`、`upstream_commit`、`integration_commit`、`snapshot_sha256`、`imported_at`、`local_patches`。
8. 如果运行环境无法安全使用 subtree，允许采用保留完整 upstream/integration 两条本地分支的等价方案，但进度文件必须说明替代机制及后续更新命令。

## 5. GPT 自主决策规则

以下规则授权执行 GPT 在无人值守期间自行裁决，不需要等待用户确认。

### 5.1 可自主决定

- 内部模块的具体文件拆分、函数命名、类型定义和测试组织。
- 上游纯业务函数是直接保留、轻度修改还是抽取重写。
- 使用 `unittest`、现有 PowerShell smoke 或新增无外部服务的测试脚本。
- 临时兼容层和特性开关的实现方式。
- 在不改变公开 API 语义时修复发现的明确采集 bug。
- 删除确认只服务于上游独立 Web 应用、且无 SmartDohub 引用的代码。
- 合并依赖时优先采用根 `requirements.txt` 已验证的新版本，并修复兼容问题。

### 5.2 必须遵守的默认裁决

1. **功能优先**：遇到结构美学与现有采集行为冲突时，先保留行为并加兼容层。
2. **主服务不换框架**：不得顺便把 SmartDohub 主服务迁到 FastAPI/Flask。
3. **进程内调用**：最终路径不得保留 localhost sidecar HTTP 调用作为正式实现。
4. **只吸收所需能力**：上游无关产品功能默认删除，不把完整独立产品原样嵌套进来。
5. **框架耦合层重写**：FastAPI `Request/Response/Depends`、静态页面和路由装饰器不得成为微信采集领域逻辑的依赖。
6. **算法实现优先保留**：签名、Cookie、HTML 解析、反爬请求与字段解析等高风险算法优先保留上游实现及版权头，不无理由重写。
7. **统一真源**：标准化后数据以 SmartDohub 模型为真源；上游响应只作为 raw snapshot。
8. **不伪造 provenance**：无法确定上游 commit 时写 `null` 并记录快照哈希，不能猜测 SHA。
9. **不自动追最新**：固定上游版本；更新只能通过显式 diff、测试和新提交完成。
10. **不使用真实凭证**：无人值守测试不得读取或发送现有 Cookie、token、二维码会话或 LLM key。

### 5.3 必须停止并标记 blocked 的情况

只有以下情况允许停止整个 runbook：

- 起始工作树存在与本计划目标文件重叠的未提交用户修改，且无法在不丢失修改的情况下建立明确基线。
- 发现当前数据迁移会覆盖或删除 `data/` 中用户凭证、采集结果或文章原文。
- 上游许可证文件缺失或内容与已记录许可证发生实质冲突。
- 三次独立尝试后仍无法得到一个可 import 的 Python 基线，且现有 legacy 路径也已无法恢复。
- 离线确定性测试暴露无法在本阶段兼容的公开 API 破坏。

网络不可用、没有真实账号、扫码过期、平台限流和 CAPTCHA 不是结构改造的 blocker。它们进入 `open_risks`，继续完成离线和契约工作。

## 6. 工作树与安全协议

### 6.1 起始闸门

当前制定计划时工作树包含未提交 UI 改动。正式执行前必须：

1. 记录 `git rev-parse --show-toplevel`、分支、HEAD、`git status --short`。
2. 若工作树干净，从当前 HEAD 创建 `refactor/collector-inline-v2`。
3. 若工作树不干净但修改与计划文件完全不重叠，可继续，但每阶段只能暂存白名单文件。
4. 若未提交修改涉及 `src/features/douyin`、`src/features/wechat`、`server/parts/01_core.py`、`02_douyin.py`、`03_wechat.py`、`05_handler.py`、`requirements.txt` 或采集路径，停止并在进度文件记录 `blocked: dirty-overlap`。
5. 禁止自动 stash、reset、clean、checkout 覆盖或提交不属于本计划的用户修改。

### 6.2 数据安全

- 不删除 `data/`、`scripts/`、Cookie、微信凭证、历史文章、视频或 sidecar 运行时目录。
- 新实现先读取旧路径并复制迁移；迁移成功后保留旧目录并写入 `MIGRATED_TO.md`，由用户以后决定是否删除。
- 新增 JSON 状态必须采用临时文件 + `Path.replace()` 原子写。
- 共享状态的 read-modify-write 必须覆盖在锁内。
- 日志不得输出 Cookie、token、完整二维码会话或 LLM key。
- 停止进程时只能停止本阶段启动并记录 PID 的 SmartDohub 进程。

## 7. 进度锚点

Phase 0 创建 `docs/COLLECTOR_INLINE_PROGRESS.md`，每次 phase 提交前更新。固定 front-matter：

```yaml
---
current_phase: 0
last_completed_phase: -1
last_version: "1.0.1"
last_commit: "<execution baseline sha>"
branch: "refactor/collector-inline-v2"
douyin_upstream_commit: null
douyin_snapshot_sha256: ""
wechat_upstream_commit: null
wechat_snapshot_sha256: ""
tests_passed: []
tests_skipped: []
open_risks: []
blocked_reason: ""
next_action: "Phase 0 provenance freeze"
---
```

恢复执行时只从该 front-matter 和 Git 历史判断进度。不得仅凭聊天记录跳过 phase。

## 8. 测试级别

### L0：静态与 import

每阶段必跑：

```powershell
python -m compileall app.py server tools
npm run build
```

完成内联后增加：

```powershell
python -c "from server.collectors.registry import get_collector; assert get_collector('douyin'); assert get_collector('wechat')"
```

### L1：离线单元与 fixture

使用脱敏固定响应，不联网：

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

至少覆盖：

- 公众号搜索结果标准化
- 微信文章列表、正文和指标标准化
- 微信登录状态机的成功、过期、需要验证和错误分支
- 抖音作者、作品、统计和下载地址标准化
- Cookie/token 不进入日志或 API 公共响应
- raw snapshot 重放
- 不支持能力的结构化错误

### L2：Collector 契约

同一套 contract suite 分别运行两个 collector。不得为通过测试而给渠道返回无意义空字段。

### L3：SmartDohub HTTP API 契约

启动当前构建的 SmartDohub 服务，使用 mock/fixture collector 检查现有 API 路径、状态码和关键字段。继续运行：

```powershell
.\tools\contract-smoke-l0.ps1
```

新增 `tools/contract-smoke-collectors.ps1`，至少覆盖引擎状态、搜索、账号采集、正文获取和指标刷新。脚本不得访问真实平台。

### L4：冷启动与打包

仅在临时副本或临时 worktree 运行，不在主工作树清理：

```powershell
.\bootstrap.ps1
.\package.ps1
```

检查：

- 新环境不下载采集项目源码。
- 包中包含两个内联采集器及许可证。
- 包中不包含 `.env`、凭证、Cookie、`data/wechat_sidecar/.venv`、用户文章或日志。
- 服务启动后 `/api/wechat/engine/status` 等兼容端点不再报告 sidecar PID/端口，但前端仍能理解响应。

### L5：真实平台验收

非无人值守闸门，由用户完成：

- 微信扫码登录、搜索公众号、采集文章、抓正文、刷新指标。
- 抖音 Cookie 状态、作者采集、作品下载、正文/转写链路。
- 真实采集结果进入统一选题池。

L5 未执行时最高版本为 `2.0.0-rc.1`，不得宣称正式 `2.0.0`。

## 9. 阶段执行计划

### Phase 0：基线、许可证与上游来源冻结 -> `1.1.0`

目标：在改代码前建立可复现基线。

执行：

1. 通过起始工作树闸门。
2. 创建进度锚点。
3. 为当前抖音 vendor 和微信 sidecar 源码计算确定性 tree SHA256；排除 `.git`、venv、缓存、凭证、数据库和生成文件。
4. 只读 fetch 两个上游仓库，记录可确认的 upstream SHA。无法确认现有快照对应 commit 时保持 `null`。
5. 创建 `third_party/upstream-lock.json` 和两个 `UPSTREAM.md`。
6. 根许可证切换为 AGPL-3.0-only，保留 Apache-2.0 第三方文本并更新 NOTICE。
7. 保存当前 API 的脱敏 fixture；不得从凭证文件取值。
8. 运行现有 L0、前端 build 和当前 L3 smoke，记录基线失败项。

闸门：provenance、license、baseline fixtures 和进度文件齐全；不得修改采集运行路径。

失败处理：上游网络失败三次后使用本地 snapshot SHA256 继续，`upstream_commit=null` 并记录风险。

提交：`phase-0(collectors): freeze upstream and license baseline [1.1.0]`

### Phase 1：统一 Collector 契约与离线测试底座 -> `1.2.0`

目标：建立不改变现有运行行为的内部接口。

执行：

1. 创建 `server/collectors/contracts.py`、`registry.py`、`storage.py`。
2. 定义统一模型、异常、能力发现和 raw snapshot 规则。
3. 用 legacy adapter 包裹现有抖音与微信实现，公开 API 仍走原路径。
4. 创建确定性 fixtures、L1/L2 测试和 collector HTTP smoke。
5. 新增临时选择开关：`SMARTDOHUB_COLLECTOR_MODE=legacy|inline`，默认仍为 `legacy`。

闸门：legacy adapter 通过同一套 L1/L2；所有旧 API 契约保持。

失败处理：契约无法覆盖某个真实渠道差异时增加可选字段或 capability，不允许用渠道判断散落到调用方。

提交：`phase-1(collectors): add shared collector contracts [1.2.0]`

### Phase 2：抖音采集器进程内正式内联 -> `1.3.0`

目标：消除根 `vendor/` 和 `sys.path` 注入作为运行时依赖。

执行：

1. 把 SmartDohub 实际使用的抖音 crawler、签名、模型和下载代码导入 `server/collectors/douyin/upstream/`。
2. 保留上游版权/许可证头和可比较目录结构。
3. 将绝对 `crawlers.*` import 改成稳定包路径；删除新路径对 `sys.path.insert()` 的需要。
4. 实现 `DouyinCollector` facade 和 normalizer。
5. Cookie 配置迁移到 `data/collectors/douyin/`；旧配置只读兼容，不覆盖。
6. `/api/collect`、下载、详情、候选池和转写调用切到统一 registry，默认 inline，允许临时回退 legacy。
7. 用相同 fixture 对 legacy 与 inline 结果做规范化 parity 对比。

闸门：抖音 L0-L3 全绿；在 `inline` 模式下不再 import 根 `vendor`；现有前端无需修改或只做兼容性修复。

失败处理：签名/请求算法不得临时重写；先保留上游代码并通过 facade 隔离。单项 parity 不一致时 legacy 仍为默认，phase 标 partial，不进入 Phase 3。

提交：`phase-2(douyin): inline collector runtime [1.3.0]`

### Phase 3：微信核心采集能力内联 -> `1.4.0`

目标：把微信搜索、列表、正文与认证存储变成可直接调用的 Python 模块。

执行：

1. 导入微信所需的 `auth_manager`、HTTP client、article fetcher、parser、search/articles/account 核心代码。
2. 保留算法实现与版权头；去除对 FastAPI 路由装饰器、`Request`、`Response` 和静态页面的领域依赖。
3. 建立框架无关的 `LoginSession`、`CookieJar`、`WechatCredentials` 和 `WechatClient`。
4. 凭证迁移到 `data/collectors/wechat/credentials.json`，采用原子写、锁和日志脱敏。
5. 实现 `WechatCollector` 的 `health/auth_status/search_accounts/collect_account/fetch_content`。
6. 通过 fixtures 覆盖登录成功、过期、验证码/验证要求、平台错误和网络错误。
7. 暂保留 sidecar legacy 模式，但 inline 模式不能启动 sidecar 或访问 localhost:5000。

闸门：微信核心 L0-L2 全绿；inline 模式的离线 API 合约通过；sidecar 仍可作为阶段回退。

失败处理：若登录路由与 FastAPI 请求对象耦合过深，重写 transport 层但保留底层请求参数、Cookie 合并与响应解析算法。

提交：`phase-3(wechat): inline auth and collection core [1.4.0]`

### Phase 4：微信登录、指标与 SmartDohub API 切换 -> `1.5.0`

目标：完整替换微信 sidecar HTTP 代理路径。

执行：

1. 将二维码、扫码状态、bizlogin 和 Cookie 合并接到 SmartDohub 现有 API。
2. 内联文章指标查询和标准化。
3. 将 `call_wechat_api()`、`proxy_wechat_login_request()` 调用点替换为 `WechatCollector` 直接调用。
4. `/api/wechat/engine/start|stop|status|logs` 保留兼容响应，但语义改为内联 collector 状态；start/stop 不得产生新进程。
5. 将账号、文章、指标和 raw snapshot 存储统一到 SmartDohub 路径。
6. 默认模式切换为 `inline`，legacy 只能通过显式环境变量开启。
7. 运行微信 L0-L3 和前端 build。

闸门：默认启动不下载、不建微信 venv、不监听 5000 端口；所有现有微信页面可加载 fixture 状态；HTTP contract 全绿。

失败处理：若某个 API 无法一次兼容，在 Handler 层加有截止日期的响应 shim；不得恢复 localhost HTTP 为默认路径。

提交：`phase-4(wechat): cut over SmartDohub APIs to inline collector [1.5.0]`

### Phase 5：移除 legacy 运行路径与收敛依赖 -> `1.6.0`

目标：删除双实现，形成唯一正式运行路径。

执行：

1. 删除 sidecar 下载、解压、venv、端口选择、进程启停和 HTTP 健康检查代码。
2. 删除抖音 `sys.path` 注入和根 `vendor` 运行引用。
3. 删除临时 `legacy|inline` 开关和 legacy adapter。
4. 清理不再需要的 FastAPI sidecar、Uvicorn sidecar及重复版本依赖；保留主项目实际使用依赖。
5. 不删除用户现有 `data/wechat_sidecar/`；写迁移标记并停止引用。
6. 更新 README、ARCHITECTURE、ROUTES、bootstrap、package 和 NOTICE。
7. 扫描 `localhost:5000`、`WECHAT_SIDECAR`、`VENDORED_API`、`sys.path.insert`，除迁移文档外不得存在运行引用。

闸门：唯一 inline 路径通过 L0-L4；冷启动不会下载任何采集项目；包内许可证和源码完整。

失败处理：发现删除项仍被运行时引用时恢复该文件并修复引用，不能用捕获 ImportError 静默降级。

提交：`phase-5(collectors): remove legacy vendor and sidecar runtime [1.6.0]`

### Phase 6：发布闸门与无人值守交付 -> `2.0.0-rc.1`

目标：证明内联架构在无真实平台凭证时可构建、可启动、可测试和可打包。

执行：

1. 运行完整 L0-L4。
2. 在临时副本检查冷启动、构建包、许可证和敏感文件。
3. 验证当前用户 `data/` 未被删除或改写。
4. 更新进度文件、CHANGELOG/README 和版本号。
5. 记录 L5 用户验收清单与真实平台风险。
6. 创建本地 annotated tag `v2.0.0-rc.1`；不 push。

闸门：L0-L4 全绿、无 partial phase、无 legacy 运行引用、无敏感信息进入 Git 或包。

失败处理：任何必跑闸门失败都保持 `1.6.x` 或 `2.0.0-rc.N`，不得标正式 `2.0.0`。

提交：`phase-6(release): close inline collector migration [2.0.0-rc.1]`

### Phase 7：用户真实平台验收与正式发布 -> `2.0.0`

本 Phase 不是无人值守范围。用户完成 L5 后，执行者：

1. 修复真实平台验收发现的问题并补回归 fixture。
2. 重跑 L0-L4。
3. 更新进度文件，清空阻断风险。
4. 版本提升为 `2.0.0`，创建正式提交和本地 tag。

提交：`release: SmartDohub 2.0.0 inline collectors`

## 10. 阶段失败处理协议

### 10.1 测试失败

1. 保存完整命令、退出码和关键错误到进度文件。
2. 判断是本阶段回归、既有基线失败还是环境问题。
3. 本阶段回归必须修复后重跑失败测试及同级全套测试。
4. 既有基线失败只有在 Phase 0 已记录时才允许继续，并且不得新增失败。
5. 环境问题连续重试最多三次；之后记录 skip，仅当该测试不是当前 phase 必跑闸门时继续。

### 10.2 外部平台或网络失败

- 上游仓库不可达：使用已存在源码快照和 tree SHA256，记录 commit 未确认。
- 微信/抖音平台不可达：使用 fixture 完成 L0-L4，记录 L5 待用户验收。
- 登录过期/CAPTCHA：不得读取用户秘密绕过；记录 L5 待验收。
- 依赖源失败：串行重试三次；仍失败则保留最后绿 phase，不做虚假提交。

### 10.3 代码回退

- 只允许回退当前 phase 由执行者新建或修改且已登记的文件。
- 不得 `git reset --hard`、`git clean -xdf`、覆盖初始用户修改或删除 `data/`。
- 已完成 phase 发生后续回归时使用新修复提交或 `git revert <phase-commit>`，不得改写已记录 phase 历史。
- 任一阶段失败时，仓库必须停留在“上一个绿 commit + 当前可审查 diff”的状态。

## 11. Git Commit 规范

### 11.1 分支与推送

- 工作分支：`refactor/collector-inline-v2`。
- 不直接在 `master` 提交迁移。
- 不自动 push、开 PR、force push、rebase 公共历史或发布远程 tag。

### 11.2 每阶段提交要求

每个 phase 至少一个、原则上恰好一个完成提交。提交前必须：

1. 当前 phase 必跑测试全绿。
2. 更新 `package.json` 版本与进度锚点。
3. `git diff --cached --name-only` 只包含本 phase 白名单文件。
4. 扫描 staged 内容，不得包含 `.env`、Cookie、token、二维码、用户文章、日志、数据库、媒体或 `data/` 运行态。
5. `git diff --cached --check` 通过。

提交主题格式：

```text
phase-N(scope): imperative summary [version]
```

提交正文至少包含：

```text
Upstream-Douyin: <sha|null> / snapshot <sha256>
Upstream-WeChat: <sha|null> / snapshot <sha256>
Tests: L0, L1, ...
Skipped: none | <reason>
Risk: none | <open risk>
```

禁止：

- 把多个 phase 合成一个“big refactor”提交。
- 测试未通过但提交信息声称完成。
- 提交用户未授权的现有脏工作树内容。
- 通过 amend 修改进度文件已经引用的历史提交。

### 11.3 Partial 提交

只有为了保存可运行中间态或明确交接 blocker 才允许 partial：

```text
phase-3(wechat): checkpoint inline login extraction [1.4.0-partial.1]
```

partial 必须在版本或进度文件中明确标识，不能进入后续 release gate。

## 12. 上游更新 Runbook

内联完成后，每次评估上游更新遵循：

1. `git fetch` 上游，只读获取新 commit。
2. 阅读 `old_sha..new_sha` commit 列表和 diff；先按 SmartDohub 实际使用模块过滤。
3. 安全、登录、签名、解析、平台字段变化优先；独立 UI、部署、RSS 等默认忽略。
4. 将相关提交移植到本地 integration branch，不直接覆盖整个目录。
5. 补充或更新 fixture，运行对应 collector 的 L0-L3。
6. 更新 `upstream-lock.json`、`UPSTREAM.md` 和 NOTICE 修改记录。
7. 单独提交：`chore(wechat-upstream): sync <old>..<new>` 或 `chore(douyin-upstream): sync <old>..<new>`。
8. 上游更新不得与产品功能开发混在同一个提交。

## 13. 最终完成检查表

- [ ] SmartDohub 根许可证为 AGPL-3.0-only，第三方版权与许可证完整。
- [ ] 两个采集器源码都在 tracked 产品树中，不在运行时下载。
- [ ] 微信无独立进程、端口、venv 或 localhost HTTP 调用。
- [ ] 抖音无根 vendor import 或 `sys.path` 注入。
- [ ] 两个采集器实现统一契约并通过同一 contract suite。
- [ ] 当前 SmartDohub 采集 API 和前端工作流兼容。
- [ ] raw snapshot 可重放，标准化模型包含 collector version。
- [ ] 运行时凭证、Cookie、文章和媒体仍在 gitignored `data/`。
- [ ] L0-L4 全绿，构建包无秘密和用户数据。
- [ ] 每个 phase 有版本、测试记录、进度锚点和独立 commit。
- [ ] `2.0.0-rc.1` 不宣称真实平台已验证。
- [ ] 用户完成 L5 后才发布 `2.0.0`。

## 14. 给执行 GPT 的启动指令

```text
你正在执行 SmartDohub 双采集引擎内联改造。
唯一主计划是 docs/collector-inline-migration-runbook.md。

先读完整 runbook、docs/COLLECTOR_INLINE_PROGRESS.md（若存在）、git status、
server/ROUTES.md、server/parts/01_core.py、02_douyin.py、03_wechat.py、
05_handler.py、requirements.txt、bootstrap.ps1 和 package.ps1。

从 last_completed_phase 后的最小 phase 开始。每阶段必须完成：
实现 -> L0/L1/L2/L3（按阶段要求）-> 更新进度 -> 版本 -> 白名单暂存 -> commit。

保护用户未提交修改和 data/。不使用真实 Cookie/token/二维码会话，不 push。
网络或真实平台失败时使用 fixtures 继续；只有 runbook 明列的 blocker 才停止。
无人值守最终目标是 2.0.0-rc.1，不得跳过真实平台 L5 宣称 2.0.0。
```
