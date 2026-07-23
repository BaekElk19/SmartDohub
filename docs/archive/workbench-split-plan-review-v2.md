# 工作台拆分方案评估 v2

评估日期: 2026-05-30
上一版评估中 4 个 P0 阻断项和大部分 P1/P2 项已被方案吸收。本次评估聚焦修订版方案中仍然存在的缝隙。

---

## 先确认：方案已解决的关键问题

方案 v2 新增了以下正确决策，不再重复评价:

- 阶段 0 设为硬前置（数据底座优先于 UI 拆分）
- Score cache 改为 `{target_form: {script_path: entry}}` 复合 key + 迁移策略
- `.cheat-state.json` per-profile 结构 + 向后兼容读取
- `GET /api/cheat/profiles` 动态维度加载
- `target_form` 硬校验（缺少=400，未知=400）
- 不做物理目录迁移
- `derivations.json` 旁路索引代替 markdown 行级编辑
- per-profile rubric 文件分离
- URL hash 支持
- 测试策略（8 条契约）

---

## P0 — 阻断级：不解决则无人值守执行必定出错

### 1. 维度 ID 从旧缩写到新全名的迁移路径完全缺失

方案 §抖音口播 profile (lines 161-169) 定义了全新的维度 ID:

```text
旧: ER    HP    QL    NA    AB    SR    SAT
新: hook  oral_flow  retention_beats  emotional_charge  social_naming  quotability  shootability
```

这不是改名，这是两套完全不同的概念框架。AB（受众广度）和 SAT（讽刺深度）在新框架中消失；oral_flow、retention_beats、shootability 是全新维度。

但以下地方全部硬编码旧 ID，且方案没有给出任何改造说明:

| 位置 | 当前行为 | 问题 |
|---|---|---|
| `CHEAT_DIMENSIONS` (app.py:65) | `["ER","HP","QL","NA","AB","SR","SAT"]` | 全局常量，被 10+ 函数引用 |
| `DIMENSION_LABELS` (app.py:66-74) | 旧中文标签映射 | 废弃 |
| `composite_from_scores()` (app.py:660) | `for dim in CHEAT_DIMENSIONS` 硬遍历 | 新增 profile 后必须按 profile 维度遍历 |
| `score_string()` (app.py:668) | `f"{dim}={int(...)}"` 格式化为 `ER=3 HP=4...` | 预测文件正文里的分数字符串用旧格式 |
| `coerce_scores()` (app.py:672) | `for dim in CHEAT_DIMENSIONS` 硬遍历 | 校验边界用的不是 profile 维度 |
| `parse_dimension_scores()` (app.py:2926) | `r"\b([A-Z]{2,3})\s*=\s*([0-5])\b"` 正则只匹大写 2-3 字母 | 无法解析 `hook=3 oral_flow=4` |
| `ai_score_script()` (app.py:2531) | `required_json_schema` 写死旧 ID | LLM 返回旧维度 ID |
| `ai_revise_script_by_dimensions()` (app.py:2594-2604) | revision_rules 每条对应一个旧维度 | 新维度无修订规则 |
| `ai_score_candidate()` (app.py:2665) | 同上写死旧 ID | 候选评分锁死旧维度 |
| `ContentLab.tsx` (line 227-249) | `dimensions`、`emptyScores`、`dimensionLabels` 全部旧 ID | 前端不认新维度 |
| 所有已有预测文件 | body 里 `分数 (v0): ER=3 HP=4...` | 与新 profile 格式不兼容 |
| `rubric_notes.md` (250 行) | 按 ER/HP/QL/NA/AB/SR/SAT 组织 | 内容与 `rubrics/douyin_speech.md` 结构完全不匹配 |

**无人值守风险**: codex goal 收到 profile registry 返回 `dimensions: [{id: "hook"}, {id: "oral_flow"}...]`，
但 `coerce_scores()` 仍在遍历 `CHEAT_DIMENSIONS`。LLM 按新 schema 返回 `{"hook": 3, "oral_flow": 4}` 但 `coerce_scores()` 只认 ER/HP 等常量，
结果分数全部被吞为 0 或默认值，composite 退化为 0。全程不报错，只是分数消失了。

**建议**: 方案 §Profile 注册表 中每个 profile 的 `dimensions` 段必须显式定义 dimension id 列表。
`CHEAT_DIMENSIONS` 降级为 `LEGACY_DIMENSIONS`，所有函数改为从 profile 读取维度列表。
新增 `map_legacy_dimension_id_to_profile(target_form, old_id) -> new_id | None` 迁移辅助函数。

