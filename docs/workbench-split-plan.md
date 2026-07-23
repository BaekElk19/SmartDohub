# SmartDohub 工作台拆分计划

## 背景

SmartDohub 当前已经有两类采集入口：

- 抖音：博主 metadata、视频下载、音频转写、公开互动数据。
- 微信公众号：账号文章索引、全文抓取、后台表现数据、历史复盘样本。

但内容工作台仍主要使用同一套观点短视频评分维度。这个设计把两个不同问题混在一起：

- 素材从哪里来。
- 最终要输出成什么形态。

这会导致同一个素材在产品里变得拧巴。例如一条抖音视频可能是为了写公众号文章准备的素材；一篇公众号文章也可能被拆成抖音口播稿。素材来源不能决定评分标准，输出形态才决定评分、修订、预测和复盘方式。

## 第一性原则

素材采集和素材管理可以共享；从“选题判断”开始必须按输出形态分流。

```text
素材来源：抖音 / 微信公众号 / 手动粘贴 / MD 导入
输出形态：抖音口播 / 微信文章
```

### 不受输出标准影响

- 抖音采集
- 微信采集
- 视频下载
- 音频转写
- 文章全文抓取
- 手动保存素材
- MD 导入素材

这些环节只负责把素材拿回来，不判断最终发到哪里。

### 受输出标准影响

- 选题评分
- 初稿生成
- 终稿打分
- 按指标补稿
- 发布前预测
- 发布后复盘
- rubric 升级

这些环节都必须知道目标输出形态。

## 核心约束

这次拆分首先要防止静默数据错位。无人值守执行时，最危险的不是接口报错，而是系统成功运行但把微信文章分数当成抖音口播分数、把抖音样本写进微信校准池。

因此 UI 拆分之前必须先落地五个底座：

1. 所有判断类接口必须显式接收并校验 `target_form`。
2. 稿件、预测、复盘、缓存都必须写出 `target_form`。
3. 打分缓存必须按 `script_path + target_form` 分区存储，并在读取时校验 `rubric_version`；版本不一致必须视为 cache miss。
4. `.cheat-state.json` 必须支持 per-profile 状态，不能继续依赖全局单值 `content_form`。
5. 旧维度 ID、旧预测文件、旧缓存和旧稿件必须有明确迁移/兼容路径，不能靠默认值静默吞掉。

## 导航方案

目标导航：

```text
抖音 / 微信公众号 / 选题 / 抖音闭环工作台 / 微信闭环工作台 / 设置
```

页面职责：

| 一级导航 | 职责 | 不做什么 |
|---|---|---|
| 抖音 | 抖音素材采集、下载、转写、加入选题 | 不做终稿预测和口播闭环 |
| 微信公众号 | 公众号文章采集、全文抓取、刷新表现、加入选题/历史样本 | 不做终稿预测和文章闭环 |
| 选题 | 所有来源素材的共享选题池；选择输出为抖音口播或微信文章 | 不做发布前预测和复盘 |
| 抖音闭环工作台 | 口播稿打分、修订、再预测、复盘、口播 rubric 校准 | 不处理微信文章标准 |
| 微信闭环工作台 | 微信文章打分、修订、再预测、复盘、文章 rubric 校准 | 不处理口播标准 |
| 设置 | Cookie、公众号引擎、LLM 配置等 | 不承载创作闭环 |

导航实现要支持 URL hash，便于无人值守执行直接定位页面：

```text
#douyin
#wechat
#topics
#douyin-loop
#wechat-loop
#settings
```

不需要引入 react-router；用 `window.location.hash` 读写和 `hashchange` 事件即可。

## Profile 注册表

后端新增统一 registry，作为前后端和 AI prompt 的单一来源。

`rubric_profile` 和 `rubric_version` 分开定义：

- `rubric_profile` 是稳定 profile 标识，例如 `douyin_speech`、`wechat_article`，不随 bump 改名。
- `rubric_version` 是该 profile 下的规则版本，例如 `v0`、`v1`、`v2`，随 bump 递进。

Prediction 文件写入 `rubric_profile: douyin_speech` 和 `rubric_version: v1` 两个字段。State 只存每个 profile 的当前 `rubric_version`，profile 元数据从 registry 读。

```python
CONTENT_PROFILES = {
    "douyin_speech": {
        "label": "抖音口播",
        "platform": "douyin",
        "rubric_file": "douyin_speech.md",
        "bump_min_calibration_samples": 10,
        "cold_start_strategy": "benchmark_guided",
        "dimensions": {
            "hook": {"id": "hook", "label": "前 3 秒锁定", "description": "前 3 秒是否能锁住观众。", "min": 0, "max": 5, "weakness_threshold": 3},
            "oral_flow": {"id": "oral_flow", "label": "口语顺滑", "description": "是否顺口、像人能自然说出来。", "min": 0, "max": 5, "weakness_threshold": 3},
            "retention_beats": {"id": "retention_beats", "label": "留存节奏", "description": "中途是否有节奏点、转折、悬念。", "min": 0, "max": 5, "weakness_threshold": 3},
            "emotional_charge": {"id": "emotional_charge", "label": "情绪代入", "description": "情绪是否具体、有代入。", "min": 0, "max": 5, "weakness_threshold": 3},
            "social_naming": {"id": "social_naming", "label": "现象命名", "description": "是否命名了一个群体现象或时代问题。", "min": 0, "max": 5, "weakness_threshold": 3},
            "quotability": {"id": "quotability", "label": "可复述金句", "description": "是否有可复述、可截图的句子。", "min": 0, "max": 5, "weakness_threshold": 3},
            "shootability": {"id": "shootability", "label": "可拍性", "description": "是否能拍，有画面、动作、停顿或镜头执行点。", "min": 0, "max": 5, "weakness_threshold": 3},
        },
        "prompts": {
            "compose": "prompts/douyin_speech/compose.json",
            "score_script": "prompts/douyin_speech/score_script.json",
            "score_candidate": "prompts/douyin_speech/score_candidate.json",
            "prediction_draft": "prompts/douyin_speech/prediction_draft.json",
            "revise_by_dimensions": "prompts/douyin_speech/revise_by_dimensions.json",
        },
        "revision_rules": [
            {"dimension": "hook", "rule": "强化前 3 秒，让冲突、悬念或具体代价在第一句出现。"},
            {"dimension": "oral_flow", "rule": "把书面句式改成口语短句，朗读检查卡顿点。"},
            {"dimension": "retention_beats", "rule": "增加中途转折、问题推进或节奏点，避免一段平铺到底。"},
            {"dimension": "emotional_charge", "rule": "补具体情境、人物处境和情绪代价。"},
            {"dimension": "social_naming", "rule": "把个案上升为可命名的群体现象或时代问题。"},
            {"dimension": "quotability", "rule": "提炼可复述、可截图的句子，但避免口号堆叠。"},
            {"dimension": "shootability", "rule": "增加可拍动作、停顿、镜头提示或画面锚点。"},
        ],
        "revision_actions": [
            {"label": "强化前 3 秒", "targets": ["hook"], "description": "重写开头，让观众立刻知道冲突和代价。"},
            {"label": "改顺口", "targets": ["oral_flow"], "description": "把长句和书面句改成口语短句。"},
            {"label": "加节奏点", "targets": ["retention_beats"], "description": "补中段转折、反问和递进。"},
            {"label": "压缩到 60 秒", "targets": ["oral_flow", "retention_beats"], "description": "删掉解释性枝节，保留主线。"},
            {"label": "增强可拍性", "targets": ["shootability"], "description": "补镜头、动作、停顿或现场画面。"},
        ],
        "compose_requirements": [
            "成稿必须是可直接朗读的口播稿，不写成公众号文章。",
            "开头第一句必须承担 hook，前 3 秒给出冲突、悬念或具体代价。",
            "显式兼顾当前 profile 的维度，尤其是 hook、oral_flow、retention_beats 和 shootability。",
            "句子偏短，允许停顿标记，但不要加入拍摄说明到正文之外。"
        ],
        "bucket_labels": ["底部", "基础盘", "命中", "小爆", "大爆"],
        "retro_fields": [
            {"id": "views", "label": "播放"},
            {"id": "likes", "label": "点赞"},
            {"id": "comments", "label": "评论"},
            {"id": "collects", "label": "收藏"},
            {"id": "shares", "label": "转发"},
            {"id": "completion_rate", "label": "完播率"},
        ],
    },
    "wechat_article": {
        "label": "微信文章",
        "platform": "wechat",
        "rubric_file": "wechat_article.md",
        "bump_min_calibration_samples": 10,
        "cold_start_strategy": "conservative",
        "dimensions": {
            "title_promise": {"id": "title_promise", "label": "标题承诺", "description": "标题是否给出明确阅读承诺。", "min": 0, "max": 5, "weakness_threshold": 3},
            "opening_ease": {"id": "opening_ease", "label": "开头进入", "description": "开头是否自然进入，不硬怼读者。", "min": 0, "max": 5, "weakness_threshold": 3},
            "readability": {"id": "readability", "label": "耐读性", "description": "段落、句长、信息密度是否耐读。", "min": 0, "max": 5, "weakness_threshold": 3},
            "structure": {"id": "structure", "label": "论证结构", "description": "论证是否递进，而不是情绪平铺。", "min": 0, "max": 5, "weakness_threshold": 3},
            "evidence": {"id": "evidence", "label": "证据可信度", "description": "事实、案例、数据是否可信。", "min": 0, "max": 5, "weakness_threshold": 3},
            "insight": {"id": "insight", "label": "信息增量", "description": "是否有信息增量或判断增量。", "min": 0, "max": 5, "weakness_threshold": 3},
            "finish_value": {"id": "finish_value", "label": "读完价值", "description": "读完后是否值得收藏、转发、引用。", "min": 0, "max": 5, "weakness_threshold": 3},
        },
        "prompts": {
            "compose": "prompts/wechat_article/compose.json",
            "score_script": "prompts/wechat_article/score_script.json",
            "score_candidate": "prompts/wechat_article/score_candidate.json",
            "prediction_draft": "prompts/wechat_article/prediction_draft.json",
            "revise_by_dimensions": "prompts/wechat_article/revise_by_dimensions.json",
        },
        "revision_rules": [
            {"dimension": "title_promise", "rule": "重新拟定标题，给出明确阅读承诺，避免空泛判断。"},
            {"dimension": "opening_ease", "rule": "重写导语，让读者自然进入，不用连续强怼开场。"},
            {"dimension": "readability", "rule": "拆分长段落，缩短句子，降低信息密度峰值。"},
            {"dimension": "structure", "rule": "重排段落，形成问题、解释、证据、结论的递进。"},
            {"dimension": "evidence", "rule": "补事实来源、案例、数据或可核验细节，削弱空判断。"},
            {"dimension": "insight", "rule": "提炼超出素材摘要的新判断或新解释框架。"},
            {"dimension": "finish_value", "rule": "强化结尾的行动价值、收藏价值或转发理由。"},
        ],
        "revision_actions": [
            {"label": "降低阅读阻力", "targets": ["readability", "opening_ease"], "description": "拆段、缩句、降低连续情绪输出。"},
            {"label": "重排结构", "targets": ["structure"], "description": "重组论证顺序，让段落递进更清楚。"},
            {"label": "补证据链", "targets": ["evidence"], "description": "补数据、案例、来源或可核验细节。"},
            {"label": "优化标题导语", "targets": ["title_promise", "opening_ease"], "description": "让标题和开头更像文章入口。"},
            {"label": "削弱口播腔", "targets": ["readability", "structure"], "description": "减少短视频式连续攻击和口号句。"},
        ],
        "compose_requirements": [
            "成稿必须是微信公众号文章，不写成口播稿。",
            "标题必须给出明确阅读承诺，导语要自然进入。",
            "显式兼顾当前 profile 的维度，尤其是 readability、structure、evidence 和 insight。",
            "正文要有小段落和清晰递进，避免只有情绪和金句。"
        ],
        "bucket_labels": ["底部", "基础盘", "命中", "小爆", "大爆"],
        "retro_fields": [
            {"id": "views", "label": "阅读"},
            {"id": "likes", "label": "点赞/在看"},
            {"id": "shares", "label": "分享"},
            {"id": "collects", "label": "收藏"},
            {"id": "avg_article_read_time", "label": "平均阅读时长"},
            {"id": "read_subscribe_user", "label": "关注转化"},
            {"id": "finish_read_rate", "label": "读完率"},
        ],
    },
}
```

