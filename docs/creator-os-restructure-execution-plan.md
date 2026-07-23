# SmartDoHub Creator OS 重构执行计划

> 目标形态：**A. Creator OS**（抖音采集 + 微信采集 + 共享选题 + 双闭环工作台 + 全局设置）  
> 运行时数据：**继续放在仓库内 `data/`**，但必须被 `.gitignore` 排除，永不提交用户态  
> 使用方式：把本文件作为过夜无人值守任务的 **唯一主计划**；执行者可自由选择实现路径，只要满足每阶段目标与验收  
> 当前基线版本：`package.json` = `0.1.0`（仓库尚无 git 时，由 Phase 0 建立版本与提交体系）  
> 当前技术事实（重构前基线，**不得假装不存在**）：
> - 主服务是 **stdlib `ThreadingHTTPServer` + `BaseHTTPRequestHandler`**（`app.py` ≈ 5328 行），**不是** FastAPI
> - 闭环端点实际为：`/api/cheat/ai-score`、`/api/cheat/ai-revision`、`/api/cheat/ai-prediction`、`/api/cheat/retro`
> - prompts/rubrics 运行时读 `data/prompts`、`data/rubrics`；profile 定义目前内嵌 `app.py` 的 `CONTENT_PROFILES`
> - 启动：`bootstrap.ps1`（venv + pip + npm + build）、`run.ps1`（`python app.py`），端口默认 `8765`

---

## 0. 给执行 Agent 的操作协议

### 0.1 你是谁、你要做成什么

你要把 `SmartDohub/` 从「个人能跑的原型堆」整理成 **可独立开源的 Creator OS 产品树**。  
开源友好 ≠ 功能砍掉。功能保留；边界、模块、文档、版本、脱敏要专业。

### 0.2 自主权（刻意不锁死）

以下事项 **由你自主判断**，本计划不规定唯一答案：

- 具体目录命名、分层深度、文件拆分粒度（在硬约束内）
- import 路径、包管理细节
- 前端状态管理、组件拆分手法、hooks 边界
- 提交信息措辞、中间临时重构步数
- 是否引入测试框架、用什么测试粒度（契约 smoke 除外，见 §12.2）
- 文档写法与章节结构（进度 front-matter 除外）
- 是否用 monorepo 工具、是否拆 workspace（**单 Phase 内不得同时换框架 + 换目录 + 换 API 协议**）

**禁止**为了「看起来整齐」而重写业务语义、删除用户数据、静默改变 `target_form` 行为。

### 0.3 硬约束（违反即失败）

1. **`data/` 仅存运行时用户态**（cookie/账号/校准/缓存/日志/用户写回的 prompts 覆盖）。**默认可提交模板与 profile 定义不进 `data/` 的 tracked 内容**——放到仓库可提交路径 **`templates/`**（如做 monorepo 也可 `packages/content-profiles/`）。bootstrap 时 **copy-if-missing** 到运行时路径（默认 `data/prompts`、`data/rubrics` 等，与现有 `app.py` 读路径兼容）。不要改成 `~/.smartdohub` 除非你同时完整迁移并保证旧路径兼容。  
   **禁止**用 `!data/templates/**` 把「产品模板」塞回 tracked `data/`——那与「data = 用户态」冲突。可提交资产只在 `templates/`（或等价产品路径）。
2. **`data/` 用户态永不进 git**。gitignore 必须覆盖 secrets、cookie、账号内容、venv、模型缓存等。
3. **可提交的只有「产品代码 + 模板/样例 + 文档」**。个人稿件、笔记、review 堆叠、日志、预测结果、私有状态不得作为默认发布内容。
4. **每阶段结束必须：验收通过 → 版本号提升 → git commit**。没有 git 时先建仓库。部分完成也要有诚实版本/进度标记（见 §0.6）。
5. **每阶段至少保证一个可运行路径**：`bootstrap` / `run` 或等价命令仍能起来；API 与前端不应长期处于「拆到一半完全不能启动」。
6. **不要提交密钥**。发现 `.env`、cookie、token、llm key 在工作区时，确保 ignore 并勿 commit。
7. **产品决策摘要（附录 A）与双 profile（`douyin_speech` / `wechat_article`）不得回退**。`target_form` 显式性是底线，含义见 §0.9。
8. **不要限制自己的中间输出格式**。可以用任何笔记、diff、脚本、子文档推进；唯一要求是阶段结束留下可追溯 commit + 版本。
9. **主服务技术栈默认保持 stdlib HTTP**。过夜重构 **禁止**把主入口换成 FastAPI/Flask/Starlette 等新框架（sidecar 内部已有的 uvicorn/Flask 不受此限）。模块化 = 拆文件与 handler，不是换框架。
10. **单 Phase 禁止同时做三件事**：换主框架 + 大规模改目录 + 改公开 API 协议。一次只动一类主轴。

### 0.4 建议工作节奏（过夜）

每个 Phase 建议循环：

1. 读本阶段目标与验收  
2. 快速 recon 当前树（不必写长报告）  
3. 直接改代码/结构  
4. 本地 smoke（L0 契约尽量跑；LLM 依赖的 L1 可记 skip；环境缺失则写清原因，但结构目标仍要完成）  
5. 更新进度锚点文件  
6. 升版本 + commit  
7. 进入下一阶段

