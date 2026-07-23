# 工作台拆分方案评估

评估日期: 2026-05-30
评估目标: 确保方案在 codex goal 无人值守自动执行场景下正确可靠

---

## 评估方法

对比方案文本与实际代码（`app.py` 4569行, `ContentLab.tsx` 2715行, `.cheat-state.json`, `script_score_cache.json`, `rubric_notes.md` 等），
找出方案与现有实现的缝隙，以及无人值守场景下的风险点。

---

## 优化项（按优先级排序）

### P0 — 阻断级：不解决则无人值守执行必定出错

#### 1. 打分缓存 key 设计存在静默覆盖 bug

方案 §数据模型调整 Score Cache 提出 `script_path + target_form + rubric_profile → score_cache` 三 key 设计。
但当前 `save_script_score_cache()` (app.py:2493) 仅以 `script_path` 为 key，不区分 profile。

**无人值守风险**: 同一稿件先以 `douyin_speech` 打分，再以 `wechat_article` 打分，后者将静默覆盖前者。
后续 codex goal 读取"抖音口播分数"时实际拿到的是微信文章分数，所有分数驱动的修订/预测决策全部错位，且无报错。
这是数据正确性问题，不是性能问题。

**建议**: 阶段 3 第一步就必须改 cache key 为 `{target_form}/{script_path}` 或复合 key，
同时提供旧 cache 迁移逻辑（旧单 key → 复制为两份 profile entry，标注 `migrated: true`）。

#### 2. `target_form` 在全链路缺失，数据模型变更没有"落笔点"

方案设计了 `target_form=douyin_speech|wechat_article` 字段，但当前创建链路没有一处写入:

| 操作 | 函数 | 问题 |
|---|---|---|
| 合成稿件 | `compose_script_from_candidates()` (app.py:2753) | 不接收 `target_form`，prompt 写死 douyin 七维度 |
| 创建稿件 | `create_cheat_script()` (app.py:3368) | 无 `target_form` 参数，生成的文件没有任何 profile 标记 |
| 保存预测 | `save_prediction()` (app.py:3548) | 生成的 .md 文件不写 `target_form` |
| 写入复盘 | `append_retro()` (app.py:3656) | 无 profile 感知 |
| 添加候选 | `append_candidate()` (app.py:3504) | 无 `source_platform` 字段 |

**无人值守风险**: codex goal 创建了一篇稿件后，后续 goal 无法判断这是口播稿还是文章稿。
会有 goal 用微信文章 rubric 去评估抖音口播，或者反过来，且整个过程没有任何校验阻拦。

**建议**: 阶段 2 之前必须先改造 `create_cheat_script` 和 `compose_script_from_candidates`，
让 `target_form` 在稿件创建时即写入（可选 YAML front matter 或旁路 json sidecar）。
否则阶段 2 "生成抖音口播/生成微信文章" 两个按钮调同一个接口，差别仅在前端 UI 文案，后端完全不知情。

#### 3. `content_form` 是全局单值，无法支撑双 profile 共存

`.cheat-state.json` 中 `"content_form": "opinion-video"` 是全局唯一值。
但方案要求同时维护 `douyin_speech` 和 `wechat_article` 两套标准。

受影响位置:
- `ai_score_script()` (app.py:2526): `"content_form": state.get("content_form") or "opinion-video"`
- `ai_revise_script_by_dimensions()` (app.py:2587): 同上
- `ai_prediction_draft()` (app.py:2851): 同上
- `compose_script_from_candidates()` (app.py:2786): 同上
- `ai_score_candidate()` (app.py:2640+): 同上

**无人值守风险**: 所有 AI prompt 的 `content_form` 字段只有 `opinion-video` 一个值。
微信文章打分时 LLM 收到的仍是 `opinion-video`，与 rubric text 可能矛盾，导致 LLM 输出不稳定。

**建议**: `content_form` 必须从全局状态字段变为 `target_form` 接口参数。
`.cheat-state.json` 中移除 `content_form` 单值，改为 `active_profiles: ["douyin_speech", "wechat_article"]`。

---

