# 工作台拆分方案评估 v5

评估日期: 2026-05-30

前四版评估涉及约 50 项问题，方案 v5 已系统性吸收。Registry 无占位符，所有阶段有 gate criteria，
derivations 改为 per-candidate 文件避免并发覆盖，冷启动策略和缓存过期机制已定义。

本次评估聚焦仅剩的边界缝隙。

---

## 已解决（v4 → v5 确认）

- v4 P0#1 derivations 并发 → `data/derivations/<candidate_id>.json` + 线程锁 + 原子替换 (line 561-584)
- v4 P1#2 bucket_labels/retro_fields 占位符 → 两个 profile 完整填入 (line 150-158, 203-212)
- v4 P1#3 微信 dimensions 占位符 → 7 个 dimension 完整展开 (line 166-174)
- v4 P1#4 prompts 占位符 → 改为独立 JSON 文件 + 结构约束 (line 122-127, 220-253)
- v4 P1#5 迁移安全标准 → 明确 5 条判定条件 (line 541-548)
- v4 P1#6 legacy_inferred 契约 → list_cheat_scripts/predictions 明确返回 (line 633-634, 674)
- v4 P2#7 冷启动策略 → cold_start_strategy + conservative 行为定义 (line 112, 165, 513-517)
- v4 P2#8 front matter hash → script_body_hash() + 正文范围 hash 计算 (line 627, 638)
- v4 P2#9 缓存过期 → expired 标记 + rubric bump 联动 (line 711-715, 820-823)

---

## P1 — 高优先级

### 1. Prompt JSON 文件中的 `required_json_schema` 是模板而非可执行 schema

方案 line 236-239 定义 prompt 文件的 schema 格式:

```json
"scores": {
  "type": "object",
  "description": "key 必须完全来自当前 profile dimensions，value 必须在 min/max 范围内。"
}
```

这个 schema 是静态文件，不包含具体的 dimension ID 列表。
但发送给 LLM 的 `required_json_schema` 必须约束具体 key:

```json
// douyin_speech 需要:
"scores": {"hook": 0, "oral_flow": 0, "retention_beats": 0, ...}

// wechat_article 需要:
"scores": {"title_promise": 0, "opening_ease": 0, "readability": 0, ...}
```

方案没有定义静态模板如何与运行时的 dimension 列表合并。
如果直接发送模板描述而非具体 schema，LLM 会自行发明 key。

**无人值守风险**: codex goal 读取 prompt 文件，将 `"description": "key 必须完全来自当前 profile dimensions"` 直接发送给 LLM。
LLM 不知道当前 profile 的 dimension ID 是什么，可能返回 legacy ER/HP，可能返回英文翻译，可能返回中文标签。
`coerce_profile_scores()` 只认 profile dimensions，其余全被吞掉。

**建议**: 在 `load_profile_prompt()` 中增加运行时插值逻辑:

```python
def load_profile_prompt(target_form, operation):
    template = read_json(PROMPTS_DIR / profile["prompts"][operation])
    dims = profile_dimensions(target_form)
    # 注入具体 dimension key 到 scores schema
    template["required_json_schema"]["properties"]["scores"] = {
        "type": "object",
        "required": list(dims.keys()),
        "properties": {dim_id: {"type": "integer", "minimum": dim["min"], "maximum": dim["max"]} 
                       for dim_id, dim in dims.items()}
    }
    return template
```

或者至少把 dimension 注入逻辑写进方案，避免 codex goal 把静态模板当成完整 schema 发送。

---

### 2. 缺少启动时完整性校验——缺失 prompt/rubric 文件时服务器应 fail-fast

方案要求 `data/prompts/<profile>/<operation>.json` 和 `data/rubrics/<profile>.md` 在阶段 0 创建。
但没有定义运行时缺失的 fail-fast 行为。

当前 `app.py` 启动时读取 `RUBRIC_PATH`、`llm_config.json` 等，某些文件缺失会导致后续请求 500。
但对于新增的 8 个 prompt 文件和 2 个 rubric 文件，没有启动校验逻辑。

**无人值守风险**: 部署新版本时，codex goal 忘记创建 `prompts/wechat_article/prediction_draft.json`。
服务器正常启动，dashboard 正常返回，采集和选题页正常。
codex goal 进入微信闭环工作台，执行"发布前预测"，服务器尝试 `read_json()` 缺失文件 → 500。
goal 收到 500 但无法判断是文件缺失还是 LLM 故障，可能重试多次后才放弃。

**建议**: 阶段 0 新增一个 `validate_startup()` 函数，在 `app.py` 初始化时调用:

```python
def validate_startup():
    errors = []
    for target_form, profile in CONTENT_PROFILES.items():
        # 校验 rubric 文件
        rubric_path = RUBRICS_DIR / profile["rubric_file"]
        if not rubric_path.exists():
            errors.append(f"Missing rubric: {rubric_path}")
        # 校验 prompt 文件
        for op, rel_path in profile["prompts"].items():
            prompt_path = DATA_ROOT / rel_path
            if not prompt_path.exists():
                errors.append(f"Missing prompt: {prompt_path}")
            else:
                # 校验 prompt 文件结构
                data = read_json(prompt_path, {})
                if not data.get("system") or not data.get("required_json_schema"):
                    errors.append(f"Invalid prompt structure: {prompt_path}")
    if errors:
        raise RuntimeError("Startup validation failed:\n" + "\n".join(f"  - {e}" for e in errors))
```

服务器在缺失必要文件时拒绝启动，codex goal 收到明确的缺失文件列表。

---

### 3. 方案没有显式说明 `get_script_payload()` 的 hash 从全文字改为正文

方案 line 627 定义了 `script_body_hash()`，line 638 规定 prediction 校验用正文 hash。
但 `get_script_payload()` 的返回值规格没有显式列出 `body_hash` 字段。

当前 `get_script_payload()` (app.py:2469) 返回:

```python
{"path": ..., "title": ..., "text": ..., "hash": ..., "char_count": ...}
```

改造后需要区分 `hash`（全文字 hash，仅老用途保留）和 `body_hash`（正文 hash，prediction 校验用）。
如果只改 hash 的计算方式而不新增字段，所有旧 prediction 的 hash 校验会失败。

**建议**: `get_script_payload()` 返回值明确定义:

```python
{
    "path": "...",
    "title": "...",
    "text": "...",        # strip_script_front_matter() 后的正文
    "hash": "...",        # body_hash，即正文的 sha256（新 prediction 用）
    "full_hash": "...",   # 全文的 sha256（旧 prediction 兼容用）
    "target_form": "...",
    "rubric_profile": "...",
    "rubric_version": "...",
    "legacy_inferred": bool,
    "char_count": ...,
}
```

---

### 4. Prompt 文件的 `system` 和 `required_json_schema` 内容无示例，codex goal 需自行编写全部 8 组

方案 line 246-253 定义了 4 种 operation 的最小约束（system 必须包含什么，schema 必须约束什么），
但没有给出任何一组完整的 prompt 文件示例。

两个 profile × 4 种操作 = 8 个 prompt JSON 文件。每个包含 system prompt（约 200-500 字）和 schema 定义。
方案要求阶段 0 结束前全部可执行 (line 962-963)，但没有给 codex goal 一个锚定示例。

**无人值守风险**: codex goal 编写 8 个 prompt 文件时，缺少锚定示例可能导致质量不一致。
例如 `score_candidate` 的 system prompt 是否需要包含 "不要推测实际播放、点赞等后验数据" ？
`prediction_draft` 的 schema 的 `probabilities` 数组是否必须 sum to 100？
不同 goal 可能做出不同选择，导致同一 profile 下不同操作间的 prompt 口径不统一。

**建议**: 在方案中为每种 operation 各提供一个最小示例（选一个 profile 即可，标注 "其他 profile 仿此结构"）:

```json
// prompts/douyin_speech/score_script.json
{
  "system": "你是 SmartDohub 的内容 rubric 盲打分器。只根据 script_text 和 rubric_text 打分。不要推测实际播放、点赞、评论等后验数据。当前输出形态是 douyin_speech。必须返回严格 JSON，维度 key 见 schema。",
  "required_json_schema": {
    "type": "object",
    "required": ["scores", "reasons", "summary"],
    "properties": {
      "scores": {"type": "object", "description": "由系统注入维度 key"},
      "reasons": {"type": "object", "description": "每个维度一句解释"},
      "summary": {"type": "string", "description": "一句话总评"}
    }
  }
}
```

不需要 8 组全部给出，但每种 operation 给出一个 concrete example 作为 codex goal 的锚点。

---

## P2 — 中优先级

### 5. `load_profile_prompt()` 的维度注入行为未写成可测试契约

方案 line 777-778 提到 `load_profile_prompt(target_form, operation)` 返回 `system` 和 `required_json_schema`。
但行为规范分散在两处:
- line 224-244 定义 prompt 文件结构
- line 246-253 定义 per-operation 最小约束

缺少一个集中定义: "调用 `load_profile_prompt("douyin_speech", "score_script")` 后，返回的 `required_json_schema.properties.scores` 必须包含 hook, oral_flow, retention_beats, emotional_charge, social_naming, quotability, shootability 共 7 个 key。"

**建议**: 阶段 0 gate criteria 增加一项: "`load_profile_prompt()` 返回的 schema 中 scores key 集合与 `profile_dimensions()` 返回的 key 集合严格一致。"（可放在已有的 line 987 旁边）