**中断恢复**：优先读 `docs/RESTRUCTURE_PROGRESS.md`（若不存在则创建），从「当前未完成的最小 Phase」继续，不要从头重做已 commit 的阶段。

### 0.5 进度锚点（强制维护）

在仓库中维护（或创建）一个进度文件，建议路径：

```text
docs/RESTRUCTURE_PROGRESS.md
```

内容最少包含 §0.11 front-matter +：

- 当前 Phase
- 已完成 Phase 列表与对应版本/commit
- 已知风险 / 跳过的 smoke
- 下一刀从哪开始

你可自由增补字段。不要把进度只写在聊天里。

### 0.6 版本约定

| 规则 | 说明 |
|---|---|
| 真源 | `package.json` 的 `version` 必改 |
| 可选同步 | 若存在 `pyproject.toml` / `__version__` / `VERSION`，保持同号；没有就别硬造 |
| 阶段号 | 每完成一个 Phase，按下表 bump（0.x 阶段 minor 允许 breaking，符合 SemVer 0.x 语义） |
| pre-release | 允许 `1.0.0-rc.1`、`0.5.0-partial.1`；Phase 8 前不要宣称正式 1.0.0 完成 |
| 阶段内工作分支 | Phase 3/4 这类大改，可用 `refactor/phase-3-backend` 等分支承接中途 commit；merge 回主线时才 bump 到目标版本 |
| 部分完成 | 若某 Phase 放弃收尾：必须 commit 进度 + 版本用 `X.Y.Z-partial.N`（或进度文件明确 `last_completed_phase` 停在上一完成 Phase），**禁止**静默跳过中间版本号却把下一 Phase 标成「全完成」 |

建议版本轨迹（可微调，但方向是向 1.0 前进）：

| Phase | 目标版本 |
|---|---|
| 0 | `0.2.0` |
| 1 | `0.3.0` |
| 2 | `0.4.0` |
| 3 | `0.5.0`（部分完成则 `0.5.0-partial.N`，见 §6） |
| 4 | `0.6.0` |
| 5 | `0.7.0` |
| 6 | `0.8.0` |
| 7 | `0.9.0` |
| 8 | `1.0.0-rc.1` 或 `1.0.0`（仅当验收全绿；有 partial 缺口则最高 rc） |

### 0.7 Commit 约定（宽松）

- 一阶段至少 **一个** 明确 commit；阶段内可多个  
- 信息用中文或英文均可  
- 建议包含：`phase-N`、版本号、一句话目标  
- 不要 `git push` 除非用户明确要求  
- 不要 force push、不要改写已存在远程历史（本仓若新建则无此问题）

### 0.8 主栈与拆分默认策略（强制）

| 项 | 默认 |
|---|---|
| 主 HTTP 服务 | 保持 `ThreadingHTTPServer` + `BaseHTTPRequestHandler` |
| 模块化手法 | 把 `Handler` 内巨型 path 分发改为「路由表 / 域 handler 函数 / 可 import 的 domain 模块」 |
| shim | 允许短期 `from old import Handler` 或薄 `app.py` 壳；**不要求** FastAPI-style router mount |
| 换框架 | **不在** Phase 0–8 默认范围内；若你坚持换，必须单独记入 `open_risks` 并仍满足契约 smoke，且不得与大目录搬家同 Phase |
| 公开 API | Phase 3 默认 **路径与字段名不变**（见 §12.2 真实路径表） |

### 0.9 `target_form` 定义（底线契约，不得回退）

`target_form` 是全流程 **必填** 的枚举字段，值域固定：

| 值 | 含义 | 对应 profile |
|---|---|---|
| `douyin_speech` | 抖音口播稿 | `douyin_speech` |
| `wechat_article` | 微信公众号文章 | `wechat_article` |

出现位置（缺一即视为回退）：

- 闭环 API 请求/响应体（`ai-score` / `ai-revision` / `ai-prediction` / `retro`）
- 选题池条目的持久化字段
- rubric 与 prompt 模板文件名或 front-matter
- 前端闭环页面的路由 param 或 store 键

Phase 8 闸门通过 §12.2 **L0** 契约校验其存在性；缺字段 = 闸门失败。

### 0.10 独立 git 根策略（一次裁决，无自由度）

`SmartDohub/` **必须成为独立 git 根**。执行 agent 在 Phase 0 起手时：

1. 在 `SmartDohub/` 执行 `git rev-parse --show-toplevel`  
   - 若成功且 toplevel **不是** `SmartDohub/` 自身（例如父目录 `ExpressionLab`）——**中止**，在进度文件写清原因；不要在父仓内部再 init 造 nested repo  
   - 若失败（无 git）——在 `SmartDohub/` 执行 `git init`  
   - 若成功且 toplevel 就是 `SmartDohub/`——继续  
2. 若父目录以后要加 git，需在父 `.gitignore` 加 `SmartDohub/` 由用户处理，本计划不代劳  

**没有**「git 根放上层也可以」的选项。

### 0.11 进度锚点 schema（强制）

`docs/RESTRUCTURE_PROGRESS.md` 顶部使用固定 YAML front-matter，body 自由：

