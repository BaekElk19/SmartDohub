# 工作台拆分方案评估 v4

评估日期: 2026-05-30

前三版评估中 v1(13项) + v2(13项) + v3(13项) 的问题已基本被方案 v4 吸收。
本次评估聚焦仅剩的缝隙。

---

## 已解决（确认清单）

方案 v4 新增了以下关键修复，不再重复评价：

- P0 cache key vs rubric_version 矛盾 → 改为 2 层 key + 读取时版本校验 + 不一致视为 miss (line 58-60, 630)
- P1 score_schema 占位符 → registry 拆为 `prompts.<4种操作>.required_json_schema` (line 122-127, 160-164)
- P1 rubric 版本过滤 → `profile_rubric_text()` 定义版本段过滤行为 (line 396-403)
- P1 revision_rules 占位符 → 两个 profile 各 7 条具体规则 (line 128-136, 165-172)
- P1 ai_revise 遗漏 → 明确列入改造 (line 193, 708)
- P1 DIMENSION_LABELS 遗漏 → 降级为 legacy reference (line 678, 879)
- P1 compose_requirements 缺失 → 两个 profile 各 4 条 (line 144-149, 181-186)
- P1 每阶段缺验收标准 → 8 个阶段全部有 gate criteria (line 892-1014)
- P2 rubrics/ 路径 → `RUBRICS_DIR = DATA_ROOT / "rubrics"` (line 376-378)
- P2 bump 门槛 → `bump_min_calibration_samples: 10` + detail 返回 required/current/remaining (line 111, 157, 732)
- P2 RUBRIC_PATH 全局引用 → dashboard 改为 per-profile rubric 端点 (line 405-411)
- P2 迁移策略 → 一次性 `tools/migrate_content_profiles.py` + 运行时兜底 (line 461-476)
- P2 revision_actions 占位符 → 两个 profile 各 5 个结构化 action (line 137-143, 174-180)

---

## P0 — 阻断级

### 1. `derivations.json` 无并发保护，多 codex goal 并行写入会丢失记录

方案 line 504-508 定义了 derivation 写入的原子性策略：先创建 script，再写 derivations.json，失败则回滚删除 script。

但 derivations.json 的写入是 read-modify-write 周期: 读取整个 JSON → 修改 → 写回。
两个 codex goal 并行执行 compose-script 时:

```
goal-A: 读取 derivations.json (version 1)
goal-B: 读取 derivations.json (version 1)
goal-A: 追加 candidate_a → script_x，写回 (version 2)
goal-B: 追加 candidate_b → script_y，写回 (version 2)  ← goal-A 的记录被覆盖消失
```

结果: script_x 和 script_y 都创建成功，但 derivations.json 只记录了一个。被覆盖的派生在选题页不可见。

**无人值守风险**: 这不是偶发 bug。plan 设计意图是 codex goal 批量处理选题派生，
并行执行是预期行为。两个 goal 同时在选题页各点一次"生成抖音口播"就会触发。
丢失的 derivation 记录导致选题页显示的派生数少于实际，goal 可能重复生成。

**建议**: 三选一:

- (a) derivations.json 写入使用文件锁 (`fcntl.lockf` / `msvcrt.locking`)，保证 read-modify-write 原子性。
- (b) 不用单文件 JSON，改为 `data/derivations/{candidate_id}.json` 每候选一个文件。追加派生只需写单个小文件，天然避免冲突。
- (c) compose-script 接口内对 derivations.json 操作加线程锁（适合单进程 server）。

推荐 (b) — 最简单，最不容易出错，且支持未来扩展（每个 candidate 的派生历史独立管理）。

---

## P1 — 高优先级

### 2. `bucket_labels` 和 `retro_fields` 仍是 `[...]` 占位符

方案 line 150-151 (douyin) 和 line 187-188 (wechat): `"bucket_labels": [...]`, `"retro_fields": [...]`。

这不是文档省略 —— 方案 line 195 明确要求 "阶段 0 结束时...都必须有可执行值"。
但这两个字段在 registry 中仍然是空数组占位符。