### P1 — 高优先级：无人值守场景下大概率出错

#### 4. AI 评分/修订/预测的 JSON schema 和修订规则写死 douyin 七维度

三处硬编码:

- `ai_score_script()` (app.py:2531): `required_json_schema` 写死 `{"ER": 0, "HP": 0, "QL": 0, "NA": 0, "AB": 0, "SR": 0, "SAT": 0}`
- `ai_revise_script_by_dimensions()` (app.py:2594-2604): `revision_rules` 每条对应一个 douyin 维度缩写
- `ai_prediction_draft()` (app.py:2864): bucket labels `底部|基础盘|命中|小爆|大爆` 是抖音体系

**无人值守风险**: 微信文章评分时 LLM 被要求按 ER/HP/QL 维度输出分数，而不是 Title Promise/Opening Ease/Readability 等。
LLM 可能输出不合规 JSON 导致 `coerce_scores()` 吞掉字段，或者乱填值。

**建议**: 阶段 3 的 `CONTENT_PROFILES` registry 必须包含 `prompt_schema` 段 ——
每个 profile 定义自己的 `required_json_schema`、`revision_rules`、`bucket_labels`。
三个 AI 函数改为从 registry 读取，而非硬编码。此改造必须在阶段 4 之前完成。

#### 5. 前端 `content_form` 状态与后端不同步时无校验

当前 `ContentLab.tsx` 和 `App.tsx` 都没有从后端拉取 profile 列表。
前端硬编码 `dimensions = ["ER", "HP", "QL", "NA", "AB", "SR", "SAT"]` (ContentLab.tsx:227)。
`App.tsx` 的 `Dimension` 类型定义也绑定这些 ID。

**无人值守风险**: 后端 profile registry 上线后，如果前端没同步更新，UI 显示的维度与后端实际使用的维度对不上。
codex goal 通过 UI 操作时可能选了"Title Promise"维度做修订，但发送给后端的仍是 ER/HP。

**建议**: 阶段 3 必须包含一个 `GET /api/cheat/profiles` 端点，返回活跃 profile 列表及其维度定义。
前端 `ContentLab.tsx` 改为从该端点动态加载维度数组，不再硬编码。
两端的 profile schema 必须同源（同一个 registry 定义）。

#### 6. `candidates.md` 文件格式不支持 `target_form` 派生状态

方案 §选题页 设计了母题-派生显示格式:
```text
已派生：
- 抖音口播稿 2 篇
- 微信文章 1 篇
```

但当前 `candidates.md` 只有 `category` 字段（douyin|wechat|markdown），没有 `derived_variants` 数组。
`append_candidate()` (app.py:3504) 不写 `source_platform` 或派生状态。
派生关系只能在调用方（前端或 codex goal）自行追踪。

**无人值守风险**: codex goal 想查看"某母题已派生多少篇"时，需要反向扫描所有 scripts 文件的 YAML front matter 找 `source_candidate_ids`。
这在 4500 行单文件后端中意味着需要新增解析逻辑，且每次扫描全量 scripts 目录，无人值守时性能不可靠。

**建议**: 两种方案二选一 ——
(a) 在 `candidates.md` 条目中追加 `derived` 引用（每次派生时更新，需要行级编辑 candidates.md）
(b) 引入 `data/derivations.json` 作为旁路索引，记录 `{candidate_id → [{target_form, script_path, created_at}]}`
方案 (b) 更安全，不涉及对 candidates.md 的行级编辑，且可原子写入。

#### 7. retrofit 复盘指标字段不包含微信文章指标

`append_retro()` (app.py:3681-3685) 的实绩字段:
```
播放/阅读：{views}
点赞：{likes}
评论：{comments}
收藏：{collects}
转发：{shares}
```

但方案 §微信文章 profile 定义的指标包括:
- 阅读, 点赞/在看, 分享, 收藏, 平均阅读时长, 关注转化

缺失字段: `finish_read_rate`, `avg_article_read_time`, `read_subscribe_user`。
`create_wechat_article_retro_sample()` (app.py:2278) 用了特殊的 8 字段格式，但这是历史样本专用路径。
普通微信文章发布后的 `append_retro` 流程用的是上面的 5 字段模板。

