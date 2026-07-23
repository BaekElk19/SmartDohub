# 工作台拆分方案评估 v6

评估日期: 2026-05-30

前五版评估涉及约 60 项问题，方案 v6 已系统性吸收。`load_profile_prompt()` 增加了维度注入代码、
`validate_startup()` 实现 fail-fast、`get_script_payload()` 返回值显式定义了 hash/body_hash/full_hash、
4 种 operation 给出了完整 prompt JSON 示例、迁移脚本支持 `--dry-run`、gate criteria 扩展到 31 项。

本次评估聚焦 v6 新增代码与 prose 之间的缝隙，以及尚未被代码覆盖的运行时行为。

---

## 已解决（v5 → v6 确认）

- v5 P1#1 schema 动态注入 → `load_profile_prompt()` 代码 + 测试契约 (line 246-268, 957-962)
- v5 P1#2 启动校验 → `validate_startup()` + `ensure_profile_dirs()` (line 568-596)
- v5 P1#3 hash 字段定义 → `get_script_payload()` 返回值规格含 hash/body_hash/full_hash (line 777-793)
- v5 P1#4 prompt 示例 → 4 种 operation 完整 JSON 示例 (line 283-350)
- v5 P2#5 维度注入可测试契约 → gate criteria line 1157-1158
- v5 P2#6 干跑迁移 → `--dry-run` + gate criteria line 1170
- v5 P2#7 rubric_version 来源 → `create_cheat_script()` 从 state 读取 (line 768)
- v5 P2#8 gate criteria 编组 → 验证脚本 5 函数建议 (line 1316-1340)
- v5 P2#9 confidence_label per-profile → line 964
- v5 P2#10 目录创建时机 → `ensure_profile_dirs()` (line 573-575)

---

## P1 — 高优先级

### 1. `load_profile_prompt()` 注入代码只覆盖 `scores`，`prediction_draft` 缺少 `bucket` 和 `predicted_actual` 注入

方案 line 253-266 的注入代码：

```python
template["required_json_schema"]["properties"]["scores"] = {
    "type": "object",
    "required": list(dims.keys()),
    ...
}
```

这段代码对所有 4 种 operation 只注入 `scores`。但 `prediction_draft` 的 prompt 模板 (line 319-332) 需要额外注入：

- `bucket` 的 `enum` 必须为当前 profile 的 `bucket_labels`
- `probabilities` 的 `properties` key 必须为当前 profile 的 `bucket_labels`
- `predicted_actual` 的 `properties` key 必须为当前 profile 的 `retro_fields`

方案 line 962 在 prose 中提到了这一点，但 line 253-266 的代码片段没有体现分支逻辑。
codex goal 实现时大概率直接复制这段代码，导致 `prediction_draft` 的 schema 缺少这些约束。

**无人值守风险**: `prediction_draft` 发送给 LLM 的 schema 中 `bucket` 没有 enum 约束，
LLM 可能返回 "爆款/热门/一般" 等自创 bucket 名。`predicted_actual` 没有字段约束，
LLM 可能返回 `plays`/`likes`（抖音字段名）而非 `views`/`likes`（profile 实际字段名）。
下游 `save_prediction()` 和 retro 渲染按 `retro_fields` 读取时字段不匹配。

**建议**: `load_profile_prompt()` 增加 operation 分支：

