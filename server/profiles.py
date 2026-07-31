"""Content profiles and target_form helpers."""
from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

from server.errors import DimensionMismatchError, api_error
from server.paths import DATA_ROOT, PROMPTS_DIR, RUBRICS_DIR, RUBRIC_VERSIONS_DIR, BENCHMARK_PATH, CHEAT_STATE_PATH

PROFILE_ALIASES = {
    "douyin": "douyin_speech",
    "douyin_speech": "douyin_speech",
    "speech": "douyin_speech",
    "opinion-video": "douyin_speech",
    "wechat": "wechat_article",
    "wechat_article": "wechat_article",
    "article": "wechat_article",
}
CONTENT_PROFILES: dict[str, dict[str, Any]] = {
    "douyin_speech": {
        "id": "douyin_speech",
        "label": "抖音口播",
        "platform": "douyin",
        "rubric_file": "douyin_speech.md",
        "bump_min_calibration_samples": 10,
        "retro_window_days": 3,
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
            "句子偏短，允许停顿标记，但不要加入拍摄说明到正文之外。",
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
        "id": "wechat_article",
        "label": "微信文章",
        "platform": "wechat",
        "rubric_file": "wechat_article.md",
        "bump_min_calibration_samples": 10,
        "retro_window_days": 3,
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
            "正文要有小段落和清晰递进，避免只有情绪和金句。",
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


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def read_text(path: Path, default: str = "") -> str:
    if not path.exists():
        return default
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return default

def canonical_target_form(value: Any, *, required: bool = True) -> str:
    text = str(value or "").strip()
    if not text:
        if required:
            raise api_error("MISSING_TARGET_FORM", "判断类接口必须显式传入 target_form。")
        return "douyin_speech"
    target = PROFILE_ALIASES.get(text)
    if not target or target not in CONTENT_PROFILES:
        raise api_error("UNKNOWN_TARGET_FORM", f"未知 target_form: {text}", {"target_form": text})
    return target


def get_profile(target_form: Any) -> dict[str, Any]:
    return CONTENT_PROFILES[canonical_target_form(target_form)]


def formal_rubric_version(target_form: Any, rubric_version: str | None = None) -> dict[str, Any] | None:
    target = canonical_target_form(target_form)
    version = str(rubric_version or profile_rubric_version(target)).strip()
    path = RUBRIC_VERSIONS_DIR / target / f"{version}.json"
    item = read_json(path, None)
    if not isinstance(item, dict) or item.get("schema_version") != "rubric-definition.v1":
        return None
    return item


def profile_dimensions(target_form: Any, rubric_version: str | None = None) -> dict[str, dict[str, Any]]:
    formal = formal_rubric_version(target_form, rubric_version)
    if formal and isinstance(formal.get("dimensions"), dict):
        return deepcopy(formal["dimensions"])
    return deepcopy(get_profile(target_form)["dimensions"])


def profile_dimension_labels(target_form: Any, rubric_version: str | None = None) -> dict[str, str]:
    return {dim_id: dim["label"] for dim_id, dim in profile_dimensions(target_form, rubric_version).items()}


def profile_state(state: dict[str, Any], target_form: Any) -> dict[str, Any]:
    target = canonical_target_form(target_form)
    profiles = state.setdefault("profiles", {})
    profile = profiles.setdefault(target, {})
    profile.setdefault("rubric_version", state.get("rubric_version") or "v0")
    profile.setdefault("calibration_samples", 0)
    profile.setdefault("historical_samples", 0)
    profile.setdefault("benchmark_status", state.get("benchmark_status") or "none")
    return profile


def profile_rubric_version(target_form: Any, state: dict[str, Any] | None = None) -> str:
    state = state if isinstance(state, dict) else read_json(CHEAT_STATE_PATH, {})
    return str(profile_state(state, target_form).get("rubric_version") or "v0")


def public_profiles() -> dict[str, Any]:
    profiles = deepcopy(CONTENT_PROFILES)
    for target, profile in profiles.items():
        version = profile_rubric_version(target)
        formal = formal_rubric_version(target, version)
        profile["rubric_version"] = version
        profile["dimensions"] = profile_dimensions(target, version)
        if formal:
            profile["bucket_labels"] = deepcopy(formal.get("buckets") or profile["bucket_labels"])
    return {"profiles": profiles}


def load_profile_prompt(target_form: Any, operation: str) -> dict[str, Any]:
    profile = get_profile(target_form)
    prompt_path = DATA_ROOT / str(profile["prompts"].get(operation) or "")
    if not prompt_path.exists():
        raise FileNotFoundError(f"缺少 prompt 文件: {prompt_path}")
    template = read_json(prompt_path, {})
    if not isinstance(template, dict) or not template.get("system") or not isinstance(template.get("required_json_schema"), dict):
        raise ValueError(f"prompt 文件格式错误: {prompt_path}")
    template = deepcopy(template)
    schema = template.setdefault("required_json_schema", {})
    schema_props = schema.setdefault("properties", {})
    dims = profile_dimensions(target_form)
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
        buckets = list(profile["bucket_labels"])
        retro_fields = list(profile["retro_fields"])
        schema_props["bucket"] = {"type": "string", "enum": buckets}
        schema_props["probabilities"] = {
            "type": "object",
            "required": buckets,
            "additionalProperties": False,
            "properties": {bucket: {"type": "integer", "minimum": 0, "maximum": 100} for bucket in buckets},
        }
        schema_props["predicted_actual"] = {
            "type": "object",
            "required": [field["id"] for field in retro_fields],
            "additionalProperties": False,
            "properties": {field["id"]: {"type": "number", "description": field["label"]} for field in retro_fields},
        }
    if operation == "revise_by_dimensions":
        schema_props["changed_dimensions"] = {
            "type": "array",
            "items": {"type": "string", "enum": list(dims.keys())},
        }
    return template


def profile_rubric_text(target_form: Any, rubric_version: str | None = None) -> str:
    formal = formal_rubric_version(target_form, rubric_version)
    if formal:
        lines = [f"## {formal['rubric_version']}", "", str(formal.get("guidance") or "").strip(), "", "### Dimensions", ""]
        for dim_id, dim in formal["dimensions"].items():
            lines.append(f"- **{dim_id} / {dim.get('label')}** (weight {dim.get('weight', 1)}): {dim.get('description')}")
        lines.extend(["", f"Formula: {formal.get('formula', {}).get('type', 'weighted_mean_scaled')}"])
        return "\n".join(lines).strip()
    profile = get_profile(target_form)
    path = RUBRICS_DIR / str(profile["rubric_file"])
    text = read_text(path)
    if not rubric_version:
        return text
    match = re.search(rf"(?ms)^##\s+{re.escape(rubric_version)}\b.*?(?=^##\s+v|\Z)", text)
    return match.group(0).strip() if match else text


def profile_benchmark_text(target_form: Any) -> str:
    target = canonical_target_form(target_form)
    text = read_text(BENCHMARK_PATH)
    if not text.strip():
        return f"暂无同 profile benchmark 数据。"
    marker = "wechat" if target == "wechat_article" else "douyin"
    sections = re.findall(r"(?ms)^##\s+(.+?)\s*$([\s\S]*?)(?=^##\s+|\Z)", text)
    matched = [f"## {title}\n{body.strip()}" for title, body in sections if marker in title.lower()]
    if matched:
        return "\n\n".join(matched)[:8000]
    if target == "wechat_article":
        return "暂无同 profile benchmark 数据。"
    return text[:8000]


def validate_prediction_probabilities(probabilities: Any, bucket_labels: list[str]) -> dict[str, int]:
    if isinstance(probabilities, list):
        probabilities = {str(item.get("label") or ""): item.get("value") for item in probabilities if isinstance(item, dict)}
    if not isinstance(probabilities, dict):
        raise DimensionMismatchError("概率分布必须是对象或 label/value 数组。", {"expected_keys": bucket_labels})
    keys = set(str(key) for key in probabilities.keys())
    expected = set(bucket_labels)
    if keys != expected:
        raise DimensionMismatchError("概率分布 bucket 与当前 profile 不匹配。", {"missing_keys": sorted(expected - keys), "unexpected_keys": sorted(keys - expected)})
    clean: dict[str, int] = {}
    for label in bucket_labels:
        try:
            value = int(probabilities.get(label) or 0)
        except Exception:
            raise DimensionMismatchError("概率值必须是整数。", {"bucket": label})
        if value < 0 or value > 100:
            raise DimensionMismatchError("概率值必须在 0 到 100 之间。", {"out_of_range_keys": [label]})
        clean[label] = value
    if sum(clean.values()) != 100:
        raise DimensionMismatchError("概率分布必须合计 100%。", {"total": sum(clean.values())})
    return clean


def coerce_profile_scores(target_form: Any, value: Any, rubric_version: str | None = None) -> dict[str, int]:
    dims = profile_dimensions(target_form, rubric_version)
    if not isinstance(value, dict):
        raise DimensionMismatchError("scores 必须是对象。", {"expected_keys": list(dims.keys())})
    source = dict(value)
    expected = set(dims.keys())
    actual = set(str(key) for key in source.keys())
    missing = sorted(expected - actual)
    unexpected = sorted(actual - expected)
    out_of_range: list[str] = []
    clean: dict[str, int] = {}
    for dim_id, dim in dims.items():
        raw = source.get(dim_id)
        if isinstance(raw, dict):
            raw = raw.get("score")
        try:
            score = int(raw)
        except Exception:
            out_of_range.append(dim_id)
            continue
        if score < int(dim["min"]) or score > int(dim["max"]):
            out_of_range.append(dim_id)
            continue
        clean[dim_id] = score
    if missing or unexpected or out_of_range:
        raise DimensionMismatchError(detail={
            "missing_keys": missing,
            "unexpected_keys": unexpected,
            "out_of_range_keys": out_of_range,
            "expected_keys": list(dims.keys()),
        })
    return clean


def composite_from_profile_scores(target_form: Any, scores: dict[str, Any], rubric_version: str | None = None) -> float:
    dims = profile_dimensions(target_form, rubric_version)
    formal = formal_rubric_version(target_form, rubric_version)
    weights = {dim_id: float(dim.get("weight", 1) or 1) for dim_id, dim in dims.items()}
    denominator = sum(weights.values())
    if denominator <= 0:
        raise ValueError("rubric 权重总和必须大于 0。")
    scale = float((formal or {}).get("formula", {}).get("scale", 2) or 2)
    weighted = sum(int(scores.get(dim_id, 0) or 0) * weights[dim_id] for dim_id in dims)
    return round(weighted / denominator * scale, 2)


def profile_score_string(target_form: Any, scores: dict[str, Any], rubric_version: str | None = None) -> str:
    return " ".join(f"{dim}={int(scores.get(dim, 0) or 0)}" for dim in profile_dimensions(target_form, rubric_version))