**无人值守风险**: codex goal 执行微信文章复盘时，如果通过通用 `append_retro` 路径（而非专用的 `create_wechat_article_retro_sample`），
会丢失平均阅读时长和关注转化数据。rubric 校准缺少关键反馈信号。

**建议**: `append_retro()` 改为接收 `actual` 自由字段字典（而非固定 5 字段）。
预测文件模板按 `target_form` 选择不同的实绩字段组。
历史样本创建和实时复盘使用同一字段模板。

---

### P2 — 中优先级：影响无人值守可维护性和可调试性

#### 8. 没有 per-profile 的校准状态隔离

`.cheat-state.json` 中 `calibration_samples`、`rubric_version`、`content_form` 均为单值。
方案 §阶段 6 说 "rubric bump 按 profile 分开" 但没有说存在哪里。

当前状态文件结构:
```json
{
  "rubric_version": "v0",
  "calibration_samples": 0,
  "content_form": "opinion-video",
  "consecutive_directional_errors": []
}
```

双 profile 后需要:
```json
{
  "profiles": {
    "douyin_speech": { "rubric_version": "v1", "calibration_samples": 3 },
    "wechat_article": { "rubric_version": "v0", "calibration_samples": 0 }
  }
}
```

**无人值守风险**: codex goal 读取 `rubric_version` 用于 AI prompt 时，两个 profile 共用同一个版本号。
当微信文章 rubric 升级到 v1 但抖音口播 rubric 仍在 v0 时，AI prompt 传错版本号。
同样，`consecutive_directional_errors` 混在一起无法判断是哪个 profile 的预测方向性错误。

**建议**: 在阶段 3 引入 `CONTENT_PROFILES` 的同时，改造 `.cheat-state.json` 为 per-profile 结构。
保留向后兼容读取：如果旧格式缺少 `profiles` key，将所有 profile 初始化为相同值。

#### 9. 目录拆分时机未定，路径依赖链断裂风险

方案 §阶段 7 把目录拆到 `scripts/douyin/`、`scripts/wechat/`、`predictions/douyin/`、`predictions/wechat/`，标记为"后续再考虑"。

但以下结构依赖 `scripts/` 和 `predictions/` 的扁平路径:
- `script_score_cache.json` key 是 `scripts/xxx.md` 的 relative_path
- 每个 prediction 的 `**Script Path**` front matter 字段指向 `scripts/xxx.md`
- `save_prediction()` (app.py:3553) 验证 `script_path` 必须在 `SCRIPTS_DIR` 内
- `delete_cheat_script()` (app.py:3486) 检查 linked predictions

**无人值守风险**: 如果目录迁移在 phase 7 执行，所有已存在的 score cache、prediction 引用、script_path 全部失效。
codex goal 会找不到对应的稿件/预测，或者更糟 —— 找到一个错误目录下的同名文件。

**建议**: 要么在阶段 1 就做目录拆分（一次性改完），要么永不拆分（通过 `target_form` front matter 做逻辑分区）。
如果选择拆分，必须编写迁移脚本并验证所有 prediction 的 `script_path` 引用更新正确。
个人建议选择"永不拆分 + YAML front matter 逻辑分区"——物理目录变更的成本远高于元数据变更。

#### 10. 微信文章 rubric 与现有 `rubric_notes.md` 的关系未定义

当前只有一个 `rubric_notes.md`（250 行，定义 ER/HP/QL/NA/AB/SR/SAT 七个维度）。
方案 §微信文章 profile 定义了 7 个完全不同的维度（Title Promise, Opening Ease, Readability 等）。

问题:
- 微信文章 rubric 写在哪里？新文件 `rubric_notes_wechat.md` 还是同一文件追加？
- `ai_score_script()` (app.py:2527) 发送 `read_text(RUBRIC_PATH)[:18000]` 给 LLM —— 如果同一文件包含两套 rubric，LLM 可能混淆
- `rubric bump` 操作（方案 §阶段 6）需要知道改哪个文件

