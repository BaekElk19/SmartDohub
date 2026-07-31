# Phase 1 — 可信评分最小可用产品

## 用户流程

首次进入抖音或微信闭环工作台时，默认打开“可信评分”。用户可以粘贴一篇新稿，或从已有稿件中加载一个**正文快照**，然后明确选择内容形态与已配置模型。

一次评分返回：

- 完整的 0–5 整数维度分；
- 每一维的 `high / medium / low` 置信度和稿件内具体理由；
- 服务端确定性计算的 0–10 composite；
- 最弱的 1–2 维、总评和可执行修改建议；
- 可选择弱项生成一份未保存修改稿，再次评分并在页面并排比较原稿/修改稿及分数变化。

修改稿只有在用户点击“另存修改稿”后才写入 `scripts/`。评分预览和 AI 修订预览都不持久化。

旧发布前预测页的辅助评分也已停止写入 `script_score_cache.json`，并明确标为“预测前临时评分”；它不冒充专用 blind 边界。已有旧缓存只为向后兼容读取，不会被新的预览评分继续追加。

## 可信边界

`POST /api/cheat/blind-score` 是原生后端能力，不是 Agent Task，也不把普通 UI 模型调用伪装成隔离 sub-agent。

服务端只将以下字段送往模型：

```text
draft_snapshot { title, content }
content_form / target_form
rubric_version
clean rubric_definition
required_json_schema
model_selection { profile_id }
```

它不读取或发送历史表现、预测、复盘、评论、Persona、benchmark 实绩、发布后指标、`script_score_cache.json` 或 `.cheat-state.json`。rubric 版本和定义仅由当前 profile 的 rubric 文件解析。

模型不得返回 composite。后端先严格校验完整结构（恰好全部维度、整数 score、confidence 枚举、非空理由、summary 和 revision_notes），再使用 profile 公式计算 composite。多余字段、缺失字段或越界分数均会拒绝。

响应中的 `persistence.kind = temporary_preview` 和 `boundary.implementation = native_blind_scoring` 是事实性状态字段：前者说明没有保存，后者说明此调用是专用后端边界，而非虚假的 blind sub-agent 证据。

## Cold-start 口径

Phase 1 只给“内容结构质量”判断。没有校准样本时，页面明确不预测流量、不划分爆款档位，也不宣称“会爆”。正式发布前预测、发布、T+3d 复盘与 rubric 校准仍是独立流程，不能由临时评分隐式触发。

## 非目标与后续边界

本阶段不包含：发布状态机、T+3d 复盘、rubric bump、Persona、热点、更多平台、自动发布或任何流量预测扩张。后续如接入预测，必须维持与本接口分离的不可变盲预测记录及独立校准约束。

## 验证

`tests/test_blind_scoring.py` 覆盖：

- 出站模型 payload 的 allowlist；
- 两个 profile 的完整维度和严格结构校验；
- 整数分、confidence 和具体理由要求；
- 拒绝 extra context / 模型 composite；
- 后端计算 composite 与临时持久化状态。
