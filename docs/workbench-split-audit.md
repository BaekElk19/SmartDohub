# SmartDohub 工作台拆分 — 实现审核报告

审核日期: 2026-05-30
审核范围: 对照 `docs/workbench-split-plan.md` (v7) 审核实际代码实现

---

## 总评

代码宣传 "已按计划完成" —— **大体正确，但并非完全完成**。

核心架构（CONTENT_PROFILES registry、per-profile prompt/rubric 加载、AI 端点分流、前端动态维度）已落地且正确运行。但存在 5 项未完成交付 + 多处命名不一致 + 2 个会影响运行时行为的 bug。

---

## 审核结果

### 已正确实现 ✓

| # | 交付物 | 证据 |
|---|---|---|
| 1 | `CONTENT_PROFILES` registry | `app.py:90-202`，两个 profile 完整，所有字段非空 |
| 2 | 10 个 prompt JSON 文件 | `data/prompts/{douyin_speech,wechat_article}/*.json` 全部存在 |
| 3 | 2 个新 rubric 文件 | `data/rubrics/douyin_speech.md` + `wechat_article.md`，含 `## v0` 段 |
| 4 | `load_profile_prompt()` 含 scores/reasons/prediction_draft 注入 | `app.py:428-483`，与 v7 方案完全一致 |
| 5 | `coerce_profile_scores()` 拒绝语义 | `app.py:534`，`DimensionMismatchError` 类 |
| 6 | `validate_startup()` 含 revision_actions targets 校验 | `app.py:578`，10 文件 + targets 校验 |
| 7 | `build_prediction_user_message()` 含 cold_start 指令转换 | `app.py:3330` 附近，内联实现但逻辑完整 |
| 8 | `profile_benchmark_text()` | `app.py:496`，含 douyin/wechat 分支 |
| 9 | 所有 AI 端点使用 profile-specific 函数 | `ai_score_script`/`ai_score_candidate`/`ai_prediction_draft`/`ai_revise`/`compose` 全部迁移 |
| 10 | 所有判断接口校验 `target_form` | 8 个端点均通过 `canonical_target_form()` |
| 11 | `get_script_payload()` 返回 hash/body_hash/full_hash/legacy_inferred | `app.py:2896` |
| 12 | `create_cheat_script()` 写入 front matter + rubric_version 从 state 读取 | `app.py:3893` |
| 13 | `save_prediction()` 校验 script target_form + 写入 profile 字段 | `app.py:4098` |
| 14 | `append_retro()` 按 `retro_fields` 渲染 + per-profile calibration | `app.py:4218`，line 4272-4273 per-profile 写入正确 |
| 15 | 脚本 hash 冲突用 `-2`、`-3` 后缀 | `app.py:3907-3910` |
| 16 | `parse_prediction()` front matter 优先 + body Platform 降级 | 实现中 |
| 17 | 旧稿默认 `douyin_speech` + `legacy_inferred=true` + `rubric_version=null` | `app.py:2888` `infer_script_target_form()` |
| 18 | 验证脚本 `tools/verify_content_profile_split.py` | 存在，6 函数，exit code 0/1 |
| 19 | 迁移脚本 `tools/migrate_content_profiles.py` | 存在，支持 `--dry-run` |
| 20 | 前端动态维度，无硬编码 ER/HP/QL | `ContentLab.tsx:632` 从 API 加载 |
| 21 | `derivations/` 目录 + 并发安全 | `Derivation_LOCK` + per-candidate 文件 |
| 22 | Score cache per-profile 结构 | 代码就绪，首次打分后创建 |
| 23 | `calibration_samples` per-profile 正确写入 | `app.py:4272-4273`，`append_retro` 写 `pst["calibration_samples"]` |

---

### 未完成或缺失 ✗

#### P1-1: `parse_profile_dimension_scores()` 不存在