**无人值守风险**: codex goal 执行"微信文章 rubric 校准"时，如果写入同一个 `rubric_notes.md`，
两个 profile 的 rubric 混在一起，后续 AI 打分时会同时看到两套维度定义，可能选错。

**建议**: 方案必须明确 per-profile rubric 文件路径。推荐 `rubric_notes_douyin_speech.md` 和 `rubric_notes_wechat_article.md`。
或者改用 `data/rubrics/` 目录。
`RUBRIC_PATH` 常量改为由 `target_form` 参数解析。

---

### P3 — 低优先级：影响长期可扩展性，不阻塞当前阶段

#### 11. 方案没有述及测试策略

7 个阶段、6 个 API 改造、4 个组件拆分，没有任何测试用例或验证方法。
对于无人值守自动执行场景，缺少 `target_form` 合规校验的自动化回归测试是危险的。

**建议**: 至少为 profile-aware 的 AI 调用路径编写集成测试契约:
- `target_form=douyin_speech` → 返回 ER/HP/QL/NA/AB/SR/SAT 维度
- `target_form=wechat_article` → 返回 title_promise/opening_ease/readability/... 维度
- 无 `target_form` → 400 错误
- 未知 `target_form` → 400 错误

#### 12. ContentLab 拆分为 7 个文件时缺少共享状态契约

方案 §前端调整点 列出 `TopicLab`, `DouyinLoopLab`, `WechatLoopLab` + 4 个 shared 组件。
但当前 ContentLab.tsx 的 `workbenchState` 是一个巨型对象（约 50 个字段，ContentLab.tsx:407-452），
大量派生值（composite, weakDimensions, candidatePool）通过 `useMemo` 计算。

**无人值守风险**: 拆分时如果状态契约不清，不同组件读写同一状态的不同分片，
会出现"A 组件改了 scores 但 B 组件的 composite 没有重新计算"这类 react 状态同步 bug。
codex goal 无法处理 UI 级别的 react 渲染不一致。

**建议**: 拆分前先定义共享状态类型和状态管理方案（React context vs zustand vs prop drilling）。
至少写出 `WorkbenchState` 接口和每个子组件的 props 契约，再动手拆。

#### 13. 导航方案没有 URL 路由，codex goal 无法直接定位页面

方案 §导航方案 定义了 6 个一级导航 tab。当前 `App.tsx` 用 `useState` 管理 `activeTab`，
无 URL hash 路由。codex goal 想"打开抖音闭环工作台"时，无法通过 URL 直达。

**建议**: 至少为每个 tab 添加 URL hash（如 `#douyin-loop`），让 codex goal 可以通过 `location.hash` 定位。
不需要引入 react-router，简单的 `window.location.hash` 读写 + `hashchange` 事件即可。

---

## 总结

### 方案整体评价

方案的设计方向（采集按来源，闭环按输出形态）是正确的。主要问题不在方向，而在**与现有实现的衔接**。

当前代码是一个快速迭代的 prototype（4500 行单文件后端，无路由框架，无数据库，无类型校验），
而方案描述的是一个成熟的、有严格边界的产品系统。从 prototype 到 system 的跳跃中，
需要大量"桥梁"代码 —— 而这些桥梁在方案中被概括为"新增字段"或"引入 registry"而忽略了具体落点。

### 对无人值守场景的核心建议

对 codex goal 自动执行而言，最致命的是**静默数据错位**（问题 1, 2, 3, 4）。
这些 bug 不会报错、不会崩溃，但会导致所有下游决策（打分→修订→预测→复盘→rubric校准）基于错误数据。
无人值守时没人发现，等到发现时可能已经污染了整个校准池。

**建议在阶段 1 之前增加一个"阶段 0"**:
1. 所有 AI 端点增加 `target_form` 参数（必填，严格校验）
2. Score cache key 改为复合 key
3. 全链路增加 `target_form` 写出逻辑
4. `.cheat-state.json` 增加 per-profile 结构

阶段 0 完成后，后续阶段 1-7 才能安全进行。