每个 dimension 必须定义 `id`、`label`、`description`、`min`、`max`、`weakness_threshold`。`coerce_profile_scores()`、composite 计算、前端弱项识别、`ai_revise_script_by_dimensions()` 的 `target_dimensions` 校验和 fallback 都按 dimension 级配置执行，不再使用全局 0-5、`<=3` 或 `CHEAT_DIMENSIONS`。

`bump_min_calibration_samples` 是 profile 初始策略值，不是不可变常数。抖音和微信可以从 10 开始，但后续可根据各自校准节奏独立调整；调整必须只影响对应 profile。

Registry 中不得保留运行时占位符。阶段 0 结束时，`prompts` 指向的文件、`revision_rules`、`revision_actions`、`compose_requirements`、`bucket_labels`、`retro_fields`、`bump_min_calibration_samples`、`cold_start_strategy` 都必须有可执行值。

Prompt 从独立 JSON 文件加载，不在 registry 大对象里硬编码长文本。每个文件必须包含：

```python
PROMPTS_DIR = DATA_ROOT / "prompts"
```

Registry 中的 prompt 路径相对 `DATA_ROOT` 解析，例如 `prompts/douyin_speech/score_script.json` 对应 `SmartDohub/data/prompts/douyin_speech/score_script.json`。

```json
{
  "system": "当前 profile 的系统提示词，必须写明目标形态、评分口径和禁止混用其他 profile。",
  "required_json_schema": {
    "type": "object",
    "required": ["scores", "rationale"],
    "properties": {
      "scores": {
        "type": "object",
        "description": "由 load_profile_prompt() 注入当前 profile 的具体 dimension key，不允许直接把这个模板发给 LLM。"
      },
      "rationale": {"type": "string"}
    }
  }
}
```

`required_json_schema` 是模板，不是最终发给 LLM 的 schema。`load_profile_prompt(target_form, operation)` 必须在运行时读取 profile dimensions，并把 `scores` 替换为具体 key：

```python
def load_profile_prompt(target_form, operation):
    profile = get_profile(target_form)
    template = read_json(DATA_ROOT / profile["prompts"][operation])
    dims = profile_dimensions(target_form)
    schema_props = template["required_json_schema"].setdefault("properties", {})

    if "scores" in schema_props:
        schema_props["scores"] = {
            "type": "object",
            "required": list(dims.keys()),
            "additionalProperties": False,
            "properties": {
                dim_id: {
                    "type": "integer",
                    "minimum": dim["min"],
                    "maximum": dim["max"],
                    "description": dim["label"],
                }
                for dim_id, dim in dims.items()
            },
        }

    if "reasons" in schema_props:
        schema_props["reasons"] = {
            "type": "object",
            "required": list(dims.keys()),
            "additionalProperties": False,
            "properties": {dim_id: {"type": "string"} for dim_id in dims},
        }

    if operation == "prediction_draft":
        buckets = profile["bucket_labels"]
        retro_fields = profile["retro_fields"]
        schema_props["bucket"] = {"type": "string", "enum": buckets}
        schema_props["probabilities"] = {
            "type": "object",
            "required": buckets,
            "additionalProperties": False,
            "properties": {
                bucket: {"type": "integer", "minimum": 0, "maximum": 100}
                for bucket in buckets
            },
        }
        schema_props["predicted_actual"] = {
            "type": "object",
            "required": [field["id"] for field in retro_fields],
            "additionalProperties": False,
            "properties": {
                field["id"]: {"type": "number", "description": field["label"]}
                for field in retro_fields
            },
        }

    return template
```

调用 `load_profile_prompt("douyin_speech", "score_script")` 后，`scores.required` 必须严格等于 `["hook", "oral_flow", "retention_beats", "emotional_charge", "social_naming", "quotability", "shootability"]`。微信 profile 同理，必须严格等于微信 7 个维度 ID。任何 profile 外 key 都由 JSON schema 和 `coerce_profile_scores()` 双重拒绝。

`coerce_profile_scores(target_form, value)` 的行为必须是“拒绝”，不是“剥离”：

- 输入缺少任一当前 profile 维度：返回/抛出 `DIMENSION_MISMATCH`。
- 输入包含任一 profile 外维度：返回/抛出 `DIMENSION_MISMATCH`，错误 detail 包含 `unexpected_keys`。
- 输入值超出该维度 `min/max`：返回/抛出 `DIMENSION_MISMATCH`，错误 detail 包含 `out_of_range_keys`。
- 只有 key 集合与当前 profile dimensions 完全一致且值在范围内，才返回规范化后的 scores。

禁止沿用旧 `coerce_scores()` 那种遍历已知维度、静默忽略未知 key 的行为。无人值守执行宁可失败，也不能悄悄吞掉旧维度或 LLM 自创维度。

五类 operation 的最小约束：

| operation | system 必须包含 | schema 必须约束 |
|---|---|---|
| `compose` | 根据素材和当前 profile 生成目标形态稿件，不把来源平台当成输出平台 | 返回可保存稿件正文、标题建议、使用的素材 ID 和简短创作说明 |
| `score_script` | 盲评终稿，只按当前 profile 的 rubric 和 dimensions 打分，不参考旧 ER/HP/QL/NA/AB/SR/SAT | `scores` 覆盖当前 profile 全部维度；不得出现 profile 外维度 |
| `score_candidate` | 评估素材是否适合派生成当前输出形态，不把来源平台当成输出平台 | `scores` 覆盖当前 profile 全部维度，并返回 `fit_reason` |
| `prediction_draft` | 根据当前 profile 的 bucket、retro_fields、benchmark/cold_start_strategy 做发布前预测 | `bucket` 必须属于 `bucket_labels`；`probabilities` 的 key 必须来自 `bucket_labels` 且总和 100；`predicted_actual` 的 key 必须来自 `retro_fields` |
| `revise_by_dimensions` | 只围绕 `target_dimensions` 和 profile 修订规则改稿，不改成另一种输出形态 | 返回 `revised_text`、`changed_dimensions`，且 `changed_dimensions` 必须来自当前 profile |

返回稿件正文的字段名必须固定：

- `compose` 返回 `script_text`。
- `revise_by_dimensions` 返回 `revised_text`。
- 其他 operation 不返回稿件正文。

禁止实现时自行发明 `body`、`content`、`draft`、`article` 等替代字段名。

五类 prompt 文件的最小示例，以下以 `douyin_speech` 为例，其他 profile 仿此结构并替换目标形态、维度语义和输出约束。

`prompts/douyin_speech/compose.json`：

```json
{
  "system": "你是 SmartDohub 的稿件生成器。当前输出形态是 douyin_speech。根据 candidates、rubric_text、profile_dimensions 和 compose_requirements 生成一篇可直接朗读的口播稿。不要因为素材来自抖音就复刻原视频，也不要写成微信公众号文章。必须返回严格 JSON。",
  "required_json_schema": {
    "type": "object",
    "required": ["title", "script_text", "used_candidate_ids", "compose_note"],
    "properties": {
      "title": {"type": "string"},
      "script_text": {"type": "string"},
      "used_candidate_ids": {"type": "array", "items": {"type": "string"}},
      "compose_note": {"type": "string"}
    }
  }
}
```

`prompts/douyin_speech/score_script.json`：

```json
{
  "system": "你是 SmartDohub 的内容 rubric 盲打分器。只根据 script_text 和 rubric_text 打分，不推测实际播放、点赞、评论等后验数据。当前输出形态是 douyin_speech，必须按口播稿标准判断，禁止使用微信文章或旧 ER/HP/QL/NA/AB/SR/SAT 标准。必须返回严格 JSON，维度 key 由 schema 注入。",
  "required_json_schema": {
    "type": "object",
    "required": ["scores", "reasons", "summary"],
    "properties": {
      "scores": {"type": "object", "description": "由 load_profile_prompt() 注入维度 key"},
      "reasons": {"type": "object", "description": "每个维度一句解释，key 与 scores 一致"},
      "summary": {"type": "string"}
    }
  }
}
```