---

### 6. 缺少干跑迁移模式

方案 line 539 说迁移脚本生成报告，但没有定义 "--dry-run" 模式。

**无人值守风险**: codex goal 执行迁移前需要预判影响范围。
如果迁移脚本只支持实际写入，goal 要么盲跑，要么读源码推断行为。

**建议**: `migrate_content_profiles.py` 必须支持 `--dry-run` flag。
干跑时只输出报告（哪些文件将被改写、哪些标记为需要人工处理），不做任何文件写入。
Gate criteria 增加一项: `python tools/migrate_content_profiles.py --dry-run` 成功运行并输出完整报告。

---

### 7. `create_cheat_script` 的 `rubric_version` 来源未指定

方案 line 631: "`create_cheat_script()` 接收 `target_form`，写入 front matter。"

Script front matter (line 611-620) 包含 `rubric_version: v0`。
但 `create_cheat_script()` 本身只接收 `target_form` 参数 —— 它从哪里获取当前的 `rubric_version`？

**无人值守风险**: codex goal 实现时可能硬编码 `rubric_version: "v0"`。
如果 `create_cheat_script()` 在 rubric 已 bump 到 v1 之后被调用，新创建的 script 会标记错误的版本号。
后续 `save_prediction()` 校验 script 的 `rubric_version` (implied by line 654) 时，可能与实际使用的版本不一致。

**建议**: 显式说明: `create_cheat_script()` 创建稿件时，从 `.cheat-state.json` 读取当前 profile 的 `rubric_version`，写入 front matter。
或者 `compose_script_from_candidates()` 负责读取 state 并透传给 `create_cheat_script()`。

---

### 8. Stage 0 有 23 项 gate criteria —— 部分可合并，部分边界重复

方案 line 985-1007 列出 23 项 checkbox，覆盖了几乎所有功能点。
但从无人值守验证角度，一些检查项测试的是同一底层机制的不同表现:

- line 993 (cache miss on version mismatch) 和 line 994 (bump 后旧 cache expired) —— 都测 `cached_script_score` 的版本校验
- line 997 (front matter 可被解析) 和 line 998 (旧稿无 front matter 不报错) 和 line 1000 (手动改 front matter 后 hash 不变) —— 都是 `parse_script_front_matter` 的不同输入

**建议**: 不是要求删除，而是给 codex goal 提供一个"验证脚本"思路 —— 把相关 gate 编组为验证函数:

```python
def verify_cache_isolation():
    # 覆盖 gate #992, #993, #994
    ...

def verify_front_matter():
    # 覆盖 gate #997, #998, #1000
    ...
```

---

### 9. 双 profile 下 `confidence_label()` 仍可能是全局函数

方案未提及 `confidence_label()` (app.py:648) 是否需要 per-profile 化。
当前它接收 `sample_count` 参数，返回中文信心标签。
Dashboard 中 per-profile metrics 使用各自的 `calibration_samples` 计算 confidence，所以功能上已经正确。
但函数签名未变，如果在 code 中某处误传全局 sample count，会得到错误标签。

**建议**: 在阶段 7 清理时检查: `confidence_label()` 是否只在 per-profile 上下文中调用，接受 `profiles[target_form].calibration_samples` 而非全局旧字段。

---

### 10. `rubrics/` 目录创建时机未指定

方案 line 435: `RUBRICS_DIR = DATA_ROOT / "rubrics"`。line 450: "阶段 0 必须从头编写 douyin_speech.md 和 wechat_article.md"。

但谁负责创建 `rubrics/` 目录本身？如果 `profile_rubric_text()` 尝试读取不存在的目录中的文件，会抛出 FileNotFoundError。
虽然方案隐含了创建行为，但对于无人值守脚本，需要显式定义。

**建议**: 阶段 0 增加一条: `RUBRICS_DIR.mkdir(parents=True, exist_ok=True)` 在初始化时执行。
`PROMPTS_DIR` 和 `data/derivations/` 同理。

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

### 方案成熟度评估

方案 v5 已达到**可交由 codex goal 无人值守执行**的成熟度。

**零 P0 阻断项**。所有数据正确性、并发安全、迁移完整性、缓存隔离问题已解决。

4 个 P1 项全部是可修复的实现细节:
- #1 (schema 动态注入) 和 #4 (prompt 示例) 影响 AI prompt 质量但不影响数据正确性
- #2 (启动校验) 防止静默部署失败
- #3 (hash 字段显式定义) 消除 prediction 校验歧义

6 个 P2 项是可以后补的完善性建议。

**阶段 0 的 23 项 gate criteria 是方案 v5 最大的力量**——它们为 codex goal 提供了可机器验证的 "done" 定义。只要这 23 项全部通过，方案的核心风险已被覆盖。
