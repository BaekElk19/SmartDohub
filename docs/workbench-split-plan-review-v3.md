# 工作台拆分方案评估 v3

评估日期: 2026-05-30

前两版评估中的 4+3+8 = 15 项问题已被方案 v3 吸收。本次评估聚焦剩余缝隙。

---

## 已解决（确认清单）

以下 v2 评估项已在方案 v3 中被明确处理，仅列一次确认：

- v2#1 维度迁移路径 → 新增 §维度迁移策略，LEGACY_DIMENSIONS，不自动映射分数
- v2#2 候选评分缺 target_form → 两个候选评分端点加入判断类接口列表
- v2#3 rubric_notes 不能复制 → 明确归档为 legacy，stage 0 从头编写新 rubric
- v2#4 script front matter 解析 → 新增 parse/strip/render 函数 + 4 个函数改造要求
- v2#5 cheat_dashboard 遗漏 → 新增 §Dashboard 数据契约
- v2#6 score_string 依赖旧维度 → 替换为 profile_score_string
- v2#7 错误格式不可解析 → 新增统一错误格式 + 6 个错误码
- v2#8 derivation 原子性 → 新增回滚策略
- v2#9 rubric_profile vs rubric_version 歧义 → 明确分开定义
- v2#10 benchmark 未分离 → per-profile benchmark 字段 + AI prompt 分流
- v2#11 rubric bump 无 API → 新增专用端点
- v2#12 parse_prediction 不返回 target_form → 新增提取逻辑 + 兼容映射
- v2#13 dimension 级配置缺失 → 每个 dimension 定义 min/max/weakness_threshold

---

## P0 — 阻断级

### 1. 打分缓存 key 设计与 `rubric_version` 不一致

方案 line 58 写:

> 打分缓存必须按 `script_path + target_form + rubric_version` 复合 key 存储。

但方案推荐的缓存结构 (lines 514-533) 是:

```json
{
  "douyin_speech": {
    "scripts/foo.md": {
      "rubric_version": "v0",
      "scores": {...}
    }
  }
}
```

`rubric_version` 是 entry 内部的 value 字段，不是 key 路径的一部分。
key 路径实际是 `target_form / script_path`，只有 2 层。

**无人值守风险**: rubric bump 后 (v0→v1)，state 里 `rubric_version` 变成 v1。
但 `cached_script_score()` 查询 `target_form/script_path` 时仍命中旧 entry（entry 内部标着 `rubric_version: v0`）。
codex goal 拿着 v1 rubric 做出的决策，用的是 v0 分数。没有报错，只是分数过时。

**修复**: 二选一:

- (a) cache key 真的用 3 层: `{target_form: {rubric_version: {script_path: entry}}}`。rubric bump 后旧 key 自然 miss，触发重新打分。
- (b) cache 保持 2 层 key，但 `cached_script_score()` 增加版本校验: entry 的 `rubric_version` 与当前 profile 的 `rubric_version` 不一致时视为 miss，返回 null 并建议重新打分。

推荐 (b) —— 更少嵌套，且保留了同一 rubric 版本下的缓存命中。

---

## P1 — 高优先级

### 2. `score_schema` 在 registry 中是占位符

方案 lines 121, 132: `"score_schema": {...}`。

这是 AI 打分时发送给 LLM 的 `required_json_schema`。当前在不同端点中硬编码:

| 端点 | 当前写死的 schema |
|---|---|
| `ai_score_script` (app.py:2531) | `{"scores": {"ER":0,...}, "reasons": {...}, "summary": "", "revision_notes": []}` |
| `ai_score_candidate` (app.py:2665) | 同上但缺少 script 特有字段 |
| `ai_prediction_draft` (app.py:2863) | 完全不同的 schema（bucket, probabilities, factors...） |
| `ai_revise_script` (app.py:2606) | 又另一种（title, target_dimensions, change_plan, revised_markdown...） |

**无人值守风险**: 如果 registry 只有一个 `score_schema` 字段，4 种操作会共用同一个 JSON 模板。
LLM 在 revision 操作时收到 scoring 的 schema，输出 JSON 结构与代码期望不匹配。
`coerce_profile_scores()` 把不符合维度的字段吞掉，返回空 scores。

**建议**: registry 中拆为:

```python
"prompts": {
    "score_script": {"system": "...", "required_json_schema": {...}},
    "score_candidate": {"system": "...", "required_json_schema": {...}},
    "prediction_draft": {"system": "...", "required_json_schema": {...}},
    "revise_by_dimensions": {"system": "...", "required_json_schema": {...}},
}
```

