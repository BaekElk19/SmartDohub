# 工作台拆分方案评估 v7

评估日期: 2026-05-30

前六版评估涉及约 70 项问题，方案 v7 已系统性吸收。v6 的 4 个 P1 项全部解决：
`load_profile_prompt()` 补全了 `reasons` 注入和 `prediction_draft` 专属分支；
`compose` 升级为第 5 个 prompt operation，拥有完整的 JSON 文件和规格；
`coerce_profile_scores()` 明确了“拒绝”语义和三条判定规则；
`build_prediction_user_message()` 定义了 `cold_start_strategy` 到自然语言指令的转换。
v6 的 7 个 P2 项也全部收敛。

本次评估聚焦 v7 新增代码中尚未被定义的函数和边界行为。

---

## 已解决（v6 → v7 确认）

- v6 P1#1 `load_profile_prompt` 注入不完整 → `reasons` 注入 (line 275-281) + `prediction_draft` 专属分支含 bucket/probabilities/predicted_actual (line 283-304)
- v6 P1#2 compose prompt 未定义 → 第 5 个 operation `compose`，含 JSON 文件示例 (line 332-348)、约束表 (line 324)、user message 规格 (line 1082-1100)
- v6 P1#3 `coerce_profile_scores` 行为歧义 → 明确定义三条“拒绝”规则：缺 key、多 key、越界 (line 311-317)，禁止静默剥离
- v6 P1#4 prediction 运行时字段注入 → `build_prediction_user_message()` 函数 (line 421-443)，`cold_start_strategy` 转自然语言指令
- v6 P2#5 验证脚本非 gate → gate criteria line 1342 + 测试策略 line 1476，列为第 6 个验证函数
- v6 P2#6 `reasons` 未注入 → `load_profile_prompt()` 中 `reasons` 注入代码 (line 275-281)
- v6 P2#7 旧稿 `rubric_version` → `legacy_inferred` 时返回 `rubric_version=null` (line 893)，`save_prediction()` 跳过校验但写入当前版本 (line 917)
- v6 P2#8 `parse_prediction` 冲突 → front matter 优先 + body Platform 降级为 legacy hint + warning (line 949-950)
- v6 P2#9 候选评分缺来源字段 → user message 含 `source_platform`/`source_type` (line 839-854)，gate criteria line 1340
- v6 P2#10 `revision_actions` targets 未校验 → `validate_startup()` 中增加校验 (line 683-686)，gate criteria line 1312
- v6 P2#11 `bump_min_calibration_samples` 不可变 → 注明为“初始策略值，不是不可变常数”(line 221)

---

## P1 — 高优先级

### 1. `profile_benchmark_text()` 被引用但从未定义

`build_prediction_user_message()` (line 439) 调用 `profile_benchmark_text(target_form)`。
方案 line 1068 列出 AI 端点从 registry 读取 `per-profile benchmark`。但整个方案中 `profile_benchmark_text()` 的
函数签名、返回值和数据来源没有任何定义。

当前 `ai_prediction_draft()` (app.py:2859) 硬编码 `read_text(BENCHMARK_PATH)[:8000]`。
改造后 douyin 应该读哪个文件？微信返回什么？

**无人值守风险**: codex goal 实现时遇到未定义的函数，可能：
- (a) 创建 `profile_benchmark_text()` 读取 `data/benchmarks/<target_form>.md` — 文件不存在 → 报错
- (b) 沿用旧 `BENCHMARK_PATH` 只给 douyin，微信返回空字符串 — 微信预测无 cold-start 锚定
- (c) 从 state 的 `benchmark_name`/`benchmark_status` 动态构建 — 行为不稳定

**建议**: 显式定义 `profile_benchmark_text()`：

```python
def profile_benchmark_text(target_form):
    profile = get_profile(target_form)
    state = read_json(CHEAT_STATE_PATH, {})
    ps = (state.get("profiles") or {}).get(target_form, {})
    if ps.get("benchmark_status") == "none":
        return "暂无同 profile benchmark 数据。"
    if ps.get("benchmark_status") == "imported" and ps.get("benchmark_name"):
        bench_path = DATA_ROOT / "benchmarks" / f"{target_form}.md"
        if bench_path.exists():
            return read_text(bench_path)[:8000]
        # fallback: legacy BENCHMARK_PATH for douyin_speech only
        if target_form == "douyin_speech" and BENCHMARK_PATH.exists():
            return read_text(BENCHMARK_PATH)[:8000]
    return "暂无同 profile benchmark 数据。"
```

并在后端调整点列表中增加此函数（当前 line 1045-1053 列表中没有它）。

---

### 2. `prediction_draft` 返回的 `probabilities` 总和校验 —— "结构化错误" vs "要求重试" vs "静默 fallback" 未定

方案 line 1111-1112: "总和不是 100 时返回结构化错误或要求重试，不允许保存预测。"

但 `prediction_draft` 不是一个 `save_prediction` 调用 —— 它是一个 AI prompt 调用。
当前 app.py:2897-2904 的做法是**静默替换为默认分布**（硬编码 30/40/20/8/2）。
方案说 "返回结构化错误或要求重试" 但没有指定用哪一种，也没有代码示例。