```markdown
---
current_phase: 3          # 整数，当前正在做的 phase
last_completed_phase: 2   # 整数，最后一个已 commit 完成的 phase；未开始填 -1
last_version: "0.4.0"     # 与 package.json 一致
last_commit: "<sha>"      # 该 phase 完成时的 commit sha
skipped_smokes: []        # 数组，元素为字符串描述
open_risks: []            # 数组
next_action: "..."        # 一句话：下一刀从哪起
api_contract_note: ""     # 若公开 API 路径相对 §12.2 有变更，写映射；无变更可空
---

（以下自由笔记）
```

跨 session 恢复只读 front-matter；body 是给人看的。字段缺失或类型错误 = 恢复失败，agent 应先修 front-matter 再继续。

### 0.12 风险处理

- **用户数据优先**：不确定是否可删的文件 → 移动到 `data/` 或 `_private_archive/`（并 gitignore），不要硬删  
- **跑不起来**：先恢复可运行，再继续拆；「结构漂亮但不能启动」算阶段失败  
- **范围膨胀**：不要顺便做新功能；本计划只做 Creator OS 结构与开源就绪  
- **父目录 ExpressionLab**：默认 **只动 `SmartDohub/`**。除非为了独立 git 必须处理父路径，否则别把内容工厂一起搅进来  
- **危险命令**：`git clean -xdf`、整盘删除 `data/` **禁止在主工作树执行**。冷启验证只在临时 worktree / 副本目录（见 §12.2 A）

---

## 1. 北星：Creator OS 最终应呈现出的能力边界

开源后陌生人打开 README，应在 5 分钟内理解：

```text
素材采集（抖音 / 微信 / 导入）
        ↓
共享选题池（选择输出形态）
        ↓
按输出形态分流的闭环
  - 抖音口播闭环：打分 / 修订 / 预测 / 复盘 / rubric
  - 微信文章闭环：打分 / 修订 / 预测 / 复盘 / rubric
        ↓
全局设置（LLM / Cookie / 渠道引擎）
```

**共享的**：素材库、下载、转写、抓取、导入  
**分流的**：评分、生成、预测、复盘、rubric（必须带 `target_form`）

产品决策摘要见 **附录 A**（不得回退）。

---

## 2. 阶段总览

| Phase | 名称 | 版本 | 一句话 |
|---|---|---|---|
| 0 | 仓库与版本底座 | 0.2.0 | 可提交、可忽略、可追踪（含防泄漏 pre-sweep） |
| 1 | 卫生与所有权分类 | 0.3.0 | 产品文件 vs 私有运行态分离（完整三分） |
| 2 | 产品树骨架 | 0.4.0 | Creator OS 目录形态就位且仍能跑 |
| 3 | 后端模块化 | 0.5.0 | 拆掉上帝 `app.py` 的核心体积（stdlib 内拆） |
| 4 | 前端模块化 | 0.6.0 | 导航=页面，去掉上帝组件 |
| 5 | 集成与 vendor 治理 | 0.7.0 | 第三方边界清晰、可说明许可证 |
| 6 | 内容配置产品化 | 0.8.0 | prompts/rubrics 成为可分发资产 + bootstrap 契约 |
| 7 | 文档与开源叙事 | 0.9.0 | README/架构/贡献路径可读 |
| 8 | 发布就绪闸门 | 1.0.0-rc / 1.0.0 | 脱敏包 + L0 smoke + 无密钥 |

阶段可在内部再切小步，但 **对外进度以 Phase 完成 + 版本 bump + commit 为准**。

---

## 3. Phase 0 — 仓库与版本底座 → `0.2.0`

### 目标

让 `SmartDohub/` 成为可独立演进的 git 工作树。建立版本真源与基础 ignore。  
**本阶段只做「防泄漏最小集 + git 底座」**，完整产品/私有三分留给 Phase 1。

### ⚠️ 顺序硬性要求（不可调换）

首个 commit 是不可撤销的（`git filter-repo` 事后清理成本远高于事前分类）。当前根目录已有 `.cheat-state.json` / `candidates.md` / `STATUS.md` / `benchmark.md` / `rubric_notes.md` / `产品结构审查报告.md` / `predictions/` / `.tmp/` 等私人或过程文件，若先 init + commit 再分类，这些将永久进入历史。因此本 Phase 步骤 **必须严格按序**：

1. **Pre-init 防泄漏 sweep（最小集，不必完美）**——把下列路径移出将被 track 的根，或移入将被 ignore 的路径（`data/` / `_private_archive/`）：
   - 根目录：`candidates.md`、`STATUS.md`、`benchmark.md`、`rubric_notes.md`、`产品结构审查报告.md`、`.cheat-state.json`
   - 日志：`.codex-server.*.log`、`*.log`
   - `predictions/` 历史结果
   - `.tmp/`（含 `SmartDohub-package` 打包镜像）
   - 任何 `.env`、cookie、token 文件
   - 可选：明显私稿；拿不准 → `_private_archive/` + ignore，不要硬删
2. 编写 §3 完整 `.gitignore`
3. `git init`（按 §0.10 校验根位置）
4. `git add` 产品文件后，用下面 **白名单校验** 扫 staged 列表（**必须在 add 之后、commit 之前**）
5. `git status` 复查：待 track 列表只有产品代码 + 文档 + 空骨架（含本计划）
6. `package.json` version → `0.2.0`
7. 创建 `docs/RESTRUCTURE_PROGRESS.md`（按 §0.11 schema）
8. **首次 commit**：底座就位

### 首次 commit 白名单校验（强制）

在 `git add` 之后运行（PowerShell 示例）：