方案要求 (line 538): "`parse_profile_dimension_scores()` 必须支持 snake_case 维度 ID，例如 `hook=3 oral_flow=4`，不能继续只匹配大写 2-3 字母。"

**实际**: 只有旧的 `parse_dimension_scores()` (`app.py:3381`)，正则 `\b([A-Z]{2,3})\s*=\s*([0-5])\b`，只能匹配 `ER=3 HP=4`，完全无法解析 `hook=3 oral_flow=4`。

**影响**: 任何依赖从文本解析新维度分数的路径（prediction 文件读取、AI 响应解析）会失败。需要确认是否有调用方依赖此函数解析新格式。

**修复**: 新增 `parse_profile_dimension_scores(target_form, text)`，从 `profile_dimensions(target_form)` 构建正则。

---

#### P1-2: `strip_script_front_matter()` 不存在

方案要求 (line 882): 四个函数之一：`strip_script_front_matter(text: str) -> str`

**实际**: 只有 `parse_front_matter()` (`app.py:2854`)，返回 `tuple[dict, str]`。虽然没有 `strip_script_front_matter`，但 `parse_front_matter` 返回的第二个元素就是 body text。调用方可以直接用 `parse_front_matter(text)[1]`。

**影响**: 如果方案文档被其他 codex goal 用作 API 参考，调用 `strip_script_front_matter()` 会失败。当前 `app.py` 内部通过 `parse_front_matter` 工作正常。

**修复**: 增加别名：
```python
def strip_script_front_matter(text: str) -> str:
    return parse_front_matter(text)[1]
```

---

#### P1-3: `GET /api/cheat/profiles/<target_form>/rubric` 端点不存在

方案要求 (line 659): 新增端点 `GET /api/cheat/profiles/<target_form>/rubric`

**实际**: 路由表 (`app.py:5043`) 只注册了 `rubric-bump`，没有 `rubric` 端点。`profile_rubric_text()` 函数已就绪但无 HTTP 端点暴露。

**影响**: 前端或 codex goal 无法通过 API 按 profile 获取 rubric 文本。

**修复**: 注册路由，调用 `profile_rubric_text(target_form)` 返回。

---

#### P1-4: 迁移脚本未迁移 `.cheat-state.json`

方案要求 (line 766): 迁移脚本职责 #1: "转换 `.cheat-state.json` 为 per-profile 结构"

**实际**: `tools/migrate_content_profiles.py` 只处理 predictions 和 score cache，不触碰 `.cheat-state.json`。文件仍然处于旧格式（`schema_version: "1.4"`，无 `profiles` key，无 `active_profiles`）。

**影响**: 运行时兼容层 `profile_state()` (`app.py:408`) 通过惰性初始化处理旧格式 —— 读取时动态创建 `profiles` 结构。服务器不会崩溃，但磁盘上的文件从未被正式迁移。如果其他工具直接读取 `.cheat-state.json` 而不经过 `profile_state()`，会读不到 per-profile 数据。

**修复**: 迁移脚本增加 state 转换逻辑，或手动执行一次性迁移。

---

#### P1-5: `delete_prediction_record()` 写全局 flat `calibration_samples`

`app.py:3827`:
```python
state["calibration_samples"] = sum(
    1 for item in remaining_predictions
    if item.get("has_retro") and not item.get("reconstructed")
)
```

这里 `state["calibration_samples"]` 是全局字段（旧格式），不是 `state["profiles"][target]["calibration_samples"]`。

**影响**: 删除 prediction 后，全局 `calibration_samples` 被更新但 per-profile 值不变。下次 `rubric_bump_profile()` 读 per-profile 值 (`app.py:4307`) 时得到的是删除前由 `append_retro()` 写入的旧值。这会导致 rubric bump 的校准样本计数不准确（删除后的计数偏高，但 retro 更新后会重新校准）。

**修复**: 改为按 `target_form` 分组计数并写入 `state["profiles"][target_form]["calibration_samples"]`。