---

### 2. 候选素材评分接口缺失 `target_form` 校验

方案 line 40 明确 "选题评分" 属于受输出标准影响的环节。line 134-141 列出了 6 个必须接收 `target_form` 的端点，
但遗漏了:

- `POST /api/cheat/candidates/<id>/ai-score` → `ai_score_candidate()` (app.py:2640)
- `POST /api/cheat/candidates/ai-score-batch` → `ai_score_candidates_batch()` (app.py:2686)

这两个函数当前:
- 硬编码 `DIMENSION_LABELS` (app.py:2651)
- 硬编码 `content_form: state.get("content_form")` (app.py:2653)
- 硬编码 `rubric_text: read_text(RUBRIC_PATH)` (app.py:2654)
- 硬编码 `required_json_schema: {"ER": 0, "HP": 0, ...}` (app.py:2665)

**无人值守风险**: codex goal 在选题页为母题评分时，无法指定"我是按口播标准评还是文章标准评"。
同一候选素材被两个 profile 分别评分时，第二次调用会覆盖第一次的分数（如果后续批量打分缓存没改好的话）。
更关键的是，选题池里的 composite 分数是旧维度算出来的，与闭环工作台里按新维度算出来的 composite 不可比较。

**建议**: 
- 候选评分接口增加可选 `target_form` 参数。不传时返回旧维度（兼容），传了按 profile 切换维度和 rubric。
- `candidates.md` 里现有的旧 composite 标注 `composite (v0)`，新增 `composite (douyin_speech_v0)` 和 `composite (wechat_article_v0)` 行。
- 选题页 UI 允许用户选择"按抖音口播标准评分"或"按微信文章标准评分"。

---

### 3. `rubric_notes.md` 内容无法直接作为 `rubrics/douyin_speech.md` 使用

方案 line 243: "现有根目录 `rubric_notes.md` 作为 `douyin_speech` 初始来源导入"。

但 `rubric_notes.md` 的 250 行内容是按 ER/HP/QL/NA/AB/SR/SAT 七个旧维度组织的（每个维度 0-5 评级标准），
而新 douyin_speech profile 用的是 hook/oral_flow/retention_beats/emotional_charge/social_naming/quotability/shootability。

这两套维度不是同一件事:
- ER（情感共鸣）→ 部分对应 emotional_charge，但后者要求"具体、有代入"，前者更宽泛
- HP（钩子强度）→ 部分对应 hook，但新定义聚焦"前 3 秒锁住观众"，旧定义更关注标题和开头承诺
- QL（金句密度）→ 部分对应 quotability，但新定义强调"可复述、可截图"
- NA（叙事性）→ 分散到 oral_flow（顺口）和 retention_beats（节奏/转折）
- AB（受众广度）→ 新框架无对应
- SR（社会议题共振）→ 部分对应 social_naming（命名群体现象）
- SAT（讽刺深度）→ 新框架无对应
- shootability（可拍性）→ 旧框架无对应

**无人值守风险**: 如果 codex goal 直接把旧 `rubric_notes.md` 的内容复制到 `rubrics/douyin_speech.md` 作为初始 rubric，
LLM 在打分时会看到旧维度名称但被要求按新维度输出 JSON schema。维度名和 rubric 内容对不上，
LLM 会自行"翻译"导致评分不稳定且不同次调用间不一致。

**建议**: 
- 明确 `rubrics/douyin_speech.md` 必须从头编写，不能复制旧内容。
- 旧 `rubric_notes.md` 归档为 `rubrics/legacy_opinion_video_v0.md`，仅供人类参考。
- 在阶段 0 中就为 `rubrics/douyin_speech.md` 和 `rubrics/wechat_article.md` 编写 starter rubric（即使是简要版）。
- AI prompt 中只发送当前 profile 的 rubric 文件内容，禁止回退到旧文件。

---

## P1 — 高优先级：无人值守场景下大概率出错

### 4. Script 文件新增 YAML front matter 的解析链路未定义

方案 line 328-338 要求 script 文件写入 YAML front matter:

```yaml
---
target_form: douyin_speech
rubric_profile: douyin_speech_v0
source_candidate_ids: [abc123]
---
```

但当前以下函数以纯文本方式读取 script 文件，不解析 front matter:

| 函数 | 行号 | 行为 | 影响 |
|---|---|---|---|
| `get_script_payload()` | app.py:2461 | `read_text()` → 返回全部文本作为 `text` | AI 打分/修订时会收到 front matter 垃圾文本 |
| `list_cheat_scripts()` | app.py:3249 | `read_text()` → regex 提取 `# 标题` | 不返回 `target_form`，闭环工作台无法过滤 |
| `get_cheat_script_detail()` | app.py:3271 | `read_text()` → 同上 | 同上 |
| `create_cheat_script()` | app.py:3368 | `path.write_text(content)` → 不写 front matter | 新创建的稿件没有 target_form 标记 |

**无人值守风险**: 闭环工作台要过滤 `target_form=douyin_speech` 的稿件，但 `list_cheat_scripts()` 返回的每条记录里没有 `target_form` 字段。
过滤逻辑只能把所有无 front matter 的旧稿归入 `douyin_speech`（方案 line 603），但新稿如果 front matter 写入了但解析函数没改，同样读不到。
结果微信闭环工作台里没有稿件，抖音闭环工作台里有所有稿件——包括微信文章稿。

**建议**: 阶段 0 中必须包含:
- 新增 `parse_script_front_matter(text: str) -> dict` 函数，用简单的 `---\n...\n---` 分割逻辑（不一定需要完整 YAML parser，但至少要能提取 key: value）
- `get_script_payload()` 返回剥离 front matter 后的 `text`，同时在返回值里附带 `target_form` 等 parsed 字段
- `list_cheat_scripts()` 返回每条记录的 `target_form`
- `create_cheat_script()` 在写入正文前拼接 front matter

---

### 5. `cheat_dashboard()` 完全没有出现在方案中

`cheat_dashboard()` (app.py:3329) 是前端仪表板的唯一数据来源。它返回:

```python
{
  "state": {...},        # 来自 .cheat-state.json（现在有 profiles 了）
  "candidates": [...],
  "scripts": [...],      # 需要返回 target_form
  "predictions": [...],  # 需要返回 target_form
  "wechat_samples": [...],
  "metrics": {
    "mode": "calibration/cold-start",  # 按哪个 profile 判断？
    "content_form": "...",             # 单值，已废弃
    "rubric_version": "v0",            # 单值，已废弃
    "calibration_samples": 0,          # 单值，已废弃
    "confidence": "...",               # 单值，已废弃
    ...
  }
}
```

双 profile 后，`metrics` 里的 `mode`、`rubric_version`、`calibration_samples`、`confidence` 对两个 profile 可能不同。

**无人值守风险**: codex goal 调用 `GET /api/cheat/dashboard` 获取仪表板状态，
如果返回的 `metrics.rubric_version` 仍是全局单值，goal 无法判断"抖音口播 rubric 是 v1 但微信文章 rubric 还是 v0"。
预测/复盘决策基于错误的 rubric 版本。

**建议**: `cheat_dashboard()` 的 `metrics` 增加 `profiles` 段:

```python
"metrics": {
    "active_profiles": ["douyin_speech", "wechat_article"],
    "profiles": {
        "douyin_speech": {
            "mode": "cold-start",
            "rubric_version": "v0",
            "calibration_samples": 0,
            "confidence": "极低",
            "script_count": 10,
            "prediction_count": 3,
            "pending_retro_count": 2
        },
        "wechat_article": { ... }
    }
}
```

---

### 6. 预测文件模板中 `score_string()` 依赖旧 `CHEAT_DIMENSIONS`

`save_prediction()` (app.py:3609) 在预测文件正文中写入:

```
**分数 (v0)**: ER=3 HP=4 QL=2 NA=3 AB=3 SR=3 SAT=4 -> composite=**6.29**
```

`score_string()` (app.py:668) 硬编码遍历 `CHEAT_DIMENSIONS`。

双 profile 后，微信文章的预测文件里出现的应该是 `title_promise=3 opening_ease=4...` 而不是 `ER=3 HP=4...`。

更关键的是 `parse_prediction()` (app.py:3223) 解析预测文件时没有提取 `target_form` 字段，
这意味着 `list_cheat_predictions()` 返回的预测记录无法按 `target_form` 过滤。
两个闭环工作台都会看到所有预测。

**建议**: 
- `save_prediction()` 改用 `profile_score_string(target_form, scores)` 格式化分数行。
- `parse_prediction()` 新增 regex 提取 `target_form` 和 `rubric_profile`。
- `list_cheat_predictions()` 返回值每条记录包含 `target_form`。

---

### 7. 错误响应格式对无人值守执行不可解析

方案 line 144-147 定义了校验规则（缺少 target_form → 400，未知 target_form → 400），
但没有定义错误响应的 JSON 结构。