或者至少每个 profile 有独立的 schema 定义——但必须覆盖以上 4 种操作类型。

---

### 3. `profile_rubric_text()` 的版本过滤策略未定义

方案 line 584 提到 `profile_rubric_text(target_form)` 但没有定义行为。

Rubric bump 在文件末尾追加 `## v{N} bump` 段。
当 `rubric_version=v1` 时，LLM 收到的 rubric 文本包含 v0 + v1 两个版本的内容。
LLM 可能参照已被替代的 v0 评分标准而不是当前的 v1 标准。

**无人值守风险**: rubric bump 后，codex goal 调用 AI 打分。LLM 同时看到:

```markdown
## v0 (2026-05-21)
- hook 0-5: 3 秒内出现冲突即给 4 分

## v1 bump (2026-06-15)
- hook 0-5: 3 秒内出现冲突且同时建立情感代价才给 4 分
```

LLM 无法判断以哪个为准，可能随机选一个，导致同 profile 同版本下不同次打分结果不一致。

**建议**: 明确 `profile_rubric_text(target_form, rubric_version=None)` 的行为:
- `rubric_version=None` → 返回最新版本段（default）
- `rubric_version="v0"` → 只返回 v0 段
- 实现上: 用 `## v{N}` 标记分段的 regex 切割，取最后一个匹配段
- 或在 rubric 文件顶部加 `current_version: v1` 元数据行，AI prompt 加 "当前生效的 rubric 版本是 v1，请只参考标记为 v1 的评分标准"

---

### 4. `revision_rules` 在 registry 中是占位符

方案 lines 122, 133: `"revision_rules": [...]`。

当前 `ai_revise_script_by_dimensions()` 的 revision_rules (app.py:2594-2604) 是 8 条 douyin 专用的规则:
- "如果 HP 低，强化标题和前 300 字钩子"
- "如果 ER 低，补具体情境、情绪代价"
- "如果 QL 低，加入可传播但不油腻的凝练句"
- ...（每条针对一个旧维度缩写）

微信文章的 revision_rules 完全不同，例如:
- "如果 title_promise 低，重新拟定标题，给出明确阅读承诺"
- "如果 readability 低，拆分长段落，缩短句子，增加小标题"
- "如果 evidence 低，补充数据来源、实验、引用或案例"

**无人值守风险**: 如果 `revision_rules: [...]` 在 registry 中没有具体内容，
codex goal 进行微信文章修订时，AI 收不到任何微信专用修订指引。LLM 自行发挥，
修订结果可能偏离微信文章质量标准。

**建议**: 阶段 0 中为两个 profile 各定义完整的 `revision_rules` 列表，每一条明确对应一个维度 ID。
格式:

```python
"revision_rules": [
    {"dimension": "hook", "rule": "强化前 3 秒，让冲突或悬念在第一句出现。"},
    {"dimension": "oral_flow", "rule": "把书面句式改成口语短句，朗读检查卡顿点。"},
    ...
]
```

---

### 5. `ai_revise_script_by_dimensions()` 的弱项 fallback 逻辑未列入改造

方案 line 228-232 列出 4 个需要替换的全局维度函数，但遗漏了 `ai_revise_script_by_dimensions()` (app.py:2553)。

这个函数内部 4 处引用 `CHEAT_DIMENSIONS`:

| 行号 | 代码 | 作用 |
|---|---|---|
| 2563 | `if dim in CHEAT_DIMENSIONS` | 校验用户传入的 target_dimensions |
| 2566 | `for dim in CHEAT_DIMENSIONS if int(scores.get(dim, 0) or 0) <= 3` | fallback: 选所有分数≤3的维度 |
| 2568 | `sorted(CHEAT_DIMENSIONS, key=lambda dim: ...)[:2]` | 最终 fallback: 选最低分的 2 个维度 |
| 2630 | `if str(dim).upper() in CHEAT_DIMENSIONS` | 校验 LLM 返回的 target_dimensions |

所有这些必须改为从 `target_form` 的 profile 读取维度列表，并使用 per-dimension 的 `weakness_threshold` 代替硬编码的 `<= 3`。

**建议**: 方案 line 228-232 增加一条: `ai_revise_script_by_dimensions()` 的 target_dimensions 校验/fallback 从 profile registry 读取。

---

