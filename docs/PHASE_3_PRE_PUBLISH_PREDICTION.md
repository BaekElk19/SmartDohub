# Phase 3 — 正式发布前预测

## 能力边界

阶段三把“内容质量评分”和“发布前表现预测”拆成两条明确的、可审计的路径：

```text
最终稿 → blind-score 临时预览 → 显式保存 ScoreRun
      → 选择未作废且未绑定的 ScoreRun
      → blind gate（发布状态 + 未看后验数据）
      → AI 生成 prediction draft
      → 用户 review
      → 显式保存 PredictionVersion（正式承诺）
```

AI 永远只负责生成草稿。没有显式保存的 ScoreRun、没有通过后端 blind gate，或者稿件 hash 与当前最终稿不一致，都不能进入正式预测。

## 新真相源与模型

正式预测的唯一可变真相源是 `data/formal-predictions/<prediction_id>/`：

- `record.json`：`prediction-record.v1`，包含稳定 `pr_<sha256>` prediction id、content id、target form、版本索引、作废状态和审计事件；
- `versions/pv_<sha256>.json`：`prediction-version.v1`，每个版本只写一次，包含稿件快照/hash、ScoreRun 与 AI 原始评分、用户 override 采用结果、rubric/model 证据、bucket、完整概率、reason、factors、anchors、counterfactuals、hypothesis、calibration、prediction basis、blind status、创建时间和版本审计；
- `data/prediction-drafts/pd_<id>.json`：临时 AI 草稿收据。保存后标记 consumed，不是正式承诺。

ScoreRun 保存 `prediction_link` 后视为进入预测闭环：不能作废，也不能继续 append override。后续调整必须重新评分、保存新 ScoreRun，并通过“追加到 prediction 的下一个版本”入口；旧版本永久保留。预测作废只接受带原因的 `POST /api/cheat/formal-predictions/<id>/void`，不删除 record 或 version 文件。

## Blind 协议

生成和保存两次都要求后端收到：

```json
{
  "confirmed": true,
  "target_published": false,
  "posterior_data_seen": false
}
```

`posterior_data_seen=true` 或确认缺失会被拒绝；已发布但未看数据可标记 `confirmed_no_data_seen_after_publish`。目标内容的播放、阅读、点赞、评论、分享、后台截图和评论内容都属于后验数据，本阶段不提供 reconstructed retro。

blind scorer 的输入白名单保持 Phase 1/2 不变：稿件快照、target form、rubric 定义/schema 和模型选择。预测生成只可读取校准样本数量和不含目标后验的聚合历史锚点，不回写或污染原始 blind ScoreRun。

## Cold-start 诚实策略

`calibration_samples < 5` 时：

- UI 明确写“内容质量评分 ≠ 发布前表现预测”；
- anchors 必须显式写 N/A 及原因；
- 概率最高档位不得超过 45%，至少三个 bucket 非零；
- reason/factors/anchors/counterfactuals/hypothesis 不得制造精确播放或阅读数字；
- 输出方向性 bet 与低 confidence，不输出精确流量中枢。

达到 5 条校准样本后才允许完整历史锚点上下文和更集中概率。所有 bucket 概率仍必须严格合计 100%。

## Markdown 兼容边界

现有 `data/predictions/*.md`（包括已发布后导入的 reconstructed 样本）不被删除、覆盖或自动重写。`GET /api/cheat/formal-predictions` 将它们作为 `legacy_markdown` 只读兼容列表返回；它们不是正式 JSON Prediction/Version 的可变真相源，也不会被拿来绕过 blind gate。旧 Markdown 的物理删除接口已关闭。

## 下一阶段接口（本阶段不实现）

- 拍摄登记、发布登记和 T+N 提醒；
- 真实表现回收与独立 retro 记录；
- rubric bump、Persona、热点和自动发布。

未来 retro 应写独立追加记录，并只引用 `prediction_id` / `prediction_version_id`，不能修改任何 PredictionVersion 字段。
