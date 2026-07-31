# Phase 5 — Rubric 进化、全量盲重打与跨模型审核

## 产品协议

规则进化是用户显式发起的高风险事务，不是后台自动调权重：

```text
合格 RetroObservation
  → 用户保存 BumpProposal / CandidateRubricDefinition
  → 用户确认模型成本
  → Channel B 对该 profile 全部合格样本重新审阅全文、逐维打分
  → 固定 RankValidation
  → 独立 Channel C 审核
  → 用户最终确认
  → 原子激活 RubricVersion + 独立 RubricMemo
```

任一硬门禁失败都保留证据并拒绝激活。页面打开、观察写入或样本达到门槛都不会自动调用模型或修改规则。

## 真相源与数据模型

Phase 5 唯一可变真相源是 gitignored 的 `data/rubric-evolution/`：

- `versions/<profile>/<version>.json`：`rubric-definition.v1`。只含通用 guidance、完整维度定义/权重、确定性公式和 bucket；激活后不可变。
- `proposals/`：`bump-proposal.v1`。保存 profile、base version/hash、候选 revision、触发观察、假设、状态和审计事件。
- `candidate-rubrics/<proposal>/revision-N.json`：完整干净候选定义。任何修改产生新 revision。
- `rescore-jobs/` 与 `rescore-results/<job>/`：持久化任务、逐样本完整维度结果、快照/hash、rubric hash、模型身份、请求摘要、尝试次数和失败状态。
- `rank-validations/`：旧/新 composite、三套 rank、delta、实际表现、资格权重、Spearman、pairwise 回归和固定阈值。
- `cross-model-audits/`：独立模型身份、脱敏输入摘要、PASS/REJECT/REVISE、异议和限制。
- `activations/` 与 `memos/`：激活事务和含真实证据的 RubricMemo。真实样本、实绩与升级理由只进入 memo，不进入正式 rubric。
- `observation-lifecycle/`：观察被吸收、推翻或仍待验证的 disposition。Phase 4 原始观察不删除，当前工作台按 disposition 清理，审计历史永久保留。

Phase 4 `retro-observation.v1` 直接充当 RubricObservation。它始终 `blind_scorer_visible=false`，不会复制到 rubric 或 Channel B 请求。

## 样本资格

每个 profile 单独建池，抖音与微信永不混排。只纳入当前有效 Retro 中满足以下条件的样本：

- Phase 4 `calibration_eligible=true`；
- 正式 PredictionVersion genuinely blind，且不是 reconstructed；
- Prediction 未作废；
- primary snapshot 为 high/medium 且存在标准 primary metric；当前两个 profile 均使用 `views`，但只在同 profile 内排序；
- 旧正式预测保存了绑定 rubric 下的 composite。

权重沿用 Phase 4：high=1.0、medium=0.8、early high=0.5、early medium=0.4。RankValidation 使用加权统计，并在逐样本表显示权重。缺失 primary metric、低质量、作废、reconstructed 或非 blind 样本只显示排除理由，不伪造 actual rank。

最小样本数来自 `CONTENT_PROFILES[profile].bump_min_calibration_samples`。不足时可以保存草稿，但不能启动 rescore、外审或激活。

## Channel B 隔离

每个请求严格只有：

```text
task
draft_snapshot {title, content, hash}
content_form / target_form
candidate_rubric_definition (clean)
required_json_schema
model_selection {profile_id}
```

请求不含实际表现、rank、Retro、评论、Observation、Persona、benchmark、其他样本或主对话。测试捕获 `call_llm_json` 下游的真实用户 payload 验证 allowlist。

每条样本必须重新审阅完整内容并返回候选 rubric 的全部维度、`confidence` 和稿件理由。composite 由后端按候选权重确定性计算；不存在“旧维度分乘新权重”或 self-scored fallback。任一样本失败即把 job 置为可恢复暂停，验证不会静默排除它。

RescoreJob 每条成功即落盘，支持进度、取消和续跑；续跑跳过已成功结果。proposal revision、rubric hash 或合格样本池 digest 变化都会让旧 job 失效，避免重复付费或复用过时证据。

### 证据绑定与并发不变量