### 6. `DIMENSION_LABELS` 被 5 个 AI 函数发送到 LLM，且未列入改造清单

方案没有提到 `DIMENSION_LABELS`（app.py:66-74）。它被以下 5 处引用:

| 行号 | 函数 | 发送字段 |
|---|---|---|
| 2524 | `ai_score_script` | `"dimensions": DIMENSION_LABELS` |
| 2588 | `ai_revise_script_by_dimensions` | 同上 |
| 2651 | `ai_score_candidate` | 同上 |
| 2787 | `compose_script_from_candidates` | 同上 |
| 2846 | `ai_prediction_draft` | 同上 |

这 5 个 AI prompt 都向 LLM 发送了 `{ER: "情感共鸣", HP: "钩子强度", ...}` 这个旧标签映射。

双 profile 后，微信文章评分时 LLM 收到的维度标签是 `ER=情感共鸣` 而不是 `title_promise=标题承诺度`，
维度名对不上 schema 要求，LLM 要么混淆要么自行翻译。

**建议**: 方案后端调整点增加: `DIMENSION_LABELS` 降级为 legacy reference。所有 AI prompt 的 `"dimensions"` 字段改为从 `profile_dimensions(target_form)` 构建的 `{id: label}` 映射。

---

### 7. `compose_script_from_candidates()` 的 prompt 写死 douyin 维度

方案说阶段 5 处理 "选题生成按 target_form 输出不同结构"，但没有给出具体转换方式。

当前 `compose_script_from_candidates()` (app.py:2774-2809) 的 prompt 包含:

```python
"writing_requirements": [
    ...
    "显式兼顾 ER、HP、QL、NA、AB、SR、SAT 七个维度，至少给出清晰开头钩子、主体推进和收束。",
    ...
]
```

这是写死在代码里的 douyin 维度列表。方案没有在 profile registry 中定义 per-profile 的 compose writing requirements。

**无人值守风险**: 选题页点"生成微信文章"，LLM 收到的 prompt 仍然要求"兼顾 ER、HP、QL、NA、AB、SR、SAT"。
生成的微信文章按抖音口播标准优化，不符合微信文章的结构/证据/可读性要求。

**建议**: profile registry 增加 `compose_requirements` 字段:

```python
"compose_requirements": [
    "成稿必须是全新原创表达...",
    "显式兼顾 {dimension_list} 七个维度...",  # 运行时插值
]
```

`compose_script_from_candidates()` 从 profile 读取并渲染 writing_requirements。

---

### 8. 每个阶段缺少明确的验收标准（gate criteria）

方案 8 个阶段全部是任务清单（"做什么"），没有一个阶段定义验收标准（"做完的判定条件"）。

以阶段 0 为例，它列出 14 项任务但没有回答:

- 怎样算 `CONTENT_PROFILES` registry 已正确新增？——两个 profile 都存在？维度字段完整？`GET /api/cheat/profiles` 返回 200？
- 怎样算 "所有判断类接口增加必填 `target_form`"？——共 8 个接口，每个都测过缺少/未知/正确三种情况？
- 怎样算 "script front matter 解析函数正确"？——旧稿无 front matter 不崩溃？新稿 front matter 能往返（render → parse → 字段一致）？
- 怎样算 "旧 score cache 迁移完成"？——旧 flat key 消失？新 per-profile 结构正确？legacy 标记存在？

**无人值守风险**: codex goal 执行阶段 0 时，完成 12/14 项即认为自己 "完成了阶段 0"。
阶段 1 开始拆分导航，阶段 3 开始动态评分面板。到阶段 5 时发现 AI 打分仍然在用旧维度——因为阶段 0 的第 13 项 `DIMENSION_LABELS` 替换被跳过了。
但此时阶段 1-4 的 UI 代码已经写在新假设上，回退成本远高于当初逐项验证。

更隐蔽的风险是阶段间依赖: 阶段 2 "选题页独立" 依赖阶段 0 的 `derivations.json` 原子写入。
如果阶段 0 的 derivation 回滚逻辑有 bug，阶段 2 的 "生成抖音口播" 按钮会静默产生孤儿 script。
没有阶段 0 的 gate check，这个 bug 要到阶段 7 "兼容和清理" 才发现。

**建议**: 每个阶段增加 `## 阶段 N 验收标准` 小节，只列可机器验证的条件。格式:

```markdown
### 阶段 0 验收标准

以下全部通过才算阶段 0 完成:

- [ ] `GET /api/cheat/profiles` 返回 200，body 包含 `douyin_speech` 和 `wechat_article`，每个 profile 的 dimensions 至少有 7 个条目
- [ ] `POST /api/cheat/ai-score` 缺少 `target_form` 时返回 400 + `MISSING_TARGET_FORM`
- [ ] `POST /api/cheat/ai-score` 传 `target_form=unknown` 时返回 400 + `UNKNOWN_TARGET_FORM`
- [ ] 同一 script 先后用 `douyin_speech` 和 `wechat_article` 打分，两个分数都出现在 `script_score_cache.json` 各自分区且互不覆盖
- [ ] 旧 flat cache 迁移后标记 `legacy_dimensions: true`
- [ ] `create_cheat_script({target_form: "douyin_speech", ...})` 创建的 .md 文件 front matter 可被 `parse_script_front_matter()` 正确提取
- [ ] 旧稿（无 front matter）通过 `get_script_payload()` 读取不报错，`target_form` 默认 `douyin_speech`
- [ ] `cheat_dashboard()` 返回 `metrics.profiles.douyin_speech` 和 `metrics.profiles.wechat_article`
- [ ] `POST /api/cheat/candidates/compose-script` + derivation 写入成功，`derivations.json` 有对应记录
- [ ] derivation 写入模拟失败时，已创建的 script 文件被回滚删除
- [ ] `append_retro({target_form: "wechat_article", actual: {...}})` 写入的复盘包含 `avg_article_read_time` 字段
- [ ] 旧 prediction 文件通过 `parse_prediction()` 能正确推断 `target_form`
```

对于 codex goal 无人值守场景，这些 checkbox 可以直接转换为 goal 的验证步骤: "调用 endpoint X，断言 response 包含 Y"。

---

## P2 — 中优先级

### 9. `rubrics/` 路径解析基准未定义

方案 line 110: `"rubric_file": "rubrics/douyin_speech.md"`——这是一个相对路径。

当时的 `RUBRIC_PATH = ROOT / "rubric_notes.md"` 会解析到父仓库根目录。

新 rubric 路径在 `rubrics/` 下，但相对于哪个目录？

- `ROOT / "SmartDohub/data/rubrics/douyin_speech.md"`（父仓库下的 SmartDohub/data/rubrics/）?
- `DATA_ROOT / "rubrics/douyin_speech.md"` (SmartDohub/data/rubrics/)?
- `APP_ROOT / "data/rubrics/douyin_speech.md"`?

方案 line 322-326 写的路径是 `SmartDohub/data/rubrics/douyin_speech.md`，这是相对于 ROOT 的路径。

**建议**: 新增常量 `RUBRICS_DIR = DATA_ROOT / "rubrics"`，`profile_rubric_text()` 读取 `RUBRICS_DIR / profile["rubric_file"]`。方案中显式写出这个路径解析逻辑。

---

### 10. rubric bump 的校准样本门槛未定义

方案 line 624: "校验对应 profile 的校准样本数达到门槛；不满足时返回 409 + `RUBRIC_BUMP_NOT_READY`"。

但门槛数值没有定义。是 5？10？20？

**无人值守风险**: codex goal 执行 rubric bump 时，如果门槛是隐式的（没有在 code 或 config 中显式定义），
goal 无法判断 "现在能不能 bump"。如果 goal 反复尝试 bump 被 409 拒绝，它需要知道门槛值才能判断 "还差几个样本"。

**建议**: 门槛值在 profile registry 或 `.cheat-state.json` per-profile 中显式定义:

```python
# 在 CONTENT_PROFILES 中
"bump_min_calibration_samples": 10
```

`GET /api/cheat/profiles` 返回这个值，让 codex goal 知道 "还差 N 个样本才能 rubric bump"。

---

### 11. `RUBRIC_PATH` 常量替换策略不完整

方案 line 58 定义了 `RUBRIC_PATH` 但 7 处引用 (app.py:2527, 2592, 2654, 2788, 2858, 3343) 都没有在方案中被逐一点名替换。

虽然方案说了 AI 端点从 profile registry 读取 `rubric_file`，但 `cheat_dashboard()` (line 3343: `"rubric_text": read_text(RUBRIC_PATH)`) 仍在返回旧文件内容作为全局字段。

**建议**: `cheat_dashboard()` 不再返回全局 `rubric_text`。改为按需读取（前端通过 `GET /api/cheat/profiles/<target_form>/rubric` 单独获取），或在 dashboard 中返回 per-profile rubric 文本。