`prompts/douyin_speech/score_candidate.json`：

```json
{
  "system": "你是 SmartDohub 的选题适配评估器。判断素材是否适合派生成 douyin_speech，不要因为素材来自抖音就默认适合口播，也不要推测发布后的真实数据。只输出当前 profile 维度分数和适配理由。",
  "required_json_schema": {
    "type": "object",
    "required": ["scores", "fit_reason", "risks"],
    "properties": {
      "scores": {"type": "object", "description": "由 load_profile_prompt() 注入维度 key"},
      "fit_reason": {"type": "string"},
      "risks": {"type": "array", "items": {"type": "string"}}
    }
  }
}
```

`prompts/douyin_speech/prediction_draft.json`：

```json
{
  "system": "你是 SmartDohub 的发布前预测器。只能基于当前 profile 的 rubric 分数、稿件文本、同 profile benchmark 和 cold_start_strategy 估计表现。bucket 必须来自 profile bucket_labels；predicted_actual 只能使用 profile retro_fields。probabilities 用百分比整数表达，总和必须为 100。",
  "required_json_schema": {
    "type": "object",
    "required": ["bucket", "probabilities", "predicted_actual", "rationale"],
    "properties": {
      "bucket": {"type": "string", "description": "由后端注入 enum=bucket_labels"},
      "probabilities": {"type": "object", "description": "key 为 bucket_labels，value 为 0-100 整数，总和 100"},
      "predicted_actual": {"type": "object", "description": "key 必须来自 profile retro_fields"},
      "rationale": {"type": "string"}
    }
  }
}
```

`prompts/douyin_speech/revise_by_dimensions.json`：

```json
{
  "system": "你是 SmartDohub 的按弱项补稿器。只围绕 target_dimensions 和当前 profile revision_rules 改稿，保留原稿主旨，不改成微信文章。不要输出解释性长报告，只返回可直接保存的新稿和改动摘要。",
  "required_json_schema": {
    "type": "object",
    "required": ["revised_text", "changed_dimensions", "change_summary"],
    "properties": {
      "revised_text": {"type": "string"},
      "changed_dimensions": {"type": "array", "items": {"type": "string"}, "description": "必须来自当前 profile dimensions"},
      "change_summary": {"type": "string"}
    }
  }
}
```

`ai_prediction_draft()` 必须通过专用 builder 组装 user message，不能只把 `cold_start_strategy` 当作裸字符串塞进去：

```python
def build_prediction_user_message(target_form, script_payload, scores):
    profile = get_profile(target_form)
    strategy = profile["cold_start_strategy"]
    strategy_instruction = {
        "benchmark_guided": "参考同 profile benchmark 和历史复盘样本作为预测锚点。",
        "conservative": (
            "当前 profile 缺少足够 benchmark。预测分布必须偏向保守，默认集中在底部和基础盘。"
            "只有在证据、结构、读完价值和账号适配度都明显超出当前基线时，才给命中或以上。"
        ),
    }.get(strategy, f"未知 cold_start_strategy '{strategy}'，默认保守预测。")
    dims = profile_dimensions(target_form)
    return {
        "target_form": target_form,
        "rubric_text": profile_rubric_text(target_form),
        "dimensions": {dim_id: dim["label"] for dim_id, dim in dims.items()},
        "scores": scores,
        "bucket_labels": profile["bucket_labels"],
        "retro_fields": profile["retro_fields"],
        "benchmark_text": profile_benchmark_text(target_form),
        "metadata": {"cold_start_strategy": strategy},
        "strategy_instruction": strategy_instruction,
        "script_text": script_payload["text"],
    }
```

`metadata.cold_start_strategy` 只用于日志和调试；LLM 的实际行为指令来自 `strategy_instruction`。`dimensions` 只发送 `{id: label}` 简单映射，完整 dimension dict 留在后端校验逻辑中，避免 LLM 混淆 schema 和元数据。

`profile_benchmark_text(target_form)` 必须显式定义：

```python
def profile_benchmark_text(target_form):
    profile = get_profile(target_form)
    state = read_json(CHEAT_STATE_PATH, {})
    profile_state = (state.get("profiles") or {}).get(target_form, {})
    if profile_state.get("benchmark_status") == "none":
        return "暂无同 profile benchmark 数据。"
    if profile_state.get("benchmark_status") == "imported" and profile_state.get("benchmark_name"):
        bench_path = DATA_ROOT / "benchmarks" / f"{target_form}.md"
        if bench_path.exists():
            return read_text(bench_path)[:8000]
        if target_form == "douyin_speech" and BENCHMARK_PATH.exists():
            return read_text(BENCHMARK_PATH)[:8000]
    return "暂无同 profile benchmark 数据。"
```

Douyin 可以兼容读取旧 `BENCHMARK_PATH`；微信文章没有同 profile benchmark 时只能返回“暂无同 profile benchmark 数据。”，不能读取抖音 benchmark。

`validate_prediction_probabilities(probabilities, bucket_labels)` 必须二次校验总和：

```python
def validate_prediction_probabilities(probabilities, bucket_labels):
    missing = [bucket for bucket in bucket_labels if bucket not in probabilities]
    extra = [bucket for bucket in probabilities if bucket not in bucket_labels]
    total = sum(probabilities.get(bucket, 0) for bucket in bucket_labels)
    if missing or extra or total != 100:
        raise ProfileError(
            code="DIMENSION_MISMATCH",
            message="prediction probabilities 必须覆盖当前 profile buckets 且总和为 100。",
            detail={"missing": missing, "extra": extra, "total": total, "required_total": 100},
        )
    return probabilities
```

不再允许沿用旧逻辑静默替换为默认分布。`ai_prediction_draft()` 可以自动重试一次 LLM；重试后仍不合法时返回结构化 `DIMENSION_MISMATCH`，不得保存 prediction。

`ai_prediction_draft()` 调用顺序：`prompt = load_profile_prompt(target_form, "prediction_draft")`，`user_message = build_prediction_user_message(...)`，然后发送 `prompt.system`、`user_message` 和注入后的 `prompt.required_json_schema`。微信 cold-start 必须在自然语言指令里明确“保守预测”，不能只依赖 schema 约束。

新增端点：

```text
GET /api/cheat/profiles
```

返回活跃 profile 列表、维度定义、bucket、修订动作和复盘字段。前端不得继续硬编码维度数组。

### 判断类接口

所有判断类 POST 端点必须接收 `target_form`：

- `POST /api/cheat/candidates/compose-script`
- `POST /api/cheat/candidates/<id>/ai-score`
- `POST /api/cheat/candidates/ai-score-batch`
- `POST /api/cheat/ai-score`
- `POST /api/cheat/ai-revision`
- `POST /api/cheat/ai-prediction`
- `POST /api/cheat/predictions`
- `POST /api/cheat/retro`

校验规则：

- 缺少 `target_form`：400。
- 未知 `target_form`：400。
- 请求里的分数字段与 profile 维度不一致：400，不允许静默吞字段。
- `save_prediction()` 中 script 的 `target_form` 与请求不一致：400。

候选评分必须支持按目标形态分别评分。同一个 candidate 可以同时有 `composite (douyin_speech:v0)` 和 `composite (wechat_article:v0)`，旧 `composite (v0)` 只能作为 legacy 显示，不能参与新闭环排序。

### 统一错误格式

所有 profile 校验错误使用统一 JSON：

```json
{
  "ok": false,
  "error": {
    "code": "UNKNOWN_TARGET_FORM",
    "message": "target_form 'unknown_type' 不在活跃 profile 列表中。",
    "detail": {
      "received": "unknown_type",
      "valid": ["douyin_speech", "wechat_article"]
    }
  }
}
```

最小错误码集合：

- `MISSING_TARGET_FORM`
- `UNKNOWN_TARGET_FORM`
- `DIMENSION_MISMATCH`
- `SCRIPT_TARGET_FORM_MISMATCH`
- `RUBRIC_BUMP_NOT_READY`
- `DERIVATION_WRITE_FAILED`

错误码到 HTTP 状态码的映射固定如下：

| error code | HTTP status | 说明 |
|---|---:|---|
| `MISSING_TARGET_FORM` | 400 | 请求缺少必填 `target_form` |
| `UNKNOWN_TARGET_FORM` | 400 | `target_form` 不在 active profiles 中 |
| `DIMENSION_MISMATCH` | 400 | 分数字段缺失、越界或包含 profile 外维度 |
| `SCRIPT_TARGET_FORM_MISMATCH` | 400 | script 目标形态与请求不一致 |
| `RUBRIC_BUMP_NOT_READY` | 409 | 校准样本不足，暂不能 bump |
| `DERIVATION_WRITE_FAILED` | 500 | script 已创建但派生记录写入失败，需要回滚 |

## 维度迁移策略

现有实现和历史文件使用旧维度：

```text
ER / HP / QL / NA / AB / SR / SAT
```

新 profile 使用新维度 ID：

```text
douyin_speech:
hook / oral_flow / retention_beats / emotional_charge / social_naming / quotability / shootability

wechat_article:
title_promise / opening_ease / readability / structure / evidence / insight / finish_value
```

旧维度不是简单改名，不能把旧分数自动当成新分数。迁移策略：

- `CHEAT_DIMENSIONS` 降级为 `LEGACY_DIMENSIONS`，只用于读取旧文件和 legacy 显示。
- 所有新评分、修订、预测和复盘必须从 profile registry 读取维度列表。
- 新增 `map_legacy_dimension_id_to_profile(target_form, old_id) -> new_id | None`，仅供人工迁移提示和兼容报告使用，不自动生成正式新分数。
- 旧 score cache 迁入 `douyin_speech` 时标记 `legacy_dimensions: true` 和 `migrated: true`，UI 必须提示“旧维度缓存，仅供参考，请重新打分”。
- 旧预测文件里的 `ER=...` 分数只用于历史展示，不用于新 profile composite。

后端需要替换所有全局维度函数：

- `composite_from_scores()` -> `composite_from_profile_scores(target_form, scores)`
- `score_string()` -> `profile_score_string(target_form, scores)`
- `coerce_scores()` -> `coerce_profile_scores(target_form, value)`
- `parse_dimension_scores()` -> `parse_profile_dimension_scores(target_form, text)`