`bucket_labels` 决定 AI 预测的输出格式。当前 `ai_prediction_draft()` (app.py:2864) 硬编码:
```
"bucket": "底部|基础盘|命中|小爆|大爆"
```

`retro_fields` 决定 `append_retro()` 渲染哪些实绩字段。当前 (app.py:3681-3685) 硬编码 5 个字段。

**无人值守风险**: codex goal 实现阶段 0 时，看到 registry 中 `bucket_labels: []` 和 `retro_fields: []`。
如果 goal 照抄空数组，AI 预测 prompt 缺少 bucket 选项，LLM 自行发明 bucket 名称；
retro 写入无字段模板，`append_retro()` 回退到旧 5 字段，微信文章丢失 `avg_article_read_time` 和 `read_subscribe_user`。

**建议**: 在 registry 中填入具体值:

```python
# douyin_speech
"bucket_labels": ["底部", "基础盘", "命中", "小爆", "大爆"],
"retro_fields": [
    {"id": "views", "label": "播放"},
    {"id": "likes", "label": "点赞"},
    {"id": "comments", "label": "评论"},
    {"id": "collects", "label": "收藏"},
    {"id": "shares", "label": "转发"},
    {"id": "completion_rate", "label": "完播率"},
],

# wechat_article
"bucket_labels": ["底部", "基础盘", "命中", "小爆", "大爆"],
"retro_fields": [
    {"id": "views", "label": "阅读"},
    {"id": "likes", "label": "点赞/在看"},
    {"id": "shares", "label": "分享"},
    {"id": "collects", "label": "收藏"},
    {"id": "avg_article_read_time", "label": "平均阅读时长"},
    {"id": "read_subscribe_user", "label": "关注转化"},
    {"id": "finish_read_rate", "label": "读完率"},
],
```

---

### 3. 微信文章 `dimensions` 在 registry 中是 `{...}`

方案 line 158: `"dimensions": {...}`。

抖音口播的 7 个维度已在 registry 中完整展开 (line 112-120)。
微信文章的 7 个维度只在 prose 中 (line 338-348) 定义，registry 代码块中仍是占位符。

虽然 line 195 要求 "不得保留运行时占位符"，但没有显式要求 dimensions 也必须在 registry 中展开。

**无人值守风险**: codex goal 读取 registry 构建维度校验逻辑时，`profile_dimensions("wechat_article")` 返回空 dict。
后续所有评分、修订、预测的维度校验全部跳过，微信文章闭环在没有维度约束的情况下运行。

**建议**: 两种方式:
- (a) 在 registry 中把微信 7 个维度展开（仿照 douyin 格式）
- (b) 在 gate criteria 中增加一项: `每个 profile 的 dimensions 非空且至少 7 个条目`（阶段 0 验收第 1 项已隐含，但可以更显式）

方案已经在线 896 有 "每个 profile 至少 7 个 dimension，且每个 dimension 有 `min/max/weakness_threshold`"。
所以这实际上是文档一致性问题 —— prose 和 registry 代码块不一致。不管选 (a) 还是 (b)，都建议在 registry 代码块中把微信 dimensions 写全以避免 codex goal 实现时误解。

---

### 4. `prompts.*.system` 和 `prompts.*.required_json_schema` 是 `"..."` 和 `{...}`

方案 line 122-127: `"score_script": {"system": "...", "required_json_schema": {...}}`。

两个 profile × 4 种操作 = 8 组 system prompt + 8 组 JSON schema。
Plan 承认这些必须可执行 (line 195)，但没有给任何一组具体值。

**无人值守风险**: codex goal 实现阶段 0 时，看到 `"system": "..."` 需要自行编写 8 段 system prompt。
如果 goal 写的 prompt 质量差（例如 score_script prompt 没有强调 "blind scoring"），
打分质量下降。更严重的是 `required_json_schema` —— 如果写错了维度 ID 名，
LLM 返回的 JSON 字段与 profile dimensions 不匹配，被 `coerce_profile_scores()` 吞掉。