---

### 12. 迁移策略没有定义一次性脚本 vs 运行时懒迁移

方案涉及大量迁移:
- 旧 score cache → per-profile 结构 + legacy 标记
- 旧 prediction 文件 → target_form 推断（Platform 字段映射）
- 旧 script 文件 → 无改动，但 list/get 时默认 douyin_speech
- 旧 `.cheat-state.json` → per-profile 结构

方案没有指定这些是 **一次性迁移脚本** 还是 **运行时懒迁移**。

**无人值守风险**: 如果采用懒迁移，每次 `list_cheat_predictions()` 调用都要扫描旧文件推断 target_form。
对于 codex goal 频繁调用的 dashboard 端点，这是重复的解析开销。而且懒迁移下的边界情况（如旧文件被并发修改）更复杂。

**建议**: 阶段 0 包含一个 `migrate.py` 脚本（或 `POST /api/cheat/migrate` 端点），一次性地:
1. 转换 `.cheat-state.json` 为 per-profile 结构
2. 转换 `script_score_cache.json` 为 per-profile 复合 key
3. 为所有 prediction 文件追加 `target_form` / `platform` / `rubric_profile` / `rubric_version` 字段
4. 输出迁移报告: 哪些文件被迁移、哪些需要人工审核

运行时函数（如 `list_cheat_predictions()`）只处理"文件缺少 target_form"的异常情况（打印 warning + 默认 douyin_speech），不做懒迁移。

---

### 13. `revision_actions` 和 UI 按钮标签的对应关系未定义

方案 §抖音口播 profile 列出 5 个修订动作（强化前3秒、改顺口、加节奏点、压缩到60秒、增强可拍性），
方案 §微信文章 profile 列出 5 个（降低阅读阻力、重排结构、补证据链、优化标题导语、削弱口播腔）。

但方案 registry (lines 122-123) 用 `"revision_actions": [...]` 占位，没有给出每个 action 的结构。

这些 action 在 UI 中作为按钮显示，在 AI revision prompt 中作为可选的修订方向。
每个 action 需要关联到具体维度:

```python
"revision_actions": [
    {"label": "强化前 3 秒", "targets": ["hook"], "description": "改写开头..."},
    {"label": "改顺口", "targets": ["oral_flow"], "description": "..."},
]
```

**建议**: 两个 profile 的 `revision_actions` 在阶段 0 的 registry 中显式写成结构化列表，而不是留在 prose 中。

---

## 总结

### 版本演进

| 版本 | P0 | P1 | P2 | 趋势 |
|---|---|---|---|---|
| v1 plan | 4 | 3 | 6 | 方向正确，与实现脱节 |
| v2 plan | 3 | 5 | 5 | 吸收了结构性问题，新概念引入产生新缝隙 |
| v3 plan | 1 | 7 | 5 | 几乎完整，缺每阶段验收标准和 registry 字段具体化 |

### 当前核心问题

方案 v3 的结构性设计已经正确。剩余问题分两类:

**A. 每阶段缺少 gate check (P1#8)**: 8 个阶段只有任务清单没有验收标准。
对于无人值守 codex goal，这意味着无法自检 "本阶段是否真正完成"。
阶段 0 的 14 项任务中漏掉一项不会在当期暴露，到阶段 5 才发现时 1-4 的 UI 已建在错误假设上。

**B. Profile registry 字段仍是占位符**: 以下字段在 registry 中为 `{...}` 或 `[...]`，阶段 0 必须填为具体值:

- `score_schema` → 按 4 种操作类型拆分 (P1#2)
- `revision_rules` → 两个 profile 各 7 条具体规则 (P1#4)
- `revision_actions` → 结构化列表，关联到维度 (P2#13)
- `compose_requirements` → 新增字段 (P1#7)
- `bump_min_calibration_samples` → 显式阈值 (P2#10)
- `rubrics/` 路径解析基准 → 常量定义 (P2#9)

以及一个数据正确性 bug:

- cache key 与 rubric_version 不一致 → 选择方案 (a) 或 (b) (P0#1)

如果阶段 0 只把 registry 写成占位符 + 没有 gate check 就进入阶段 1，codex goal 在实际调用 AI 打分/修订/预测时，会因为 registry 缺少具体 prompt schema 而回退到旧硬编码逻辑，所有 profile 分流在 AI 调用层面失效。