`parse_profile_dimension_scores()` 必须支持 snake_case 维度 ID，例如 `hook=3 oral_flow=4`，不能继续只匹配大写 2-3 字母。

## 两套输出标准

### 抖音口播 profile

Profile id：

```text
douyin_speech
```

评分维度：

| 维度 | 说明 |
|---|---|
| hook | 前 3 秒是否能锁住观众 |
| oral_flow | 是否顺口、像人能自然说出来 |
| retention_beats | 中途是否有节奏点、转折、悬念 |
| emotional_charge | 情绪是否具体、有代入 |
| social_naming | 是否命名了一个群体现象或时代问题 |
| quotability | 是否有可复述、可截图的句子 |
| shootability | 是否能拍，有画面、动作、停顿或镜头执行点 |

修订动作：

- 强化前 3 秒
- 改顺口
- 加节奏点
- 压缩到 60 秒
- 增强可拍性

预测/复盘字段：

| 字段 | 说明 |
|---|---|
| views | 播放 |
| likes | 点赞 |
| comments | 评论 |
| collects | 收藏 |
| shares | 转发 |
| completion_rate | 完播率，后续可选 |

### 微信文章 profile

Profile id：

```text
wechat_article
```

评分维度：

| 维度 | 说明 |
|---|---|
| title_promise | 标题是否给出明确阅读承诺 |
| opening_ease | 开头是否自然进入，不硬怼读者 |
| readability | 段落、句长、信息密度是否耐读 |
| structure | 论证是否递进，而不是情绪平铺 |
| evidence | 事实、案例、数据是否可信 |
| insight | 是否有信息增量或判断增量 |
| finish_value | 读完后是否值得收藏、转发、引用 |

修订动作：

- 降低阅读阻力
- 重排结构
- 补证据链
- 优化标题导语
- 削弱口播腔

预测/复盘字段：

| 字段 | 说明 |
|---|---|
| views | 阅读 |
| likes | 点赞/在看 |
| shares | 分享 |
| collects | 收藏 |
| avg_article_read_time | 平均阅读时长 |
| read_subscribe_user | 关注转化 |
| finish_read_rate | 读完率，后续可选 |

## Rubric 文件

不再把所有 profile 写进同一个 `rubric_notes.md`。每个 profile 使用独立 rubric 文件，避免 AI 打分时同时看到两套标准。

路径解析基准：

```python
RUBRICS_DIR = DATA_ROOT / "rubrics"
```

推荐路径：

```text
SmartDohub/data/rubrics/douyin_speech.md
SmartDohub/data/rubrics/wechat_article.md
SmartDohub/data/rubrics/legacy_opinion_video_v0.md
```

兼容策略：

- 现有根目录 `rubric_notes.md` 不能直接复制为 `douyin_speech.md`。它按 ER/HP/QL/NA/AB/SR/SAT 组织，与新维度不一致。
- 旧 `rubric_notes.md` 归档为 `legacy_opinion_video_v0.md`，仅供人类参考和迁移说明。
- 阶段 0 必须从头编写 `douyin_speech.md` 和 `wechat_article.md` starter rubric，即使先是简要版。
- AI prompt 只发送当前 profile 的 rubric 文件内容，禁止回退到旧 `rubric_notes.md`。
- 后续 `rubric bump` 必须明确 `target_form`，只改对应 rubric 文件。

`profile_rubric_text(target_form, rubric_version=None)` 行为：

- `rubric_version=None`：读取 state 中该 profile 当前版本，只返回当前生效版本段。
- `rubric_version="v0"`：只返回 `## v0` 段。
- `rubric_version="v1"`：只返回 `## v1` 段。
- 如果文件中还没有版本段，整个文件视为 `v0`。

Rubric 文件使用 `## v0`、`## v1` 这样的二级标题分段。AI prompt 必须写明“当前生效的 rubric 版本是 vN，只参考该版本段”。Bump 追加新版本段后，旧段保留作历史，但不发送给常规打分/修订/预测。

`cheat_dashboard()` 不再返回全局 `rubric_text` 作为新 UI 依据。新增按 profile 获取 rubric 的端点：

```text
GET /api/cheat/profiles/<target_form>/rubric
```

或者在 dashboard 中返回 `rubrics[target_form]` 的 per-profile 文本；禁止继续用单一 `RUBRIC_PATH` 驱动新闭环。

## 启动完整性校验

新增 `ensure_profile_dirs()` 和 `validate_startup()`，在 `app.py` 初始化时执行。必要目录由程序负责创建，必要文件缺失则 fail-fast。

```python
def ensure_profile_dirs():
    RUBRICS_DIR.mkdir(parents=True, exist_ok=True)
    PROMPTS_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_ROOT / "derivations").mkdir(parents=True, exist_ok=True)


def validate_startup():
    ensure_profile_dirs()
    errors = []
    for target_form, profile in CONTENT_PROFILES.items():
        rubric_path = RUBRICS_DIR / profile["rubric_file"]
        if not rubric_path.exists():
            errors.append(f"Missing rubric: {rubric_path}")
        dims = profile.get("dimensions", {})
        for action in profile.get("revision_actions", []):
            for target in action.get("targets", []):
                if target not in dims:
                    errors.append(f"Invalid revision_action target '{target}' in {target_form}")
        for operation, rel_path in profile["prompts"].items():
            prompt_path = DATA_ROOT / rel_path
            if not prompt_path.exists():
                errors.append(f"Missing prompt: {prompt_path}")
                continue
            data = read_json(prompt_path, {})
            if not data.get("system") or not data.get("required_json_schema"):
                errors.append(f"Invalid prompt structure: {prompt_path}")
    if errors:
        raise RuntimeError("Startup validation failed:\n" + "\n".join(f"  - {e}" for e in errors))
```

缺失 10 个 prompt 文件、2 个 rubric 文件，或 prompt 文件缺少 `system` / `required_json_schema` 时，服务器必须拒绝启动并输出明确文件列表。无人值守流程不得在缺文件状态下继续进入选题或闭环页面。

## 状态文件

`.cheat-state.json` 不再依赖全局单值 `content_form`、`rubric_version`、`calibration_samples`。

目标结构：

```json
{
  "schema_version": "1.5",
  "active_profiles": ["douyin_speech", "wechat_article"],
  "profiles": {
    "douyin_speech": {
      "rubric_version": "v0",
      "calibration_samples": 0,
      "baseline_views": null,
      "benchmark_status": "imported",
      "benchmark_name": "小天fotos",
      "benchmark_sample_count": 3,
      "consecutive_directional_errors": []
    },
    "wechat_article": {
      "rubric_version": "v0",
      "calibration_samples": 0,
      "baseline_views": null,
      "benchmark_status": "none",
      "benchmark_name": null,
      "benchmark_sample_count": 0,
      "consecutive_directional_errors": []
    }
  }
}
```

兼容读取：

- 如果旧 state 缺少 `profiles`，初始化两个 profile。
- 旧 `content_form=opinion-video` 映射到 `douyin_speech`。
- 旧 `rubric_version` 和 `calibration_samples` 复制到 `douyin_speech`，微信 profile 从 v0 开始。
- 旧 benchmark 字段复制到 `douyin_speech`，`wechat_article` 默认为无 benchmark。

AI prediction draft 按 `target_form` 选择 benchmark 文本。微信文章无 benchmark 时，prompt 明确写入“暂无微信文章 benchmark 数据”，不能发送抖音对标账号内容。

Cold-start 预测策略按 profile registry 的 `cold_start_strategy` 执行：

- `benchmark_guided`：有 benchmark 时，以同 profile 的历史样本和对标账号为主要锚点。
- `conservative`：无 benchmark 时，预测分布默认靠近“底部/基础盘”，只有在证据、结构和阅读价值都明显高于当前账号基线时才给“命中”以上。

微信文章初期默认 `conservative`，避免 rubric 高分被直接解释为传播高预期。

## 数据模型调整

短期不做物理目录迁移。继续使用现有 `scripts/` 和 `predictions/`，通过元数据逻辑分区。

明确决策：不拆成 `scripts/douyin/`、`scripts/wechat/`。物理目录迁移会破坏现有 prediction 引用、score cache key 和删除检查，收益低于风险。

迁移采用“一次性迁移脚本 + 运行时兼容兜底”的方式，不做全量懒迁移。

新增：

```text
SmartDohub/tools/migrate_content_profiles.py
```

迁移脚本职责：

1. 转换 `.cheat-state.json` 为 per-profile 结构。
2. 转换 `script_score_cache.json` 为 per-profile 结构，并标记 legacy。
3. 为可安全改写的 prediction 文件追加 `target_form`、`platform`、`rubric_profile`、`rubric_version` 字段。
4. 生成迁移报告，列出已迁移文件、默认映射文件、需要人工审核文件。

迁移脚本必须支持干跑：

```text
python tools/migrate_content_profiles.py --dry-run
```

`--dry-run` 只输出报告，不写入任何文件；报告必须包含将被改写的 state/cache/prediction 文件、将被标记 legacy 的 cache 条目、需要人工处理的文件，以及预计创建的目录。正式迁移不加 `--dry-run`，写入前仍要按下面的“可安全改写”规则逐项校验。

“可安全改写”的判定标准必须固定，不能由实现者临场判断：

- 文件编码为 UTF-8 或 UTF-8-BOM。
- 文件包含 `**Script Path**:` 或 `**Wechat Article ID**:` 中至少一个结构标记。
- 文件没有已有的 `target_form`、`rubric_profile`、`rubric_version` 字段，避免重复追加。若只存在部分 profile 字段，视为“半迁移文件”，不自动改写。
- 文件能被 `parse_prediction()` 解析出原始正文和 metadata。
- 改写必须先写临时文件再原子替换；任何异常都保留原文件，并写入迁移报告的“需人工处理”列表。

不可安全改写的 prediction 文件保持原样，由运行时兼容逻辑读取。迁移报告必须把“半迁移文件”单独分组，列出已有字段和缺失字段，例如 `existing=["target_form"]`、`missing=["rubric_profile","rubric_version"]`，让无人值守 goal 能区分“完全旧文件”和“上次迁移中断留下的部分字段文件”。

运行时函数只做异常兜底：如果遇到缺少 `target_form` 的旧稿或旧预测，按兼容规则推断并在响应中标记 `legacy_inferred: true`，不在每次读取时重复改写文件。