**建议**: 这不是要求 plan 文档包含全部 8 段的完整文本（那会很长），但 plan 至少应包含:
- 每个 operation 的 system prompt 模板（一段即可，标注 `<PROFILE_DIMENSIONS>` 等插值点）
- 每个 operation 的 `required_json_schema` 关键约束（维度名必须来自 profile dimensions，格式必须可被 `coerce_profile_scores` 解析）

或者更实际的方案: prompts 从独立文件加载，不在 Python 代码中硬编码:

```python
"prompts": {
    "score_script": "prompts/douyin_speech/score_script.json",
    ...
}
```

文件内容包含 system 和 schema，registry 只存路径。codex goal 可以逐文件验证而非在一个大结构体中找。

---

### 5. 迁移脚本 "可安全改写" 的判定标准未定义

方案 line 473: "为可安全改写的 prediction 文件追加 `target_form`、`platform`、`rubric_profile`、`rubric_version` 字段。"

什么条件构成 "可安全改写"？

- 文件没有被外部编辑器打开？
- 文件编码是 UTF-8？
- 文件结构符合预期模板（有 `**Script Path**` 字段）？
- 文件不含非标准 front matter？

对于一次性迁移脚本，即使判断失误也只是损坏一个文件。但对于无人值守场景，
如果迁移脚本静默跳过了某些文件（认为 "不可安全改写"），这些文件的 target_form 推断
就落到运行时兜底 —— 而运行时兜底可能和行为不一致。

**建议**: 定义明确的可改写条件，至少包含:
- 文件编码为 UTF-8 或 UTF-8-BOM
- 文件包含 `**Script Path**:` 或 `**Wechat Article ID**:` 标记
- 文件不含已有的 `target_form` 字段（避免重复追加）
- 改写失败时保留原文件并记录到迁移报告 "需人工处理" 列表

不可安全改写的文件保留原样，由运行时 `parse_prediction()` 的兼容逻辑处理。

---

### 6. `list_cheat_scripts()` 的 `legacy_inferred` 字段未在响应契约中定义

方案 line 476 定义运行时兜底: "在响应中标记 `legacy_inferred: true`"。line 906 gate criteria 验证 `get_script_payload()` 返回该字段。

但 `list_cheat_scripts()` 的响应契约（改自 app.py:3249）没有相应定义。
`get_cheat_script_detail()` (app.py:3271) 也没有。

**无人值守风险**: 闭环工作台过滤稿件时调用 `list_cheat_scripts()`，返回的列表中:
- 新稿有 `target_form: "douyin_speech"`
- 旧稿可能有 `target_form: "douyin_speech"` 且 `legacy_inferred: true`

如果列表项缺少 `legacy_inferred` 字段，UI 或 codex goal 无法区分 "确定的 douyin_speech" 和 "推断的 douyin_speech"。
旧稿可能在微信闭环工作台中被当作口播稿处理（因为无法知道它被错误推断）。

**建议**: `list_cheat_scripts()` 和 `get_cheat_script_detail()` 的返回值类型定义中增加 `target_form` 和 `legacy_inferred` 字段。
Gate criteria 中为此增加一项。

---

## P2 — 中优先级

### 7. 微信文章 cold-start 无 benchmark 锚定策略

方案 line 453 定义: "微信文章无 benchmark 时，prompt 明确写入'暂无微信文章 benchmark 数据'"。

但这只告诉 LLM "没有参考数据"，不告诉它 "该怎么做"。

抖音口播有 benchmark（小天fotos，3 个样本），LLM 可以通过对比 benchmark 的分数和实际播放来校准预测。
微信文章从零开始时，LLM 没有任何锚点，可能:
- 过度依赖 rubric 分数做预测（rubric high → 预测大爆）
- 使用训练数据中的微信公众号平均值（可能严重偏离这个具体账号）

**建议**: 微信文章 cold-start prompt 增加一个冷启动锚定策略，例如:
- "你是第一次为这个公众号做预测。预测可以偏向保守，probabilities 分布应靠近基础盘和底部。"
- 或在 state 中记录 `cold_start_strategy: "conservative"` 传给 prompt。