```python
def load_profile_prompt(target_form, operation):
    profile = get_profile(target_form)
    template = read_json(DATA_ROOT / profile["prompts"][operation])
    dims = profile_dimensions(target_form)

    # scores 注入（所有 operation 共用）
    if "scores" in template["required_json_schema"].get("properties", {}):
        template["required_json_schema"]["properties"]["scores"] = {
            "type": "object",
            "required": list(dims.keys()),
            "additionalProperties": False,
            "properties": {
                dim_id: {"type": "integer", "minimum": dim["min"], "maximum": dim["max"]}
                for dim_id, dim in dims.items()
            },
        }

    # prediction_draft 专属注入
    if operation == "prediction_draft":
        buckets = profile["bucket_labels"]
        template["required_json_schema"]["properties"]["bucket"] = {
            "type": "string", "enum": buckets
        }
        template["required_json_schema"]["properties"]["probabilities"] = {
            "type": "object",
            "required": buckets,
            "additionalProperties": False,
            "properties": {
                b: {"type": "integer", "minimum": 0, "maximum": 100}
                for b in buckets
            },
        }
        template["required_json_schema"]["properties"]["predicted_actual"] = {
            "type": "object",
            "required": [f["id"] for f in profile["retro_fields"]],
            "additionalProperties": False,
            "properties": {
                f["id"]: {"type": "number", "description": f["label"]}
                for f in profile["retro_fields"]
            },
        }

    return template
```

或者更干净的方案：`prediction_draft` 使用独立的注入函数 `load_prediction_prompt()`，
避免单个函数内 operation 分支膨胀。

---

### 2. `compose_script_from_candidates()` 的 prompt 迁移未在方案中显式定义

方案 line 955 只说 `compose_script_from_candidates()` 使用 profile `compose_requirements`，
禁止再出现旧维度串。但方案没有给它定义 prompt JSON 文件，也没有说明 system prompt 如何构建。

当前 `app.py:2774-2805` 的实现是硬编码 system prompt + 硬编码 `DIMENSION_LABELS` +
硬编码 `RUBRIC_PATH` + 硬编码 `required_json_schema`。改造后需要：

- system prompt 改为从 registry 构建（类似其他 4 种 operation）
- dimensions 从 `profile_dimensions(target_form)` 构建
- rubric 从 `profile_rubric_text(target_form)` 获取
- `writing_requirements` 从 profile 的 `compose_requirements` 获取
- `required_json_schema` 应该定义在 prompt 文件中或在代码中按 target_form 构建

但 registry 中 `prompts` 只有 4 个 key，没有 `compose`。方案没有回答：compose 是否也需要一个 prompt JSON 文件？

**无人值守风险**: codex goal 改造 `compose_script_from_candidates()` 时，发现其他 4 种操作都有
prompt 文件可以参考，但 compose 没有。goal 可能：
- (a) 保留硬编码 system prompt 只替换 dimensions 和 rubric 引用 → 部分迁移，quality 不一致
- (b) 自创一个 `prompts/<profile>/compose.json` → 格式可能与其他 4 种不一致
- (c) 把 compose_requirements 直接拼进 system prompt → 缺少 schema 约束，LLM 输出格式不稳定

**建议**: 二选一：

- (a) Registry 中增加第 5 个 prompt 路径 `"compose": "prompts/<profile>/compose.json"`，
  仿照其他 operation 定义 system 和 required_json_schema。
- (b) 在方案中显式说明 compose 不需要独立 prompt 文件，并给出 compose 专用的 prompt 构建逻辑
  （system prompt 模板 + compose_requirements 注入 + schema 构建），与 `load_profile_prompt()` 同等详细。

---

### 3. `coerce_profile_scores()` 的 "拒绝" 行为未定义：抛错 vs 剥离 vs 静默吞

方案 line 217 说 `coerce_profile_scores()` 按 dimension 级配置执行。line 270 说
"任何 profile 外 key 都由 JSON schema 和 `coerce_profile_scores()` 双重拒绝。"

但当前 `coerce_scores()` (app.py:672-684) 的行为是**静默吞掉**不认识的 key（只遍历
`CHEAT_DIMENSIONS`，其余 key 被忽略）。新函数 `coerce_profile_scores()` 如果也遍历
`profile_dimensions(target_form)` 并忽略其余 key，那就不是 "拒绝" 而是 "剥离"。

两种行为对无人值守执行有本质区别：