### Candidate

现有 `candidates.md` 保持作为素材池正文存储，新增旁路索引记录派生关系，不在 markdown 中做复杂行级编辑。

推荐新增：

```text
SmartDohub/data/derivations/
SmartDohub/data/derivations/<candidate_id>.json
```

结构：

```json
[
  {
    "target_form": "douyin_speech",
    "script_path": "scripts/...",
    "prediction_path": null,
    "created_at": "2026-05-30T00:00:00Z",
    "script_created": true
  }
]
```

派生写入必须处理并发安全。采用 per-candidate 文件，不使用全局 `data/derivations.json`，避免多个无人值守 goal 并行执行时 read-modify-write 覆盖彼此记录。

- `compose-script` 内部先创建 script，再写 `data/derivations/<candidate_id>.json`。
- 写入单个 candidate 文件时仍要使用进程内线程锁；如果未来改回全局 JSON，则必须增加文件锁。
- 写入方式为读取当前 candidate 文件、追加记录、写临时文件、原子替换。
- 如果 derivation 写入失败，删除本次创建的 script 文件，并返回 `DERIVATION_WRITE_FAILED`。
- 不允许留下有 script 文件但没有 derivation 记录的孤儿状态。

Candidate 标准字段：

```json
{
  "id": "candidate id",
  "source_platform": "douyin|wechat|manual|md",
  "source_type": "video|article|note",
  "source_url": "",
  "title": "",
  "snapshot_text": ""
}
```

候选 AI 评分 user message 必须显式传入 `source_platform` 和 `source_type`，让 prompt 能判断“素材来源”和“目标输出形态”的关系：

```python
{
    "target_form": target_form,
    "candidate": {
        "id": candidate.id,
        "source_platform": candidate.source_platform,
        "source_type": candidate.source_type,
        "title": candidate.title,
        "snapshot_text": candidate.snapshot_text,
    },
    "dimensions": {dim_id: dim["label"] for dim_id, dim in profile_dimensions(target_form).items()},
    "rubric_text": profile_rubric_text(target_form),
}
```

`ai_score_candidate()` 和批量评分都必须使用同一结构，不能只把 candidate 正文丢给 LLM。

候选评分字段：

```text
- **composite (douyin_speech:v0)**: 7.14 (hook=4 oral_flow=3 ...)
- **composite (wechat_article:v0)**: 6.00 (title_promise=3 readability=4 ...)
- **composite (v0)**: 6.57 (legacy ER=3 HP=4 ...)
```

### Script

稿件创建时必须写出 `target_form`。采用轻量 front matter；解析逻辑只需支持本文档定义的 key，不要求完整 YAML 语法。

```yaml
---
target_form: douyin_speech
rubric_profile: douyin_speech
rubric_version: v0
source_candidate_ids:
  - abc123
variant_group_id: oa-feishu-topic
---
```

必须新增：

- `parse_script_front_matter(text: str) -> dict`
- `strip_script_front_matter(text: str) -> str`
- `render_script_front_matter(metadata: dict) -> str`
- `script_body_hash(text: str) -> str`
- `next_available_script_path(base_path: Path) -> Path`

改造要求：

- `create_cheat_script()` 接收 `target_form`，从 `.cheat-state.json` 读取该 profile 当前 `rubric_version`，写入 front matter。禁止硬编码 `rubric_version: "v0"`。
- `create_cheat_script()` 生成文件名时如果 `{date}_{hash}_{title}.md` 已存在，使用微递增后缀 `{date}_{hash}_{title}-2.md`、`-3.md`，不得抛 `FileExistsError`。
- `compose_script_from_candidates()` 接收 `target_form` 并传给 `create_cheat_script()`。
- `get_script_payload()` 返回剥离 front matter 后的 `text`，并附带 `target_form`、`rubric_profile`、`rubric_version`、`legacy_inferred`、`hash`、`body_hash`、`full_hash`。
- `list_cheat_scripts()` 和 `get_cheat_script_detail()` 返回每条记录的 `target_form` 和 `legacy_inferred`。
- 手动粘贴最终稿时必须选择目标形态。
- 旧稿无 `target_form` 时默认 `douyin_speech`，返回 `legacy_inferred=true`，`rubric_version=null`，UI 必须提示这是兼容推断值。
- UI 允许手动改旧稿的目标形态；确认后写回 front matter，`legacy_inferred` 变为 `false`。
- `script_hash` 和 prediction 校验 hash 只基于 `strip_script_front_matter()` 后的正文计算，避免仅修改 front matter 导致历史 prediction hash 失配。

`get_script_payload()` 返回值规格：

```python
{
    "path": "scripts/example.md",
    "title": "example",
    "text": "正文，不含 front matter",
    "hash": "body sha256 for new prediction",
    "body_hash": "same as hash, explicit alias for new code",
    "full_hash": "full file sha256 for legacy compatibility",
    "target_form": "douyin_speech",
    "rubric_profile": "douyin_speech",
    "rubric_version": "v1",
    "legacy_inferred": False,
    "char_count": 1200,
}
```

新 prediction 保存和校验使用 `body_hash` / `hash`。`full_hash` 只给旧 prediction 兼容和迁移报告使用，不能作为新闭环的判断依据。

对 `legacy_inferred=true` 且 `rubric_version=null` 的旧稿，`save_prediction()` 跳过 script rubric_version 一致性检查，但 prediction 文件必须写入当前 state 中该 profile 的 `rubric_version`。这样旧稿可以进入新预测闭环，但不会被误认为创建时已经绑定过某个 rubric 版本。

### Prediction

预测文件必须写入：

```yaml
target_form: douyin_speech
platform: douyin
rubric_profile: douyin_speech
rubric_version: v0
```

`save_prediction()` 必须校验：

- `target_form` 存在。
- `script_path` 指向的 script 的 `target_form` 与请求一致。
- `scores` 维度属于该 profile。

`save_prediction()` 使用 `profile_score_string(target_form, scores)` 写分数行，不能再输出旧 `ER=...` 格式。

`parse_prediction()` 必须提取：

- `target_form`
- `platform`
- `rubric_profile`
- `rubric_version`

旧预测兼容：

- 先匹配 YAML/front matter 风格 key。
- 再匹配旧正文中的 `**Platform**: wechat`。
- 如果 front matter 中已有 `target_form`，则 front matter 优先；body 中的 `**Platform**` 只作为 legacy hint。
- 如果 front matter `target_form` 与 body `**Platform**` 推断结果冲突，按 front matter 解析并记录 warning，不自动改写文件。
- `Platform: wechat` 映射到 `target_form=wechat_article`。
- `Platform: douyin` 或缺失映射到 `target_form=douyin_speech`。
- 旧预测中的旧维度分数只做历史展示，不参与新 composite。

`list_cheat_predictions()` 返回值每条记录必须包含 `target_form` 和 `legacy_inferred`，否则两个闭环台无法过滤，也无法提示旧预测是推断归类。

### Retro

`append_retro()` 不再只写固定 5 个字段。它接收 `actual` 自由字段字典，再按 profile 的 `retro_fields` 渲染。

历史样本创建和普通发布后复盘共用同一字段模板，避免微信文章丢失 `avg_article_read_time`、`read_subscribe_user` 等关键指标。

### Score Cache

当前 `script_score_cache.json` 以 `script_path` 为 key，会静默覆盖不同 profile 的分数。必须改为复合 key。

推荐结构：

```json
{
  "douyin_speech": {
    "scripts/foo.md": {
      "rubric_version": "v0",
      "scores": {},
      "composite": 0,
      "updated_at": ""
    }
  },
  "wechat_article": {
    "scripts/foo.md": {
      "rubric_version": "v0",
      "scores": {},
      "composite": 0,
      "updated_at": ""
    }
  }
}
```

缓存 key 保持两层：`target_form -> script_path`。读取缓存时必须校验 entry 的 `rubric_version` 与 state 当前版本一致；不一致视为 cache miss，返回 null，并提示重新打分。不要在 rubric bump 后继续使用旧版本缓存。

过期缓存处理：

- `cached_script_score(target_form, script_path)` 发现版本不一致时返回 miss，并把 entry 标记为 `expired: true`、`expired_at`、`expired_reason: "rubric_version_mismatch"`。
- `rubric-bump` 成功后遍历当前 profile 的 cache entry，将旧版本 entry 标记为 expired；不删除文件，保留审计能力。
- UI 不展示 expired entry 为当前分数，只在历史/调试信息里展示。

迁移策略：

- 旧单 key cache 迁移为 `douyin_speech` entry。
- 迁移条目标注 `migrated: true` 和 `legacy_dimensions: true`。
- 不自动复制到 `wechat_article`，避免把口播分数伪装成文章分数。
- UI 对 migrated cache 显示“旧维度缓存，仅供参考，建议重新打分”。

## Dashboard 数据契约

`GET /api/cheat/dashboard` 是前端工作台唯一数据源，必须同步改造。`metrics` 不再暴露单值 `content_form`、`rubric_version`、`calibration_samples`、`confidence` 作为新逻辑依据。