---

### 8. 旧稿 front matter 写入时机未定义

方案 line 559: "旧稿无 target_form 时默认 douyin_speech，但 UI 允许手动改。"

"手动改" 后是否写回 front matter？如果写回，文件被修改，hash 变化 —— 所有引用该 script 的 prediction 的 `script_hash` 不再匹配。
如果不写回，每次读取都要做推断，且 UI 的修改只在内存中，刷新后丢失。

**建议**: 手动修改后写回 front matter 到文件。`get_script_payload()` 的 hash 计算基于**剥离 front matter 后的正文**，保证 front matter 修改不改变 script hash。
方案 line 549 的 `strip_script_front_matter()` 已经隐含这个方向，但需要显式确认 hash 计算范围。

---

### 9. `rubric_bump` 成功后的 cache 清理未定义

方案 line 630: "rubric bump 后继续使用旧版本缓存 → 视为 miss"。
当 rubric 从 v0 bump 到 v1 后，所有 v0 缓存自然过期，下次 `cached_script_score()` 返回 null。

但 plan 没有说明旧缓存 entry 是否清理。如果一直不清理，`script_score_cache.json` 会堆积每个历史版本的缓存。

**建议**: `cached_script_score()` 在返回 miss 的同时，可选地删除过期 entry（或标记 `expired: true`）。
或在 rubric bump 端点中遍历当前 profile 的所有 cache entry，标记 `rubric_version` 不是最新的为 `expired`。

---

### 10. 双 profile 下 `rubric_version` 递增独立性的边界情况

方案 line 98-103: `rubric_profile` 稳定不变，`rubric_version` 随 bump 递进。
State 中每个 profile 独立存储版本号。

但如果两个 profile 的初版 rubric 都是从零开始（都叫 v0），而 douyin 的 v0 是从旧 `rubric_notes.md` 迁移概念过来的，
微信的 v0 是全新编写的 —— 两个 v0 的成熟度完全不同。douyin v0 可能已经有 3 个 benchmark 样本作为基线，
微信 v0 没有任何校准数据。

**建议**: 在 state 中通过 `calibration_samples` 区分成熟度即可，版本号不需要反映这一点。
但如果未来需要对比 "douyin 的 v1 和 wechat 的 v1 谁的校准样本更多"，
`GET /api/cheat/profiles` 已经返回了 `bump_min_calibration_samples` 和 per-profile metrics，
足够做判断。这个不是问题，只是提醒。

---

## 总结

### 版本演进

| 版本 | P0 | P1 | P2 | 核心问题 |
|---|---|---|---|---|
| v1 plan | 4 | 3 | 6 | 方向正确，与实现脱节 |
| v2 plan | 3 | 5 | 5 | 结构性问题吸收，新概念引入新缝隙 |
| v3 plan | 1 | 7 | 5 | registry 占位符 + 缺 per-phase gate check |
| v4 plan | 1 | 5 | 4 | 并发安全 + registry 最后几个占位符 |

### 方案成熟度

方案 v4 已达到可执行状态。剩余 10 项中:

- **P0#1 (derivations 并发)**: 唯一可能在无人值守中产生数据丢失的 bug。fix 成本低（方案 b: 拆为 per-candidate 文件）。
- **P1#2-6**: registry 最后几个占位符 (`bucket_labels`, `retro_fields`, wechat `dimensions`, `prompts` 内容) 和响应契约细节。这些不会导致数据丢失，但会导致 codex goal 在实现阶段 0 时需要自行填补空缺，填补质量决定后续闭环质量。
- **P2#7-10**: 边界情况和完善性建议。

### 与 v3 的对比

v3 的最大问题（缺每阶段 gate check、registry 字段占位符）已被方案 v4 系统性解决。
8 个阶段全部有可机器验证的 checkbox 验收标准，这为 codex goal 无人值守执行提供了关键的进度自检能力。

v4 剩余问题的特征: 不再有 "计划说 A 但结构示例是 B" 这类自我矛盾，
而是 "结构已正确定义，但有些叶子节点还没填值"。