- 一个 proposal revision 只能有一个 active RescoreJob；同 revision 的重复启动会复用现有 job，暂停 job 只能通过续跑接口恢复。
- RankValidation、Channel C 和激活都必须同时匹配 `proposal_revision`、`active_rescore_job_id`、`candidate_rubric_hash`、校准池 digest，以及上游证据的 ID；不能把不同 job 或不同 revision 的结果拼接起来。
- Channel C 返回 `revise` 或 `reject` 后，当前 revision 的审计结论不可覆盖；必须先创建新 revision，再重新全量重打、排序和外审。
- 修订、用户拒绝和激活与 proposal 写入使用同一 activation lock + proposal lock 顺序。旧 worker 在每次状态回写前重新校验绑定，发现 revision/status 已变化只能标记 `stale`，不能回写新 revision。

## 固定排序门禁

`RANK_THRESHOLD = 0.8`、`RANK_DELTA_TOLERANCE = 1` 写死在服务端且普通 UI 不可编辑。

对同 profile 的 N 个样本，按 composite/primary metric 降序计算平均并列 rank。资格权重为 `w_i`：

```text
weighted Spearman = 1 - 6 * Σ(w_i * (new_rank_i - actual_rank_i)^2)
                         / (Σw_i * (N^2 - 1))

rank consistency = Σ(w_i where |new_rank_i - actual_rank_i| <= 1) / Σw_i
```

同时检查所有“旧 composite 相对顺序与 actual 一致”的 pair；候选将任何这类 pair 反转或打成并列都属于 regression。

只有以下条件同时成立才通过：

- 全部冻结样本均有成功 Channel B 结果；
- `weighted Spearman >= 0.8`；
- `rank consistency >= 0.8`；
- pairwise regression 数量为 0；
- 样本池 digest 未变化。

统计不可判定、排序不足、样本不完整或出现 pairwise regression 均本地拒绝，不能进入 Channel C。

## Channel C 与状态机

Channel C 只在 RankValidation 通过后可发起，且正式审核要求与 Channel B **同时不同模型、不同提供商 base URL**。缺少这种配置时 proposal 保持 `waiting_external_audit`；不提供自审冒充通过的通道。

Channel C 输入包括候选通用规则、匿名 sample key 的新旧分/rank/actual rank、固定统计、脱敏观察摘要与限制。URL、凭据、评论原文和样本标题不发送。输出必须为 `pass | reject | revise`。`revise` 必须创建新 proposal revision，并重新全量重打。

主要状态：

```text
draft_insufficient_samples
  → ready_to_rescore
  → rescore_queued/running
  → rescore_paused | rank_rejected | waiting_external_audit
  → audit_rejected | audit_revision_required | ready_to_activate
  → activated | rejected_by_user
```

## 激活事务与 leak guard

激活要求同一 proposal revision 的四项证据同时成立：rescore completed、RankValidation pass、独立 Channel C pass、`user_confirmed=true`。

事务在单一 activation lock 下执行：先写不可变新版本、memo 和 activation，再原子更新 state 的 active version 指针并失效旧评分缓存。任何异常恢复 state/cache 原字节并删除本事务新建文件。旧 RubricVersion、ScoreRun、PredictionVersion、Retro 与它们的版本绑定不改写。

候选保存和激活前各运行一次 leak guard。URL、凭据、真实样本标题、实绩/actual 模式、带单位的表现数字、Retro/评论证据命中即拒绝。正式 rubric 与含实绩 RubricMemo 物理分目录保存。

## 兼容与迁移

第一次打开规则进化工作台时，系统把当前 profile 的 code-defined dimensions 与旧 Markdown 版本只读物化为 `rubric-definition.v1`，不覆盖 Markdown。此后：

- active version 指针来自 `.cheat-state.json` 的 profile state；
- `data/rubric-evolution/versions/` 是正式版本唯一可变真相源；
- Phase 1 blind scorer 按指定 active version 读取干净定义和动态维度；
- Phase 2 旧 ScoreRun 的有效 composite/override 始终按记录绑定的 rubric version 计算；
- Phase 3/4 历史 JSON 和旧 Markdown 继续只读解析；
- `POST /api/cheat/profiles/<profile>/rubric-bump` 永久返回 `RUBRIC_BUMP_GATE_REQUIRED`，不能直接加版本号。

本阶段不实现 bucket-only recalibration。候选 definition 显式携带当前 bucket，但完整 bump 不允许借 bucket 变化绕过门禁。

## 下一阶段接口

后续可以在不改变本协议的前提下增加 deterministic bucket-only 重校、离线统计导出或更多审核提供商。Persona、热点、推荐选题、更多平台、自动/定时发布和团队协作仍在范围外。