目标结构：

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
        "wechat_article": {
            "mode": "cold-start",
            "rubric_version": "v0",
            "calibration_samples": 0,
            "confidence": "极低",
            "script_count": 2,
            "prediction_count": 0,
            "pending_retro_count": 0
        }
    }
}
```

兼容字段可以短期保留，但必须标记为 `legacy_*` 或只用于老 UI，不允许新闭环逻辑读取。

## 后端调整点

当前后端写死 `CHEAT_DIMENSIONS` 和 `DIMENSION_LABELS`。改造后：

- `CHEAT_DIMENSIONS` 改名或视为 `LEGACY_DIMENSIONS`，只用于旧文件读取。
- `DIMENSION_LABELS` 改名或视为 legacy reference。所有 AI prompt 的 `dimensions` 字段必须从 `profile_dimensions(target_form)` 构建 `{id: label}` 映射。
- 新增 `get_profile(target_form)`。
- 新增 `profile_dimensions(target_form)`。
- 新增 `profile_rubric_text(target_form)`。
- 新增 `coerce_profile_scores(target_form, value)`。
- 新增 `composite_from_profile_scores(target_form, scores)`。
- 新增 `profile_score_string(target_form, scores)`。
- 新增 `parse_profile_dimension_scores(target_form, text)`。
- 新增 `parse_script_front_matter()` 和 `strip_script_front_matter()`。
- 新增 `load_profile_prompt(target_form, operation)`，负责读取 prompt 模板并注入当前 profile 的具体 schema。
- 新增 `profile_benchmark_text(target_form)`，负责按 profile 返回 benchmark 文本并防止跨 profile 混用。
- 新增 `validate_prediction_probabilities(probabilities, bucket_labels)`，负责 prediction 概率分布二次校验。
- 新增 `validate_startup()`，负责启动时校验 profile registry、prompt 文件和 rubric 文件。

AI 端点从 profile registry 读取：

- `dimensions`
- `prompts.<operation>` 指向的 JSON 文件
- `load_profile_prompt(target_form, operation).system`
- `load_profile_prompt(target_form, operation).required_json_schema`
- `revision_rules`
- `revision_actions`
- `compose_requirements`
- `bucket_labels`
- `rubric_file`
- `retro_fields`
- per-profile benchmark
- `cold_start_strategy`

禁止在 AI prompt 里写死 ER/HP/QL/NA/AB/SR/SAT 或固定 bucket。

具体替换点：

- `compose_script_from_candidates()` 使用 `load_profile_prompt(target_form, "compose")`、`profile_rubric_text(target_form)`、`profile_dimensions(target_form)` 和 profile `compose_requirements`。
- `ai_score_script()` 使用 `load_profile_prompt(target_form, "score_script")`。
- `ai_score_candidate()` 和批量评分使用 `load_profile_prompt(target_form, "score_candidate")`。
- `ai_prediction_draft()` 使用 `load_profile_prompt(target_form, "prediction_draft")`、profile `bucket_labels`、`retro_fields`、benchmark 和 `cold_start_strategy`。
- `ai_revise_script_by_dimensions()` 使用 `load_profile_prompt(target_form, "revise_by_dimensions")`、profile `revision_rules` 和 dimension `weakness_threshold`。
- `compose_script_from_candidates()` 禁止再出现“显式兼顾 ER、HP、QL、NA、AB、SR、SAT”。

`compose_script_from_candidates()` 的 user message 必须包含：

```python
{
    "target_form": target_form,
    "rubric_text": profile_rubric_text(target_form),
    "dimensions": {dim_id: dim["label"] for dim_id, dim in profile_dimensions(target_form).items()},
    "compose_requirements": profile["compose_requirements"],
    "candidates": [
        {
            "id": candidate.id,
            "source_platform": candidate.source_platform,
            "source_type": candidate.source_type,
            "title": candidate.title,
            "snapshot_text": candidate.snapshot_text,
        }
    ],
}
```

Compose 是第 5 个 prompt operation，必须和打分、预测、修订一样从 registry + prompt 文件加载，不能保留硬编码 system prompt、硬编码 `DIMENSION_LABELS` 或旧 `RUBRIC_PATH`。

`load_profile_prompt()` 的测试契约：

- 返回的 `required_json_schema.properties.scores.required` 必须与 `profile_dimensions(target_form).keys()` 严格一致。
- `scores.properties` 中每个维度都必须带 `minimum`、`maximum`，取值来自 registry 中该维度的 `min`、`max`。
- `scores.additionalProperties` 必须为 `false`。
- 如果 schema 中存在 `reasons`，`reasons.required` 和 `reasons.properties` 的 key 集合必须与 `scores` 一致，`additionalProperties=false`。
- `prediction_draft` 还必须把 `bucket` enum 注入为当前 profile 的 `bucket_labels`，把 `probabilities` 约束为当前 profile 的 `bucket_labels`，并把 `predicted_actual` 约束为当前 profile 的 `retro_fields`。
- `probabilities` 的总和必须在 LLM 返回后做二次校验；总和不是 100 时最多自动重试一次，仍失败则返回结构化 `DIMENSION_MISMATCH`，不允许保存预测。

`confidence_label()` 可以保留函数名，但调用点必须在 per-profile 上下文中传入 `profiles[target_form].calibration_samples`。阶段 7 清理时必须检查没有任何新路径继续用旧全局 `calibration_samples` 计算 confidence。

## Rubric Bump

Rubric bump 必须按 profile 执行，新增端点：

```text
POST /api/cheat/profiles/<target_form>/rubric-bump
```

请求字段：

```json
{
  "rationale": "为什么升级",
  "proposed_changes": "具体修改",
  "audit": "optional"
}
```

行为：

- 校验 `target_form`。
- 校验对应 profile 的校准样本数达到 `bump_min_calibration_samples`；不满足时返回 409 + `RUBRIC_BUMP_NOT_READY`，响应 detail 必须包含 `required`、`current`、`remaining`。
- 在对应 rubric 文件末尾追加 `## v{N} bump — YYYY-MM-DD` 段。
- 更新 `.cheat-state.json` 中该 profile 的 `rubric_version`。
- 将该 profile 下旧 `rubric_version` 的 score cache entry 标记为 expired，不删除其他 profile 的 cache。
- 不修改其他 profile。

`GET /api/cheat/profiles` 必须返回每个 profile 的 `bump_min_calibration_samples`，让无人值守流程能判断还差多少样本。

## 前端调整点

当前 `ContentLab.tsx` 可以逐步拆分，但拆分前先定义状态契约，避免 React 状态同步 bug。

建议类型：

```ts
type WorkbenchProfileId = "douyin_speech" | "wechat_article"

type ContentProfile = {
  id: WorkbenchProfileId
  label: string
  coldStartStrategy: "benchmark_guided" | "conservative" | string
  dimensions: Array<{
    id: string
    label: string
    description: string
    min: number
    max: number
    weaknessThreshold: number
  }>
  revisionActions: Array<{
    label: string
    targets: string[]
    description: string
  }>
  bucketLabels: string[]
  retroFields: Array<{ id: string; label: string }>
  bumpMinCalibrationSamples: number
}

type LoopWorkbenchState = {
  targetForm: WorkbenchProfileId
  selectedScript: string
  scores: Record<string, number>
  selectedWeakDimensions: string[]
  predictionDraft: unknown
}
```

组件拆分方向：

```text
ContentLab.tsx
├─ TopicLab / 选题页
├─ LoopLab / 闭环通用容器
├─ DouyinLoopLab / target_form=douyin_speech 的薄封装
├─ WechatLoopLab / target_form=wechat_article 的薄封装
└─ shared/
   ├─ ScorePanel
   ├─ RevisionPanel
   ├─ PredictionPanel
   └─ PredictionList
```

`coldStartStrategy` 可用于前端展示当前预测模式；实际预测策略仍由后端 `build_prediction_user_message()` 决定，前端不得自行解释或改写该策略。

`ScorePanel` 不再使用固定维度数组，而是接收 profile。`DouyinLoopLab` 和 `WechatLoopLab` 共享底层闭环组件，只传入不同 profile。

## 选题页

选题页从原工作台里拆出来，成为一级页面。

核心职责：

- 汇总所有来源素材。
- 保留素材来源标签：抖音、微信公众号、手动、MD。
- 不把素材绑定到单一输出形态。
- 允许同一素材派生多个版本。
- 支持按 `douyin_speech` 或 `wechat_article` 分别给候选素材评分。

每个选题卡提供两个输出动作：

```text
生成抖音口播
生成微信文章
```

生成结果：

- `生成抖音口播`：调用 `compose-script`，传 `target_form=douyin_speech`，创建稿件并写入 `data/derivations/<candidate_id>.json`。
- `生成微信文章`：调用 `compose-script`，传 `target_form=wechat_article`，创建稿件并写入 `data/derivations/<candidate_id>.json`。

选题页展示派生状态来自 `data/derivations/<candidate_id>.json`：

```text
母题：OA 已死，飞书当立
来源：抖音视频 / 微信文章 / 手动笔记
已派生：
- 抖音口播稿 2 篇
- 微信文章 1 篇
```

## 工作台拆分

### 抖音闭环工作台

只展示 `target_form=douyin_speech` 的稿件和预测。

闭环流程：

```text
口播稿 -> 口播打分 -> 按弱项补稿 -> 另存修订版 -> 再打分 -> 发布前预测 -> 发布后复盘 -> 口播 rubric 校准
```

界面重点：

- 口播稿编辑区。
- 口播专用评分面板。
- 口播弱项按钮。
- 发布前播放预测。
- 抖音实绩复盘。

### 微信闭环工作台

只展示 `target_form=wechat_article` 的稿件和预测。

闭环流程：

```text
微信文章 -> 文章打分 -> 按弱项补稿 -> 另存修订版 -> 再打分 -> 发布前预测 -> 发布后复盘 -> 文章 rubric 校准
```

界面重点：

- 文章编辑区。
- 文章专用评分面板。
- 结构诊断和可读性诊断。
- 发布前阅读预测。
- 微信实绩复盘。

## 实施阶段

### 阶段 0：数据正确性底座

必须先做，完成前不拆 UI。