| 行为 | LLM 返回额外 key 时 | 影响 |
|---|---|---|
| 剥离（遍历 profile dims，忽略其余） | 静默成功 | 旧维度分数丢失，无人察觉 |
| 拒绝（raise/return error） | 400/500 | goal 重试或人工介入 |

**建议**: 显式定义 `coerce_profile_scores()` 的行为契约：

- 方案说 "拒绝" → 应该抛 `DIMENSION_MISMATCH` 错误或至少 log warning
- 如果意图是 "剥离 + log"，应该改掉 "拒绝" 这个词
- 不论哪种，都要在 gate criteria 中增加一项：`coerce_profile_scores()` 对包含非 profile 维度 key 的输入有可观测行为（error 或 warning log）

---

### 4. `ai_prediction_draft()` 运行时如何注入 `bucket_labels`、`retro_fields`、benchmark、`cold_start_strategy` 未定义

方案 line 953 说 `ai_prediction_draft()` 使用 `load_profile_prompt(target_form, "prediction_draft")`、
profile `bucket_labels`、`retro_fields`、benchmark 和 `cold_start_strategy`。

但当前 `ai_prediction_draft()` (app.py:2833-2917) 把这些全部打包在一个 user message dict 里
（line 2842-2878: `dimensions`、`scores`、`state`、`rubric_text`、`benchmark_text`、`script_text`、
`required_json_schema`）。改造后：

- `system` 和 `required_json_schema` 由 `load_profile_prompt()` 返回 ✓
- `rubric_text` 由 `profile_rubric_text(target_form)` 返回 ✓
- 但 `bucket_labels`、`retro_fields`、benchmark、`cold_start_strategy` 的去向未定义：
  它们进入 system prompt？还是继续作为 user message 的额外字段？还是两者都有？

如果是 `cold_start_strategy=conservative`，system prompt 应该写 "当前账号无历史 benchmark，
预测必须偏向保守，分布靠近底部和基础盘"，而不仅仅是把字符串 `"conservative"` 放进 user message。

**无人值守风险**: codex goal 改造时，如果只替换 `load_profile_prompt()` 的返回值而保留旧的
user message 构建逻辑，`bucket_labels` 和 `retro_fields` 从 registry 获取但
`cold_start_strategy` 的处理可能被遗漏。微信文章 cold-start 预测可能仍然过度自信。

**建议**: 在方案中增加 `build_prediction_user_message(target_form, script, scores)` 的规格，
定义哪些字段进入 user message、`cold_start_strategy` 如何转化为自然语言指令：

```python
def build_prediction_user_message(target_form, script, scores):
    profile = get_profile(target_form)
    strategy = profile["cold_start_strategy"]
    strategy_instruction = {
        "benchmark_guided": "参考 benchmark 账号的历史表现作为锚点。",
        "conservative": "当前 profile 无历史 benchmark。预测分布必须偏向保守，"
                        "默认集中在底部和基础盘。只有在证据、结构和阅读价值都明显超出"
                        "当前账号历史基线时，才给命中或以上。",
    }[strategy]
    ...
```

---

## P2 — 中优先级

### 5. 验证脚本 `verify_content_profile_split.py` 是建议而非 gate

方案 line 1342: "验证脚本可以是 `tools/verify_content_profile_split.py`，用于无人值守 goal
在阶段 0 完成后一次性跑完核心 gate。"

但阶段 0 的 31 项 gate criteria (line 1150-1184) 没有一项是 "验证脚本通过"。
对于无人值守执行，验证脚本比手工逐项检查 31 个 checkbox 更可靠。

**建议**: 阶段 0 gate criteria 增加一项：
`[ ] python tools/verify_content_profile_split.py 全部通过（覆盖 5 个验证函数）。`
或者至少把验证脚本列为阶段 0 的交付物之一。

---

### 6. `score_script` 模板的 `reasons` 字段缺少维度 key 注入

