# Phase 2 — 评分历史与用户纠偏

## 产品边界

Phase 2 把 Phase 1 的临时盲评分扩展为个人评分工作台，但不改变评分调用的低副作用语义：

- `POST /api/cheat/blind-score` 仍只返回内存预览，不自动写历史；
- 只有用户点击“保存评分”后，前端才调用 `POST /api/cheat/score-runs`；
- 重复点击保存使用评分响应中的 `preview_id` 幂等命中同一条记录；
- 历史、纠偏与洞察不属于预测、发布或复盘生命周期。

## ScoreRun

评分记录保存在 gitignored 的 `data/score-runs/sr_<id>.json`，采用 `score-run.v1` schema。每条记录包含：

- 稳定 `content_id` 与正文版本 `version_id`；
- 标题、正文快照、`content_form` / `target_form`；
- rubric 版本、模型预设、模型名与供应商主机名；
- AI 原始完整 dimensions（整数分、置信度、理由）、服务端 composite、summary、revision notes；
- 原稿或修订稿来源、可选父评分记录；
- 创建/更新时间、保存/纠偏/作废审计事件；
- `preview_id` 对应的请求摘要；同一预览 ID 若携带不同内容会被拒绝；
- append-only overrides 与可选作废信息。

写入复用锁保护和原子文件替换。保存时服务端重新校验完整维度 schema、正文 hash 和 composite，不能由客户端伪造原始评分。
另存修订稿时会把评分 `content_id` 写入稿件 front matter，重新打开后仍归入同一稿件的版本组。

## 用户纠偏

纠偏只追加 `{dimension_id, score, reason?, created_at}` 事件。AI 原始分与理由永不覆盖。若同一维度多次纠偏，最新事件决定当前有效分，历史事件全部保留。纠偏后 composite 始终由后端用当前 profile 公式重算。

作废要求显式确认。Phase 2 记录当前没有预测链接，因此可以作废；文件与审计事件仍保留，默认不进入历史列表和洞察。未来若记录已进入预测闭环，本端点会拒绝作废。

## 历史与洞察

工作台可按内容形态、稿件、正文版本、模型和 rubric 筛选，并按时间、稿件、模型或 rubric 分组。详情区同时展示 AI 原始结果、最新用户纠偏和两种 composite；比较区展示任意两条记录的逐维原始分变化，并标明修订稿重评。

个人洞察只读取未作废、已明确保存的 ScoreRun：常见弱项、维度均值、常纠正维度，以及同一稿件版本和 rubric 下的模型明显分歧。少于 3 条记录时显示“样本不足”，不输出弱项或均值趋势；模型分歧必须有同版本双模型评分。这里不产生流量预测。

## Blind boundary

数据流是单向隔离的：

```text
draft snapshot + clean rubric + model selection
                  |
                  v
          /api/cheat/blind-score  ---> temporary preview
                                               |
                                      explicit save only
                                               v
                                      data/score-runs/
                                               |
                                    history / overrides / insights
```

`build_blind_score_request` 继续使用严格 allowlist。它不读取 `data/score-runs/`，模型实际 HTTP 请求中不包含 score runs、overrides、insights、predictions、retros、comments、Persona、benchmark 或发布后信息。`tests/test_blind_scoring.py` 捕获真实模型 HTTP body 验证该边界；`tests/test_score_history.py` 验证保存、幂等、append-only 纠偏、作废和样本门槛。

## 明确不包含

本阶段不正式化发布前预测，不新增拍摄/发布状态机、T+3d 复盘、rubric bump、Persona、热点、新平台或自动发布。