当前后端错误返回格式不统一——有的用 `{"error": "..."}` 字符串，有的用 `{"ok": false, "message": "..."}`。

**无人值守风险**: codex goal 收到 400 响应后，需要根据错误码决定是"重试"还是"修复参数"还是"终止"。
如果错误体只是一个 `"未知 target_form"` 字符串，goal 无法程序化判断错误类别。

**建议**: 统一错误格式:

```json
{
  "ok": false,
  "error": {
    "code": "UNKNOWN_TARGET_FORM",
    "message": "target_form 'unknown_type' 不在活跃 profile 列表中。活跃: douyin_speech, wechat_article",
    "detail": {
      "received": "unknown_type",
      "valid": ["douyin_speech", "wechat_article"]
    }
  }
}
```

错误码体系至少包含: `MISSING_TARGET_FORM`, `UNKNOWN_TARGET_FORM`, `DIMENSION_MISMATCH`, `SCRIPT_TARGET_FORM_MISMATCH`。

---

### 8. `derivations.json` 写入和 script 创建不是原子操作

方案设计的流程: 选题页点"生成抖音口播" → `compose-script` 创建 `scripts/xxx.md` → 写入 `data/derivations.json` 记录 `candidate_id → script_path`。

如果 LLM 合成成功、script 文件写入成功、但 `derivations.json` 写入失败（JSON 序列化异常、磁盘满、并发写冲突），
就会出现 script 存在但 derivation 记录缺失的孤儿状态。

**无人值守风险**: codex goal 后续查询"母题 X 已派生哪些版本"时，通过 `derivations.json` 查不到孤儿 script。
选题页显示的派生数量不对，goal 可能误判为"还没生成过"而重复生成。

**建议**: 两种方案:
- (a) 先写 derivations.json，成功后再写 script 文件。derivation 记录标记 `script_created: false`，script 创建成功后更新为 `true`。
- (b) `compose-script` 接口内部用 try/except 包裹：script 创建成功但 derivation 写入失败时，删除已创建的 script 文件，返回错误。

---

## P2 — 中优先级：影响数据质量和长期可维护性

### 9. `rubric_profile` 和 `rubric_version` 两个概念的关系未定义

方案中同时出现了两个术语:
- line 103: `"rubric_profile": "douyin_speech_v0"` （profile registry 里）
- line 259: `"rubric_version": "v0"` （per-profile state 里）
- line 354: `rubric_profile: douyin_speech_v0` （prediction 文件里）

这两个是同一个东西还是两个概念？
如果是同一个，为什么名字不同且在 state 和 prediction 中分别出现？
如果不是同一个，`rubric_version` 在 `rubric_profile=douyin_speech_v0` 的上下文中自增（v0→v1→v2），
那 profile registry 里的 `rubric_profile` 是否需要跟着变？还是 registry 里永远是 `douyin_speech_v0` 作为 anchor？

**无人值守风险**: codex goal 进行 rubric bump 时，不知道该更新 state 里的 `rubric_version` 还是 registry 里的 `rubric_profile`。
如果两处不一致，AI prompt 会收到矛盾信号。

**建议**: 统一为一个概念。推荐: `rubric_profile` 作为稳定 profile 标识（不变），`rubric_version` 作为该 profile 的版本（按 bump 递进）。
Prediction 文件写入 `rubric_profile: douyin_speech` 和 `rubric_version: v1` 两个字段。
State 只存 `rubric_version`，`rubric_profile` 从 registry 读。

---

### 10. `benchmark.md` 未按 profile 分离

AI 预测 draft 发送 benchmark 文本给 LLM (app.py:2859): `read_text(BENCHMARK_PATH)[:8000]`。

当前 `benchmark.md` 包含的是抖音博主"小天fotos"的对标信号（`.cheat-state.json` line 10: `"benchmark_name": "小天fotos"`）。

微信文章预测时，LLM 收到的 benchmark 是抖音视频的播放/互动数据，对于预估微信文章阅读量完全无参考价值。

**建议**: 
- `.cheat-state.json` 的 per-profile state 增加 `benchmark_status`、`benchmark_name`、`benchmark_sample_count`。
- AI prediction draft 按 `target_form` 选择发送对应的 benchmark 文本。
- 初期微信文章若无 benchmark，显式告知 LLM "暂无微信文章 benchmark 数据"。

---

### 11. `rubric bump` 操作缺少 API 终点

方案 line 46 列出 "rubric 升级" 为受输出标准影响的环节，line 599 说 "rubric bump 按 profile 分开"。
但整个方案没有定义 rubric bump 的 API 或流程。