`score_script.json` 示例 (line 285-298):

```json
"required": ["scores", "reasons", "summary"],
"properties": {
  "scores": {"type": "object", ...},
  "reasons": {"type": "object", "description": "每个维度一句解释，key 与 scores 一致"},
  "summary": {"type": "string"}
}
```

`load_profile_prompt()` 注入后，`scores.properties` 被替换为具体维度，但 `reasons` 的
`properties` 仍然是空 object。LLM 可能在 `reasons` 中使用旧维度 key（ER/HP）或中文标签，
与 `scores` 的 key 不一致。虽然 `reasons` 不参与 composite 计算，但前端展示和调试时会困惑。

**建议**: `load_profile_prompt()` 同步注入 `reasons` 的 properties：

```python
template["required_json_schema"]["properties"]["reasons"] = {
    "type": "object",
    "required": list(dims.keys()),
    "additionalProperties": False,
    "properties": {dim_id: {"type": "string"} for dim_id in dims},
}
```

或者在 gate criteria 中增加：`score_script prompt 的 reasons key 集合与 scores key 集合一致`。

---

### 7. 旧 script 的 `rubric_version` 在 `legacy_inferred` 场景下未定义

方案 line 773: "旧稿无 `target_form` 时默认 `douyin_speech`，返回 `legacy_inferred=true`"。
line 768: "`create_cheat_script()` 从 state 读取当前 profile 的 `rubric_version`"。

但旧稿没有 front matter，也没有被 `create_cheat_script()` 创建过。当 `save_prediction()`
校验 script 的 `rubric_version` (line 814 隐含) 时，旧稿的 `rubric_version` 是什么？
- 如果返回 `null`，prediction 的版本校验是否跳过？允许任何版本？
- 如果默认返回 state 当前版本，bump 后旧 prediction 的版本引用与 script 不匹配？

**建议**: `get_script_payload()` 对 `legacy_inferred` 稿件明确返回 `rubric_version: null`。
`save_prediction()` 对 `script_rubric_version=null` 的稿件的校验行为定义为：
"跳过 rubric_version 一致性检查，但 prediction 文件写入当前 state 的 rubric_version"。
这样旧稿可以被预测，但不会被错误地版本绑定。

---

### 8. `parse_prediction()` 在 front matter 与 body `**Platform**` 冲突时的优先级未定义

方案 line 823-829 定义解析顺序：先 YAML/front matter，再 body `**Platform**`。
但没有定义两者同时存在且冲突时的行为。

例如：front matter 写 `target_form: douyin_speech`，但 body 中有 `**Platform**: wechat`。
这可能是人工编辑 front matter 后留下的旧标记，也可能是迁移脚本写入了 front matter 但
body 中的原始标记未清理。

**建议**: 定义优先级规则：front matter 优先于 body 推断。
如果 front matter 有 `target_form`，忽略 body 中的 `**Platform**`。
如果两者冲突，log warning 但不改变结果。
在 gate criteria 中增加一项：
`parse_prediction()` 对 front matter 与 body Platform 冲突的文件按 front matter 优先解析。

---

### 9. 候选评分 prompt 不知道素材来源平台，无法执行 prompt 中要求的 "不要因为来源平台就当输出平台"

`score_candidate.json` (line 304): "不要因为素材来自抖音就默认适合口播"。

但方案没有定义 candidate 评分请求中是否传入 `source_platform`。当前 `ai_score_candidate()`
(app.py:2640) 的调用方传入 candidate_id，后端读取 candidate 全文。如果 candidate 的
`source_platform` 字段不在 prompt 中，LLM 不知道素材来自抖音还是微信，自然也无法执行
"不要因来源平台误判" 的指令。

**建议**: `ai_score_candidate()` 的 user message 中传入 `source_platform` 和 `source_type`
字段，让 LLM 能区分 "素材来自抖音但目标是微信文章" vs "素材来自微信但目标是抖音口播"。
或者把这条指令从 system prompt 移到 user message 中并附带 source_platform 具体值。