```powershell
# 必须在 git add 之后、git commit 之前运行；不应命中任何 staged 路径
$hits = @(git diff --cached --name-only | Select-String -Pattern `
  '\.env$|cookie|\.cheat-state|candidates\.md|STATUS\.md|benchmark\.md|rubric_notes\.md|产品结构审查|predictions/|\.tmp/|llm_config|edge-cookie|_private_archive/|\.log$')
if ($hits.Count -gt 0) { throw "staged 含敏感/私有路径: $($hits -join ', ')" }
```

命中任何一行 → 撤回暂存、修 ignore、重来。**不允许**「先 commit 再改 ignore」。

### `.gitignore` 最低覆盖面（可扩展，不可少于）

```text
# deps / build
node_modules/
dist/            # 若你选择提交构建产物，需在进度文件写明理由；默认 ignore
.venv/
**/__pycache__/
*.pyc
.tmp/
logs/
_private_archive/

# runtime user data (repo-local)
# 注意：git 规则「被 ignore 的目录，内容默认无法 unignore」——因此这里必须写
# `data/*` 而不是 `data/`，否则 `!data/.gitkeep` 会失效。
data/*
!data/.gitkeep
# 不要使用 !data/templates/** 把产品模板放进 data 的 tracked 白名单。
# 可提交模板一律放仓库根 templates/（Phase 6）。

# secrets & local state
.env
**/.env
.cheat-state.json
*.log
.codex-server.*.log