两种选择对无人值守执行影响不同：

| 选择 | LLM 返回 99/101 时 | goal 行为 |
|---|---|---|
| 返回错误 | 400/500 | goal 读取 error code 后重试或报告失败 |
| 要求重试 | 自动重发一次 LLM 请求 | 多一次延迟，可能仍失败 |

**建议**: 明确选择一种，并给出代码：

```python
# 推荐：一次重试，仍失败则返回错误
def validate_prediction_probabilities(probabilities, bucket_labels):
    total = sum(p.get("value", 0) for p in probabilities)
    if total == 100:
        return probabilities
    # 不在 prompt 层自动 fallback
    raise ValueError(
        f"prediction probabilities 总和为 {total}，必须为 100。"
        f"buckets: {bucket_labels}"
    )
```

同时在 gate criteria line 1310 ("总和不为 100 时不会保存 prediction") 补充：
"且返回结构化错误而非静默替换为默认分布"。

---

## P2 — 中优先级

### 3. `cold_start_strategy` dict 查找无 fallback

`build_prediction_user_message()` (line 424-431):

```python
strategy_instruction = {
    "benchmark_guided": "...",
    "conservative": "...",
}[strategy]
```

如果未来 registry 中新增第三种策略（如 `confidence_weighted`），或 codex goal 在 registry 中
写了 typo，此处 KeyError 会导致 prediction 请求 500。

**建议**: 增加 fallback：

```python
strategy_instruction = {
    "benchmark_guided": "参考同 profile benchmark 和历史复盘样本作为预测锚点。",
    "conservative": "...",
}.get(strategy, f"未知 cold_start_strategy '{strategy}'，默认保守预测。")
```

---

### 4. `build_prediction_user_message()` 同时发送 `cold_start_strategy` 裸值和 `strategy_instruction` 自然语言，语义冗余

Line 440-441:

```python
"cold_start_strategy": strategy,         # "conservative"
"strategy_instruction": strategy_instruction,  # "当前 profile 缺少足够 benchmark..."
```

LLM 在两个字段中收到同一个信息。如果 `cold_start_strategy` 字段只作为 metadata（不进入 LLM
上下文），那 `strategy_instruction` 才是 LLM 实际看到的指令 —— 但方案没有说明
哪些 user message 字段发送给 LLM、哪些只做日志/审计。

**建议**: 要么删掉 `cold_start_strategy` 裸值（LLM 不需要），要么
在方案中注明 `cold_start_strategy` 是给日志/调试用的 metadata，LLM 只看 `strategy_instruction`。

---

### 5. 迁移脚本 "不可安全改写" 条件中缺少 "部分已迁移文件" 处理

方案 line 783: "文件没有已有的 `target_form`、`rubric_profile`、`rubric_version` 字段，避免重复追加。"

但如果迁移脚本上一次运行中途中断（只写了 `target_form` 但未写 `rubric_version`），
留下部分字段的文件，当前条件会判定为 "不可安全改写" → 进入 "需人工处理"。

这种半迁移文件实际上是可以修复的：补充缺失的 `rubric_profile` 和 `rubric_version`，
使用与已写入的 `target_form` 一致的推断。

**建议**: 在迁移报告的 "需人工处理" 列表中，对 "已有部分 profile 字段" 的文件
单独分组，并给出差异提示（已有字段 X，缺少字段 Y）。不要求脚本自动修复，
但需要让无人值守 goal 能区分 "完全旧文件" 和 "半迁移文件"。

---

### 6. `coerce_profile_scores()` 抛出 `DIMENSION_MISMATCH` 时，caller 的 HTTP 状态码未定义

方案 line 311-316 定义了 `coerce_profile_scores()` 的三种拒绝场景，统一使用 `DIMENSION_MISMATCH`。
但方案没有说这个错误在 HTTP 层映射到什么状态码。

对比其他错误码：
- `MISSING_TARGET_FORM` → 400 (line 1315)
- `UNKNOWN_TARGET_FORM` → 400 (line 1316)
- `DIMENSION_MISMATCH` → ? (未指定)

**建议**: 在统一错误格式段落 (line 478-503) 中增加 HTTP 状态码映射表：

```text
MISSING_TARGET_FORM        → 400
UNKNOWN_TARGET_FORM        → 400
DIMENSION_MISMATCH         → 400
SCRIPT_TARGET_FORM_MISMATCH → 400
RUBRIC_BUMP_NOT_READY      → 409
DERIVATION_WRITE_FAILED    → 500
```

---

### 7. `compose-script` 对同一 candidate 同一 target_form 重复调用可能产生 hash 冲突

当前 `create_cheat_script()` (app.py:3374) 的文件名：`{date}_{hash}_{title}.md`。
如果同一 candidate 在同一天用同一 title 调用两次 compose，且 LLM 返回完全相同的内容，
script hash 相同 → 文件名相同 → `FileExistsError`（app.py:3378）。

虽然概率低（LLM 很少返回完全相同的内容），但对于无人值守批量生成场景，
两个 goal 可能同时处理同一批 candidate。