**无人值守风险**: codex goal 执行 "rubric 校准" 任务时，需要知道:
- 调用哪个 API？（方案没有定义 `/api/cheat/rubric/bump` 或类似端点）
- bump 的触发条件是什么？（校准样本 N≥20？方向性错误连续 ≥3 次？）
- bump 的结果写到哪里？（rubric 文件追加新版本段？state 版本号 +1？）

如果这些不定义，codex goal 无法自动执行 rubric bump，只能人工操作。

**建议**: 阶段 6 至少增加:
- `POST /api/cheat/profiles/<target_form>/rubric-bump` — 接收 bump rationale，在对应 rubric 文件末尾追加 `## v{N} bump — {date}` 段，state 版本号 +1。
- bump 前置条件校验（校准样本数 ≥ 建议值，否则返回 409 + 说明）。

---

### 12. 旧预测文件解析不返回 `target_form`

`parse_prediction()` (app.py:3223) 提取字段: title, reconstructed, composite, bucket, script_path, has_retro。
不提取 `target_form` 或 `platform`。

已存在的预测文件（如 `2026-05-27_*_wechat_retro.md`）的 front matter 里写的是 `**Platform**: wechat`（app.py:2327），
而不是方案定义的 `target_form: wechat_article`。

**无人值守风险**: `list_cheat_predictions()` 用于闭环工作台过滤。
如果返回的记录没有 `target_form`，两个闭环台的过滤逻辑都会失效——旧预测要么全显示要么全不显示。

**建议**: 
- `parse_prediction()` 增加 `target_form` 提取，regex 匹配 `target_form` YAML key 或 `**Platform**` front matter 字段。
- `Platform: wechat` 映射到 `target_form=wechat_article`，`Platform: douyin` 或缺失时映射到 `douyin_speech`。
- 方案 line 603 的兼容策略从 "scripts 默认 douyin_speech" 扩展到 predictions 也一样。

---

### 13. Profile registry 的 `dimensions` 段缺少 score range 和 weakness threshold

方案设计的 profile registry (lines 98-123) 中 `dimensions` 用了 `{...}` 占位符，没有显式列出每个 dimension 的定义结构。

当前逻辑中，分数的 range (0-5) 和 weakness threshold (≤3) 是全局硬编码的:
- `coerce_scores()` → `max(0, min(5, value))`
- `ContentLab.tsx` → `weakDimensionsFromScores()` 用 `<= 3` 作为弱项判断

但微信文章 profile 的某些维度可能使用不同的 range（如 readability 可能 1-10），
或不同的 weakness threshold（如校准后调整为 ≤2）。

**建议**: 每个 dimension 在 registry 中定义:

```python
"dimensions": {
    "hook": {
        "label": "前 3 秒锁定",
        "description": "...",
        "min": 0, "max": 5,
        "weakness_threshold": 3
    }
}
```

`coerce_profile_scores()` 和前端弱项判断按 dimension 级配置而非全局常量。

---

## 总结

### 方案修订评价

方案 v2 在数据正确性底座（阶段 0）、per-profile 状态隔离、缓存 key 设计、rubric 文件分离
等关键结构决策上是正确的。上一版评估的 4 个 P0 问题已被吸收。

### 仍然存在的结构性缝隙

核心问题是**方案引入了新概念（新维度 ID、YAML front matter、rubric_profile vs rubric_version、derivations.json）但没有定义旧实现向新概念的转换路径**。

13 个优化项的分布:
- P0 (3): 都围绕"旧维度 ID 体系 → 新 profile 维度体系"的迁移缺失
- P1 (5): 函数级改造遗漏 —— `cheat_dashboard()`、`list_cheat_scripts()`、`parse_prediction()`、`save_prediction()` 等在方案中没被提及但必须改
- P2 (5): 语义歧义、边界情况和扩展性

### 对无人值守执行的最大风险

如果阶段 0 只实现了方案中列出的 8 项（line 550-558），而不包含本次评估的 P0/P1 项，
codex goal 将在以下路径上产生静默错误:

1. AI 打分 → LLM 返回新维度 JSON → `coerce_scores()` 旧常量遍历 → 分数全丢 → composite=0
2. 闭环工作台过滤 `target_form` → `list_cheat_scripts()` 不返回该字段 → 过滤失效 → 两个台看到相同内容
3. 候选评分 → 无 `target_form` 参数 → 永远用旧维度 → 无法为微信文章素材做针对性评分
4. Dashboard metrics → 无 per-profile 拆分 → goal 读取错误的校准样本数 → 预测决策失误