- 新增 `CONTENT_PROFILES` registry，维度结构包含 `min`、`max`、`weakness_threshold`。
- Registry 中填入可执行的 prompt 文件路径、`revision_rules`、`revision_actions`、`compose_requirements`、`bucket_labels`、`retro_fields`、`bump_min_calibration_samples`、`cold_start_strategy`，不得保留运行时占位符。
- 新增 `data/prompts/<profile>/<operation>.json`，每个 profile 包含 `compose`、`score_script`、`score_candidate`、`prediction_draft`、`revise_by_dimensions` 五个文件，每个文件包含 `system` 和 `required_json_schema`。
- 初始化时创建 `data/rubrics/`、`data/prompts/`、`data/derivations/`，并执行 `validate_startup()`。
- 新增 `GET /api/cheat/profiles`。
- 所有判断类接口增加必填 `target_form` 并严格校验，包括候选单篇和批量 AI 打分。
- 新增统一错误响应格式和错误码。
- 将 `CHEAT_DIMENSIONS` 降级为 `LEGACY_DIMENSIONS`，新增 profile 维度函数和旧维度迁移辅助。
- 将 `DIMENSION_LABELS` 降级为 legacy reference，AI prompt 维度映射从 profile 构建。
- 从头编写 `data/rubrics/douyin_speech.md` 和 `data/rubrics/wechat_article.md`，旧 `rubric_notes.md` 归档为 legacy。
- 新增 `RUBRICS_DIR = DATA_ROOT / "rubrics"`，并实现 `profile_rubric_text(target_form, rubric_version=None)` 的版本段过滤。
- 新增 `profile_benchmark_text(target_form)` 和 `validate_prediction_probabilities(probabilities, bucket_labels)`。
- 新增 `tools/migrate_content_profiles.py`，执行 state、score cache、prediction 元数据迁移并输出报告，必须支持 `--dry-run`。
- 新增 script front matter 解析、剥离、渲染和 `script_body_hash()` 函数。
- `create_cheat_script()`、`compose_script_from_candidates()`、`get_script_payload()`、`list_cheat_scripts()`、`get_cheat_script_detail()` 读写 `target_form`、`legacy_inferred`、`hash/body_hash/full_hash`。
- `save_prediction()`、`parse_prediction()`、`list_cheat_predictions()` 读写 `target_form`、`platform`、`rubric_profile`、`rubric_version`、`legacy_inferred`。
- `append_retro()` 按 profile 的 `retro_fields` 渲染自由字段。
- `script_score_cache.json` 改为 per-profile key，并在读取时校验 `rubric_version`；迁移旧缓存为 legacy。
- `.cheat-state.json` 增加 per-profile `profiles` 结构和 per-profile benchmark 字段。
- `cheat_dashboard()` 返回 per-profile metrics。
- 新增 `data/derivations/<candidate_id>.json`，并保证并发写入安全；script 创建和 derivation 写入失败时可回滚。
- 新增 `tools/verify_content_profile_split.py`，按脚本契约覆盖阶段 0 核心 gate。

#### 阶段 0 验收标准

以下全部通过才算阶段 0 完成：

- [ ] `GET /api/cheat/profiles` 返回 200，body 包含 `douyin_speech` 和 `wechat_article`，每个 profile 至少 7 个 dimension，且每个 dimension 有 `min/max/weakness_threshold`。
- [ ] 每个 profile 的 `prompts` 指向 `compose`、`score_script`、`score_candidate`、`prediction_draft`、`revise_by_dimensions` 五个 JSON 文件，且文件存在。
- [ ] 每个 prompt 文件都包含非空 `system` 和 `required_json_schema`，schema 约束维度 key 必须来自当前 profile。
- [ ] `load_profile_prompt("douyin_speech", "score_script")` 返回的 `scores.required` 与抖音 7 个维度 ID 严格一致，且 `additionalProperties=false`。
- [ ] `load_profile_prompt("wechat_article", "score_script")` 返回的 `scores.required` 与微信 7 个维度 ID 严格一致，且 `additionalProperties=false`。
- [ ] `load_profile_prompt(..., "score_script")` 注入的 `reasons.required` 与 `scores.required` 一致，且 `reasons.additionalProperties=false`。
- [ ] `load_profile_prompt(..., "prediction_draft")` 注入的 `bucket` enum 来自当前 profile `bucket_labels`，`probabilities` key 来自 `bucket_labels`，`predicted_actual` 字段来自当前 profile `retro_fields`。
- [ ] `profile_benchmark_text("wechat_article")` 在微信无 benchmark 时返回“暂无同 profile benchmark 数据。”，不会读取抖音 benchmark。
- [ ] `prediction_draft` 返回的 `probabilities` 总和不为 100 时不会保存 prediction；自动重试一次后仍失败则返回结构化 `DIMENSION_MISMATCH`，不静默替换默认分布。
- [ ] `validate_startup()` 在缺少任一 prompt/rubric 文件时抛出包含缺失路径的错误，文件齐全时通过。
- [ ] `validate_startup()` 对 `revision_actions[].targets` 中不存在的 dimension ID 抛出明确错误。
- [ ] 初始化会创建 `data/rubrics/`、`data/prompts/`、`data/derivations/`。
- [ ] 每个 profile 的 `revision_rules`、`revision_actions`、`compose_requirements`、`bucket_labels`、`retro_fields`、`bump_min_calibration_samples`、`cold_start_strategy` 非空。
- [ ] `POST /api/cheat/ai-score` 缺少 `target_form` 时返回 400 + `MISSING_TARGET_FORM`。
- [ ] `POST /api/cheat/ai-score` 传未知 `target_form` 时返回 400 + `UNKNOWN_TARGET_FORM`。
- [ ] 候选单篇评分和批量评分缺少 `target_form` 时返回结构化 400。
- [ ] `DIMENSION_MISMATCH` 映射 HTTP 400，`RUBRIC_BUMP_NOT_READY` 映射 HTTP 409，`DERIVATION_WRITE_FAILED` 映射 HTTP 500。
- [ ] `coerce_profile_scores()` 对包含 profile 外 key、缺少维度 key 或超出范围的输入返回/抛出 `DIMENSION_MISMATCH`，不静默剥离。
- [ ] 同一 script 先后用 `douyin_speech` 和 `wechat_article` 打分，两个分数都出现在各自 cache 分区且互不覆盖。
- [ ] cache entry 的 `rubric_version` 与 state 当前版本不一致时，读取结果为 miss。
- [ ] rubric bump 后当前 profile 的旧 cache entry 被标记为 `expired: true`，另一个 profile 不受影响。
- [ ] `tools/migrate_content_profiles.py` 能生成迁移报告，旧 flat cache 迁移后标记 `legacy_dimensions: true`。
- [ ] `python tools/migrate_content_profiles.py --dry-run` 成功运行并输出完整报告，且不修改任何文件。
- [ ] migration 只改写符合“可安全改写”条件的 prediction 文件，不符合条件的文件进入“需人工处理”报告。
- [ ] migration 对只含部分 profile 字段的半迁移 prediction 文件单独分组报告 existing/missing 字段。
- [ ] `create_cheat_script({target_form: "douyin_speech", ...})` 创建的 `.md` 文件 front matter 可被解析。
- [ ] rubric 已 bump 到 v1 时，`create_cheat_script({target_form: "douyin_speech", ...})` 写入 `rubric_version: v1`，不硬编码 v0。
- [ ] `create_cheat_script()` 遇到同名 hash 文件时写入 `-2.md`、`-3.md` 递增后缀，不抛 `FileExistsError`。
- [ ] 旧稿无 front matter 时 `get_script_payload()` 不报错，并返回 `target_form=douyin_speech`、`legacy_inferred=true`、`rubric_version=null`。
- [ ] `get_script_payload()` 返回 `hash`、`body_hash`、`full_hash`，其中 `hash == body_hash` 且 front matter 变化不会改变 `body_hash`。
- [ ] `list_cheat_scripts()` 和 `get_cheat_script_detail()` 对旧稿返回 `target_form` 和 `legacy_inferred`。
- [ ] 手动修改旧稿 `target_form` 后写回 front matter，但 `script_body_hash()` 不变化。
- [ ] `list_cheat_predictions()` 对旧预测返回 `target_form` 和 `legacy_inferred`。
- [ ] `cheat_dashboard()` 返回 `metrics.profiles.douyin_speech` 和 `metrics.profiles.wechat_article`。
- [ ] `compose-script` 成功时写入 `data/derivations/<candidate_id>.json`；模拟 derivation 写入失败时，已创建 script 被回滚删除。
- [ ] 两个并行 `compose-script` 请求写同一 candidate 的派生记录时，两个记录都保留，不发生覆盖。
- [ ] `append_retro({target_form: "wechat_article", actual: {...}})` 写入内容包含 `avg_article_read_time`。
- [ ] 旧 prediction 文件通过 `parse_prediction()` 能按 `Platform` 推断 `target_form`。
- [ ] `parse_prediction()` 对 front matter `target_form` 与 body `**Platform**` 冲突的文件按 front matter 优先解析，并记录 warning。
- [ ] `compose_script_from_candidates()` 的 prompt 不再包含旧维度串 `ER、HP、QL、NA、AB、SR、SAT`。
- [ ] `compose_script_from_candidates()` 使用 `load_profile_prompt(target_form, "compose")`，并在 user message 中包含 `source_platform`、`source_type`、`dimensions` label map、`rubric_text` 和 `compose_requirements`。
- [ ] `ai_score_candidate()` 和批量评分的 user message 包含 `source_platform`、`source_type`，不会只传 candidate 正文。
- [ ] `ai_prediction_draft()` 使用 `build_prediction_user_message()`，微信 `conservative` cold-start 会转成自然语言保守预测指令。
- [ ] `python tools/verify_content_profile_split.py --phase 0` 全部通过，按契约输出 PASS/FAIL 行并用退出码表达结果。

### 阶段 1：导航拆分

- 把现有工作台入口拆成 `选题`、`抖音闭环工作台`、`微信闭环工作台`。
- 抖音和微信公众号页面文案明确为采集入口。
- 增加 URL hash：`#topics`、`#douyin-loop`、`#wechat-loop`。
- 暂时复用现有内部组件，但所有入口必须传 `target_form`。

#### 阶段 1 验收标准

- [ ] URL hash `#topics`、`#douyin-loop`、`#wechat-loop` 可直接打开对应页面。
- [ ] 顶层导航显示 `抖音 / 微信公众号 / 选题 / 抖音闭环工作台 / 微信闭环工作台 / 设置`。
- [ ] 抖音和微信公众号页面只出现采集、下载、转写、抓取、加入选题相关动作，不出现发布前预测按钮。
- [ ] 进入两个闭环工作台时，前端请求都携带对应 `target_form`。

### 阶段 2：选题页独立

- 将候选素材列表、手动保存、MD 导入从工作台移到选题页。
- 增加 `生成抖音口播`、`生成微信文章` 两个动作。
- 选题页支持按抖音口播/微信文章分别评分候选素材。
- 生成稿件时写入 `target_form` 和 derivation 记录。
- 选题页不做发布前预测和复盘。

#### 阶段 2 验收标准

- [ ] 选题页能显示抖音、微信公众号、手动、MD 来源素材。
- [ ] 同一个 candidate 可以分别执行 `生成抖音口播` 和 `生成微信文章`。
- [ ] 两次派生都写入同一个 `data/derivations/<candidate_id>.json`，且 target_form 不同。
- [ ] 选题页能分别显示 `composite (douyin_speech:vN)` 和 `composite (wechat_article:vN)`。
- [ ] 选题页没有保存发布前预测和追加复盘的入口。