**建议**: `create_cheat_script()` 对 hash 冲突使用微递增后缀（`{date}_{hash}_{title}-2.md`），
而不是抛 `FileExistsError`。或者至少把冲突处理策略写入方案。

---

### 8. `verify_content_profile_split.py` 的输入/输出契约未定义

方案 line 1511: "验证脚本必须落地为 `tools/verify_content_profile_split.py`"。
Gate criteria line 1342 要求脚本 "全部通过"。

但方案没有定义脚本的：
- 输入参数（无参数？`--target-form`？`--phase 0`？）
- 输出格式（JSON？human-readable checklist？exit code 0/1？）
- 依赖的服务器状态（是否需要 `app.py` 先启动？还是静态文件校验？）

**建议**: 在方案中给验证脚本一个最简契约：

```text
python tools/verify_content_profile_split.py [--phase 0]

- 退出码 0：全部通过。
- 退出码 1：至少一项失败，stderr 输出失败项。
- 不依赖运行中的 app.py 服务器；直接 import 必要的 Python 模块。
- 每个验证函数输出一行 "PASS: <name>" 或 "FAIL: <name> — <reason>"。
```

---

### 9. 前端类型定义中缺少 `cold_start_strategy` 字段

方案 line 1150-1181 的 TypeScript 类型定义：

```ts
type ContentProfile = {
  id: WorkbenchProfileId
  label: string
  dimensions: Array<{...}>
  revisionActions: Array<{...}>
  bucketLabels: string[]
  retroFields: Array<{ id: string; label: string }>
  bumpMinCalibrationSamples: number
}
```

缺少 `coldStartStrategy` 字段。前端可能在 UI 中需要展示 "当前预测模式：保守模式 / 基准锚定模式"。

**建议**: 如果前端需要展示，增加该字段。如果前端不需要，在方案中注明 `cold_start_strategy` 是纯后端字段。

---

### 10. 五个 prompt JSON 文件的 `required_json_schema` 字段命名不一致

| operation | 稿件主体字段名 |
|---|---|
| compose | `script_text` |
| score_script | (无，接受 script_text 在 user message) |
| revise_by_dimensions | `revised_text` |
| prediction_draft | (无) |
| score_candidate | (无) |

`compose` 返回 `script_text`，`revise_by_dimensions` 返回 `revised_text`。
虽然不是 bug，但如果 codex goal 在编写 prompt 文件时自行决定命名，
可能出现 `body`、`content`、`draft`、`article` 等不同叫法，
导致 `save_prediction()` 或前端渲染时字段名不匹配。

**建议**: 在方案中显式规定三个会返回稿件文本的 operation 的字段名：
- compose → `script_text`
- revise_by_dimensions → `revised_text`

其他 profile 仿此命名。不允许 goal 自行发明。

---

### 11. `build_prediction_user_message()` 的 `dimensions` 字段（line 435）与 `load_profile_prompt()` 注入的 schema 信息重叠

User message 中包含 `"dimensions": profile_dimensions(target_form)`，这会把维度定义
以 `{hook: {...}, oral_flow: {...}}` 的完整形式发送给 LLM。与此同时
`required_json_schema` 已经通过 schema 约束了 key。

LLM 可能混淆 "user message 里的 dimensions 对象" 和 "我需要返回的 scores 对象"。
当前 `ai_prediction_draft()` (app.py:2846) 发送 `dimensions: DIMENSION_LABELS`（简单 label 映射），
新方案发送完整的 dimension dict（含 min/max/weakness_threshold 等 LLM 不需要的元数据）。

**建议**: user message 中的 `dimensions` 改为简单映射 `{id: label}`，与旧代码保持一致。
完整 dimension dict 只有后端函数需要，不应发送给 LLM。

```python
"dimensions": {dim_id: dim["label"] for dim_id, dim in dims.items()},
```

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
| v7 plan | 0 | 2 | 9 | 仅剩函数定义缺失和 contract 细节 |

### 方案成熟度评估

方案 v7 已达到**高置信度可交由 codex goal 无人值守执行**的成熟度。零 P0 阻断项。

2 个 P1 项的共同特征：**方案引用了尚未定义的函数或未确定的行为**。
- #1 (`profile_benchmark_text()`) 是 build_prediction_user_message 的依赖，函数不存在则 prediction 流程无法完整实现。
- #2 (probabilities 校验行为) 决定 LLM 返回不合规数据时的系统行为 —— error 还是 silent fallback，影响无人值守的可靠性。

9 个 P2 项都是 contract 层面的收尾工作：状态码映射、命名规范、冲突处理策略、
验证脚本契约。这些不影响核心数据正确性，但补齐后 codex goal 的实现路径更直。

**阶段 0 的 40 项 gate criteria 是目前最强的质量保障**。从 v5 的 23 项到 v6 的 31 项
再到 v7 的 40 项，覆盖密度持续增加。如果能落地 `tools/verify_content_profile_split.py`
并把它的 6 个验证函数与 40 项 gate —— 对应，阶段 0 的 complete 定义就完全机器可判定。
