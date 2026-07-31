# Phase 4 — 发布、T+N 实绩与复盘

## 用户闭环

```text
只读正式 PredictionVersion
  → 抖音登记拍摄 / 微信确认发布成稿
  → 登记发布
  → waiting / due / overdue
  → 自动精确匹配或手工录入 PerformanceSnapshot
  → AI 草稿（可选）+ 用户 review
  → 保存 Retro
  → 隔离的 RetroObservation
```

工作台复用 ContentLab 的“复盘”页和 FormalPredictionWorkspace 的正式预测，不增加一级导航，也不实现自动发布或定时发布。

## 真相源与不可变模型

Phase 4 的唯一新真相源是 `data/publish-retro/`：

- `production-events/`：`production-event.v1`。抖音事件类型为 `shoot`，保存拍摄时间、最终拍摄稿快照/hash 和相对正式预测稿的 diff；微信事件类型为 `publication_copy_confirmation`，保存发布成稿确认，不使用视频拍摄术语。
- `publish-events/`：`publish-event.v1`。保存稳定 event id、Prediction/Version、平台、URL、可选 external content id、发布时间、T+N 到期时间、来源和审计。
- `performance-snapshots/`：`performance-snapshot.v1`。保存 profile 完整指标、snapshot 时间、T+N、来源、证据引用、可用性、缺失字段、质量和原始证据引用。
- `retro-drafts/`：AI 复盘草稿收据；消费后不能重复绑定，不是最终判断。
- `retros/`：`retro.v1`。保存不可变预测副本对照、所选 snapshots、选择依据、用户 review、模型审计、early 标记与 calibration 资格。
- `observations/`：`retro-observation.v1`。只存未来 bump 可消费的候选观察，`blind_scorer_visible=false`。

正式事件只追加。ProductionEvent、PublishEvent 和 Retro 的纠错都必须引用当前有效记录并填写原因，写入新的 superseding 记录；旧记录永久保留。发布事件不支持硬删除。同一预测版本、相同发布信息重复提交会幂等返回原 event；不同信息没有 supersede 时返回冲突。

## 生命周期约束

- 只有未作废正式 Prediction 的最新 PredictionVersion 可登记制作与发布。
- 发布必须绑定当前有效 ProductionEvent。作废预测、旧版本或发生实质改稿的 ProductionEvent 均不能发布或复盘。
- 稿件 diff 策略是 `normalized_character_sequence_matcher.v1`：标题和正文去首尾空白、折叠连续空白后连接，使用 `difflib.SequenceMatcher(autojunk=false)` 计算字符相似度，`changed_ratio = 1 - similarity_ratio`。`changed_ratio >= 0.30` 视为实质变化，必须重新评分并追加 prediction v2/redo；旧版本不改写。
- 微信成稿与抖音拍摄稿使用同一可验证阈值。低于阈值可继续，但 diff、hash 和策略仍保存在事件中供审计。
- `RETRO_WINDOW_DAYS` 来自 profile，当前抖音和微信默认均为 3。`due_at = published_at + N days`。
- 到期前为 `waiting`；到期日为 `due`；之后且未复盘为 `overdue`；存在 Retro 后为 `retrospected`。
- 到期前保存 Retro 必须显式二次确认，并保存 `early_retro=true`。

## 实绩来源与降级

两个 profile 都有严格的手工录入路径。请求字段必须与 profile 的 `retro_fields` 完全相同；计数必须为非负整数，比例必须在 0–1，所有数值必须有限，并保留证据引用和 high/medium/low 质量。

微信自动回收复用 owned account 数据：当前登录账号、已验证 fakeid、发布登记 external content id、文章 identity 和 `mp_backend` 指标来源必须准确一致。标题猜测、不确定匹配或缺少可验证阅读数时拒绝写 snapshot。

抖音自动回收只复用本地 collector 已存在的 `sec_user_id + aweme_id` 作品记录；aweme id 必须等于发布登记 external content id。当前能力不承诺后台自动刷新，缺少播放指标时拒绝伪装成功并提示手工录入。

同一次发布可以保存多个 snapshot。Retro 明确保存以下一种选择依据：

- `latest_available`：所选 primary snapshot 必须是当前最新保存快照；
- `latest_at_or_after_due`：必须存在到期后快照，且 primary 必须是其中最新一条；
- `selected_by_user`：用户明确勾选一个或多个快照。

## 复盘与 calibration 资格

AI 只能根据不可变 PredictionVersion、所选 PerformanceSnapshot、评论和受众备注生成草稿。用户必须 review 后才能保存。Retro 并列保存原 scores/composite、bucket、概率、reason、anchors、counterfactuals、hypothesis，以及实际档位、结果、verified、disproved、关键偏差、受众接收、新观察和 review 结论；它不会写回 PredictionVersion。

只有 genuinely blind、非 reconstructed、未作废且 primary snapshot 至少 medium 质量并含 views 的样本可进入 calibration：

- 正常 high 质量：权重 `1.0`；
- 正常 medium 质量：权重 `0.8`；
- early high：权重 `0.5`；early medium：权重 `0.4`；
- low/unusable、reconstructed、非 blind 或作废：不合格，权重 `0`，保留原因。

同一发布只有第一条合格 Retro 增加 calibration sample，superseding retro 不重复计数。旧 Markdown prediction/retro 和已发布历史导入继续按 reconstructed 只读展示，不进入 blind 预测准确率，也不形成第二套可变真相。

## Blind 隔离

Phase 1 blind scorer 的 payload 白名单不变，只包含待评分稿件、target/content form、干净 rubric schema 和模型选择。ProductionEvent、PublishEvent、PerformanceSnapshot、Retro、评论、样本名、证据和 RetroObservation 均不进入 blind scorer payload。

观察只写 `data/publish-retro/observations/`，不写 `rubric_notes.md`、profile rubric 或 prompt。本阶段只积累和展示候选观察，不修改权重、维度、rubric 版本，也不触发全量重打。

## 下一阶段接口

未来 rubric bump 可以只读取 `calibration_eligible=true` 的 Retro 及其 observation，并按 `eligibility.weight` 降权 early/medium 样本。任何实际 bump、全量重打、跨模型升级审核和 rubric 版本变更均不属于 Phase 4。