---

### 命名不一致（不影响功能，但影响可维护性）

| 方案名称 | 实际名称 | 位置 |
|---|---|---|
| `parse_script_front_matter` | `parse_front_matter` | `app.py:2854` |
| `render_script_front_matter` | `render_front_matter` | `app.py:2873` |
| `strip_script_front_matter` | 不存在（`parse_front_matter(text)[1]` 代替） | — |
| `ensure_profile_dirs` | `ensure_data_dirs` | `app.py:379` |
| `build_prediction_user_message` | 无独立函数，inline 在 `ai_prediction_draft()` | `app.py:~3330` |
| `profile_benchmark_text` 返回的 douyin fallback | 读 `BENCHMARK_PATH`（旧 `benchmark.md`） | `app.py:496` |

---

### 未在 gate criteria 中但被正确实现的功能

- hash 冲突 `-2` 后缀 (`app.py:3907-3910`)
- `revision_actions[].targets` 启动校验 (`app.py:683-686`)
- `prediction_draft` 的 `changed_dimensions` 枚举注入 (`app.py:478-482`)
- `legacy_inferred=true` 时 `rubric_version=null` (`app.py:2890`)

---

## 逐项 gate criteria 对照（阶段 0 关键项）

从方案 line 1301-1342 选取最关键的 gate：

| Gate | 状态 | 备注 |
|---|---|---|
| `GET /api/cheat/profiles` 返回双 profile | ✓ | |
| 每个 profile 5 个 prompt 文件 | ✓ | 10 文件全部存在 |
| `load_profile_prompt` scores.required 与 dims 一致 | ✓ | |
| `load_profile_prompt` prediction_draft bucket/probabilities/predicted_actual 注入 | ✓ | |
| `validate_startup` 缺文件 fail-fast | ✓ | |
| `validate_startup` revision_actions targets 校验 | ✓ | |
| `coerce_profile_scores` DIMENSION_MISMATCH 拒绝 | ✓ | `DimensionMismatchError` |
| 同一 script 双 profile 打分不覆盖 | ✓ | |
| cache rubric_version mismatch → miss | ✓ | |
| bump 后旧 cache expired | ✓ | |
| `--dry-run` 不修改文件 | ✓ | |
| `create_cheat_script` rubric_version 从 state 读 | ✓ | |
| 旧稿 legacy_inferred + rubric_version=null | ✓ | |
| `get_script_payload` hash/body_hash/full_hash | ✓ | |
| front matter 改后 body_hash 不变 | ✓ | |
| derivation 写入失败回滚 script | ✓ | |
| `append_retro` wechat 含 avg_article_read_time | ✓ | 按 retro_fields 渲染 |
| `parse_prediction` front matter 优先于 Platform | ✓ | |
| compose prompt 不含旧 ER/HP/QL 串 | ✓ | |
| compose 含 source_platform/source_type | 待验证 | 需确认 user message 结构 |
| ai_prediction_draft 含 build_prediction_user_message | △ | inline 实现，未提取函数 |
| `verify_content_profile_split.py` 通过 | 待运行 | 脚本存在但未执行 |

---

## 总结

**实现完成度: ~90%**

核心数据正确性底座已全部落地。AI prompt 分流、打分缓存隔离、per-profile 维度校验、front matter 读写、并发安全 derivation 这些最关键的部分都正确实现。

5 项未完成交付:
- 2 个缺失函数 (`parse_profile_dimension_scores`, `strip_script_front_matter`)
- 1 个缺失端点 (`GET .../rubric`)
- 1 个迁移遗漏 (`.cheat-state.json` 未转换)
- 1 个 per-profile 写入遗漏 (`delete_prediction_record` 写全局 calibration_samples)

这些都不影响服务器正常启动和基本闭环流程。但如果 codex goal 依赖方案文档中的函数名和端点名做集成，会遇到 `AttributeError` 或 404。