### 阶段 3：动态评分面板

- 前端从 `GET /api/cheat/profiles` 读取 profile。
- `ScorePanel` 改成动态维度。
- 弱项识别按当前 profile 维度配置计算。
- 候选素材评分和最终稿评分都使用 profile 维度。

#### 阶段 3 验收标准

- [ ] 抖音评分面板显示 `hook/oral_flow/.../shootability`。
- [ ] 微信评分面板显示 `title_promise/opening_ease/.../finish_value`。
- [ ] 弱项识别使用 profile dimension 的 `weakness_threshold`。
- [ ] 前端代码中没有新的固定 `["ER","HP","QL","NA","AB","SR","SAT"]` 维度数组驱动新 UI。

### 阶段 4：两个闭环台复用同一套闭环组件

- 抖音闭环台过滤 `target_form=douyin_speech` 的 scripts 和 predictions。
- 微信闭环台过滤 `target_form=wechat_article` 的 scripts 和 predictions。
- 两个页面共享底层组件，但传入不同 profile。
- 打分缓存读取必须带 `target_form`。

#### 阶段 4 验收标准

- [ ] `list_cheat_scripts()` 返回的 `target_form` 能让两个闭环台正确过滤。
- [ ] `list_cheat_predictions()` 返回的 `target_form` 能让两个闭环台正确过滤。
- [ ] 抖音闭环台不显示微信文章稿，微信闭环台不显示抖音口播稿。
- [ ] 两个闭环台读取同一 script 的不同 profile cache 时互不覆盖。

### 阶段 5：AI prompt 分流

- 选题生成按 target_form 输出不同结构。
- AI 打分按 profile 返回不同维度。
- AI 修订按 profile 使用不同修订动作。
- AI 预测按 profile 的 bucket、retro_fields 和 benchmark 生成判断。

#### 阶段 5 验收标准

- [ ] `target_form=douyin_speech` 的 compose prompt 使用口播 `compose_requirements`。
- [ ] `target_form=wechat_article` 的 compose prompt 使用微信文章 `compose_requirements`。
- [ ] 微信文章修订不会收到抖音旧维度或口播专用修订规则。
- [ ] 抖音预测使用抖音 benchmark；微信无 benchmark 时 prompt 明确写“暂无微信文章 benchmark 数据”。

### 阶段 6：预测、复盘和 rubric bump 分池

- prediction 写入 `target_form`、`platform`、`rubric_profile`、`rubric_version`。
- retro 更新对应 profile 的校准池。
- 微信普通复盘和微信历史样本使用同一字段模板。
- 新增 `POST /api/cheat/profiles/<target_form>/rubric-bump`。
- rubric bump 按 profile 分开。

#### 阶段 6 验收标准

- [ ] prediction 文件包含 `target_form`、`platform`、`rubric_profile`、`rubric_version`。
- [ ] 抖音 retro 只增加 `profiles.douyin_speech.calibration_samples`。
- [ ] 微信 retro 只增加 `profiles.wechat_article.calibration_samples`。
- [ ] 样本数不足时 rubric bump 返回 409 + `RUBRIC_BUMP_NOT_READY`，detail 包含 `required/current/remaining`。
- [ ] Bump 成功只追加对应 profile rubric 文件的新版本段，并只更新对应 profile 的 `rubric_version`。

### 阶段 7：兼容和清理

- 旧 `scripts/` 中无 `target_form` 的稿件默认归入 `douyin_speech`，但允许在 UI 中手动改。
- 旧 prediction 缺少 `target_form` 时按 `Platform` 字段映射，缺失则默认 `douyin_speech`。
- 现有微信历史样本归入 `wechat_article`。
- 移除对全局 `content_form` 的新写入。
- 检查 `confidence_label()` 所有调用点，确认只使用 per-profile `calibration_samples`。
- 保留 `scripts/` 和 `predictions/` 扁平目录，不做物理目录迁移。

#### 阶段 7 验收标准

- [ ] 新代码路径不再写入全局 `content_form`。
- [ ] 旧稿、旧 prediction、旧 cache 都有 legacy/migrated 标记或推断标记。
- [ ] `RUBRIC_PATH` 不再驱动新 AI 端点和新 dashboard rubric 展示。
- [ ] `confidence_label()` 不再接收旧全局 sample count；dashboard confidence 由各 profile 的 `calibration_samples` 计算。
- [ ] 扁平 `scripts/`、`predictions/` 目录仍可删除、查看、引用，不破坏已有路径。

## 测试策略

至少覆盖以下契约：

1. `target_form=douyin_speech` 的 AI 打分只返回抖音口播维度。
2. `target_form=wechat_article` 的 AI 打分只返回微信文章维度。
3. 候选单篇和批量评分缺少 `target_form` 返回结构化 400。
4. 未知 `target_form` 返回结构化 400。
5. 新维度 JSON 不会被旧 `coerce_scores()` 吞掉，profile 分数能正确计算 composite。
6. 同一稿件分别按两个 profile 打分，不会互相覆盖缓存。
7. `list_cheat_scripts()` 返回 `target_form`，两个闭环台能正确过滤稿件。
8. `parse_prediction()` 能从新字段和旧 `Platform` 字段推断 `target_form`。
9. `save_prediction()` 拒绝 script target_form 与请求 target_form 不一致的保存。
10. `append_retro()` 按 profile 渲染不同实绩字段。
11. `cheat_dashboard()` 返回 per-profile metrics。
12. `data/derivations/<candidate_id>.json` 在同一 candidate 派生两个 target_form 后能正确列出两个版本。
13. derivation 写入失败时不会留下孤儿 script。
14. `load_profile_prompt()` 注入后的 schema 与当前 profile dimensions 严格一致。
15. `validate_startup()` 对缺失 prompt/rubric 文件 fail-fast。
16. `migrate_content_profiles.py --dry-run` 不修改文件且输出完整影响报告。
17. `get_script_payload()` 的 `body_hash` 不受 front matter 修改影响。
18. `create_cheat_script()` 使用当前 profile 的 state rubric_version。
19. `coerce_profile_scores()` 对 profile 外 key、缺失 key 和越界值返回 `DIMENSION_MISMATCH`。
20. `prediction_draft` schema 注入 bucket/probabilities/predicted_actual 三类 profile 约束。
21. `compose_script_from_candidates()` 通过 `compose` prompt 文件生成稿件，不保留旧硬编码 prompt。
22. `parse_prediction()` 在 front matter 与 body Platform 冲突时 front matter 优先。
23. `ai_score_candidate()` user message 明确包含素材来源字段。
24. `profile_benchmark_text()` 只返回同 profile benchmark，微信无 benchmark 时不回退抖音。
25. `validate_prediction_probabilities()` 对总和非 100 返回结构化错误，不静默 fallback。
26. `create_cheat_script()` 同名 hash 冲突时使用递增后缀。
27. `tools/verify_content_profile_split.py` 覆盖阶段 0 核心 gate，并遵守退出码和 PASS/FAIL 输出契约。

阶段 0 的验收项较多，建议落成一个验证脚本而不是手工逐条点 UI：

验证脚本契约：

```text
python tools/verify_content_profile_split.py [--phase 0]
```

- 退出码 `0`：全部验证通过。
- 退出码 `1`：至少一项失败，stderr 输出失败项和原因。
- 默认不依赖运行中的 `app.py` 服务器，直接 import 后端模块和读取本地数据文件做静态/函数级校验。
- 每个验证函数输出一行 `PASS: <name>` 或 `FAIL: <name> - <reason>`。
- `--phase 0` 只运行阶段 0 gate；后续阶段可扩展 `--phase 1` 等参数。

```python
def verify_profile_registry_and_prompts():
    # 覆盖 profile 非空、5 类 prompt 文件存在、load_profile_prompt schema 注入、startup validation。
    ...


def verify_cache_isolation():
    # 覆盖同一 script 双 profile 打分、rubric_version mismatch miss、bump 后 expired 标记。
    ...


def verify_front_matter_and_hash():
    # 覆盖新稿 front matter、旧稿 legacy_inferred、手动改 target_form 后 body_hash 不变。
    ...


def verify_migration_contract():
    # 覆盖 --dry-run、可安全改写判定、legacy/migrated 标记和人工处理报告。
    ...


def verify_derivation_atomicity():
    # 覆盖 per-candidate derivation 写入、并行写入不覆盖、失败回滚 script。
    ...


def verify_prediction_and_compose_prompts():
    # 覆盖 prediction_draft bucket/retro/cold-start/benchmark 注入、probability 校验、compose prompt 文件和 candidate source fields。
    ...
```

验证脚本必须落地为 `tools/verify_content_profile_split.py`，用于无人值守 goal 在阶段 0 完成后一次性跑完核心 gate。

## 验收用例

1. 同一条抖音视频素材可以生成一篇口播稿和一篇微信文章。
2. 两个派生版本分别出现在不同闭环工作台。
3. 抖音闭环工作台只显示口播维度和口播修订动作。
4. 微信闭环工作台只显示文章维度和文章修订动作。
5. 同一稿件在两个 profile 下不会共用打分缓存。
6. 公众号历史样本不会污染抖音口播 rubric。
7. 抖音发布复盘不会污染微信文章 rubric。
8. 选题页不再承担发布前预测和复盘，只负责素材到目标稿件的派生。
9. URL hash 可以直接打开 `#topics`、`#douyin-loop`、`#wechat-loop`。
10. 旧稿、旧预测和旧缓存迁移后不会丢失，但会明确标记 legacy/migrated 状态。
11. `rubric_profile` 稳定不变，`rubric_version` 随对应 profile bump 递进。

## 当前决策

采用“采集入口按来源，闭环工作台按输出形态”的结构。

```text
来源采集：抖音 / 微信公众号
共享中台：选题
输出闭环：抖音闭环工作台 / 微信闭环工作台
```

执行顺序采用“先数据正确性，后 UI 拆分”。阶段 0 是硬前置，且必须包含旧维度、旧稿件、旧预测、旧缓存到新 profile 体系的转换路径，避免无人值守执行中出现分数丢失、profile 串池、复盘字段丢失和派生孤儿状态。