---

### 10. `revision_actions` 的 `targets` 数组没有校验是否都是合法 dimension ID

方案 line 137-143 定义了 douyin 的 5 个 revision_actions，每个都有 `targets` 数组。
但没有任何校验逻辑确保 `targets` 中的值都是对应 profile 的有效 dimension ID。

如果 codex goal 在 registry 中写了一个 typo（例如 `targets: ["hook", "oral_flaw"]`
而非 `oral_flow`），前端渲染按钮时 `oral_flaw` 无法匹配到 dimension 定义，弱项识别
和修订 prompt 的 `target_dimensions` 校验都会受影响。

**建议**: `validate_startup()` 中增加 revision_actions 校验：

```python
for action in profile["revision_actions"]:
    for target in action["targets"]:
        if target not in profile["dimensions"]:
            errors.append(f"Invalid revision_action target '{target}' in {target_form}")
```

---

### 11. 双 profile 下 `rubric_bump` 的 `bump_min_calibration_samples` 相同（都是 10），但成熟度完全不同

方案 line 111 和 164: 两个 profile 的 `bump_min_calibration_samples` 都是 10。

douyin 有 3 个 benchmark 样本作为起点，微信从零开始。如果两个 profile 都用同一阈值 10，
微信达到首次 bump 需要的时间远长于 douyin。这本身不是 bug，但在方案中值得注明：
微信文章 cold-start 的 `bump_min_calibration_samples` 可能需要根据实际运营节奏调整，
codex goal 不应把 10 当作不可变更的常数。

**建议**: 在方案中注明 `bump_min_calibration_samples` 是初始值，每个 profile 可根据
校准节奏独立调整，不属于 registry 的不可变字段。

---

## 总结

### 版本演进

| 版本 | P0 | P1 | P2 | 特征 |
|---|---|---|---|---|
| v1 plan | 4 | 3 | 6 | 方向正确，与实现完全脱节 |
| v2 plan | 3 | 5 | 5 | 概念引入产生新缝隙 |
| v3 plan | 1 | 7 | 5 | registry 占位符 + 缺 gate check |
| v4 plan | 1 | 5 | 4 | 并发 + 最后几个占位符 |
| v5 plan | 0 | 4 | 6 | 无阻断项，仅边界和实现细节 |
| v6 plan | 0 | 4 | 7 | 代码注入不完整 + prompt 机制缝隙 |

### 方案成熟度评估

方案 v6 仍然处于**可交由 codex goal 无人值守执行**的成熟度。零 P0 阻断项。

4 个 P1 项的共同特征：**方案在 prose 中说了要做，但 code 片段或机制定义不足以让
codex goal 直接实现而不出错**。

- #1 (`load_profile_prompt` 注入不完整) 和 #4 (prediction 运行时字段注入) 是同一个
  根因：方案只给出了 scores 注入的代码，prediction_draft 的特殊需求靠 prose 补充。
  codex goal 读代码片段比读 prose 更仔细，缺少 prediction_draft 专属代码分支会导致
  实现遗漏。

- #2 (compose prompt 未定义) 是唯一缺少 prompt 文件的 LLM 调用点。
  如果目标是 "所有 LLM prompt 从 registry + 文件加载"，compose 是遗留的硬编码点。

- #3 (`coerce_profile_scores` 行为) 是一个词的选择问题。"拒绝" vs "剥离" 的歧义
  会导致两种完全不同的错误处理路径。

7 个 P2 项都是可以在阶段 7（清理）中补全的完善性建议。

**阶段 0 的 31 项 gate criteria 仍然是方案 v6 最大的力量**。如果 #1 和 #4 的注入逻辑
能补上 prediction_draft 分支，剩下的问题都不影响核心数据正确性。