# editors / OS
.DS_Store
Thumbs.db
```

**用户要求**：运行时数据继续用仓库内 `data/`，**务必 ignore `data` 用户态**。  
开源「空数据骨架」用 `data/.gitkeep` + 仓库根 `templates/`，不要提交真实账号内容。

### 验收

- `git status` 干净或仅剩有意暂存  
- `data/` 下真实文件不会被 stage  
- 版本已是 `0.2.0`  
- 进度文件存在  
- 首次 commit 白名单校验无命中  

### 本阶段自由度

- 是否保留 `dist/` 提交：默认不提交  
- pre-sweep 时私有目录命名（`_private_archive/` 推荐）  

（**无** git 根位置自由度——见 §0.10）

### Commit 后

进入 Phase 1。

---

## 4. Phase 1 — 卫生与所有权分类 → `0.3.0`

### 目标

在 Phase 0 防泄漏最小集之上，完成 **产品 / 过程 / 私有** 完整三分。开源树不应像私人笔记本。  
Phase 0 已搬的路径 **不要再搬回根目录**；本阶段处理剩余噪音与文档入口。

### 分类原则（执行时自行落盘）

| 类别 | 例子 | 处置 |
|---|---|---|
| 产品代码 | `app.py`、`src/`、`adapters.py`、启动脚本 | 保留并进入后续结构 |
| 产品文档 | 架构、决策、本执行计划 | 进 `docs/`，去重 |
| 过程文档 | `workbench-split-plan-review-v2…v7` | 归档到 `docs/archive/` 或删除重复，只留「当前真相」 |
| 个人内容工厂产物 | 根目录长文 md、`scripts/*.md` 文章稿、`predictions/`、`candidates.md`、`STATUS.md`（cheat 状态） | 保持在 `data/` 或 `_private_archive/`（gitignore），或迁回 ExpressionLab |
| 运行时 | cookie、账号、llm 配置、sidecar venv | 必须在 `data/` 且被 ignore |
| 可分发模板 | 脱敏 prompts/rubrics 样例 | 仓库根 `templates/`（Phase 6 深化）；**不要** tracked `data/templates` |

### 必须完成

- 根目录不再堆叠明显个人笔记/多版本 review 噪音  
- 明确一份「当前产品真相」文档入口（可新建 `docs/ARCHITECTURE.md` 或精简旧 plan）  
- `package.ps1` 脱敏排除列表与所有权模型对齐（与 §12.2 C 禁止清单交叉一致）  
- `package.json` → `0.3.0`  
- commit

### 验收

- 新 clone（或模拟：只看未被 ignore 的文件）时，看不到 cookie/密钥/私人文章正文  
- 产品仍可从现有本地 `data/` 运行（你的机器上数据还在）  
- 进度文件更新

### 自由度

- 归档策略、是否物理删除 review 旧稿、私有目录命名  
- 是否把 cheat 工作流文件彻底移出产品树  

---

## 5. Phase 2 — 产品树骨架 → `0.4.0`

### 目标

目录开始像 Creator OS 产品，而不是单文件 demo。  
**此阶段以搬迁/分层为主，不要求一次拆完所有业务逻辑。**  
**不要**在本阶段换 HTTP 框架。

### 意图结构（示例，非强制抄路径）

执行者可自定，但应能映射出这些职责：

```text
应用入口（server + web）
领域 API / services
前端 pages（对齐导航）
集成第三方（vendor/integrations）
工具脚本（真 scripts）
文档
templates/（可提交）
data/（运行时，ignore）
```

### 必须完成

- 前后端入口位置清晰（新人知道从哪启动）  
- 避免双前端真相（旧 `static/` 与 React `src/` 二选一作为正式 UI；另一套删除或明确 archive）  
- 启动脚本路径更新且可用  
- version → `0.4.0` + commit

### 验收

- 按 README/脚本能启动  
- 目录职责可用一句话解释  
- 不破坏 `data/` 路径语义（或有兼容层）

### 自由度

- `apps/server` + `apps/web`、或 `backend/` + `frontend/`、或保持扁平但模块分包——皆可  
- 大文件可先「移动再拆」或「拆完再移动」

---

## 6. Phase 3 — 后端模块化 → `0.5.0`

### 目标

消除「单文件 5000+ 行」（当前 `app.py` ≈ 5328 行）作为唯一真相。后端按 Creator OS 领域切开。  
**默认在 stdlib HTTP 内拆分**（§0.8），不是重写成 FastAPI 应用。

### 规模警告与工作分支

单文件 5000+ 行的拆分 **不适合作为一次原子 commit 完成**。本 Phase 强制以下节奏：

- **必须在专用分支上工作**（建议 `refactor/phase-3-backend`），Phase 结束再合入主干；主干保持 Phase 2 的可运行状态直到本 Phase 全绿
- 分支内 **每域一个 commit**（见 §6.1 子阶段），保证任何一域出问题都可 `git reset --hard HEAD~1` 回到上一域的绿点
- **版本 bump 只在 §6.1 3c 结束时执行一次**（`0.5.0`）；中途 commit 保持 `0.4.0` 或不改版本
- 若过夜期间任一子步骤 **L0 契约 smoke** 连续失败超过 2 次 → 停止继续拆分，回退到上一绿 commit；在进度文件 `open_risks` 记录未完成域；版本标 `0.5.0-partial.N`（若已有可合并进展）或保持 `0.4.x` 并 `last_completed_phase: 2`  
- **允许**进入 Phase 4，但：
  - 进度文件必须写清后端缺口  
  - Phase 8 **不得**因「前端做完」而标 `1.0.0`；有 Phase 3 partial 时最高 `1.0.0-rc.1`  
  - **禁止**假装已发布 `0.5.0` 全完成

### §6.1 强制子阶段（顺序不可换）

| 子步骤 | 内容 | 结束条件 | 回滚点 |
|---|---|---|---|
| **3a** 骨架 | 新建 domain 包目录；把纯函数/常量先迁出；`app.py` 仍为入口，Handler 可变薄 | `run.ps1` 能起；§12.2 L0 全绿 | commit A |
| **3b** 逐域搬迁 | 一次搬一个域的 handler/业务函数：抖音采集 → 微信采集 → 选题池 → 内容闭环 → 设置 → provider → 存储。**每域一 commit**，搬完立即 §12.2 L0 | 该域逻辑在新模块，path 仍由总 Handler/路由表分发，L0 绿 | 每域 commit B1..Bn |
| **3c** 收尾 | 删除无用死代码；入口唯一（仍建议 `app.py` 或薄壳）；version → `0.5.0` | 无第二上帝文件；L0 绿 | commit C |

**行为契约**：Phase 3 不允许改动 §12.2 列出的接口路径、请求/响应关键字段名、`target_form` 语义。任何路径变更必须：先更新 §12.2 与进度文件 `api_contract_note`，并提供兼容期或同步改前端。

### 建议领域切分（可合并/再分，但覆盖这些能力）

- 抖音采集 / 下载 / cookie
- 微信采集 / 引擎 sidecar 管理
- 选题池
- 内容闭环（ai-score / ai-revision / ai-prediction / retro），强制 `target_form`
- 设置（LLM 等）
- provider 路由与 adapter
- 存储与路径工具

### 验收

- §12.2 **L0** 契约 smoke 全绿  
- 无循环依赖导致的导入崩溃  
- `data/` 读写仍正常  
- 主干（合入前）与分支尾部（合入后）均能启动（`bootstrap` 若已做过可只 `run.ps1`）

### 自由度

- 包名、路由表实现（dict 映射 / 注册装饰器 / 手动 if 减薄皆可）  
- 是否顺便整理错误码（不改对外 code 字符串语义为佳）  
- 3b 搬迁顺序（表格为建议）

### 明确不做

- 新业务功能  
- 换主 HTTP 框架  
- 改动 §12.2 路径/字段（除非走契约更新流程）  
- 换数据库（默认保持文件存储）

---

## 7. Phase 4 — 前端模块化 → `0.6.0`

### 目标

UI 信息架构对齐 Creator OS 导航；消灭「一个 ContentLab 吞天下」。

### 导航职责（产品约束，页面实现自由）

| 区域 | 做什么 | 不做什么 |
|---|---|---|
| 抖音 | 采集、下载、转写、加入选题 | 口播终稿预测闭环 |
| 微信 | 账号文章、全文、表现、入池/历史样本 | 文章终稿预测闭环 |
| 选题 | 共享池；选择输出形态 | 发布预测/复盘 |
| 抖音闭环 | 口播打分修订预测复盘 | 微信标准 |
| 微信闭环 | 文章打分修订预测复盘 | 口播标准 |
| 设置 | LLM / Cookie / 引擎等全局配置 | 创作闭环 |

### 必须完成

- 一级导航与页面模块对应  
- 共享 UI 原子组件与业务页分离  
- 大体量 TSX 拆到可维护单元（不要求完美，要求可导航、可改）  
- version → `0.6.0` + commit

### 验收

- `npm run build` 通过（若依赖可装）  
- 关键页面可切换、不白屏  
- `target_form` 在闭环 UI 中仍然明确  

### 自由度

- 组件库组织、状态提升位置、是否路由库  
- 视觉大改不做；保持可用优先  

---

## 8. Phase 5 — 集成与 vendor 治理 → `0.7.0`

### 目标

第三方代码边界清晰：来自哪里、什么许可、如何更新、哪些是可选能力。

### 必须完成

- `vendor` / sidecar / whisper 等位置合理化（不要埋在 `data/` 当「数据」）  
- 文档说明：必选依赖 vs 可选集成  
- 去掉明显无用的整仓噪音（在不影响功能前提下）  
- version → `0.7.0` + commit

### 验收

- 核心路径不依赖「偶然拷贝在 data 里的工程」  
- README 或 docs 能说清集成安装  
- 许可证信息可找到（NOTICE 或 docs 一节）

### 自由度

- submodule / 精简 vendoring / 文档链到 upstream  
- sidecar 启动方式封装  

---

## 9. Phase 6 — 内容配置产品化 → `0.8.0`

### 目标

把 prompts、rubrics、维度配置变成 **可分发的产品资产**，与用户运行态数据分离。

### 路径契约（强制，与 §0.3 一致）

| 资产 | Tracked 位置 | 运行时位置（ignore） | 加载策略 |
|---|---|---|---|
| 默认 prompts | `templates/prompts/**` | `data/prompts/**` | bootstrap **copy-if-missing**（不覆盖用户已改文件） |
| 默认 rubrics | `templates/rubrics/**` | `data/rubrics/**` | 同上 |
| profile 定义 | `templates/profiles/**` 或代码内可提交模块 | 内存 / 可选用户覆盖文件在 `data/` | 双 profile 必须可被干净树加载 |
| 用户校准/缓存 | — | `data/**` | 永不 commit |

现状基线：`app.py` 读 `data/prompts`、`data/rubrics`，`CONTENT_PROFILES` 在代码内。本 Phase 允许：

1. 从当前 `data/prompts`、`data/rubrics` **脱敏拷贝**出首版 `templates/`（去掉个人笔记与密钥），再  
2. 改 bootstrap 实现 copy-if-missing，并  
3. 可选：把 `CONTENT_PROFILES` 迁到可提交模块（非必须，但双 profile 必须完整）

### 必须完成

- 干净树（无用户 `data` 内容）仅靠 tracked 文件 + bootstrap 能得到可加载默认模板  
- 运行时仍写回 `data/`（用户校准、状态、缓存）  
- 双 profile 完整：`douyin_speech`、`wechat_article`  
- `bootstrap.ps1`（或等价）实现上述 copy-if-missing；缺模板时 **明确报错**（禁止静默空转）  
- version → `0.8.0` + commit

### 验收

- 在 **临时副本**（§12.2 A）清空 `data/*` 后跑 bootstrap：出现 `data/prompts`、`data/rubrics`（或代码证明从 templates 直读）  
- 不会把用户校准文件当仓库默认提交  
- §12.2 L0 仍绿  

### 自由度

- 模板子目录命名、是否 symlink（Windows 上优先 copy）  
- profile 用 JSON/YAML/Python 模块均可  

---

## 10. Phase 7 — 文档与开源叙事 → `0.9.0`

### 目标

陌生人能靠文档安装、理解边界、贡献。

### 必须完成

- README 对齐 **Creator OS**（不要再只写 minimal Douyin demo）  
- 架构说明、数据布局（`data/` ignore + `templates/` 策略）、合法与使用边界  
- 启动、构建、打包（若有）路径正确  
- 贡献/开发说明足够起步  
- version → `0.9.0` + commit

### 验收

- 仅读文档能回答：这是什么、怎么跑、数据在哪、什么不进 git  
- 过时路径、过时双前端说明清理掉  

### 自由度

- 文档语言中英、是否 docs 站点  
- 是否保留 archive 文档  

---

## 11. Phase 8 — 发布就绪闸门 → `1.0.0-rc.1` 或 `1.0.0`

### 目标

确认「可以开源」而不是「结构想开源」。

### 发布闸门清单（全部满足才能标 1.0.0）

- [ ] `git diff --cached`/`git ls-files` 匹配 §3 白名单校验 regex → 无命中  
- [ ] `data/` 用户态 untracked（`git check-ignore -v data/<任一真实用户文件>` 命中 rule）  
- [ ] 空 `data/` 冷启：在 **临时 worktree/副本** 按 §12.2 A 通过（禁止主仓 `git clean -xdf`）  
- [ ] 后端可启动；前端 `npm run build` 退出码 0  
- [ ] §12.2 **L0** 契约 smoke 全绿（`target_form` 校验）  
- [ ] vendor/集成许可与来源写清（NOTICE 或 docs 一节）  
- [ ] `package.ps1`（或替代）打出的包用 §12.2 C 脱敏检查通过  
- [ ] `docs/RESTRUCTURE_PROGRESS.md` front-matter：`last_completed_phase: 8`  
- [ ] README 叙事 = Creator OS  
- [ ] **无**未关闭的 Phase 3 partial / 其它 `open_risks` 阻断项（有则最多 rc）

### 版本决策

- 闸门有缺口或存在 partial 后端 → `1.0.0-rc.1`，进度文件列剩余缺口  
- 闸门全绿且无 partial 阻断 → `1.0.0`  

### Commit

发布就绪 commit；可附 `CHANGELOG`（可选）。

---

## 12. Smoke

### 12.1 一般启动 smoke（环境允许时执行；不允许则记录跳过）

```powershell
cd SmartDohub
# 或迁移后的实际根目录
.\bootstrap.ps1
.\run.ps1
```

```powershell
Invoke-RestMethod http://127.0.0.1:8765/api/authors
Invoke-RestMethod http://127.0.0.1:8765/api/cheat/dashboard
Invoke-RestMethod http://127.0.0.1:8765/api/cheat/profiles
```

```powershell
npm run build
```

端口、路径若在重构中变更：以你更新后的 README / 进度文件 `api_contract_note` 为准。

### 12.2 契约 smoke（分层；L0 为闸门，L1 可选）

#### 真实 API 路径表（基线，变更必须写 `api_contract_note`）

| 能力 | 方法 | 路径 | 关键请求字段 |
|---|---|---|---|
| 打分 | POST | `/api/cheat/ai-score` | `target_form`（必填）；业务上还要 `script_path`（位于 `scripts/`） |
| 修订 | POST | `/api/cheat/ai-revision` | `target_form` + 业务字段 |
| 预测 | POST | `/api/cheat/ai-prediction` | `target_form` + 业务字段 |
| 复盘 | POST | `/api/cheat/retro` | `target_form` + 业务字段 |
| 画像列表 | GET | `/api/cheat/profiles` | — |
| 看板 | GET | `/api/cheat/dashboard` | — |
| 作者 | GET | `/api/authors` | — |

> 计划旧稿中的 `/api/cheat/score` 等名称 **作废**，以本表与代码为准。

#### L0 — 结构契约（Phase 3 每域后 + Phase 8 闸门 **必跑，不可 skip**）

L0 **不得依赖 LLM 成功**。只验证校验逻辑与服务存活。

```powershell
$base = "http://127.0.0.1:8765"

# 1) 服务存活
Invoke-RestMethod "$base/api/cheat/profiles" | Out-Null

# 2) 缺 target_form 必须 4xx（不要依赖 WebException 类型名）
function Assert-HttpStatus {
  param(
    [Parameter(Mandatory)][scriptblock]$Call,
    [int[]]$Expect = @(400, 422)
  )
  try {
    & $Call | Out-Null
    throw "expected HTTP error, got success"
  } catch {
    $resp = $_.Exception.Response
    if (-not $resp) {
      # PS7+ 某些错误把状态码放在 Exception 上
      $code = $null
      if ($_.ErrorDetails -and $_.ErrorDetails.Message) { $msg = $_.ErrorDetails.Message } else { $msg = "$_" }
      if ($msg -match '(\b400\b|\b422\b|\b404\b)') { return }
      throw "no HTTP response: $msg"
    }
    $code = [int]$resp.StatusCode
    if ($Expect -notcontains $code) { throw "status $code not in $($Expect -join ',')" }
  }
}

Assert-HttpStatus -Call {
  Invoke-RestMethod -Method Post "$base/api/cheat/ai-score" `
    -Body (@{ text = "测试稿" } | ConvertTo-Json) `
    -ContentType "application/json"
}

# 3) 非法 target_form 必须 4xx
Assert-HttpStatus -Call {
  Invoke-RestMethod -Method Post "$base/api/cheat/ai-score" `
    -Body (@{ target_form = "not_a_profile"; script_path = "scripts/__missing__.md" } | ConvertTo-Json) `
    -ContentType "application/json"
}

# 4) 合法 target_form + 明确不存在的 script：允许 4xx，但错误不得是 MISSING_TARGET_FORM
try {
  Invoke-RestMethod -Method Post "$base/api/cheat/ai-score" `
    -Body (@{ target_form = "douyin_speech"; script_path = "scripts/__contract_missing__.md" } | ConvertTo-Json) `
    -ContentType "application/json"
} catch {
  $msg = "$_"
  if ($msg -match 'MISSING_TARGET_FORM|必须显式传入 target_form') {
    throw "合法 target_form 仍被当成缺字段: $msg"
  }
}

# 对 ai-revision / ai-prediction / retro 重复「缺 target_form → 4xx」
foreach ($path in @("/api/cheat/ai-revision", "/api/cheat/ai-prediction", "/api/cheat/retro")) {
  $url = "$base$path"
  Assert-HttpStatus -Call ({
    Invoke-RestMethod -Method Post $url `
      -Body (@{ text = "x" } | ConvertTo-Json) `
      -ContentType "application/json"
  }.GetNewClosure())
}
```

若公开错误码/状态码与上表不完全一致，允许在实现保持「4xx + 可区分缺 form」前提下微调脚本，但必须把最终脚本落在 `scripts/` 或 `docs/` 并在进度文件引用。

#### L1 — 业务 smoke（可选；失败写入 `skipped_smokes`，**单独不否决** 1.0.0 结构闸门）

需要：真实或 fixture 脚本在 `scripts/`、可用 LLM 配置。  
验证：`ai-score` 等对 `douyin_speech` / `wechat_article` 返回体含 `target_form` 且与请求一致。  
无 LLM / 无网 → skip 并记录，**不要**为此标 Phase 失败。

#### A — 冷启动 bootstrap（Phase 8 必跑；**仅临时副本**）

```powershell
# 禁止在主工作树：git clean -xdf
# 推荐：git worktree add ..\SmartDohub-coldclean <branch>
# 或：robocopy 产品树到临时目录（排除 node_modules/data 用户态后于副本内操作）

Set-Location <cold-copy-root>
# 清空副本的 data 用户态，保留结构
Remove-Item -Recurse -Force .\data\* -ErrorAction SilentlyContinue
New-Item -ItemType File -Force .\data\.gitkeep | Out-Null

.\bootstrap.ps1
# 期望：templates → data 的 copy-if-missing 成功；无 "template not found" 类致命错误
.\run.ps1
# 另开终端跑 L0
```

#### C — 打包脱敏契约（Phase 8 必跑）

与 `package.ps1` 排除列表保持同一禁止精神：

```powershell
.\package.ps1
# 打包产物解压目录记为 $out
$hits = Get-ChildItem -Recurse $out -File -ErrorAction SilentlyContinue |
  Where-Object { $_.Name -match '\.env$|\.cheat-state|candidates\.md|^STATUS\.md$' -or $_.FullName -match 'edge-cookie|llm_config\.json|cookie_sync_state' }
if ($hits) { throw "打包泄漏: $($hits.FullName -join ', ')" }

Get-ChildItem -Recurse $out -File -ErrorAction SilentlyContinue |
  Where-Object { $_.Length -lt 2MB -and $_.Extension -match '\.(md|json|txt|py|ts|tsx|js|env|ya?ml|ps1)$' } |
  ForEach-Object {
    Select-String -Path $_.FullName -Pattern 'sk-[A-Za-z0-9]{20,}|Bearer [A-Za-z0-9\-_\.]{20,}' -ErrorAction SilentlyContinue |
      ForEach-Object { throw "打包中疑似 API key: $($_.Path):$($_.LineNumber)" }
  }
```

**闸门判定**：L0 + A + C 全绿且无 partial 阻断 → 可标 `1.0.0`；任一红或有阻断缺口 → `1.0.0-rc.1` 并写入 `open_risks`。L1 失败只进 `skipped_smokes`。

---

## 13. 明确不在本次过夜范围

- 新平台渠道（B 站/小红书等）  
- 云部署、多用户账号体系  
- 数据库大迁移（默认保持本地文件）  
- UI 视觉大改版  
- 主服务换 FastAPI/其它框架（见 §0.8）  
- 与 ExpressionLab cheat skill 的深度合并（保持可互操作即可）  
- 主动 `git push` 到公开远程（需用户醒来后决定）  
- 在主工作树执行 `git clean -xdf` / 无备份清空 `data/`

---

## 14. 完成定义（Definition of Done）

当且仅当：

1. Phase 0–8 均有对应版本与 commit；若存在 partial，必须在版本号或进度文件 **诚实标注**，且正式 `1.0.0` 未带未关闭阻断缺口  
2. 产品形态可被描述为 Creator OS，而不是单点抖音 demo  
3. 运行时仍在仓库 `data/`，且 git 永不跟踪用户态；默认可分发模板在 `templates/`  
4. 模块边界让贡献者能定位：采集 / 选题 / 闭环 / 设置  
5. 文档足够让陌生人本地跑起来  
6. §12.2 L0 + 冷启 A + 打包 C 通过  

则本执行计划完成。

---

## 15. 给过夜 Agent 的最后一句

**先保证可运行与数据安全，再追求目录美学。**  
每阶段交付的是：可验证的结构进展 + 版本 + commit + 进度文件，而不是长篇汇报。  
实现细节完全交给你；本文件只锁定目标、边界与完成节奏。  
**契约 smoke 以真实 API 为准；冷启验证永不在主仓 `git clean`。**

---

## 附录 A — 产品决策摘要（不得回退）

> 编号供本计划硬约束引用。详细论证见 `docs/workbench-split-plan.md` 及 archive 评审稿；**冲突时以本附录 + §0.9 为准**（开源重构期）。

| ID | 决策 |
|---|---|
| A1 | 产品形态 = **Creator OS**（采集 + 共享选题 + 双闭环 + 设置），不是单点抖音 demo |
| A2 | 输出形态用显式 **`target_form`**，枚举仅 `douyin_speech` / `wechat_article` |
| A3 | 素材采集与下载能力 **共享**；评分/修订/预测/复盘/rubric **按 target_form 分流** |
| A4 | 运行时用户态留在仓库内 **`data/`**，且 **gitignore**，不默认改 `~/.smartdohub` |
| A5 | 默认可分发 prompts/rubrics/profile 在 **`templates/`**（tracked），bootstrap copy-if-missing 到 `data/` |
| A6 | `SmartDohub/` **独立 git 根**，便于单独开源 |
| A7 | 开源树只含产品代码 + 模板/样例 + 文档；私稿/预测/cookie/密钥不进默认发布 |
| A8 | 判断类闭环 API **禁止**缺省推断 `target_form` 作为正式路径（缺字段应 4xx） |
| A9 | 不在本次范围做多租户云、新渠道平台、数据库大迁移、UI 视觉大改 |
| A10 | 主服务过夜重构 **保持 stdlib HTTP**，模块化优先于换框架 |
| A11 | 发布正式 `1.0.0` 前必须：L0 契约 + 冷启（副本）+ 打包脱敏；有 partial 阻断则最多 rc |

（历史文档中的 D1–D11 若存在不同编号，**以本附录 A1–A11 为重构执行真源**。）
