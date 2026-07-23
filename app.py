#!/usr/bin/env python
from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import mimetypes
import os
import shutil
import re
import socket
import subprocess
import sys
import threading
import time
import traceback
import uuid
import zipfile
from copy import deepcopy
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import httpx

import adapters as smart_adapters
from provider_router import Provider, ProviderRouter


APP_ROOT = Path(__file__).resolve().parent
ROOT = APP_ROOT
DATA_ROOT = APP_ROOT / "data"
STATIC_ROOT = APP_ROOT / "static"
DIST_ROOT = APP_ROOT / "dist"
VENDOR_ROOT = APP_ROOT / "vendor"
VENDORED_API = VENDOR_ROOT / "Douyin_TikTok_Download_API-main"
DOUYIN_COOKIE_CONFIG = VENDORED_API / "crawlers" / "douyin" / "web" / "config.yaml"
COOKIE_SYNC_STATE = DATA_ROOT / "cookie_sync_state.json"
LLM_CONFIG_PATH = DATA_ROOT / "llm_config.json"
SCRIPT_SCORE_CACHE_PATH = DATA_ROOT / "script_score_cache.json"
RUBRICS_DIR = DATA_ROOT / "rubrics"
PROMPTS_DIR = DATA_ROOT / "prompts"
DERIVATIONS_DIR = DATA_ROOT / "derivations"
WECHAT_CONFIG_PATH = DATA_ROOT / "wechat_config.json"
WECHAT_SIDECAR_REPO = "https://github.com/tmwgsicp/wechat-download-api.git"
WECHAT_SIDECAR_ARCHIVES = [
    "https://github.com/tmwgsicp/wechat-download-api/archive/refs/heads/master.zip",
    "https://github.com/tmwgsicp/wechat-download-api/archive/refs/heads/main.zip",
]
WECHAT_SIDECAR_ROOT = DATA_ROOT / "wechat_sidecar"
WECHAT_SIDECAR_SOURCE = WECHAT_SIDECAR_ROOT / "wechat-download-api"
WECHAT_SIDECAR_VENV = WECHAT_SIDECAR_ROOT / ".venv"
WECHAT_SIDECAR_STATE_PATH = WECHAT_SIDECAR_ROOT / "state.json"
WECHAT_SIDECAR_LOG_PATH = WECHAT_SIDECAR_ROOT / "engine.log"
WECHAT_SIDECAR_INSTALL_STAMP = WECHAT_SIDECAR_ROOT / "requirements.stamp"
COOKIE_EXTENSION_PATH = VENDORED_API / "chrome-cookie-sniffer"
EDGE_COOKIE_PROFILE = DATA_ROOT / "edge-cookie-profile"
TRANSCRIBE_ADAPTER = APP_ROOT / "tools" / "transcribe" / "whisper" / "run.py"
CHEAT_STATE_PATH = ROOT / ".cheat-state.json"
RUBRIC_PATH = ROOT / "rubric_notes.md"
STATUS_PATH = ROOT / "STATUS.md"
WORKFLOW_PATH = ROOT / "WORKFLOW.md"
BENCHMARK_PATH = ROOT / "benchmark.md"
CANDIDATES_PATH = ROOT / "candidates.md"
SCRIPTS_DIR = ROOT / "scripts"
PREDICTIONS_DIR = ROOT / "predictions"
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
TRANSCRIBE_JOBS: dict[str, dict[str, Any]] = {}
TRANSCRIBE_LOCK = threading.Lock()
DERIVATION_LOCK = threading.Lock()
PROVIDER_ROUTER: ProviderRouter | None = None


def ensure_imports() -> None:
    sys.path.insert(0, str(VENDORED_API))


def get_provider_router() -> ProviderRouter:
    global PROVIDER_ROUTER
    if PROVIDER_ROUTER is not None:
        return PROVIDER_ROUTER

    ensure_imports()
    from crawlers.douyin.web.web_crawler import DouyinWebCrawler
    from crawlers.hybrid.hybrid_crawler import HybridCrawler

    douyin_web = DouyinWebCrawler()
    hybrid = HybridCrawler()

    async def author_posts(args: dict[str, Any]) -> dict[str, Any]:
        return await douyin_web.fetch_user_post_videos(
            str(args["sec_user_id"]),
            int(args.get("cursor") or 0),
            int(args.get("count") or 20),
        )

    async def video_detail_web(args: dict[str, Any]) -> dict[str, Any]:
        return await douyin_web.fetch_one_video(str(args["aweme_id"]))

    async def video_detail_hybrid(args: dict[str, Any]) -> dict[str, Any]:
        url = str(args.get("url") or f"https://www.douyin.com/video/{args['aweme_id']}")
        return await hybrid.hybrid_parsing_single_video(url, minimal=True)

    async def comments(args: dict[str, Any]) -> dict[str, Any]:
        return await douyin_web.fetch_video_comments(
            str(args["aweme_id"]),
            int(args.get("cursor") or 0),
            int(args.get("count") or 20),
        )

    PROVIDER_ROUTER = ProviderRouter({
        "author_posts": [
            Provider("web_user_post", author_posts, smart_adapters.adapt_author_posts, "author_posts"),
        ],
        "video_detail": [
            Provider("web_post_detail", video_detail_web, smart_adapters.adapt_video_detail_web, "video_detail"),
            Provider("hybrid", video_detail_hybrid, smart_adapters.adapt_video_detail_hybrid, "video_detail"),
        ],
        "comments": [
            Provider("web_comment", comments, smart_adapters.adapt_comments, "comments"),
        ],
        "download_parse": [
            Provider("hybrid", video_detail_hybrid, smart_adapters.adapt_download_parse, "download_parse"),
        ],
    })
    return PROVIDER_ROUTER


def extract_first_url(text: str) -> str | None:
    match = re.search(r"https?://[^\s，。；,;]+", text or "")
    return match.group(0).rstrip("，。；,;") if match else None


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def json_default(value: Any) -> Any:
    return str(value)


def safe_author_dir(sec_user_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", sec_user_id)[:120]
    return DATA_ROOT / "authors" / safe


def safe_wechat_account_dir(fakeid: str) -> Path:
    digest = hashlib.sha256(fakeid.encode("utf-8")).hexdigest()[:16]
    return DATA_ROOT / "wechat_accounts" / digest


WECHAT_REFERENCE_FAKEID = "__local_wechat_references__"


def normalize_post(item: dict[str, Any]) -> dict[str, Any]:
    return smart_adapters.normalize_post(item)


def merge_posts(existing: list[dict[str, Any]], incoming: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {post.get("aweme_id"): post for post in existing if post.get("aweme_id")}
    for post in incoming:
        aweme_id = post.get("aweme_id")
        if not aweme_id:
            continue
        old = by_id.get(aweme_id) or {}
        post["downloaded"] = bool(old.get("downloaded"))
        post["download_path"] = old.get("download_path")
        by_id[aweme_id] = post
    return list(by_id.values())


def write_author_files(author_dir: Path, author_meta: dict[str, Any], posts: list[dict[str, Any]], run_state: dict[str, Any]) -> None:
    author_dir.mkdir(parents=True, exist_ok=True)
    (author_dir / "author_metadata.json").write_text(
        json.dumps(author_meta, ensure_ascii=False, indent=2, default=json_default),
        encoding="utf-8",
    )
    (author_dir / "posts_index.json").write_text(
        json.dumps(posts, ensure_ascii=False, indent=2, default=json_default),
        encoding="utf-8",
    )
    (author_dir / "run_state.json").write_text(
        json.dumps(run_state, ensure_ascii=False, indent=2, default=json_default),
        encoding="utf-8",
    )

    with (author_dir / "posts_index.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["aweme_id", "url", "desc", "create_time", "likes", "comments", "collects", "shares", "downloaded"])
        for post in posts:
            stats = post.get("statistics") or {}
            writer.writerow([
                post.get("aweme_id"),
                post.get("url"),
                post.get("desc"),
                post.get("create_time"),
                stats.get("digg_count"),
                stats.get("comment_count"),
                stats.get("collect_count"),
                stats.get("share_count"),
                post.get("downloaded"),
            ])

    lines = ["# Posts Index", ""]
    for post in posts:
        stats = post.get("statistics") or {}
        lines.append(f"- [{post.get('aweme_id')}]({post.get('url')}) {post.get('desc')}")
        lines.append(f"  - likes={stats.get('digg_count')} comments={stats.get('comment_count')} collects={stats.get('collect_count')} shares={stats.get('share_count')}")
    (author_dir / "posts_index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def read_text(path: Path, default: str = "") -> str:
    if not path.exists() or not path.is_file():
        return default
    return path.read_text(encoding="utf-8")


class CheatApiError(ValueError):
    status = 400

    def __init__(self, code: str, message: str, detail: dict[str, Any] | None = None, status: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.detail = detail or {}
        if status is not None:
            self.status = status


class DimensionMismatchError(CheatApiError):
    def __init__(self, message: str = "评分维度与当前 profile 不匹配。", detail: dict[str, Any] | None = None) -> None:
        super().__init__("DIMENSION_MISMATCH", message, detail, 400)


def api_error(code: str, message: str, detail: dict[str, Any] | None = None, status: int = 400) -> CheatApiError:
    return CheatApiError(code, message, detail, status)


def ensure_data_dirs() -> None:
    for path in (DATA_ROOT, RUBRICS_DIR, PROMPTS_DIR, DERIVATIONS_DIR):
        path.mkdir(parents=True, exist_ok=True)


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


def profile_dimensions(target_form: Any) -> dict[str, dict[str, Any]]:
    return get_profile(target_form)["dimensions"]


def profile_dimension_labels(target_form: Any) -> dict[str, str]:
    return {dim_id: dim["label"] for dim_id, dim in profile_dimensions(target_form).items()}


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
    return {"profiles": deepcopy(CONTENT_PROFILES)}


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


def coerce_profile_scores(target_form: Any, value: Any) -> dict[str, int]:
    dims = profile_dimensions(target_form)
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


def composite_from_profile_scores(target_form: Any, scores: dict[str, Any]) -> float:
    dims = profile_dimensions(target_form)
    values = [int(scores.get(dim_id, 0) or 0) for dim_id in dims]
    return round((sum(values) / len(values)) * 2, 2)


def profile_score_string(target_form: Any, scores: dict[str, Any]) -> str:
    return " ".join(f"{dim}={int(scores.get(dim, 0) or 0)}" for dim in profile_dimensions(target_form))


def validate_startup() -> None:
    ensure_data_dirs()
    missing: list[str] = []
    for target, profile in CONTENT_PROFILES.items():
        dims = profile.get("dimensions") or {}
        if len(dims) < 7:
            raise ValueError(f"profile {target} 维度不足。")
        for dim_id, dim in dims.items():
            for key in ("id", "label", "description", "min", "max", "weakness_threshold"):
                if key not in dim:
                    raise ValueError(f"profile {target} dimension {dim_id} 缺少 {key}。")
        for key in ("revision_rules", "revision_actions", "compose_requirements", "bucket_labels", "retro_fields", "bump_min_calibration_samples", "cold_start_strategy"):
            if not profile.get(key):
                raise ValueError(f"profile {target} 缺少 {key}。")
        for action in profile.get("revision_actions") or []:
            for dim_id in action.get("targets") or []:
                if dim_id not in dims:
                    raise ValueError(f"profile {target} revision action 引用了未知 dimension: {dim_id}")
        rubric_path = RUBRICS_DIR / str(profile.get("rubric_file") or "")
        if not rubric_path.exists():
            missing.append(str(rubric_path))
        for operation in ("compose", "score_script", "score_candidate", "prediction_draft", "revise_by_dimensions"):
            prompt_path = DATA_ROOT / str((profile.get("prompts") or {}).get(operation) or "")
            if not prompt_path.exists():
                missing.append(str(prompt_path))
                continue
            loaded = load_profile_prompt(target, operation)
            if not loaded.get("system"):
                raise ValueError(f"prompt {prompt_path} system 为空。")
    if missing:
        raise FileNotFoundError("缺少启动文件: " + "; ".join(missing))


def safe_project_path(relative_path: str, base: Path = ROOT) -> Path:
    if not relative_path:
        raise ValueError("缺少路径。")
    candidate = (base / relative_path).resolve()
    try:
        candidate.relative_to(base.resolve())
    except ValueError:
        raise ValueError("路径必须位于 SmartDohub 项目内。")
    return candidate


def relative_to_root(path: Path) -> str:
    return str(path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")


def cookie_fingerprint(cookie: str) -> str:
    return hashlib.sha256(cookie.encode("utf-8")).hexdigest()[:12]


def validate_douyin_cookie(cookie: str) -> None:
    cookie = (cookie or "").strip()
    if len(cookie) < 80 or "=" not in cookie:
        raise ValueError("Cookie 内容太短或格式不正确。")
    markers = ("ttwid=", "s_v_web_id=", "passport_csrf_token=", "UIFID", "msToken=")
    if not any(marker in cookie for marker in markers):
        raise ValueError("这不像抖音 Web Cookie：缺少 ttwid、s_v_web_id 等常见字段。")


def update_douyin_cookie(cookie: str, source: str = "webhook") -> dict[str, Any]:
    ensure_imports()
    import yaml

    cookie = (cookie or "").strip()
    validate_douyin_cookie(cookie)

    config = yaml.safe_load(DOUYIN_COOKIE_CONFIG.read_text(encoding="utf-8"))
    config["TokenManager"]["douyin"]["headers"]["Cookie"] = cookie
    DOUYIN_COOKIE_CONFIG.write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False, width=10_000),
        encoding="utf-8",
    )

    module_name = "crawlers.douyin.web.web_crawler"
    if module_name in sys.modules:
        sys.modules[module_name].config["TokenManager"]["douyin"]["headers"]["Cookie"] = cookie
    if PROVIDER_ROUTER is not None:
        PROVIDER_ROUTER.reset_dead_cache()

    state = {
        "service": "douyin",
        "source": source,
        "updated_at": now_iso(),
        "cookie_length": len(cookie),
        "fingerprint": cookie_fingerprint(cookie),
        "config_path": str(DOUYIN_COOKIE_CONFIG),
    }
    COOKIE_SYNC_STATE.parent.mkdir(parents=True, exist_ok=True)
    COOKIE_SYNC_STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return state


def find_edge_executable() -> str:
    executable = shutil.which("msedge")
    if executable:
        return executable

    candidates = [
        Path(os.environ.get("ProgramFiles", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("LocalAppData", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    raise FileNotFoundError("找不到 Microsoft Edge: msedge.exe")


def launch_edge(args: list[str]) -> None:
    if sys.platform != "win32":
        raise RuntimeError("当前一键打开扩展安装向导只支持 Windows。")
    subprocess.Popen(
        [find_edge_executable(), *args],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        shell=False,
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
    )


def open_extension_setup(mode: str = "quick") -> dict[str, Any]:
    if not COOKIE_EXTENSION_PATH.exists():
        raise FileNotFoundError(f"扩展目录不存在: {COOKIE_EXTENSION_PATH}")
    if not (COOKIE_EXTENSION_PATH / "manifest.json").exists():
        raise FileNotFoundError(f"扩展 manifest 不存在: {COOKIE_EXTENSION_PATH / 'manifest.json'}")
    if sys.platform != "win32":
        raise RuntimeError("当前一键打开扩展安装向导只支持 Windows。")

    if mode == "manual":
        launch_edge(["--new-window", "edge://extensions/"])
        os.startfile(str(COOKIE_EXTENSION_PATH))
        return {
            "ok": True,
            "mode": "manual",
            "message": "已打开 Edge 扩展管理页和本地扩展目录。开启开发人员模式后，点击“加载解压缩的扩展”，选择已打开的目录。",
            "extension_path": str(COOKIE_EXTENSION_PATH),
            "edge_extensions_url": "edge://extensions/",
            "webhook_url": "http://127.0.0.1:8765/api/cookie-webhook",
        }

    EDGE_COOKIE_PROFILE.mkdir(parents=True, exist_ok=True)
    launch_edge([
        f"--user-data-dir={EDGE_COOKIE_PROFILE}",
        f"--load-extension={COOKIE_EXTENSION_PATH}",
        "--no-first-run",
        "--new-window",
        "https://www.douyin.com/",
        "edge://extensions/",
    ])
    return {
        "ok": True,
        "mode": "quick",
        "message": "已打开一个已加载 Cookie Sniffer 扩展的 Edge 窗口。请在这个窗口登录或刷新抖音，扩展会自动把 Cookie 同步到 SmartDohub。",
        "extension_path": str(COOKIE_EXTENSION_PATH),
        "edge_profile": str(EDGE_COOKIE_PROFILE),
        "edge_extensions_url": "edge://extensions/",
        "webhook_url": "http://127.0.0.1:8765/api/cookie-webhook",
    }


async def collect_author_metadata(raw_input: str, limit: int = 30, page_size: int = 20, max_pages: int = 2) -> dict[str, Any]:
    ensure_imports()
    from crawlers.douyin.web.web_crawler import DouyinWebCrawler

    input_url = extract_first_url(raw_input)
    if not input_url:
        raise ValueError("请输入抖音名片分享链接、短链，或用户主页 URL。")

    limit = max(1, min(int(limit or 30), 100))
    page_size = max(1, min(int(page_size or 20), 20))
    max_pages = max(1, min(int(max_pages or 2), 5))

    crawler = DouyinWebCrawler()
    sec_user_id = await crawler.get_sec_user_id(input_url)
    author_dir = safe_author_dir(sec_user_id)
    existing_posts = read_json(author_dir / "posts_index.json", [])

    posts: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    cursor = 0
    seen_cursors: set[int] = set()
    last_response_meta: dict[str, Any] = {}
    router = get_provider_router()

    for page in range(max_pages):
        response = await router.call("author_posts", {
            "sec_user_id": sec_user_id,
            "cursor": cursor,
            "count": page_size,
        })
        page_posts = response.get("posts") or []
        if page == 0 and not page_posts and response.get("has_login_prompt"):
            extra = response.get("login_prompt") or {}
            raise ValueError(
                "已解析到博主，但抖音返回登录/权限提示，未开放作品列表。"
                f"提示字段: {json.dumps(extra, ensure_ascii=False)[:500]}"
            )
        for post in page_posts:
            aweme_id = post.get("aweme_id")
            if aweme_id and aweme_id not in seen_ids:
                posts.append(post)
                seen_ids.add(aweme_id)
            if len(posts) >= limit:
                break

        next_cursor = response.get("cursor")
        last_response_meta = {
            "has_more": response.get("has_more"),
            "max_cursor": next_cursor,
            "page": page + 1,
            "item_count": len(page_posts),
            "provider": response.get("_provider"),
            "latency_ms": response.get("_latency_ms"),
        }
        if len(posts) >= limit or not response.get("has_more") or not next_cursor or next_cursor in seen_cursors:
            break
        seen_cursors.add(next_cursor)
        cursor = next_cursor
        await asyncio.sleep(2)

    merged_posts = merge_posts(existing_posts, posts)
    first_author = (posts[0].get("author") if posts else {}) or ((existing_posts[0].get("author") if existing_posts else {}) or {})
    author_meta = {
        "sec_user_id": sec_user_id,
        "nickname": first_author.get("nickname"),
        "input": raw_input,
        "resolved_url": input_url,
        "updated_at": now_iso(),
        "post_count": len(merged_posts),
    }
    run_state = {
        "last_run_at": now_iso(),
        "limit": limit,
        "page_size": page_size,
        "max_pages": max_pages,
        "last_response": last_response_meta,
    }
    write_author_files(author_dir, author_meta, merged_posts, run_state)

    return {
        "author": author_meta,
        "posts": merged_posts,
        "author_dir": str(author_dir),
        "run_state": run_state,
    }


async def stream_download(url: str, headers: dict[str, str], target: Path) -> int:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")
    bytes_written = 0
    async with httpx.AsyncClient(timeout=None, follow_redirects=True) as client:
        async with client.stream("GET", url, headers=headers) as response:
            response.raise_for_status()
            with tmp.open("wb") as handle:
                async for chunk in response.aiter_bytes():
                    if chunk:
                        handle.write(chunk)
                        bytes_written += len(chunk)
    tmp.replace(target)
    return bytes_written


async def download_author_video(sec_user_id: str, aweme_id: str) -> dict[str, Any]:
    ensure_imports()
    from crawlers.douyin.web.web_crawler import DouyinWebCrawler

    author_dir = safe_author_dir(sec_user_id)
    posts = read_json(author_dir / "posts_index.json", [])
    if not posts:
        raise ValueError("本地没有这个博主的数据，请先采集 metadata。")

    post = next((item for item in posts if str(item.get("aweme_id")) == str(aweme_id)), None)
    if not post:
        raise ValueError("这个视频不在当前博主的本地列表中。")

    parsed_result = await get_provider_router().call("download_parse", {
        "aweme_id": aweme_id,
        "url": f"https://www.douyin.com/video/{aweme_id}",
    })
    parsed = parsed_result.get("raw") or {}
    playback_url = parsed_result.get("playback_url")
    if not playback_url:
        raise ValueError("未拿到可下载播放地址。")

    target = author_dir / "videos" / str(aweme_id) / "source_01.mp4"
    if target.exists():
        bytes_written = target.stat().st_size
    else:
        headers = await DouyinWebCrawler().get_douyin_headers()
        bytes_written = await stream_download(playback_url, headers.get("headers") or {}, target)

    for item in posts:
        if str(item.get("aweme_id")) == str(aweme_id):
            item["downloaded"] = True
            item["download_path"] = str(target.relative_to(author_dir))
            item["downloaded_at"] = now_iso()
    author_meta = read_json(author_dir / "author_metadata.json", {"sec_user_id": sec_user_id})
    run_state = read_json(author_dir / "run_state.json", {})
    write_author_files(author_dir, author_meta, posts, run_state)

    (target.parent / "metadata.json").write_text(
        json.dumps(parsed, ensure_ascii=False, indent=2, default=json_default),
        encoding="utf-8",
    )
    return {
        "aweme_id": aweme_id,
        "media_file": str(target),
        "bytes_written": bytes_written,
    }


async def check_cookie_status() -> dict[str, Any]:
    ensure_imports()

    status = {
        "ok": False,
        "checked_at": now_iso(),
        "checks": [],
        "login_url": "https://www.douyin.com/",
        "config_path": str(DOUYIN_COOKIE_CONFIG),
        "sync_state": read_json(COOKIE_SYNC_STATE, None),
        "webhook_url": "http://127.0.0.1:8765/api/cookie-webhook",
        "extension_path": str(COOKIE_EXTENSION_PATH),
        "message": "",
    }

    router = get_provider_router()
    sample_sec_uid = "MS4wLjABAAAALt54qyyG0n4QKc9diYjo6lwt2XVg3O2p837R12Gwd2k"
    sample_aweme_id = None

    try:
        page = await router.call("author_posts", {
            "sec_user_id": sample_sec_uid,
            "cursor": 0,
            "count": 10,
        })
        posts = page.get("posts") or []
        aweme_count = len(posts)
        has_login_prompt = bool(page.get("has_login_prompt"))
        list_ok = aweme_count > 0 and not has_login_prompt
        sample_aweme_id = (posts[0] or {}).get("aweme_id") if posts else None
        status["checks"].append({
            "name": "author_post_list",
            "ok": list_ok,
            "aweme_count": aweme_count,
            "has_login_prompt": has_login_prompt,
            "has_more": page.get("has_more"),
            "provider": page.get("_provider"),
            "latency_ms": page.get("_latency_ms"),
        })
    except Exception as exc:
        status["checks"].append({"name": "author_post_list", "ok": False, "error": str(exc)})

    if sample_aweme_id:
        try:
            detail = await router.call("video_detail", {
                "aweme_id": sample_aweme_id,
                "url": f"https://www.douyin.com/video/{sample_aweme_id}",
            })
            post = detail.get("post") or {}
            status["checks"].append({
                "name": "video_detail",
                "ok": bool(post.get("aweme_id") or post.get("desc")),
                "provider": detail.get("_provider"),
                "latency_ms": detail.get("_latency_ms"),
            })
        except Exception as exc:
            status["checks"].append({"name": "video_detail", "ok": False, "error": str(exc)})

        try:
            parsed = await router.call("download_parse", {
                "aweme_id": sample_aweme_id,
                "url": f"https://www.douyin.com/video/{sample_aweme_id}",
            })
            status["checks"].append({
                "name": "download_parse",
                "ok": bool(parsed.get("playback_url")),
                "provider": parsed.get("_provider"),
                "latency_ms": parsed.get("_latency_ms"),
            })
        except Exception as exc:
            status["checks"].append({"name": "download_parse", "ok": False, "error": str(exc)})

        try:
            comments = await router.call("comments", {
                "aweme_id": sample_aweme_id,
                "cursor": 0,
                "count": 20,
            })
            status["checks"].append({
                "name": "comments",
                "ok": True,
                "comment_count": len(comments.get("comments") or []),
                "provider": comments.get("_provider"),
                "latency_ms": comments.get("_latency_ms"),
            })
        except Exception as exc:
            status["checks"].append({"name": "comments", "ok": False, "error": str(exc)})

    status["ok"] = all(item.get("ok") for item in status["checks"])
    if status["ok"]:
        status["message"] = "当前配置 Cookie 可以请求作品列表、作品详情、下载解析和评论接口。"
    else:
        status["message"] = "当前配置 Cookie 不完整、已过期，或被抖音限制了作品列表访问。普通网页登录不会自动同步到脚本；安装本地扩展后，刷新抖音 Web 即可自动同步。"
    return status


def list_authors() -> list[dict[str, Any]]:
    root = DATA_ROOT / "authors"
    if not root.exists():
        return []
    output = []
    for author_dir in root.iterdir():
        if not author_dir.is_dir():
            continue
        meta = read_json(author_dir / "author_metadata.json", {})
        posts = read_json(author_dir / "posts_index.json", [])
        meta["post_count"] = len(posts)
        meta["downloaded_count"] = sum(1 for post in posts if post.get("downloaded"))
        meta["latest_post_time"] = max(
            (post.get("create_time") for post in posts if isinstance(post.get("create_time"), (int, float))),
            default=None,
        )
        meta["total_like_count"] = sum(
            (post.get("statistics") or {}).get("digg_count") or 0
            for post in posts
            if isinstance(post, dict)
        )
        meta["total_comment_count"] = sum(
            (post.get("statistics") or {}).get("comment_count") or 0
            for post in posts
            if isinstance(post, dict)
        )
        output.append(meta)
    return sorted(output, key=lambda x: x.get("updated_at") or "", reverse=True)


def get_author(sec_user_id: str) -> dict[str, Any]:
    author_dir = safe_author_dir(sec_user_id)
    if not author_dir.exists():
        raise FileNotFoundError("Author not found")
    return {
        "author": read_json(author_dir / "author_metadata.json", {}),
        "posts": read_json(author_dir / "posts_index.json", []),
        "run_state": read_json(author_dir / "run_state.json", {}),
    }


def confidence_label(sample_count: int) -> str:
    if sample_count <= 2:
        return "极低：只建立纪律，不信中枢"
    if sample_count <= 5:
        return "偏低：能看方向，不信精确数"
    if sample_count <= 10:
        return "中：bucket 排序开始有参考价值"
    if sample_count <= 20:
        return "较高：中枢可作为决策参考之一"
    return "高：rubric 已有稳定个人校准"
def extract_json_object(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        data = json.loads(text[start : end + 1])
        if isinstance(data, dict):
            return data
    raise ValueError("模型没有返回可解析的 JSON。")


def mask_secret(value: str | None) -> str | None:
    if not value:
        return None
    if len(value) <= 10:
        return "*" * len(value)
    return f"{value[:6]}...{value[-4:]}"


def _env_llm_api_key() -> str:
    return os.environ.get("SMARTDOHUB_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""


def _normalize_llm_timeout(value: Any, fallback: float = 60) -> float:
    try:
        return max(5, min(300, float(fallback if value is None or value == "" else value)))
    except Exception:
        return fallback


def _slug_profile_id(value: str, fallback: str = "model") -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", (value or "").strip()).strip("-_").lower()
    return (slug or fallback)[:40]


def _legacy_llm_profile(saved: dict[str, Any], include_secret: bool = False) -> dict[str, Any]:
    env_key = _env_llm_api_key()
    api_key = saved.get("api_key") or env_key or ""
    source = "profile" if saved.get("api_key") else ("env" if env_key else "missing")
    profile = {
        "id": "default",
        "name": saved.get("name") or "默认模型",
        "configured": bool(api_key),
        "api_key_source": source,
        "api_key_masked": mask_secret(api_key),
        "model": saved.get("model") or os.environ.get("SMARTDOHUB_LLM_MODEL") or "gpt-4o-mini",
        "base_url": saved.get("base_url") or os.environ.get("SMARTDOHUB_LLM_BASE_URL") or "https://api.openai.com/v1",
        "timeout": _normalize_llm_timeout(saved.get("timeout") or os.environ.get("SMARTDOHUB_LLM_TIMEOUT") or 60),
    }
    if include_secret:
        profile["api_key"] = api_key
    return profile


def _normalize_llm_profiles(saved: dict[str, Any], include_secret: bool = False) -> list[dict[str, Any]]:
    raw_profiles = saved.get("profiles")
    if not isinstance(raw_profiles, list) or not raw_profiles:
        return [_legacy_llm_profile(saved, include_secret=include_secret)]

    env_key = _env_llm_api_key()
    used_ids: set[str] = set()
    profiles: list[dict[str, Any]] = []
    for index, raw_profile in enumerate(raw_profiles):
        if not isinstance(raw_profile, dict):
            continue
        name = str(raw_profile.get("name") or raw_profile.get("model") or f"模型 {index + 1}").strip()
        profile_id = _slug_profile_id(str(raw_profile.get("id") or name), f"model-{index + 1}")
        if profile_id in used_ids:
            profile_id = f"{profile_id}-{index + 1}"
        used_ids.add(profile_id)

        saved_key = str(raw_profile.get("api_key") or "")
        api_key = saved_key or env_key
        source = "profile" if saved_key else ("env" if env_key else "missing")
        profile = {
            "id": profile_id,
            "name": name or f"模型 {index + 1}",
            "configured": bool(api_key),
            "api_key_source": source,
            "api_key_masked": mask_secret(api_key),
            "model": str(raw_profile.get("model") or "gpt-4o-mini").strip() or "gpt-4o-mini",
            "base_url": str(raw_profile.get("base_url") or "https://api.openai.com/v1").strip().rstrip("/") or "https://api.openai.com/v1",
            "timeout": _normalize_llm_timeout(raw_profile.get("timeout"), 60),
        }
        if include_secret:
            profile["api_key"] = api_key
        profiles.append(profile)

    return profiles or [_legacy_llm_profile(saved, include_secret=include_secret)]


def read_llm_config(include_secret: bool = False) -> dict[str, Any]:
    saved = read_json(LLM_CONFIG_PATH, {})
    profiles = _normalize_llm_profiles(saved, include_secret=include_secret)
    default_profile_id = str(saved.get("default_profile_id") or profiles[0]["id"])
    default_profile = next((profile for profile in profiles if profile["id"] == default_profile_id), profiles[0])
    config = {
        "configured": bool(default_profile.get("configured")),
        "api_key_source": default_profile.get("api_key_source") or "missing",
        "api_key_masked": default_profile.get("api_key_masked"),
        "model": default_profile.get("model") or "gpt-4o-mini",
        "base_url": default_profile.get("base_url") or "https://api.openai.com/v1",
        "timeout": float(default_profile.get("timeout") or 60),
        "default_profile_id": default_profile.get("id") or "default",
        "profiles": profiles,
        "config_path": str(LLM_CONFIG_PATH),
    }
    if include_secret:
        config["api_key"] = default_profile.get("api_key") or ""
    return config


def update_llm_config(body: dict[str, Any]) -> dict[str, Any]:
    current = read_json(LLM_CONFIG_PATH, {})
    if isinstance(body.get("profiles"), list):
        existing_profiles = {
            str(profile.get("id") or ""): profile
            for profile in (current.get("profiles") if isinstance(current.get("profiles"), list) else [])
            if isinstance(profile, dict)
        }
        existing_legacy_key = str(current.get("api_key") or "")
        next_profiles: list[dict[str, Any]] = []
        used_ids: set[str] = set()
        for index, raw_profile in enumerate(body.get("profiles") or []):
            if not isinstance(raw_profile, dict):
                continue
            name = str(raw_profile.get("name") or raw_profile.get("model") or f"模型 {index + 1}").strip()
            profile_id = _slug_profile_id(str(raw_profile.get("id") or name), f"model-{index + 1}")
            if profile_id in used_ids:
                profile_id = f"{profile_id}-{index + 1}"
            used_ids.add(profile_id)

            previous = existing_profiles.get(profile_id, {})
            if profile_id == "default" and not previous and existing_legacy_key:
                previous = {"api_key": existing_legacy_key}
            api_key = "" if raw_profile.get("clear_api_key") else str(raw_profile.get("api_key") or previous.get("api_key") or "").strip()
            profile = {
                "id": profile_id,
                "name": name or f"模型 {index + 1}",
                "model": str(raw_profile.get("model") or "gpt-4o-mini").strip() or "gpt-4o-mini",
                "base_url": str(raw_profile.get("base_url") or "https://api.openai.com/v1").strip().rstrip("/") or "https://api.openai.com/v1",
                "timeout": _normalize_llm_timeout(raw_profile.get("timeout"), 60),
            }
            if api_key:
                profile["api_key"] = api_key
            next_profiles.append(profile)
        if not next_profiles:
            raise ValueError("至少保留一个模型预设。")

        default_profile_id = _slug_profile_id(str(body.get("default_profile_id") or next_profiles[0]["id"]), next_profiles[0]["id"])
        if default_profile_id not in {profile["id"] for profile in next_profiles}:
            default_profile_id = next_profiles[0]["id"]
        current["profiles"] = next_profiles
        current["default_profile_id"] = default_profile_id
        default_profile = next(profile for profile in next_profiles if profile["id"] == default_profile_id)
        current["model"] = default_profile.get("model") or "gpt-4o-mini"
        current["base_url"] = default_profile.get("base_url") or "https://api.openai.com/v1"
        current["timeout"] = default_profile.get("timeout") or 60
        if default_profile.get("api_key"):
            current["api_key"] = default_profile["api_key"]
        elif body.get("clear_api_key"):
            current.pop("api_key", None)
        LLM_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        LLM_CONFIG_PATH.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        return read_llm_config()

    if body.get("clear_api_key"):
        current.pop("api_key", None)
    elif str(body.get("api_key") or "").strip():
        current["api_key"] = str(body.get("api_key") or "").strip()
    if "model" in body:
        model = str(body.get("model") or "").strip()
        if model:
            current["model"] = model
    if "base_url" in body:
        base_url = str(body.get("base_url") or "").strip().rstrip("/")
        if base_url:
            current["base_url"] = base_url
    if "timeout" in body:
        try:
            current["timeout"] = max(5, min(300, float(body.get("timeout") or 60)))
        except Exception:
            current["timeout"] = 60
    LLM_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    LLM_CONFIG_PATH.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    return read_llm_config()


def resolve_llm_config(llm_selection: Any = None) -> dict[str, Any]:
    config = read_llm_config(include_secret=True)
    profiles = config.get("profiles") if isinstance(config.get("profiles"), list) else []
    profile_id = ""
    if isinstance(llm_selection, dict):
        profile_id = str(llm_selection.get("profile_id") or "").strip()
    elif isinstance(llm_selection, str):
        profile_id = llm_selection.strip()
    if not profile_id:
        profile_id = str(config.get("default_profile_id") or "")

    profile = next((item for item in profiles if isinstance(item, dict) and item.get("id") == profile_id), None)
    if profile is None:
        available = "、".join(str(item.get("name") or item.get("id")) for item in profiles if isinstance(item, dict))
        raise ValueError(f"未找到模型预设：{profile_id or 'default'}。可用预设：{available or '无'}。")
    return {
        "api_key": str(profile.get("api_key") or ""),
        "base_url": str(profile.get("base_url") or "https://api.openai.com/v1").rstrip("/"),
        "model": str(profile.get("model") or "gpt-4o-mini"),
        "timeout": float(profile.get("timeout") or 60),
        "profile_id": str(profile.get("id") or profile_id),
        "profile_name": str(profile.get("name") or profile.get("model") or profile_id),
    }


def read_wechat_config() -> dict[str, Any]:
    saved = read_json(WECHAT_CONFIG_PATH, {})
    state = read_json(WECHAT_SIDECAR_STATE_PATH, {})
    base_url = (
        os.environ.get("SMARTDOHUB_WECHAT_API_BASE")
        or state.get("base_url")
        or saved.get("base_url")
        or "http://127.0.0.1:5000"
    )
    timeout = float(saved.get("timeout") or os.environ.get("SMARTDOHUB_WECHAT_API_TIMEOUT") or "45")
    return {
        "base_url": str(base_url).strip().rstrip("/"),
        "timeout": max(5, min(180, timeout)),
        "config_path": str(WECHAT_CONFIG_PATH),
    }


def update_wechat_config(body: dict[str, Any]) -> dict[str, Any]:
    current = read_json(WECHAT_CONFIG_PATH, {})
    if "base_url" in body:
        base_url = str(body.get("base_url") or "").strip().rstrip("/")
        if not base_url.startswith(("http://", "https://")):
            raise ValueError("公众号引擎内部地址必须以 http:// 或 https:// 开头。")
        current["base_url"] = base_url
    if "timeout" in body:
        try:
            current["timeout"] = max(5, min(180, float(body.get("timeout") or 45)))
        except Exception:
            current["timeout"] = 45
    WECHAT_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    WECHAT_CONFIG_PATH.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    return read_wechat_config()


def public_wechat_config() -> dict[str, Any]:
    config = read_wechat_config()
    return {
        "managed": True,
        "timeout": config["timeout"],
        "config_path": config["config_path"],
    }


def append_wechat_sidecar_log(message: str) -> None:
    WECHAT_SIDECAR_ROOT.mkdir(parents=True, exist_ok=True)
    with WECHAT_SIDECAR_LOG_PATH.open("a", encoding="utf-8", errors="replace") as handle:
        handle.write(f"\n[{datetime.now().isoformat(timespec='seconds')}] {message}\n")


def read_wechat_sidecar_state() -> dict[str, Any]:
    return read_json(WECHAT_SIDECAR_STATE_PATH, {})


def write_wechat_sidecar_state(update: dict[str, Any]) -> dict[str, Any]:
    WECHAT_SIDECAR_ROOT.mkdir(parents=True, exist_ok=True)
    state = {**read_wechat_sidecar_state(), **update, "updated_at": now_iso()}
    WECHAT_SIDECAR_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return state


def is_pid_running(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except Exception:
        return False


def is_tcp_port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.25)
        return sock.connect_ex(("127.0.0.1", int(port))) == 0


def pick_wechat_sidecar_port() -> int:
    state = read_wechat_sidecar_state()
    configured = read_json(WECHAT_CONFIG_PATH, {})
    candidates: list[int] = []
    for value in (state.get("port"), configured.get("port"), 5000):
        try:
            port = int(value)
        except Exception:
            continue
        if 1024 <= port <= 65535 and port not in candidates:
            candidates.append(port)
    for port in candidates:
        if not is_tcp_port_open(port):
            return port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wechat_sidecar_python() -> Path:
    if os.name == "nt":
        return WECHAT_SIDECAR_VENV / "Scripts" / "python.exe"
    return WECHAT_SIDECAR_VENV / "bin" / "python"


def run_wechat_setup_command(args: list[str], cwd: Path | None = None) -> None:
    append_wechat_sidecar_log("$ " + " ".join(args))
    WECHAT_SIDECAR_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with WECHAT_SIDECAR_LOG_PATH.open("a", encoding="utf-8", errors="replace") as log:
        result = subprocess.run(
            args,
            cwd=str(cwd or APP_ROOT),
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=600,
        )
    if result.returncode != 0:
        raise RuntimeError(f"公众号引擎准备失败，命令退出码 {result.returncode}。请查看日志：{WECHAT_SIDECAR_LOG_PATH}")


def ensure_wechat_sidecar_source() -> None:
    if WECHAT_SIDECAR_SOURCE.exists():
        return
    git = shutil.which("git")
    WECHAT_SIDECAR_ROOT.mkdir(parents=True, exist_ok=True)
    clone_error = ""
    if git:
        try:
            run_wechat_setup_command([git, "clone", "--depth", "1", WECHAT_SIDECAR_REPO, str(WECHAT_SIDECAR_SOURCE)], WECHAT_SIDECAR_ROOT)
            return
        except Exception as exc:
            clone_error = str(exc)
            append_wechat_sidecar_log(f"git 下载失败，改用 zip 下载：{exc}")
    else:
        clone_error = "未找到 git。"
        append_wechat_sidecar_log("未找到 git，改用 zip 下载。")
    try:
        download_wechat_sidecar_archive()
    except Exception as exc:
        raise RuntimeError(f"公众号引擎自动下载失败。git：{clone_error}；zip：{exc}") from exc


def download_wechat_sidecar_archive() -> None:
    archive_path = WECHAT_SIDECAR_ROOT / "wechat-download-api.zip"
    extract_root = WECHAT_SIDECAR_ROOT / "_extract"
    for candidate in (archive_path, extract_root):
        if candidate.exists():
            if candidate.is_dir():
                shutil.rmtree(candidate)
            else:
                candidate.unlink()

    last_error = ""
    for url in WECHAT_SIDECAR_ARCHIVES:
        try:
            append_wechat_sidecar_log(f"下载公众号引擎 zip：{url}")
            with httpx.Client(timeout=120, follow_redirects=True) as client:
                response = client.get(url)
            response.raise_for_status()
            archive_path.write_bytes(response.content)
            break
        except Exception as exc:
            last_error = str(exc)
            append_wechat_sidecar_log(f"zip 下载失败：{exc}")
    else:
        raise RuntimeError(last_error or "zip 下载失败。")

    extract_root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as archive:
        archive.extractall(extract_root)
    source_candidates = [
        item for item in extract_root.iterdir()
        if item.is_dir() and ((item / "app.py").exists() or (item / "requirements.txt").exists())
    ]
    if not source_candidates:
        raise RuntimeError("zip 包里没有找到可启动的公众号引擎源码。")
    source = source_candidates[0]
    if WECHAT_SIDECAR_SOURCE.exists():
        shutil.rmtree(WECHAT_SIDECAR_SOURCE)
    shutil.move(str(source), str(WECHAT_SIDECAR_SOURCE))
    if archive_path.exists():
        archive_path.unlink()
    if extract_root.exists():
        shutil.rmtree(extract_root)
    append_wechat_sidecar_log(f"公众号引擎源码已准备：{WECHAT_SIDECAR_SOURCE}")


def ensure_wechat_sidecar_env() -> Path:
    ensure_wechat_sidecar_source()
    python_bin = wechat_sidecar_python()
    if not python_bin.exists():
        run_wechat_setup_command([sys.executable, "-m", "venv", str(WECHAT_SIDECAR_VENV)], WECHAT_SIDECAR_ROOT)

    requirements = WECHAT_SIDECAR_SOURCE / "requirements.txt"
    needs_install = requirements.exists() and (
        not WECHAT_SIDECAR_INSTALL_STAMP.exists()
        or requirements.stat().st_mtime > WECHAT_SIDECAR_INSTALL_STAMP.stat().st_mtime
    )
    if needs_install:
        run_wechat_setup_command([str(python_bin), "-m", "pip", "install", "-r", str(requirements)], WECHAT_SIDECAR_SOURCE)
        WECHAT_SIDECAR_INSTALL_STAMP.write_text(now_iso(), encoding="utf-8")
    return python_bin


def find_wechat_sidecar_command(python_bin: Path, port: int) -> list[str]:
    candidates = ("app.py", "main.py", "server.py", "run.py")
    for name in candidates:
        if (WECHAT_SIDECAR_SOURCE / name).exists():
            return [str(python_bin), name]
    return [str(python_bin), "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)]


def tail_wechat_sidecar_log(max_chars: int = 6000) -> str:
    if not WECHAT_SIDECAR_LOG_PATH.exists():
        return ""
    data = WECHAT_SIDECAR_LOG_PATH.read_text(encoding="utf-8", errors="replace")
    return redact_wechat_internal_details(data[-max_chars:])


def redact_wechat_internal_details(text: str) -> str:
    text = re.sub(r"https?://127\.0\.0\.1:\d+", "内部公众号引擎地址", text)
    text = re.sub(r"https?://localhost:\d+", "内部公众号引擎地址", text)
    text = re.sub(r"(?i)(port|端口)\s*[:= ]+\d+", r"\1: 内部端口", text)
    return text


def wechat_sidecar_status(check_health: bool = True) -> dict[str, Any]:
    state = read_wechat_sidecar_state()
    config = read_wechat_config()
    pid = int(state.get("pid") or 0) if str(state.get("pid") or "").isdigit() else None
    pid_running = is_pid_running(pid)
    installed = WECHAT_SIDECAR_SOURCE.exists()
    base_url = str(state.get("base_url") or config.get("base_url") or "http://127.0.0.1:5000").rstrip("/")
    port = int(state.get("port") or urlparse(base_url).port or 5000)
    reachable = False
    health_error = ""
    if check_health:
        try:
            with httpx.Client(timeout=2.5, follow_redirects=True) as client:
                response = client.get(f"{base_url}/api/health")
            reachable = response.status_code < 500
            if not reachable:
                health_error = f"HTTP {response.status_code}"
        except Exception as exc:
            health_error = str(exc)
    running = bool(pid_running or reachable)
    status = "running" if running else ("installed" if installed else "missing")
    message = "公众号引擎运行中。" if running else ("公众号引擎已安装但未启动。" if installed else "公众号引擎未安装，点击启动后会自动下载并准备。")
    if health_error and installed and not running:
        message = f"公众号引擎未响应：{health_error}"
    return {
        "installed": installed,
        "running": running,
        "managed": bool(pid_running),
        "status": status,
        "pid": pid if pid_running else None,
        "port": port,
        "source_path": str(WECHAT_SIDECAR_SOURCE),
        "log_path": str(WECHAT_SIDECAR_LOG_PATH),
        "base_url": base_url,
        "health_ok": reachable,
        "health_error": health_error,
        "message": message,
        "updated_at": state.get("updated_at"),
    }


def public_wechat_sidecar_status(status: dict[str, Any] | None = None) -> dict[str, Any]:
    status = status or wechat_sidecar_status()
    public = {
        "installed": bool(status.get("installed")),
        "running": bool(status.get("running")),
        "managed": bool(status.get("managed")),
        "status": status.get("status") or ("running" if status.get("running") else "missing"),
        "message": status.get("message") or "",
        "health_ok": bool(status.get("health_ok")),
        "health_error": redact_wechat_internal_details(str(status.get("health_error") or "")),
        "log_path": status.get("log_path") or str(WECHAT_SIDECAR_LOG_PATH),
        "updated_at": status.get("updated_at"),
    }
    if status.get("log_tail"):
        public["log_tail"] = redact_wechat_internal_details(str(status.get("log_tail") or ""))
    return public


def start_wechat_sidecar() -> dict[str, Any]:
    status = wechat_sidecar_status(check_health=True)
    if status["running"]:
        return public_wechat_sidecar_status(status)

    try:
        python_bin = ensure_wechat_sidecar_env()
        port = pick_wechat_sidecar_port()
        base_url = f"http://127.0.0.1:{port}"
        command = find_wechat_sidecar_command(python_bin, port)
        env = os.environ.copy()
        env.update({
            "HOST": "127.0.0.1",
            "PORT": str(port),
            "SERVER_PORT": str(port),
            "SITE_URL": base_url,
            "FLASK_RUN_HOST": "127.0.0.1",
            "FLASK_RUN_PORT": str(port),
            "SMARTDOHUB_WECHAT_MANAGED": "1",
        })
        WECHAT_SIDECAR_ROOT.mkdir(parents=True, exist_ok=True)
        append_wechat_sidecar_log("启动公众号引擎：" + " ".join(command))
        log_handle = WECHAT_SIDECAR_LOG_PATH.open("a", encoding="utf-8", errors="replace")
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        process = subprocess.Popen(
            command,
            cwd=str(WECHAT_SIDECAR_SOURCE),
            env=env,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            text=True,
            creationflags=creationflags,
        )
        write_wechat_sidecar_state({
            "pid": process.pid,
            "port": port,
            "base_url": base_url,
            "command": command,
            "source_path": str(WECHAT_SIDECAR_SOURCE),
            "log_path": str(WECHAT_SIDECAR_LOG_PATH),
        })
        current = read_json(WECHAT_CONFIG_PATH, {})
        current["base_url"] = base_url
        current["port"] = port
        WECHAT_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        WECHAT_CONFIG_PATH.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        time.sleep(2)
        status = wechat_sidecar_status(check_health=True)
        if not status["running"]:
            status["message"] = "公众号引擎启动后未响应，请查看启动日志。"
            status["log_tail"] = tail_wechat_sidecar_log(2000)
        return public_wechat_sidecar_status(status)
    except Exception as exc:
        append_wechat_sidecar_log(f"启动失败：{exc}")
        return public_wechat_sidecar_status({
            **wechat_sidecar_status(check_health=False),
            "status": "error",
            "running": False,
            "message": str(exc),
            "log_tail": tail_wechat_sidecar_log(3000),
        })


def stop_wechat_sidecar() -> dict[str, Any]:
    state = read_wechat_sidecar_state()
    pid = int(state.get("pid") or 0) if str(state.get("pid") or "").isdigit() else None
    if pid and is_pid_running(pid):
        append_wechat_sidecar_log(f"停止公众号引擎 PID {pid}")
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.kill(pid, 15)
    write_wechat_sidecar_state({"pid": None, "stopped_at": now_iso()})
    return public_wechat_sidecar_status(wechat_sidecar_status(check_health=True))


async def call_wechat_api(method: str, path: str, *, params: dict[str, Any] | None = None, json_body: dict[str, Any] | None = None) -> Any:
    config = read_wechat_config()
    base_url = str(config["base_url"])
    url = f"{base_url}{path if path.startswith('/') else '/' + path}"
    async with httpx.AsyncClient(timeout=float(config["timeout"]), follow_redirects=True) as client:
        response = await client.request(method.upper(), url, params=params, json=json_body)
    if response.status_code >= 400:
        raise ValueError(f"公众号引擎 HTTP {response.status_code}: {response.text[:500]}")
    content_type = response.headers.get("content-type", "")
    if "application/json" in content_type:
        return response.json()
    try:
        return response.json()
    except Exception:
        return {"text": response.text}


async def proxy_wechat_login_request(
    method: str,
    path: str,
    *,
    cookie_header: str = "",
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
) -> httpx.Response:
    config = read_wechat_config()
    base_url = str(config["base_url"])
    url = f"{base_url}{path if path.startswith('/') else '/' + path}"
    headers = {"Cookie": cookie_header} if cookie_header else {}
    async with httpx.AsyncClient(timeout=float(config["timeout"]), follow_redirects=True) as client:
        return await client.request(method.upper(), url, params=params, json=json_body, headers=headers)


def unwrap_wechat_data(payload: Any) -> Any:
    if isinstance(payload, dict):
        if "data" in payload and isinstance(payload.get("data"), (dict, list)):
            return payload["data"]
        if "result" in payload and isinstance(payload.get("result"), (dict, list)):
            return payload["result"]
    return payload


async def wechat_status() -> dict[str, Any]:
    config = read_wechat_config()
    engine = wechat_sidecar_status(check_health=True)
    status: dict[str, Any] = {
        "ok": False,
        "managed": True,
        "checked_at": now_iso(),
        "checks": [],
        "engine": public_wechat_sidecar_status(engine),
    }
    if not engine.get("running"):
        status["checks"].append({"name": "engine", "ok": False, "error": "公众号引擎未启动。"})
        status["message"] = "公众号引擎未启动。请先点击“启动引擎”。"
        return status

    try:
        health = await call_wechat_api("GET", "/api/health")
        status["checks"].append({"name": "health", "ok": True, "data": health})
    except Exception as exc:
        status["checks"].append({"name": "health", "ok": False, "error": str(exc)})

    try:
        admin = await call_wechat_api("GET", "/api/admin/status")
        status["admin_status"] = admin
        admin_data = unwrap_wechat_data(admin)
        is_expired = bool(admin_data.get("isExpired")) if isinstance(admin_data, dict) else False
        status["checks"].append({"name": "login", "ok": not is_expired, "data": admin})
    except Exception as exc:
        status["checks"].append({"name": "login", "ok": False, "error": str(exc)})

    status["ok"] = bool(status["checks"]) and all(item.get("ok") for item in status["checks"])
    status["engine"] = public_wechat_sidecar_status(wechat_sidecar_status(check_health=False))
    status["message"] = (
        "公众号引擎可用，登录状态可用于公众号搜索和文章获取。"
        if status["ok"]
        else "公众号引擎未启动，或微信公众平台登录已过期。"
    )
    return status


def normalize_wechat_account(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "fakeid": str(item.get("fakeid") or item.get("fakeId") or ""),
        "nickname": item.get("nickname") or item.get("nick_name") or item.get("name") or "",
        "alias": item.get("alias") or item.get("username") or "",
        "signature": item.get("signature") or item.get("desc") or "",
        "round_head_img": item.get("round_head_img") or item.get("head_img") or item.get("avatar") or "",
        "service_type": item.get("service_type"),
        "verify_status": item.get("verify_status") or item.get("is_verify"),
        "raw": item,
    }


def extract_wechat_list(payload: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
    data = unwrap_wechat_data(payload)
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        for key in keys:
            value = data.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        for value in data.values():
            if isinstance(value, list) and all(isinstance(item, dict) for item in value):
                return value
    return []


async def search_wechat_accounts(query: str) -> dict[str, Any]:
    query = query.strip()
    if not query:
        raise ValueError("请输入公众号名称关键词。")
    payload = await call_wechat_api("GET", "/api/public/searchbiz", params={"query": query})
    accounts = [normalize_wechat_account(item) for item in extract_wechat_list(payload, ("list", "accounts", "items"))]
    return {"query": query, "accounts": accounts, "raw": payload}


def normalize_wechat_article(item: dict[str, Any]) -> dict[str, Any]:
    url = str(
        item.get("link")
        or item.get("url")
        or item.get("content_url")
        or item.get("appmsg_url")
        or ""
    ).strip()
    title = str(item.get("title") or item.get("appmsg_title") or "未命名文章").strip()
    article_id = hashlib.sha256((url or title).encode("utf-8")).hexdigest()[:16]
    publish_time = item.get("publish_time") or item.get("update_time") or item.get("create_time")
    return {
        "article_id": article_id,
        "title": title,
        "url": url,
        "digest": item.get("digest") or item.get("summary") or "",
        "author": item.get("author") or item.get("author_name") or "",
        "cover": item.get("cover") or item.get("cover_url") or item.get("thumb_url") or "",
        "publish_time": publish_time,
        "item_show_type": item.get("item_show_type"),
        "copyright_stat": item.get("copyright_stat"),
        "content_fetched": False,
        "content_path": None,
        "plain_content_path": None,
        "fetched_at": now_iso(),
        "raw": item,
    }


def wechat_article_sort_value(item: dict[str, Any]) -> float:
    value = first_present_value(
        item.get("publish_time"),
        ((item.get("metrics") or {}) if isinstance(item.get("metrics"), dict) else {}).get("ref_date"),
        item.get("fetched_at"),
    )
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip()
    if not text:
        return 0
    if text.isdigit():
        if len(text) == 8:
            try:
                return datetime.strptime(text, "%Y%m%d").timestamp()
            except Exception:
                return 0
        return float(text[:10])
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:10], fmt).timestamp()
        except Exception:
            pass
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0


def merge_wechat_articles(existing: list[dict[str, Any]], incoming: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {str(item.get("article_id")): item for item in existing if item.get("article_id")}
    for article in incoming:
        old = by_id.get(str(article.get("article_id"))) or {}
        if old.get("content_fetched"):
            article["content_fetched"] = True
            article["content_path"] = old.get("content_path")
            article["plain_content_path"] = old.get("plain_content_path")
            article["content_fetched_at"] = old.get("content_fetched_at")
        by_id[str(article["article_id"])] = {**old, **article}
    return sorted(
        by_id.values(),
        key=wechat_article_sort_value,
        reverse=True,
    )


def write_wechat_account_files(account_dir: Path, account_meta: dict[str, Any], articles: list[dict[str, Any]], run_state: dict[str, Any]) -> None:
    account_dir.mkdir(parents=True, exist_ok=True)
    (account_dir / "account_metadata.json").write_text(
        json.dumps(account_meta, ensure_ascii=False, indent=2, default=json_default),
        encoding="utf-8",
    )
    (account_dir / "articles_index.json").write_text(
        json.dumps(articles, ensure_ascii=False, indent=2, default=json_default),
        encoding="utf-8",
    )
    (account_dir / "run_state.json").write_text(
        json.dumps(run_state, ensure_ascii=False, indent=2, default=json_default),
        encoding="utf-8",
    )


def list_wechat_accounts() -> list[dict[str, Any]]:
    root = DATA_ROOT / "wechat_accounts"
    if not root.exists():
        return []
    output = []
    for account_dir in root.iterdir():
        if not account_dir.is_dir():
            continue
        meta = read_json(account_dir / "account_metadata.json", {})
        articles = read_json(account_dir / "articles_index.json", [])
        meta["article_count"] = len(articles)
        meta["content_fetched_count"] = sum(1 for item in articles if item.get("content_fetched"))
        meta["metrics_fetched_count"] = sum(1 for item in articles if item.get("metrics"))
        latest_article = max(articles, key=wechat_article_sort_value, default=None)
        meta["latest_publish_time"] = latest_article.get("publish_time") if latest_article else None
        output.append(meta)
    return sorted(output, key=lambda x: x.get("updated_at") or "", reverse=True)


def list_wechat_metric_samples(limit: int = 20) -> list[dict[str, Any]]:
    root = DATA_ROOT / "wechat_accounts"
    if not root.exists():
        return []
    samples: list[dict[str, Any]] = []
    for account_dir in root.iterdir():
        if not account_dir.is_dir():
            continue
        meta = read_json(account_dir / "account_metadata.json", {})
        fakeid = str(meta.get("fakeid") or "").strip()
        if not fakeid:
            continue
        for article in read_json(account_dir / "articles_index.json", []):
            metrics = article.get("metrics") or {}
            if not isinstance(metrics, dict) or not metrics:
                continue
            samples.append(
                {
                    "fakeid": fakeid,
                    "account_nickname": meta.get("nickname") or fakeid,
                    "article_id": article.get("article_id") or "",
                    "title": article.get("title") or "",
                    "url": article.get("url") or "",
                    "publish_time": article.get("publish_time"),
                    "metrics": metrics,
                    "content_fetched": bool(article.get("content_fetched")),
                    "updated_at": metrics.get("fetched_at") or meta.get("updated_at") or "",
                }
            )
    return sorted(
        samples,
        key=lambda item: (
            str((item.get("metrics") or {}).get("ref_date") or ""),
            str(item.get("updated_at") or ""),
        ),
        reverse=True,
    )[:limit]


def get_wechat_account(fakeid: str) -> dict[str, Any]:
    account_dir = safe_wechat_account_dir(fakeid)
    if not account_dir.exists():
        raise FileNotFoundError("WeChat account not found")
    return {
        "account": read_json(account_dir / "account_metadata.json", {}),
        "articles": annotate_wechat_retro_status(read_json(account_dir / "articles_index.json", [])),
        "run_state": public_wechat_run_state(read_json(account_dir / "run_state.json", {})),
    }


def public_wechat_run_state(run_state: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in (run_state or {}).items() if key != "api_base"}


async def collect_wechat_articles(body: dict[str, Any]) -> dict[str, Any]:
    fakeid = str(body.get("fakeid") or "").strip()
    if not fakeid:
        raise ValueError("缺少公众号 fakeid。")
    nickname = str(body.get("nickname") or "").strip()
    alias = str(body.get("alias") or "").strip()
    keyword = str(body.get("keyword") or "").strip()
    begin = max(0, int(body.get("begin") or 0))
    count = max(1, min(int(body.get("count") or 20), 100))
    params: dict[str, Any] = {"fakeid": fakeid, "begin": begin, "count": count}
    if keyword:
        params["keyword"] = keyword
    payload = await call_wechat_api("GET", "/api/public/articles", params=params)
    incoming = [normalize_wechat_article(item) for item in extract_wechat_list(payload, ("list", "articles", "items", "app_msg_list"))]

    account_dir = safe_wechat_account_dir(fakeid)
    existing = read_json(account_dir / "articles_index.json", [])
    articles = merge_wechat_articles(existing, incoming)
    account_meta = {
        **read_json(account_dir / "account_metadata.json", {}),
        "fakeid": fakeid,
        "nickname": nickname or read_json(account_dir / "account_metadata.json", {}).get("nickname") or fakeid,
        "alias": alias or read_json(account_dir / "account_metadata.json", {}).get("alias") or "",
        "updated_at": now_iso(),
        "source": "wechat-download-api",
    }
    run_state = {
        "last_run_at": now_iso(),
        "begin": begin,
        "count": count,
        "keyword": keyword,
        "incoming_count": len(incoming),
    }
    write_wechat_account_files(account_dir, account_meta, articles, run_state)
    return {"account": account_meta, "articles": articles, "run_state": run_state}


def get_wechat_article_record(fakeid: str, article_id: str) -> tuple[Path, dict[str, Any], list[dict[str, Any]]]:
    account_dir = safe_wechat_account_dir(fakeid)
    if not account_dir.exists():
        raise FileNotFoundError("WeChat account not found")
    articles = read_json(account_dir / "articles_index.json", [])
    article = next((item for item in articles if str(item.get("article_id")) == str(article_id)), None)
    if not article:
        raise FileNotFoundError("WeChat article not found")
    return account_dir, article, articles


def article_plain_text_from_payload(payload: dict[str, Any]) -> str:
    data = unwrap_wechat_data(payload)
    if isinstance(data, dict):
        plain = str(data.get("plain_content") or data.get("text") or "").strip()
        if plain:
            return plain
        content = str(data.get("content") or data.get("html") or "")
    else:
        content = str(payload)
    text = re.sub(r"<br\s*/?>", "\n", content)
    text = re.sub(r"</(p|div|section|h1|h2|h3|li)>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html_unescape(text)
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def html_unescape(text: str) -> str:
    import html as html_module

    return html_module.unescape(text)


def safe_int_value(value: Any, default: int | None = None) -> int | None:
    try:
        if value in (None, ""):
            return default
        return int(float(str(value)))
    except Exception:
        return default


def safe_float_value(value: Any, default: float | None = None) -> float | None:
    try:
        if value in (None, ""):
            return default
        return float(str(value))
    except Exception:
        return default


def first_present_value(*values: Any) -> Any:
    for value in values:
        if value not in (None, ""):
            return value
    return None


WECHAT_SCENE_LABELS = {
    0: "公众号消息",
    1: "聊天会话",
    2: "朋友圈",
    4: "公众号主页",
    5: "其它",
    6: "推荐",
    7: "搜一搜",
    9999: "全部",
}


def extract_js_json_object(text: str, marker: str) -> dict[str, Any] | None:
    start = text.find(marker)
    if start < 0:
        return None
    brace_start = text.find("{", start)
    if brace_start < 0:
        return None
    depth = 0
    in_string = False
    quote = ""
    escaped = False
    for index in range(brace_start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                in_string = False
            continue
        if char in ("'", '"'):
            in_string = True
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[brace_start : index + 1])
                except Exception:
                    return None
    return None


def normalize_wechat_scene_rows(rows: Any) -> list[dict[str, Any]]:
    if not isinstance(rows, list):
        return []
    normalized: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        scene = safe_int_value(row.get("scene"))
        normalized.append(
            {
                "ref_date": row.get("ref_date") or "",
                "scene": scene,
                "scene_label": WECHAT_SCENE_LABELS.get(scene, f"场景 {scene}" if scene is not None else "未知"),
                "read_user": safe_int_value(first_present_value(row.get("read_user"), row.get("read_count"))),
                "share_user": safe_int_value(first_present_value(row.get("share_user"), row.get("share_count"))),
            }
        )
    return normalized


def normalize_wechat_dimension_rows(rows: Any) -> list[dict[str, Any]]:
    if not isinstance(rows, list):
        return []
    normalized: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        normalized.append(
            {
                "label": str(row.get("dimension_value") or row.get("name") or "").strip(),
                "read_user": safe_int_value(first_present_value(row.get("read_uv"), row.get("user_count"))),
            }
        )
    return [item for item in normalized if item["label"]]


def normalize_wechat_jump_rows(rows: Any) -> list[dict[str, Any]]:
    if not isinstance(rows, list):
        return []
    normalized: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        position = safe_int_value(row.get("jump_pos_type"))
        label = ""
        if position is not None:
            start = max(0, position - 1) * 20
            end = position * 20
            label = f"{start}-{end}%"
        normalized.append(
            {
                "position": position,
                "position_label": label,
                "jump_user": safe_int_value(row.get("jump_uv")),
                "total_user": safe_int_value(row.get("jump_total_uv")),
                "jump_rate": safe_float_value(row.get("jump_pos_rate")),
            }
        )
    return normalized


def read_wechat_backend_credentials() -> dict[str, Any]:
    credentials_path = WECHAT_SIDECAR_SOURCE / "data" / ".credentials.json"
    creds = read_json(credentials_path, {})
    if not creds:
        env_path = WECHAT_SIDECAR_SOURCE / ".env"
        if env_path.exists():
            values: dict[str, str] = {}
            for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    key, value = line.split("=", 1)
                    values[key.strip()] = value.strip().strip('"').strip("'")
            creds = {
                "token": values.get("WECHAT_TOKEN", ""),
                "cookie": values.get("WECHAT_COOKIE", ""),
                "fakeid": values.get("WECHAT_FAKEID", ""),
                "nickname": values.get("WECHAT_NICKNAME", ""),
            }
    if not creds.get("token") or not creds.get("cookie"):
        raise ValueError("公众号后台未登录，请先扫码登录。")
    return creds


def wechat_metric_msgid(article: dict[str, Any]) -> str:
    raw = article.get("raw") or {}
    aid = str(raw.get("aid") or article.get("aid") or "").strip()
    if aid:
        return aid
    url = str(article.get("url") or raw.get("link") or "")
    parsed = parse_qs(urlparse(url).query)
    mid = (parsed.get("mid") or [""])[0]
    idx = (parsed.get("idx") or [""])[0]
    return f"{mid}_{idx}" if mid and idx else ""


def normalize_wechat_metric_article(metric: dict[str, Any]) -> dict[str, Any]:
    msgid = str(metric.get("msgid") or "").strip()
    title = str(metric.get("title") or f"后台文章 {msgid}" or "未命名文章").strip()
    article_id = hashlib.sha256(f"wechat-metric:{msgid}".encode("utf-8")).hexdigest()[:16]
    return {
        "article_id": article_id,
        "title": title,
        "url": "",
        "digest": "来自公众号后台表现数据，尚未关联原文链接。",
        "author": "",
        "cover": "",
        "publish_time": metric.get("publish_date") or metric.get("ref_date") or "",
        "item_show_type": metric.get("item_show_type"),
        "copyright_stat": None,
        "content_fetched": False,
        "content_path": None,
        "plain_content_path": None,
        "fetched_at": now_iso(),
        "metrics": metric,
        "raw": {
            "aid": msgid,
            "msgid": msgid,
            "source": "mp_backend",
            "metric": metric,
        },
    }


async def fetch_wechat_article_detail_metrics(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    token: str,
    metric: dict[str, Any],
) -> dict[str, Any]:
    msgid = str(metric.get("msgid") or "").strip()
    publish_date = str(metric.get("ref_date") or "").strip()
    if not msgid or not publish_date:
        return {}
    params = {
        "action": "detailpage",
        "msgid": msgid,
        "publish_date": publish_date,
        "pageVersion": 1,
        "type": "int",
        "token": token,
        "lang": "zh_CN",
    }
    response = await client.get("https://mp.weixin.qq.com/misc/appmsganalysis", params=params, headers=headers)
    response.raise_for_status()
    html = response.text
    if "mass_detail_new" not in html or "articleData:" not in html:
        return {}
    article_data = extract_js_json_object(html, "articleData:") or {}
    summary_data = extract_js_json_object(html, "articleSummaryData:") or {}
    detail_data = extract_js_json_object(html, "detailData:") or {}
    article_new = article_data.get("article_data_new") or {}
    if not isinstance(article_new, dict):
        article_new = {}
    subs_transform = article_data.get("subs_transform") or {}
    if not isinstance(subs_transform, dict):
        subs_transform = {}
    detail = {
        "title": article_data.get("title") or metric.get("title") or "",
        "publish_date": article_data.get("publish_date") or publish_date,
        "read_user": safe_int_value(article_new.get("read_uv"), metric.get("read_user")),
        "share_user": safe_int_value(article_new.get("share_uv"), metric.get("share_user")),
        "read_subscribe_user": safe_int_value(article_new.get("follow_after_read_uv"), metric.get("read_subscribe_user")),
        "finish_read_rate": safe_float_value(article_new.get("finished_read_pv_ratio"), metric.get("finish_read_rate")),
        "avg_article_read_time": safe_int_value(article_new.get("avg_article_read_time")),
        "like_count": safe_int_value(article_new.get("like_cnt")),
        "zaikan_count": safe_int_value(article_new.get("zaikan_cnt")),
        "comment_count": safe_int_value(article_new.get("comment_cnt")),
        "collection_user": safe_int_value(article_new.get("collection_uv")),
        "listen_count": safe_int_value(article_new.get("listen_pv")),
        "listen_user": safe_int_value(article_new.get("listen_uv")),
        "praise_money_fen": safe_int_value(article_new.get("praise_money")),
        "interaction_rate": safe_float_value(article_new.get("interaction_ratio")),
        "subs_transform": {
            "send_user": safe_int_value(subs_transform.get("send_uv")),
            "read_count": safe_int_value(subs_transform.get("read_pv")),
            "fans_share_count": safe_int_value(subs_transform.get("fans_share_pv")),
            "share_count": safe_int_value(subs_transform.get("all_share_pv")),
            "share_scene_read_count": safe_int_value(subs_transform.get("read_in_share_scene_pv")),
        },
        "read_channels": normalize_wechat_scene_rows(summary_data.get("list") if isinstance(summary_data, dict) else []),
        "audience_ages": normalize_wechat_dimension_rows(detail_data.get("ages") if isinstance(detail_data, dict) else []),
        "audience_genders": normalize_wechat_dimension_rows(detail_data.get("genders") if isinstance(detail_data, dict) else []),
        "audience_regions": normalize_wechat_dimension_rows(detail_data.get("regions") if isinstance(detail_data, dict) else []),
        "jump_stats": normalize_wechat_jump_rows(article_data.get("article_jump_stat")),
        "detail_source": "mp_backend:detailpage",
    }
    return {key: value for key, value in detail.items() if value not in (None, "", [], {})}


async def fetch_wechat_backend_metrics(
    days: int = 365,
    page_size: int = 50,
    detail_msgids: set[str] | None = None,
) -> dict[str, dict[str, Any]]:
    creds = read_wechat_backend_credentials()
    end_ts = int(time.time())
    begin_ts = end_ts - max(1, min(days, 1095)) * 86400
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": "https://mp.weixin.qq.com/",
        "Cookie": str(creds["cookie"]),
    }
    metrics: dict[str, dict[str, Any]] = {}

    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        for publish_list_type in (0, 1):
            offset = 0
            while offset < 1000:
                params = {
                    "action": "get_article_total",
                    "begin_timestamp": begin_ts,
                    "end_timestamp": end_ts,
                    "offset": offset,
                    "size": page_size,
                    "publish_list_type": publish_list_type,
                    "token": creds["token"],
                    "lang": "zh_CN",
                    "f": "json",
                    "ajax": 1,
                }
                response = await client.get("https://mp.weixin.qq.com/misc/appmsganalysis", params=params, headers=headers)
                response.raise_for_status()
                payload = response.json()
                base_resp = payload.get("base_resp") or {}
                if int(base_resp.get("ret") or 0) != 0:
                    raise ValueError(f"公众号后台统计接口错误：{base_resp.get('err_msg') or base_resp.get('ret')}")
                tables = ((payload.get("body") or {}).get("tables") or [])
                if not tables:
                    break
                lines = tables[0].get("lines") or []
                for line in lines:
                    fields = {
                        str(field.get("key")): field.get("value")
                        for field in line.get("fields", [])
                        if isinstance(field, dict) and field.get("key")
                    }
                    msgid = str(fields.get("msgid") or "").strip()
                    if not msgid:
                        continue
                    metrics[msgid] = {
                        **metrics.get(msgid, {}),
                        "msgid": msgid,
                        "title": fields.get("title") or "",
                        "ref_date": fields.get("ref_date") or fields.get("refdate") or "",
                        "read_user": safe_int_value(fields.get("read_user")),
                        "share_user": safe_int_value(fields.get("share_user")),
                        "read_subscribe_user": safe_int_value(fields.get("read_subscribe_user")),
                        "finish_read_rate": safe_float_value(fields.get("finish_read_rate")),
                        "publish_type": fields.get("publish_type") or fields.get("publishtype"),
                        "item_show_type": fields.get("item_show_type"),
                        "publish_list_type": publish_list_type,
                        "source": "mp_backend:get_article_total",
                        "fetched_at": now_iso(),
                    }
                if len(lines) < page_size:
                    break
                offset += page_size

        for tmpl in (17, 18):
            offset = 0
            while offset < 1000:
                args = {
                    "begin_date": datetime.fromtimestamp(begin_ts).strftime("%Y%m%d"),
                    "end_date": datetime.fromtimestamp(end_ts).strftime("%Y%m%d"),
                    "offset": offset,
                    "size": page_size,
                }
                data = {
                    "action": "query",
                    "busi": 3,
                    "tmpl": tmpl,
                    "args": json.dumps(args, separators=(",", ":")),
                    "token": creds["token"],
                    "lang": "zh_CN",
                    "f": "json",
                    "ajax": 1,
                }
                response = await client.post("https://mp.weixin.qq.com/misc/datacubequery", data=data, headers=headers)
                response.raise_for_status()
                payload = response.json()
                base_resp = payload.get("base_resp") or {}
                if int(base_resp.get("ret") or 0) != 0:
                    break
                rows = payload.get("data") or []
                for row in rows:
                    msgid = str(row.get("msgid") or "").strip()
                    if not msgid:
                        continue
                    metrics[msgid] = {
                        **metrics.get(msgid, {}),
                        "msgid": msgid,
                        "ref_date": metrics.get(msgid, {}).get("ref_date") or row.get("refdate") or "",
                        "read_count": safe_int_value(row.get("total_pv")),
                        "share_count": safe_int_value(row.get("total_share")),
                        "send_read_rate": safe_float_value(row.get("read_rate")),
                        "finish_read_rate": safe_float_value(row.get("finish_read_rate"), metrics.get(msgid, {}).get("finish_read_rate")),
                        "source": "mp_backend:appmsganalysis+datacube",
                        "fetched_at": now_iso(),
                    }
                if len(rows) < page_size:
                    break
                offset += page_size

        for msgid in list(metrics):
            if detail_msgids is not None and msgid not in detail_msgids:
                continue
            detail = await fetch_wechat_article_detail_metrics(client, headers, str(creds["token"]), metrics[msgid])
            if detail:
                metrics[msgid] = {
                    **metrics[msgid],
                    **detail,
                    "source": "mp_backend:appmsganalysis+datacube+detailpage",
                    "fetched_at": now_iso(),
                }

    return metrics


async def refresh_wechat_account_metrics(fakeid: str) -> dict[str, Any]:
    account_dir = safe_wechat_account_dir(fakeid)
    if not account_dir.exists():
        raise FileNotFoundError("WeChat account not found")
    account_meta = read_json(account_dir / "account_metadata.json", {"fakeid": fakeid})
    creds = read_wechat_backend_credentials()
    own_fakeid = str(creds.get("fakeid") or "").strip()
    if own_fakeid and own_fakeid != fakeid:
        raise ValueError("当前后台登录态只允许刷新自己的公众号表现数据。")

    articles = read_json(account_dir / "articles_index.json", [])
    metrics_by_msgid = await fetch_wechat_backend_metrics()
    articles_by_msgid = {
        msgid: article
        for article in articles
        for msgid in [wechat_metric_msgid(article)]
        if msgid
    }
    matched = 0
    added = 0
    for msgid, metric in metrics_by_msgid.items():
        article = articles_by_msgid.get(msgid)
        if article is not None:
            article["metrics"] = metric
            matched += 1
        else:
            articles.append(normalize_wechat_metric_article(metric))
            added += 1
    articles = sorted(articles, key=wechat_article_sort_value, reverse=True)
    account_meta["updated_at"] = now_iso()
    previous_run_state = public_wechat_run_state(read_json(account_dir / "run_state.json", {}))
    run_state = {
        **previous_run_state,
        "metrics_last_run_at": now_iso(),
        "metrics_source": "mp_backend",
        "metrics_available_count": len(metrics_by_msgid),
        "metrics_matched_count": matched,
        "metrics_added_count": added,
        "metrics_imported_count": matched + added,
    }
    write_wechat_account_files(account_dir, account_meta, articles, run_state)
    return {"account": account_meta, "articles": articles, "run_state": run_state, "metrics": metrics_by_msgid}


async def fetch_wechat_article_content(fakeid: str, article_id: str) -> dict[str, Any]:
    account_dir, article, articles = get_wechat_article_record(fakeid, article_id)
    url = str(article.get("url") or "").strip()
    if not url:
        raise ValueError("这篇文章没有 URL，无法获取全文。")
    payload = await call_wechat_api("POST", "/api/article", json_body={"url": url})
    data = unwrap_wechat_data(payload)
    detail = data if isinstance(data, dict) else {"raw": data}
    title = str(detail.get("title") or article.get("title") or "未命名文章")
    plain_text = article_plain_text_from_payload(payload)
    article_dir = account_dir / "articles" / article_id
    article_dir.mkdir(parents=True, exist_ok=True)
    (article_dir / "article.json").write_text(
        json.dumps({"source": article, "detail": detail, "raw": payload}, ensure_ascii=False, indent=2, default=json_default),
        encoding="utf-8",
    )
    markdown = "\n".join([
        f"# {title}",
        "",
        "## 来源",
        "",
        f"- 平台：微信公众号",
        f"- 公众号：{read_json(account_dir / 'account_metadata.json', {}).get('nickname') or fakeid}",
        f"- fakeid：{fakeid}",
        f"- URL：{url}",
        f"- 发布时间：{detail.get('publish_time') or article.get('publish_time') or '-'}",
        "",
        "## 摘要",
        "",
        str(article.get("digest") or "-"),
        "",
        "## 正文",
        "",
        plain_text or "未提取到纯文本正文。",
        "",
    ])
    (article_dir / "article.md").write_text(markdown, encoding="utf-8")

    for item in articles:
        if str(item.get("article_id")) == article_id:
            item.update({
                "title": title,
                "author": detail.get("author") or item.get("author") or "",
                "publish_time": detail.get("publish_time") or item.get("publish_time"),
                "content_fetched": True,
                "content_path": str((article_dir / "article.json").relative_to(account_dir)),
                "plain_content_path": str((article_dir / "article.md").relative_to(account_dir)),
                "content_fetched_at": now_iso(),
            })
            article = item
            break
    account_meta = read_json(account_dir / "account_metadata.json", {"fakeid": fakeid})
    account_meta["updated_at"] = now_iso()
    write_wechat_account_files(account_dir, account_meta, articles, read_json(account_dir / "run_state.json", {}))
    return {"article": article, "detail": detail, "plain_text": plain_text, "path": str(article_dir / "article.md")}


def validate_wechat_article_url(value: str) -> str:
    url = (extract_first_url(value) or value or "").strip()
    if not url:
        raise ValueError("请粘贴微信公众号文章链接。")
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if host != "mp.weixin.qq.com" or parsed.path not in {"/s"} and not parsed.path.startswith("/s/"):
        raise ValueError("当前只支持 mp.weixin.qq.com/s 开头的公众号文章链接。")
    return url


def wechat_detail_field(detail: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = detail.get(key)
        if value not in (None, ""):
            return value
    raw = detail.get("raw")
    if isinstance(raw, dict):
        for key in keys:
            value = raw.get(key)
            if value not in (None, ""):
                return value
    return None


async def import_wechat_article_url(body: dict[str, Any]) -> dict[str, Any]:
    url = validate_wechat_article_url(str(body.get("url") or body.get("input") or ""))
    article_id = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    account_dir = safe_wechat_account_dir(WECHAT_REFERENCE_FAKEID)
    existing_articles = read_json(account_dir / "articles_index.json", [])
    existing = next(
        (
            item
            for item in existing_articles
            if str(item.get("article_id")) == article_id or str(item.get("url") or "").strip() == url
        ),
        None,
    )

    payload = await call_wechat_api("POST", "/api/article", json_body={"url": url})
    data = unwrap_wechat_data(payload)
    detail = data if isinstance(data, dict) else {"raw": data}
    plain_text = article_plain_text_from_payload(payload)
    title = str(wechat_detail_field(detail, "title", "appmsg_title") or (existing or {}).get("title") or "未命名文章").strip()
    digest = str(wechat_detail_field(detail, "digest", "summary", "description") or (existing or {}).get("digest") or "").strip()
    author = str(wechat_detail_field(detail, "author", "author_name") or (existing or {}).get("author") or "").strip()
    publish_time = wechat_detail_field(detail, "publish_time_str", "publish_time", "update_time", "create_time") or (existing or {}).get("publish_time")
    imported_at = now_iso()

    account_meta = {
        **read_json(account_dir / "account_metadata.json", {}),
        "fakeid": WECHAT_REFERENCE_FAKEID,
        "nickname": "本地参考",
        "alias": "wechat-fixture-account-8c919904d20c",
        "updated_at": imported_at,
        "source": "wechat-fixture-account-8c919904d20c",
    }
    article_dir = account_dir / "articles" / article_id
    article_dir.mkdir(parents=True, exist_ok=True)
    article = {
        **(existing or {}),
        "article_id": article_id,
        "title": title,
        "url": url,
        "digest": digest,
        "author": author,
        "cover": wechat_detail_field(detail, "cover", "cover_url", "thumb_url") or (existing or {}).get("cover") or "",
        "publish_time": publish_time,
        "content_fetched": True,
        "content_path": str((article_dir / "article.json").relative_to(account_dir)),
        "plain_content_path": str((article_dir / "article.md").relative_to(account_dir)),
        "content_fetched_at": imported_at,
        "imported_at": (existing or {}).get("imported_at") or imported_at,
        "source": "url_import",
        "raw": (existing or {}).get("raw") or {"url": url},
    }
    (article_dir / "article.json").write_text(
        json.dumps({"source": article, "detail": detail, "raw": payload}, ensure_ascii=False, indent=2, default=json_default),
        encoding="utf-8",
    )
    markdown = "\n".join([
        f"# {title}",
        "",
        "## 来源",
        "",
        "- 平台：微信公众号",
        "- 类型：本地参考",
        f"- URL：{url}",
        f"- 作者：{author or '-'}",
        f"- 发布时间：{publish_time or '-'}",
        "",
        "## 摘要",
        "",
        digest or "-",
        "",
        "## 正文",
        "",
        plain_text or "未提取到纯文本正文。",
        "",
    ])
    (article_dir / "article.md").write_text(markdown, encoding="utf-8")

    articles = merge_wechat_articles([item for item in existing_articles if str(item.get("article_id")) != article_id], [article])
    run_state = {
        **read_json(account_dir / "run_state.json", {}),
        "last_url_import_at": imported_at,
        "last_url": url,
        "source": "wechat-fixture-account-8c919904d20c",
    }
    write_wechat_account_files(account_dir, account_meta, articles, run_state)
    return {
        "account": account_meta,
        "articles": articles,
        "article": article,
        "detail": detail,
        "plain_text": plain_text,
        "path": str(article_dir / "article.md"),
        "existing": existing is not None,
    }


def wechat_article_lab_payload(fakeid: str, article_id: str) -> dict[str, Any]:
    account_dir, article, _articles = get_wechat_article_record(fakeid, article_id)
    account_meta = read_json(account_dir / "account_metadata.json", {"fakeid": fakeid})
    plain_path = account_dir / str(article.get("plain_content_path") or "")
    body = plain_path.read_text(encoding="utf-8") if plain_path.exists() and plain_path.is_file() else ""
    title = str(article.get("title") or article_id).strip()
    if not body:
        body = "\n".join([
            f"# {title}",
            "",
            "## 来源",
            "",
            f"- 平台：微信公众号",
            f"- 公众号：{account_meta.get('nickname') or fakeid}",
            f"- fakeid：{fakeid}",
            f"- URL：{article.get('url') or '-'}",
            "",
            "## 摘要",
            "",
            str(article.get("digest") or "-"),
            "",
            "## 正文",
            "",
            "尚未获取全文。请先点击“获取全文”，再搬入脚本池。",
            "",
        ])
    return {
        "title": title[:90],
        "content": body,
        "has_content": bool(article.get("content_fetched")),
        "account": account_meta,
        "article": article,
    }


def move_wechat_article_to_candidate(fakeid: str, article_id: str) -> dict[str, Any]:
    payload = wechat_article_lab_payload(fakeid, article_id)
    candidate_body = {
        "title": payload["title"],
        "snapshot_text": payload["content"],
        "tier": "tier1" if payload["has_content"] else "tier2",
        "source": "smartdohub:wechat-download-api",
        "url": payload["article"].get("url") or "",
        "category": "wechat",
        "note": f"公众号：{payload['account'].get('nickname') or fakeid}",
    }
    candidate_id = candidate_id_from_payload(
        str(candidate_body["title"]),
        str(candidate_body["source"]),
        str(candidate_body["url"]),
    )
    existing = bool(payload["article"].get("candidate_id")) or candidate_id in read_text(CANDIDATES_PATH)
    if existing:
        result = {"ok": True, "candidate_id": candidate_id, "candidates": parse_candidates_md(), "existing": True}
    else:
        result = append_candidate(candidate_body)
        result["existing"] = False

    account_dir, article, articles = get_wechat_article_record(fakeid, article_id)
    saved_at = article.get("candidate_saved_at") or now_iso()
    for item in articles:
        if str(item.get("article_id")) == str(article_id):
            item.update({
                "candidate_id": candidate_id,
                "candidate_path": relative_to_root(CANDIDATES_PATH),
                "candidate_saved_at": saved_at,
            })
            article = item
            break
    account_meta = read_json(account_dir / "account_metadata.json", {"fakeid": fakeid})
    account_meta["updated_at"] = now_iso()
    write_wechat_account_files(account_dir, account_meta, articles, read_json(account_dir / "run_state.json", {}))
    result["material"] = {
        "title": payload["title"],
        "has_content": payload["has_content"],
        "platform": "wechat",
    }
    result["article"] = article
    return result


def move_wechat_article_to_script(fakeid: str, article_id: str) -> dict[str, Any]:
    payload = wechat_article_lab_payload(fakeid, article_id)
    result = create_cheat_script({
        "title": payload["title"],
        "content": payload["content"],
        "target_form": "wechat_article",
    })
    result["material"] = {
        "title": payload["title"],
        "has_content": payload["has_content"],
        "platform": "wechat",
    }
    return result


def wechat_metric_actuals(metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "views": first_present_value(metrics.get("read_count"), metrics.get("read_user")),
        "likes": metrics.get("like_count"),
        "comments": metrics.get("comment_count"),
        "collects": metrics.get("collection_user"),
        "shares": first_present_value(metrics.get("share_count"), metrics.get("share_user")),
        "finish_read_rate": metrics.get("finish_read_rate"),
        "avg_article_read_time": metrics.get("avg_article_read_time"),
        "read_subscribe_user": metrics.get("read_subscribe_user"),
    }


def wechat_retro_paths_by_article_id() -> dict[str, Path]:
    paths: dict[str, Path] = {}
    if not PREDICTIONS_DIR.exists():
        return paths
    pattern = re.compile(r"^\*\*Wechat Article ID\*\*:\s*(.+?)\s*$", re.MULTILINE)
    for path in PREDICTIONS_DIR.glob("*.md"):
        match = pattern.search(read_text(path))
        if match:
            paths[match.group(1).strip()] = path
    return paths


def annotate_wechat_retro_status(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    retro_paths = wechat_retro_paths_by_article_id()
    output: list[dict[str, Any]] = []
    for article in articles:
        next_article = dict(article)
        article_id = str(next_article.get("article_id") or "")
        retro_path = retro_paths.get(article_id)
        if retro_path:
            next_article["retro_path"] = relative_to_root(retro_path)
            next_article["retro_saved_at"] = datetime.fromtimestamp(retro_path.stat().st_mtime).isoformat()
        else:
            next_article.pop("retro_path", None)
            next_article.pop("retro_saved_at", None)
        output.append(next_article)
    return output


def create_wechat_article_retro_sample(fakeid: str, article_id: str) -> dict[str, Any]:
    creds = read_wechat_backend_credentials()
    own_fakeid = str(creds.get("fakeid") or "").strip()
    if own_fakeid and own_fakeid != fakeid:
        raise ValueError("历史复盘只允许导入自己的文章。请先切换到当前后台登录的公众号。")

    payload = wechat_article_lab_payload(fakeid, article_id)
    article = payload["article"]
    metrics = article.get("metrics") or {}
    if not isinstance(metrics, dict) or not metrics:
        raise ValueError("这篇文章还没有表现数据。请先点“刷新表现”。")

    existing_marker = f"**Wechat Article ID**: {article_id}"
    existing_prediction_path: Path | None = None
    for path in (PREDICTIONS_DIR.glob("*.md") if PREDICTIONS_DIR.exists() else []):
        if existing_marker in read_text(path):
            existing_prediction_path = path
            break

    title = payload["title"]
    actual = wechat_metric_actuals(metrics)
    metric_lines = [
        f"- 阅读：{actual.get('views') or '-'}",
        f"- 点赞：{actual.get('likes') if actual.get('likes') is not None else '-'}",
        f"- 评论：{actual.get('comments') if actual.get('comments') is not None else '-'}",
        f"- 收藏：{actual.get('collects') if actual.get('collects') is not None else '-'}",
        f"- 分享：{actual.get('shares') if actual.get('shares') is not None else '-'}",
        f"- 完成率：{float(actual['finish_read_rate']) * 100:.1f}%" if actual.get("finish_read_rate") is not None else "- 完成率：-",
        f"- 平均阅读时长：{actual.get('avg_article_read_time') or '-'} 秒",
        f"- 读后关注：{actual.get('read_subscribe_user') if actual.get('read_subscribe_user') is not None else '-'}",
    ]
    channel_lines = []
    for item in (metrics.get("read_channels") or [])[:8]:
        if not isinstance(item, dict) or item.get("scene") == 9999:
            continue
        channel_lines.append(f"- {item.get('scene_label') or item.get('scene')}：阅读 {item.get('read_user') or 0}，分享 {item.get('share_user') or 0}")
    region_lines = [
        f"- {item.get('label')}：{item.get('read_user') or 0}"
        for item in (metrics.get("audience_regions") or [])[:8]
        if isinstance(item, dict) and item.get("label")
    ]
    gender_lines = [
        f"- {item.get('label')}：{item.get('read_user') or 0}"
        for item in (metrics.get("audience_genders") or [])[:6]
        if isinstance(item, dict) and item.get("label")
    ]

    script_hash = hashlib.sha256((str(article_id) + "|" + title).encode("utf-8")).hexdigest()[:12]
    filename = f"{datetime.now().strftime('%Y-%m-%d')}_{script_hash}_{sanitize_slug(title, 'wechat_retro')}_wechat_retro.md"
    PREDICTIONS_DIR.mkdir(parents=True, exist_ok=True)
    prediction_path = existing_prediction_path or (PREDICTIONS_DIR / filename)
    prediction_text = f"""# {title} — 历史复盘样本

**Article ID**: {script_hash}
**Wechat Article ID**: {article_id}
**Title**: {title}
**Platform**: wechat
**Target Form**: wechat_article
**Rubric Profile**: wechat_article
**Rubric Version**: **{(read_json(CHEAT_STATE_PATH, {}) or {}).get("rubric_version") or "v0"}**
**预测时间**: N/A（发布后导入）
**Script Path**: N/A
**Script Hash**: {script_hash}
**Prediction Basis**: reconstructed_post_publish
**Scored By**: N/A
**BlindScored By**: N/A
**BlindScore Disagreement**: []
**预测时数据状态**: **not_blind**（这是已发布后从公众号后台导入的历史样本，不计入 blind calibration_samples）

## 输入快照

**公众号**: {payload['account'].get('nickname') or fakeid}
**发布时间**: {article.get('publish_time') or metrics.get('publish_date') or metrics.get('ref_date') or '-'}
**发布链接**: {article.get('url') or '-'}

## 预测

无。该样本是在看到公众号后台数据之后导入，只用于历史 benchmark 和 rubric 观察，不作为盲预测准确率样本。

## 复盘

### 复盘记录 — {datetime.now().date().isoformat()}

**抓取时间**: {now_iso()}
**数据来源**: mp_backend:wechat_detailpage
**发布链接**: {article.get('url') or '-'}

#### 实绩数据
{chr(10).join(metric_lines)}

#### 阅读来源
{chr(10).join(channel_lines) if channel_lines else "-"}

#### 读者画像
**地域**
{chr(10).join(region_lines) if region_lines else "-"}

**性别**
{chr(10).join(gender_lines) if gender_lines else "-"}

#### 哪些预测被验证
N/A。该样本没有发布前预测。

#### 哪些预测被推翻
N/A。该样本没有发布前预测。

#### 需要写进 rubric_notes.md 的新观察
待人工判断。建议只沉淀可复用观察，不把单篇数据直接当规则。
"""
    state = read_json(CHEAT_STATE_PATH, {})
    rubric_version = profile_rubric_version("wechat_article", state)
    prediction_text = prediction_text.replace(f"**Rubric Version**: **{(state or {}).get('rubric_version') or 'v0'}**", f"**Rubric Version**: **{rubric_version}**")
    prediction_path.write_text(render_front_matter({
        "target_form": "wechat_article",
        "platform": "wechat",
        "rubric_profile": "wechat_article",
        "rubric_version": rubric_version,
        "created_at": now_iso(),
        "legacy_inferred": False,
    }, prediction_text), encoding="utf-8")
    state["last_retro_at"] = now_iso()
    if existing_prediction_path is None:
        profile_state(state, "wechat_article")["historical_samples"] = int(profile_state(state, "wechat_article").get("historical_samples") or 0) + 1
    CHEAT_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    account_dir, _article, articles = get_wechat_article_record(fakeid, article_id)
    retro_article = None
    for item in articles:
        if str(item.get("article_id")) == str(article_id):
            item["retro_path"] = relative_to_root(prediction_path)
            item["retro_saved_at"] = now_iso()
            retro_article = item
            break
    write_wechat_account_files(
        account_dir,
        read_json(account_dir / "account_metadata.json", {"fakeid": fakeid}),
        articles,
        read_json(account_dir / "run_state.json", {}),
    )
    return {
        "ok": True,
        "prediction": parse_prediction(prediction_path),
        "path": relative_to_root(prediction_path),
        "existing": existing_prediction_path is not None,
        "updated": existing_prediction_path is not None,
        "article": retro_article,
    }


def get_wechat_article_detail(fakeid: str, article_id: str) -> dict[str, Any]:
    account_dir, article, _articles = get_wechat_article_record(fakeid, article_id)
    plain_text = ""
    detail = None
    plain_path = account_dir / str(article.get("plain_content_path") or "")
    detail_path = account_dir / str(article.get("content_path") or "")
    if plain_path.exists() and plain_path.is_file():
        plain_text = plain_path.read_text(encoding="utf-8")
    if detail_path.exists() and detail_path.is_file():
        detail = read_json(detail_path, None)
    return {
        "account": read_json(account_dir / "account_metadata.json", {}),
        "article": article,
        "plain_text": plain_text,
        "detail": detail,
    }


async def call_llm_json(
    system_prompt: str,
    user_payload: dict[str, Any],
    max_tokens: int = 1800,
    timeout_override: float | None = None,
    llm_selection: Any = None,
) -> dict[str, Any]:
    llm_config = resolve_llm_config(llm_selection)
    api_key = str(llm_config.get("api_key") or "")
    if not api_key:
        raise ValueError(
            f"模型预设“{llm_config.get('profile_name') or llm_config.get('profile_id') or '默认模型'}”缺少 LLM API key。请在 SmartDohub 的“AI设置”页保存 API key，"
            "或设置 SMARTDOHUB_LLM_API_KEY / OPENAI_API_KEY 后重启服务。"
        )

    base_url = str(llm_config.get("base_url") or "https://api.openai.com/v1").rstrip("/")
    model = str(llm_config.get("model") or "gpt-4o-mini")
    timeout = float(timeout_override if timeout_override is not None else (llm_config.get("timeout") or 60))
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ],
        "temperature": 0.2,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            response = await client.post(
                f"{base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
        except httpx.ReadTimeout as exc:
            raise ValueError(f"AI 生成超时（>{int(timeout)}s）。当前选材较长，建议减少素材篇数或在 AI设置里提高超时。") from exc
        except httpx.HTTPStatusError as exc:
            if exc.response is not None and exc.response.status_code == 524:
                raise ValueError("AI 生成超时（上游服务 524）。当前请求过重，建议减少素材篇数或缩短单篇内容后再试。") from exc
            raise
    content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    result = extract_json_object(content)
    result["_llm"] = {
        "model": model,
        "base_url": base_url,
        "profile_id": llm_config.get("profile_id"),
        "profile_name": llm_config.get("profile_name"),
    }
    return result


def parse_front_matter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 4)
    if end < 0:
        return {}, text
    raw = text[4:end].strip()
    body = text[end + 4 :]
    if body.startswith("\n"):
        body = body[1:]
    data: dict[str, str] = {}
    for line in raw.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        data[key.strip()] = value.strip().strip('"')
    return data, body


def strip_script_front_matter(text: str) -> str:
    return parse_front_matter(text)[1]


def render_front_matter(data: dict[str, Any], body: str) -> str:
    lines = ["---"]
    for key, value in data.items():
        if value is None:
            continue
        text = str(value).replace("\n", " ").strip()
        lines.append(f"{key}: {text}")
    lines.append("---")
    return "\n".join(lines) + "\n\n" + body.strip() + "\n"


def script_body_hash(body: str) -> str:
    return hashlib.sha256((body or "").strip().encode("utf-8")).hexdigest()[:12]


def infer_script_target_form(front_matter: dict[str, Any], text: str = "") -> str:
    if front_matter.get("target_form"):
        return canonical_target_form(front_matter.get("target_form"), required=False)
    if "平台：微信公众号" in text or "mp.weixin.qq.com" in text or "公众号" in text[:500]:
        return "wechat_article"
    return "douyin_speech"


def get_script_payload(script_path_text: str) -> dict[str, Any]:
    script_path = safe_project_path(script_path_text)
    try:
        script_path.relative_to(SCRIPTS_DIR.resolve())
    except ValueError:
        raise ValueError("脚本必须位于 scripts/ 目录。")
    if not script_path.exists() or not script_path.is_file():
        raise FileNotFoundError("脚本文件不存在。")
    full_text = read_text(script_path)
    front_matter, script_text = parse_front_matter(full_text)
    target_form = infer_script_target_form(front_matter, full_text)
    rubric_version = front_matter.get("rubric_version") if front_matter else None
    body_hash = script_body_hash(script_text)
    return {
        "path": relative_to_root(script_path),
        "title": script_path.stem,
        "text": script_text,
        "content": script_text,
        "front_matter": front_matter,
        "target_form": target_form,
        "rubric_profile": target_form,
        "rubric_version": rubric_version,
        "legacy_inferred": not bool(front_matter.get("target_form")),
        "hash": body_hash,
        "body_hash": body_hash,
        "full_hash": hashlib.sha256(full_text.encode("utf-8")).hexdigest()[:12],
        "char_count": len(script_text),
    }


def read_script_score_cache() -> dict[str, Any]:
    cache = read_json(SCRIPT_SCORE_CACHE_PATH, {})
    return cache if isinstance(cache, dict) else {}


def cached_script_score(relative_path: str, script_hash: str | None = None, target_form: Any = "douyin_speech") -> dict[str, Any] | None:
    item = read_script_score_cache().get(relative_path)
    if not isinstance(item, dict):
        return None
    target = canonical_target_form(target_form, required=False)
    if "profiles" in item:
        item = item.get("profiles", {}).get(target)
        if not isinstance(item, dict):
            return None
    elif item.get("scores"):
        if target != "douyin_speech":
            return None
        item = {**item, "legacy_dimensions": True, "target_form": "douyin_speech", "rubric_profile": "douyin_speech"}
    current_version = profile_rubric_version(target)
    if item.get("rubric_version") and item.get("rubric_version") != current_version:
        return None
    if script_hash and item.get("script_hash") and item.get("script_hash") != script_hash:
        return None
    return item


def save_script_score_cache(script: dict[str, Any], score_result: dict[str, Any], target_form: Any = "douyin_speech") -> dict[str, Any]:
    relative_path = str(script.get("path") or "")
    if not relative_path:
        return score_result
    target = canonical_target_form(target_form, required=False)
    state = read_json(CHEAT_STATE_PATH, {})
    cache = read_script_score_cache()
    existing = cache.get(relative_path)
    if not isinstance(existing, dict) or "profiles" not in existing:
        existing = {"profiles": {}}
    entry = {
        "scores": score_result.get("scores") or {},
        "composite": score_result.get("composite"),
        "reasons": score_result.get("reasons") if isinstance(score_result.get("reasons"), dict) else {},
        "summary": str(score_result.get("summary") or ""),
        "revision_notes": score_result.get("revision_notes") if isinstance(score_result.get("revision_notes"), list) else [],
        "llm": score_result.get("llm"),
        "script_hash": script.get("hash"),
        "target_form": target,
        "rubric_profile": target,
        "rubric_version": profile_rubric_version(target, state),
        "updated_at": now_iso(),
    }
    existing["profiles"][target] = entry
    cache[relative_path] = existing
    SCRIPT_SCORE_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCRIPT_SCORE_CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2, default=json_default), encoding="utf-8")
    return entry


async def ai_score_script(body: dict[str, Any]) -> dict[str, Any]:
    target_form = canonical_target_form(body.get("target_form"))
    script = get_script_payload(str(body.get("script_path") or ""))
    state = read_json(CHEAT_STATE_PATH, {})
    prompt = load_profile_prompt(target_form, "score_script")
    system_prompt = prompt["system"]
    result = await call_llm_json(
        system_prompt,
        {
            "task": "score_script",
            "target_form": target_form,
            "rubric_profile": target_form,
            "dimensions": profile_dimension_labels(target_form),
            "profile_dimensions": profile_dimensions(target_form),
            "rubric_version": profile_rubric_version(target_form, state),
            "rubric_text": profile_rubric_text(target_form)[:18000],
            "script_path": script["path"],
            "script_text": script["text"],
            "required_json_schema": prompt["required_json_schema"],
        },
        llm_selection=body.get("llm"),
    )
    scores = coerce_profile_scores(target_form, result.get("scores"))
    response = {
        "ok": True,
        "target_form": target_form,
        "scores": scores,
        "composite": composite_from_profile_scores(target_form, scores),
        "reasons": result.get("reasons") if isinstance(result.get("reasons"), dict) else {},
        "summary": str(result.get("summary") or ""),
        "revision_notes": result.get("revision_notes") if isinstance(result.get("revision_notes"), list) else [],
        "llm": result.get("_llm"),
    }
    save_script_score_cache(script, response, target_form)
    return response


async def ai_revise_script_by_dimensions(body: dict[str, Any]) -> dict[str, Any]:
    target_form = canonical_target_form(body.get("target_form"))
    script = get_script_payload(str(body.get("script_path") or ""))
    state = read_json(CHEAT_STATE_PATH, {})
    profile = get_profile(target_form)
    dims = profile_dimensions(target_form)
    scores = coerce_profile_scores(target_form, body.get("scores"))

    raw_dimensions = body.get("target_dimensions")
    target_dimensions: list[str] = []
    if isinstance(raw_dimensions, list):
        for value in raw_dimensions:
            dim = str(value or "").strip()
            if dim in dims and dim not in target_dimensions:
                target_dimensions.append(dim)
    if not target_dimensions:
        target_dimensions = [dim for dim, conf in dims.items() if int(scores.get(dim, 0) or 0) <= int(conf["weakness_threshold"])]
    if not target_dimensions:
        target_dimensions = sorted(dims, key=lambda dim: int(scores.get(dim, 0) or 0))[:2]

    script_text = str(body.get("script_text") or script["text"]).strip()
    if not script_text:
        raise ValueError("修订稿内容不能为空。")

    prompt = load_profile_prompt(target_form, "revise_by_dimensions")
    system_prompt = prompt["system"]
    result = await call_llm_json(
        system_prompt,
        {
            "task": "revise_script_by_weak_dimensions",
            "target_form": target_form,
            "script_path": script["path"],
            "title": body.get("title") or script["title"],
            "rubric_version": profile_rubric_version(target_form, state),
            "dimensions": profile_dimension_labels(target_form),
            "profile_dimensions": dims,
            "target_dimensions": target_dimensions,
            "current_scores": scores,
            "score_reasons": body.get("score_reasons") if isinstance(body.get("score_reasons"), dict) else {},
            "rubric_text": profile_rubric_text(target_form)[:12000],
            "script_text": script_text,
            "revision_rules": profile["revision_rules"],
            "revision_actions": profile["revision_actions"],
            "required_json_schema": prompt["required_json_schema"],
        },
        max_tokens=2800,
        timeout_override=180,
        llm_selection=body.get("llm"),
    )

    revised_markdown = str(result.get("revised_text") or result.get("revised_markdown") or "").strip()
    if not revised_markdown:
        raise ValueError("AI 没有返回可用修订稿。")

    returned_dimensions = result.get("target_dimensions")
    if not isinstance(returned_dimensions, list):
        returned_dimensions = target_dimensions

    return {
        "ok": True,
        "target_form": target_form,
        "title": str(result.get("title") or body.get("title") or script["title"]).strip(),
        "target_dimensions": [str(dim) for dim in returned_dimensions if str(dim) in dims],
        "changed_dimensions": [str(dim) for dim in (result.get("changed_dimensions") or returned_dimensions) if str(dim) in dims],
        "change_plan": result.get("change_plan") if isinstance(result.get("change_plan"), list) else [],
        "dimension_targets": result.get("dimension_targets") if isinstance(result.get("dimension_targets"), dict) else {},
        "risk_notes": result.get("risk_notes") if isinstance(result.get("risk_notes"), list) else [],
        "revised_markdown": revised_markdown,
        "revised_text": revised_markdown,
        "source_path": script["path"],
        "llm": result.get("_llm"),
    }


async def ai_score_candidate(candidate_id: str, target_form: Any, llm_selection: Any = None) -> dict[str, Any]:
    target_form = canonical_target_form(target_form)
    candidate = get_candidate_payload(candidate_id)
    state = read_json(CHEAT_STATE_PATH, {})
    prompt = load_profile_prompt(target_form, "score_candidate")
    system_prompt = prompt["system"]
    source_platform = candidate_source_platform(candidate)
    result = await call_llm_json(
        system_prompt,
        {
            "task": "score_candidate_material",
            "target_form": target_form,
            "rubric_profile": target_form,
            "dimensions": profile_dimension_labels(target_form),
            "profile_dimensions": profile_dimensions(target_form),
            "rubric_version": profile_rubric_version(target_form, state),
            "rubric_text": profile_rubric_text(target_form)[:18000],
            "source_platform": source_platform,
            "source_type": candidate.get("category") or source_platform,
            "candidate": {
                "id": candidate.get("id"),
                "title": candidate.get("title"),
                "tier": candidate.get("tier"),
                "source": candidate.get("source"),
                "category": candidate.get("category"),
                "note": candidate.get("note"),
                "body": str(candidate.get("body") or "")[:18000],
            },
            "required_json_schema": prompt["required_json_schema"],
        },
        llm_selection=llm_selection,
    )
    scores = coerce_profile_scores(target_form, result.get("scores"))
    return {
        "ok": True,
        "target_form": target_form,
        "candidate_id": candidate.get("id"),
        "scores": scores,
        "composite": composite_from_profile_scores(target_form, scores),
        "reasons": result.get("reasons") if isinstance(result.get("reasons"), dict) else {},
        "summary": str(result.get("summary") or ""),
        "fit_reason": str(result.get("fit_reason") or result.get("summary") or ""),
        "revision_notes": result.get("revision_notes") if isinstance(result.get("revision_notes"), list) else [],
        "llm": result.get("_llm"),
    }


async def ai_score_candidates_batch(body: dict[str, Any]) -> dict[str, Any]:
    target_form = canonical_target_form(body.get("target_form"))
    raw_ids = body.get("candidate_ids")
    if not isinstance(raw_ids, list):
        raise ValueError("candidate_ids 必须是数组。")

    candidate_ids: list[str] = []
    for value in raw_ids:
        candidate_id = str(value or "").strip()
        if candidate_id and candidate_id not in candidate_ids:
            candidate_ids.append(candidate_id)

    if not candidate_ids:
        raise ValueError("请至少选择 1 篇素材。")

    llm_selection = body.get("llm")
    settled = await asyncio.gather(*(ai_score_candidate(candidate_id, target_form, llm_selection=llm_selection) for candidate_id in candidate_ids), return_exceptions=True)
    successes: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []

    for candidate_id, item in zip(candidate_ids, settled):
        if isinstance(item, Exception):
            failures.append({"candidate_id": candidate_id, "error": str(item)})
            continue
        try:
            saved = update_candidate_score(candidate_id, {"scores": item.get("scores") or {}, "target_form": target_form})
            successes.append({
                "candidate_id": candidate_id,
                "title": (saved.get("candidate") or {}).get("title"),
                "scores": item.get("scores") or {},
                "composite": saved.get("composite"),
                "summary": item.get("summary") or "",
                "revision_notes": item.get("revision_notes") or [],
                "llm": item.get("llm"),
            })
        except Exception as exc:
            failures.append({"candidate_id": candidate_id, "error": str(exc)})

    return {
        "ok": True,
        "target_form": target_form,
        "success_count": len(successes),
        "failure_count": len(failures),
        "results": successes,
        "failures": failures,
        "candidates": parse_candidates_md(),
    }


def _compose_candidate_material(candidate: dict[str, Any], max_body_chars: int = 1000) -> dict[str, Any]:
    source_platform = candidate_source_platform(candidate)
    summary = str(
        candidate.get("snapshot_text")
        or extract_markdown_summary(str(candidate.get("body") or ""), str(candidate.get("title") or ""))
    ).strip()
    body = extract_candidate_compose_excerpt(candidate, max_body_chars)
    return {
        "id": candidate.get("id"),
        "title": candidate.get("title"),
        "tier": candidate.get("tier"),
        "source": candidate.get("source"),
        "source_platform": source_platform,
        "source_type": candidate.get("category") or source_platform,
        "category": candidate.get("category"),
        "note": candidate.get("note"),
        "composite_score": candidate.get("composite_score"),
        "dimension_scores": candidate.get("dimension_scores") or {},
        "summary": summary,
        "body": body,
    }


def candidate_source_platform(candidate: dict[str, Any]) -> str:
    text = " ".join(str(candidate.get(key) or "") for key in ("source", "category", "body", "snapshot_text")).lower()
    if "wechat" in text or "mp.weixin" in text or "公众号" in text:
        return "wechat"
    if "douyin" in text or "抖音" in text:
        return "douyin"
    if "manual" in text:
        return "manual"
    return "markdown"


def append_derivation(candidate_id: str, record: dict[str, Any]) -> dict[str, Any]:
    candidate_id = sanitize_slug(candidate_id, "candidate")
    DERIVATIONS_DIR.mkdir(parents=True, exist_ok=True)
    path = DERIVATIONS_DIR / f"{candidate_id}.json"
    with DERIVATION_LOCK:
        payload = read_json(path, {})
        if not isinstance(payload, dict):
            payload = {}
        records = payload.setdefault("derivations", [])
        if not isinstance(records, list):
            records = []
            payload["derivations"] = records
        records.append({**record, "id": uuid.uuid4().hex[:12]})
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=json_default), encoding="utf-8")
    return payload


async def compose_script_from_candidates(body: dict[str, Any]) -> dict[str, Any]:
    target_form = canonical_target_form(body.get("target_form"))
    raw_ids = body.get("candidate_ids")
    if not isinstance(raw_ids, list):
        raise ValueError("candidate_ids 必须是数组。")

    candidate_ids: list[str] = []
    for value in raw_ids:
        candidate_id = str(value or "").strip()
        if candidate_id and candidate_id not in candidate_ids:
            candidate_ids.append(candidate_id)

    if len(candidate_ids) < 2:
        raise ValueError("至少选择 2 篇素材，建议 3 到 4 篇。")
    if len(candidate_ids) > 4:
        raise ValueError("一次最多综合 4 篇素材，避免主题被稀释。")

    candidates = [get_candidate_payload(candidate_id) for candidate_id in candidate_ids]
    state = read_json(CHEAT_STATE_PATH, {})
    profile = get_profile(target_form)
    desired_title = str(body.get("title") or "").strip()
    goal = str(body.get("goal") or "").strip()

    prompt = load_profile_prompt(target_form, "compose")
    system_prompt = prompt["system"]
    result = await call_llm_json(
        system_prompt,
        {
            "task": "compose_script_from_candidates",
            "target_form": target_form,
            "rubric_profile": target_form,
            "rubric_version": profile_rubric_version(target_form, state),
            "dimensions": profile_dimension_labels(target_form),
            "profile_dimensions": profile_dimensions(target_form),
            "rubric_text": profile_rubric_text(target_form)[:4000],
            "compose_requirements": profile["compose_requirements"],
            "goal": goal,
            "desired_title": desired_title,
            "candidate_count": len(candidates),
            "selected_candidates": [_compose_candidate_material(candidate) for candidate in candidates],
            "required_json_schema": prompt["required_json_schema"],
        },
        max_tokens=1800,
        timeout_override=180,
        llm_selection=body.get("llm"),
    )

    resolved_title = str(result.get("title") or desired_title or "综合稿").strip() or "综合稿"
    draft_markdown = str(result.get("script_text") or result.get("draft_markdown") or "").strip()
    if not draft_markdown:
        raise ValueError("AI 没有返回可保存的稿件内容。")

    created = create_cheat_script({
        "title": resolved_title,
        "content": draft_markdown,
        "target_form": target_form,
    })
    for candidate_id in candidate_ids:
        append_derivation(candidate_id, {
            "target_form": target_form,
            "script_path": created.get("path"),
            "title": resolved_title,
            "created_at": now_iso(),
            "source_candidate_ids": candidate_ids,
        })
    return {
        "ok": True,
        "target_form": target_form,
        "script": created.get("script"),
        "path": created.get("path"),
        "title": resolved_title,
        "candidate_ids": candidate_ids,
        "angle": str(result.get("angle") or ""),
        "outline": result.get("outline") if isinstance(result.get("outline"), list) else [],
        "dimension_targets": result.get("dimension_targets") if isinstance(result.get("dimension_targets"), dict) else {},
        "llm": result.get("_llm"),
    }


async def ai_prediction_draft(body: dict[str, Any]) -> dict[str, Any]:
    target_form = canonical_target_form(body.get("target_form"))
    script = get_script_payload(str(body.get("script_path") or ""))
    state = read_json(CHEAT_STATE_PATH, {})
    profile = get_profile(target_form)
    scores = coerce_profile_scores(target_form, body.get("scores"))
    prompt = load_profile_prompt(target_form, "prediction_draft")
    system_prompt = prompt["system"]
    result = await call_llm_json(
        system_prompt,
        {
            "task": "prediction_draft",
            "target_form": target_form,
            "dimensions": profile_dimension_labels(target_form),
            "profile_dimensions": profile_dimensions(target_form),
            "scores": scores,
            "composite": composite_from_profile_scores(target_form, scores),
            "state": {
                "rubric_version": profile_rubric_version(target_form, state),
                "target_form": target_form,
                "calibration_samples": profile_state(state, target_form).get("calibration_samples") or 0,
                "confidence": confidence_label(int(profile_state(state, target_form).get("calibration_samples") or 0)),
                "baseline_plays": state.get("baseline_plays"),
                "benchmark_status": profile_state(state, target_form).get("benchmark_status"),
                "benchmark_name": profile_state(state, target_form).get("benchmark_name"),
                "cold_start_strategy": profile["cold_start_strategy"],
            },
            "bucket_labels": profile["bucket_labels"],
            "retro_fields": profile["retro_fields"],
            "rubric_text": profile_rubric_text(target_form)[:16000],
            "benchmark_text": profile_benchmark_text(target_form)[:8000],
            "script_path": script["path"],
            "script_text": script["text"],
            "required_json_schema": prompt["required_json_schema"],
        },
        max_tokens=2600,
        llm_selection=body.get("llm"),
    )
    clean_probability_map = validate_prediction_probabilities(result.get("probabilities"), list(profile["bucket_labels"]))
    clean_probabilities = [{"label": label, "value": clean_probability_map[label]} for label in profile["bucket_labels"]]

    return {
        "ok": True,
        "target_form": target_form,
        "title": str(result.get("title") or script["title"]),
        "bucket": str(result.get("bucket") or "基础盘"),
        "probabilities": clean_probabilities,
        "reason": str(result.get("reason") or ""),
        "factors": str(result.get("factors") or ""),
        "anchors": str(result.get("anchors") or ""),
        "counterfactuals": str(result.get("counterfactuals") or ""),
        "hypothesis": str(result.get("hypothesis") or ""),
        "llm": result.get("_llm"),
    }


def sanitize_slug(value: str, fallback: str = "draft") -> str:
    slug = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", (value or "").strip(), flags=re.UNICODE)
    slug = re.sub(r"_+", "_", slug).strip("_")
    return (slug or fallback)[:32]


def parse_profile_dimension_scores(target_form: Any, text: str) -> dict[str, int]:
    dims = profile_dimensions(target_form)
    scores: dict[str, int] = {}
    if not text:
        return scores
    dim_pattern = "|".join(re.escape(dim_id) for dim_id in sorted(dims, key=len, reverse=True))
    if not dim_pattern:
        return scores
    for match in re.finditer(rf"(?<![A-Za-z0-9_])({dim_pattern})\s*=\s*(-?\d+)(?![A-Za-z0-9_])", text):
        dim = match.group(1)
        value = int(match.group(2))
        if int(dims[dim]["min"]) <= value <= int(dims[dim]["max"]):
            scores[dim] = value
    return scores


def parse_dimension_scores(text: str, target_form: Any = "douyin_speech") -> dict[str, int]:
    return parse_profile_dimension_scores(target_form, text)


def collapse_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def extract_markdown_section(text: str, headings: list[str]) -> str:
    for heading in headings:
        match = re.search(rf"(?ms)^##\s*{re.escape(heading)}\s*$([\s\S]*?)(?=^##\s+|\Z)", text or "")
        if match:
            return match.group(1).strip()
    return ""


def extract_markdown_field(text: str, field_name: str) -> str:
    match = re.search(rf"(?m)^\s*[-*]?\s*{re.escape(field_name)}[:：]\s*(.+?)\s*$", text or "")
    return collapse_whitespace(match.group(1)) if match else ""


def extract_markdown_summary(text: str, fallback_title: str) -> str:
    summary_section = extract_markdown_section(text, ["摘要", "Summary"])
    if summary_section:
        summary_lines = [collapse_whitespace(re.sub(r"^[-*]\s*", "", line)) for line in summary_section.splitlines() if line.strip()]
        summary = collapse_whitespace(" ".join(summary_lines[:4]))
        if summary and summary not in {"-", "N/A"}:
            return summary[:240]

    body_section = extract_markdown_section(text, ["正文", "内容"])
    if body_section:
        paragraphs = [collapse_whitespace(line) for line in re.split(r"\n\s*\n", body_section) if collapse_whitespace(line)]
        for paragraph in paragraphs:
            if len(paragraph) >= 12:
                return paragraph[:240]

    compact_text = collapse_whitespace((text or "").replace("\n", " "))
    for marker in ["## 摘要", "## 正文", "## 内容"]:
        if marker in compact_text:
            compact_section = compact_text.split(marker, 1)[1]
            compact_section = re.split(r"\s+##\s+", compact_section, maxsplit=1)[0]
            compact_section = collapse_whitespace(compact_section)
            compact_section = re.sub(r"^[-:：\s]+", "", compact_section).strip()
            if compact_section and compact_section != fallback_title:
                return compact_section[:240]

    plain_lines = []
    for line in text.splitlines():
        if re.match(r"^\s*-\s+\*\*[^*]+\*\*:", line):
            continue
        clean = collapse_whitespace(re.sub(r"^[>*\-\s]+", "", line))
        if not clean or clean.startswith("#"):
            continue
        if any(token in clean for token in ["平台：", "类型：", "URL：", "作者：", "发布时间："]):
            continue
        if "## 正文" in clean:
            clean = collapse_whitespace(clean.split("## 正文", 1)[1])
        elif "## 摘要" in clean:
            clean = collapse_whitespace(clean.split("## 摘要", 1)[1])
        clean = re.sub(r"^[-:：\s]+", "", clean).strip()
        if not clean:
            continue
        plain_lines.append(clean)
    summary = collapse_whitespace(" ".join(plain_lines[:3]))
    return (summary or fallback_title)[:240]


def infer_markdown_candidate_metadata(text: str, filename: str, title: str) -> dict[str, str]:
    url = extract_markdown_field(text, "URL")
    author = extract_markdown_field(text, "作者")
    platform = extract_markdown_field(text, "平台")
    article_type = extract_markdown_field(text, "类型")
    content_lower = (text or "").lower()
    category = "markdown"
    source = "imported-md"
    note = f"来源文件：{filename}"

    if "mp.weixin.qq.com" in content_lower or "微信公众号" in platform:
        category = "wechat"
        source = "imported-md:wechat"
        note = f"公众号：{author}" if author else "来源：微信公众号"
    elif "douyin.com" in content_lower or platform == "抖音":
        category = "douyin"
        source = "imported-md:douyin"
        note = f"作者：{author}" if author else "来源：抖音"
    elif platform:
        category = sanitize_slug(platform, "markdown").lower()
        source = f"imported-md:{category}"
        note = f"来源：{platform}"
    elif article_type:
        note = article_type

    return {
        "title": title,
        "snapshot": extract_markdown_summary(text, title),
        "category": category,
        "source": source,
        "note": note,
        "url": url or filename,
    }


def extract_candidate_compose_excerpt(candidate: dict[str, Any], max_chars: int = 2200) -> str:
    body = str(candidate.get("body") or "").strip()
    title = str(candidate.get("title") or "").strip()
    summary = str(candidate.get("snapshot_text") or "").strip()

    body_section = extract_markdown_section(body, ["正文", "内容"])
    source_text = body_section or body
    source_text = re.sub(r"(?m)^\s*-\s+\*\*[^*]+\*\*:\s*.*$", "", source_text)
    source_text = re.sub(r"(?m)^\s*>\s?", "", source_text)
    source_text = collapse_whitespace(source_text)
    if title and source_text.startswith(title):
        source_text = collapse_whitespace(source_text[len(title):])
    if summary and source_text.startswith(summary):
        source_text = collapse_whitespace(source_text[len(summary):])
    if not source_text:
        source_text = summary or title
    return source_text[:max_chars].rstrip()


def parse_candidates_md() -> list[dict[str, Any]]:
    content = read_text(CANDIDATES_PATH)
    if not content.strip():
        return []

    entries: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    body_lines: list[str] = []
    snapshot_lines: list[str] = []

    def flush() -> None:
        nonlocal current, body_lines, snapshot_lines
        if current is None:
            return
        current["body"] = "\n".join(body_lines).strip()
        current["snapshot_text"] = collapse_whitespace(" ".join(snapshot_lines))
        if not current["snapshot_text"] or "## 来源" in current["snapshot_text"] or current["snapshot_text"].startswith("#"):
            current["snapshot_text"] = extract_markdown_summary(current["body"], current.get("title") or "")
        entries.append(current)
        current = None
        body_lines = []
        snapshot_lines = []

    for line in content.splitlines():
        match = re.match(r"^###\s+\[([^\]]+)\]\s+(.+)$", line)
        if match:
            flush()
            current = {
                "tier": match.group(1).strip(),
                "title": match.group(2).strip(),
                "id": None,
                "source": None,
                "category": None,
                "composite_score": None,
                "dimension_scores": {},
                "predicted_bucket": None,
                "note": "",
                "snapshot_text": "",
            }
            continue
        if current is None:
            continue

        body_lines.append(line)
        quote_match = re.match(r"^>\s?(.*)$", line)
        if quote_match:
            quote_text = collapse_whitespace(quote_match.group(1))
            if quote_text:
                snapshot_lines.append(quote_text)
        field = re.match(r"^-\s+\*\*([^*]+)\*\*:\s*(.*)$", line)
        if not field:
            continue
        key = field.group(1).strip().lower()
        value = field.group(2).strip()
        if key == "id":
            current["id"] = value
        elif key == "source":
            current["source"] = value
        elif key == "category":
            current["category"] = value
        elif key.startswith("composite"):
            score_match = re.search(r"([0-9]+(?:\.[0-9]+)?)", value)
            current["composite_score"] = float(score_match.group(1)) if score_match else None
            profile_match = re.search(r"\((douyin_speech|wechat_article):([^)\s]+)\)", line)
            parsed_target = profile_match.group(1) if profile_match else "douyin_speech"
            current["dimension_scores"] = parse_dimension_scores(value, parsed_target)
            if profile_match:
                scores_by_profile = current.setdefault("scores_by_profile", {})
                scores_by_profile[profile_match.group(1)] = {
                    "rubric_version": profile_match.group(2),
                    "composite": current["composite_score"],
                    "scores": parse_profile_dimension_scores(profile_match.group(1), value),
                }
        elif key == "predicted bucket":
            current["predicted_bucket"] = value
        elif key == "note":
            current["note"] = value
    flush()
    return entries


def get_candidate_payload(candidate_id: str) -> dict[str, Any]:
    candidate_id = str(candidate_id or "").strip()
    candidate = next((item for item in parse_candidates_md() if item.get("id") == candidate_id), None)
    if not candidate:
        raise FileNotFoundError("没有找到这个候选。")
    return candidate


def update_candidate_score(candidate_id: str, body: dict[str, Any]) -> dict[str, Any]:
    candidate_id = str(candidate_id or "").strip()
    if not candidate_id:
        raise ValueError("缺少候选 id。")
    content = read_text(CANDIDATES_PATH)
    if not content.strip():
        raise FileNotFoundError("候选池为空。")

    target_form = canonical_target_form(body.get("target_form"))
    state = read_json(CHEAT_STATE_PATH, {})
    scores = coerce_profile_scores(target_form, body.get("scores") or {})
    composite = composite_from_profile_scores(target_form, scores)
    rubric_version = profile_rubric_version(target_form, state)
    composite_line = f"- **composite ({target_form}:{rubric_version})**: {composite} ({profile_score_string(target_form, scores)})"
    lines = content.splitlines()
    output: list[str] = []
    section: list[str] = []
    updated = False

    def flush_section() -> None:
        nonlocal section, updated
        if not section:
            return
        section_text = "\n".join(section)
        if re.search(rf"^-\s+\*\*id\*\*:\s*{re.escape(candidate_id)}\s*$", section_text, re.MULTILINE):
            replaced = False
            new_section: list[str] = []
            for line in section:
                if re.match(rf"^-\s+\*\*composite\s+\({re.escape(target_form)}:[^)]+\)\*\*:", line):
                    new_section.append(composite_line)
                    replaced = True
                else:
                    new_section.append(line)
            if not replaced:
                insert_at = next(
                    (index for index, line in enumerate(new_section) if re.match(r"^-\s+\*\*predicted bucket\*\*:", line)),
                    len(new_section),
                )
                new_section.insert(insert_at, composite_line)
            section = new_section
            updated = True
        output.extend(section)
        section = []

    for line in lines:
        if re.match(r"^###\s+\[[^\]]+\]\s+.+$", line):
            flush_section()
        section.append(line)
    flush_section()

    if not updated:
        raise FileNotFoundError("没有找到这个候选。")
    CANDIDATES_PATH.write_text("\n".join(output).rstrip() + "\n", encoding="utf-8")
    candidate = next((item for item in parse_candidates_md() if item.get("id") == candidate_id), None)
    return {"ok": True, "candidate": candidate, "composite": composite, "scores": scores, "candidates": parse_candidates_md()}


def delete_candidate(candidate_id: str) -> dict[str, Any]:
    candidate_id = str(candidate_id or "").strip()
    if not candidate_id:
        raise ValueError("缺少候选 id。")
    content = read_text(CANDIDATES_PATH)
    if not content.strip():
        raise FileNotFoundError("候选池为空。")

    lines = content.splitlines()
    output: list[str] = []
    section: list[str] = []
    removed = False

    def flush_section() -> None:
        nonlocal section, removed
        if not section:
            return
        section_text = "\n".join(section)
        if re.search(rf"^-\s+\*\*id\*\*:\s*{re.escape(candidate_id)}\s*$", section_text, re.MULTILINE):
            removed = True
            section = []
            return
        output.extend(section)
        section = []

    for line in lines:
        if re.match(r"^###\s+\[[^\]]+\]\s+.+$", line):
            flush_section()
        section.append(line)
    flush_section()

    if not removed:
        raise FileNotFoundError("没有找到这个候选。")

    next_text = "\n".join(output).rstrip()
    CANDIDATES_PATH.write_text((next_text + "\n") if next_text else "", encoding="utf-8")
    return {"ok": True, "candidate_id": candidate_id, "candidates": parse_candidates_md()}


def parse_prediction(path: Path) -> dict[str, Any]:
    full_text = read_text(path)
    front_matter, content = parse_front_matter(full_text)
    title = path.stem
    first_heading = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
    if first_heading:
        title = first_heading.group(1).replace("— 预测日志", "").strip()
    reconstructed = bool(re.search(r"Prediction Basis\*\*:\s*reconstructed_post_publish|预测时数据状态\*\*:\s*\*\*not_blind", content, re.IGNORECASE))
    composite_match = re.search(r"composite\s*=\s*\*\*?([0-9]+(?:\.[0-9]+)?)", content, re.IGNORECASE)
    bucket_match = re.search(r"\*\*Bucket\*\*:\s*`?([^`\n]+)`?", content)
    script_match = re.search(r"\*\*Script Path\*\*:\s*([^\n]+)", content)
    platform_match = re.search(r"\*\*Platform\*\*:\s*([^\n]+)", content)
    retro_match = re.search(r"^##\s+复盘\s*$([\s\S]*)", content, re.MULTILINE)
    retro_text = retro_match.group(1).strip() if retro_match else ""
    has_retro_data = bool(retro_text and "待填" not in retro_text[:80])
    warnings: list[str] = []
    body_target = canonical_target_form(platform_match.group(1), required=False) if platform_match else "douyin_speech"
    target_form = canonical_target_form(front_matter.get("target_form"), required=False) if front_matter.get("target_form") else body_target
    if front_matter.get("target_form") and platform_match and target_form != body_target:
        warnings.append("front_matter_target_form_overrode_body_platform")
    return {
        "path": relative_to_root(path),
        "name": path.name,
        "title": title,
        "bucket": bucket_match.group(1).strip() if bucket_match else None,
        "composite": float(composite_match.group(1)) if composite_match else None,
        "script_path": script_match.group(1).strip() if script_match else None,
        "target_form": target_form,
        "platform": get_profile(target_form)["platform"],
        "rubric_profile": front_matter.get("rubric_profile") or target_form,
        "rubric_version": front_matter.get("rubric_version"),
        "legacy_inferred": not bool(front_matter.get("target_form")),
        "warnings": warnings,
        "has_retro": has_retro_data,
        "reconstructed": reconstructed,
        "updated_at": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
    }


def list_cheat_scripts() -> list[dict[str, Any]]:
    if not SCRIPTS_DIR.exists():
        return []
    scripts = []
    for path in sorted(SCRIPTS_DIR.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True):
        full_text = read_text(path)
        front_matter, text = parse_front_matter(full_text)
        target_form = infer_script_target_form(front_matter, full_text)
        title = path.stem
        heading = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
        if heading:
            title = heading.group(1).strip()
        script_hash = script_body_hash(text)
        scripts.append({
            "path": relative_to_root(path),
            "name": path.name,
            "title": title,
            "char_count": len(text),
            "target_form": target_form,
            "rubric_profile": target_form,
            "rubric_version": front_matter.get("rubric_version"),
            "legacy_inferred": not bool(front_matter.get("target_form")),
            "hash": script_hash,
            "body_hash": script_hash,
            "full_hash": hashlib.sha256(full_text.encode("utf-8")).hexdigest()[:12],
            "score_cache": cached_script_score(relative_to_root(path), script_hash, target_form),
            "score_caches": {
                profile_id: cached_script_score(relative_to_root(path), script_hash, profile_id)
                for profile_id in CONTENT_PROFILES
            },
            "updated_at": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
        })
    return scripts


def get_cheat_script_detail(path_text: str) -> dict[str, Any]:
    script_path = safe_project_path(path_text)
    try:
        script_path.relative_to(SCRIPTS_DIR.resolve())
    except ValueError:
        raise ValueError("脚本必须位于 scripts/ 目录。")
    if not script_path.exists() or not script_path.is_file():
        raise FileNotFoundError("脚本文件不存在。")

    full_text = read_text(script_path)
    front_matter, text = parse_front_matter(full_text)
    target_form = infer_script_target_form(front_matter, full_text)
    title = script_path.stem
    heading = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    if heading:
        title = heading.group(1).strip()
    script_hash = script_body_hash(text)
    return {
        "path": relative_to_root(script_path),
        "name": script_path.name,
        "title": title,
        "content": text,
        "front_matter": front_matter,
        "target_form": target_form,
        "rubric_profile": target_form,
        "rubric_version": front_matter.get("rubric_version"),
        "legacy_inferred": not bool(front_matter.get("target_form")),
        "hash": script_hash,
        "body_hash": script_hash,
        "full_hash": hashlib.sha256(full_text.encode("utf-8")).hexdigest()[:12],
        "char_count": len(text),
        "score_cache": cached_script_score(relative_to_root(script_path), script_hash, target_form),
        "score_caches": {
            profile_id: cached_script_score(relative_to_root(script_path), script_hash, profile_id)
            for profile_id in CONTENT_PROFILES
        },
        "updated_at": datetime.fromtimestamp(script_path.stat().st_mtime, timezone.utc).isoformat(),
    }


def list_cheat_predictions() -> list[dict[str, Any]]:
    if not PREDICTIONS_DIR.exists():
        return []
    return [
        parse_prediction(path)
        for path in sorted(PREDICTIONS_DIR.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
        if path.name != ".gitkeep"
    ]


def delete_prediction_record(path_text: str) -> dict[str, Any]:
    prediction_path = safe_project_path(path_text)
    try:
        prediction_path.relative_to(PREDICTIONS_DIR.resolve())
    except ValueError:
        raise ValueError("预测记录必须位于 predictions/ 目录。")
    if not prediction_path.exists() or not prediction_path.is_file():
        raise FileNotFoundError("预测记录不存在。")

    relative_path = relative_to_root(prediction_path)
    prediction_path.unlink()

    remaining_predictions = list_cheat_predictions()
    state = read_json(CHEAT_STATE_PATH, {})
    calibration_by_profile = {
        target: sum(1 for item in remaining_predictions if item.get("target_form") == target and item.get("has_retro") and not item.get("reconstructed"))
        for target in CONTENT_PROFILES
    }
    historical_by_profile = {
        target: sum(1 for item in remaining_predictions if item.get("target_form") == target and item.get("has_retro") and item.get("reconstructed"))
        for target in CONTENT_PROFILES
    }
    for target in CONTENT_PROFILES:
        pst = profile_state(state, target)
        pst["calibration_samples"] = calibration_by_profile[target]
        pst["historical_samples"] = historical_by_profile[target]
    state["calibration_samples"] = sum(calibration_by_profile.values())
    state["historical_samples"] = sum(1 for item in remaining_predictions if item.get("has_retro") and item.get("reconstructed"))
    if state.get("in_progress_session", {}).get("file") == relative_path:
        state["in_progress_session"] = None
    CHEAT_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "path": relative_path, "predictions": remaining_predictions}


def cheat_dashboard() -> dict[str, Any]:
    state = read_json(CHEAT_STATE_PATH, {})
    predictions = list_cheat_predictions()
    candidates = parse_candidates_md()
    scripts = list_cheat_scripts()
    wechat_samples = list_wechat_metric_samples()
    calibration_samples = sum(1 for item in predictions if item.get("has_retro") and not item.get("reconstructed"))
    historical_samples = sum(1 for item in predictions if item.get("has_retro") and item.get("reconstructed"))
    state_samples = int(state.get("calibration_samples") or 0)
    sample_count = max(calibration_samples, state_samples)
    active_candidates = [item for item in candidates if item.get("tier") not in {"skip", "done"}]
    profile_metrics: dict[str, Any] = {}
    for target in CONTENT_PROFILES:
        pst = profile_state(state, target)
        profile_predictions = [item for item in predictions if item.get("target_form") == target]
        profile_calibration = sum(1 for item in profile_predictions if item.get("has_retro") and not item.get("reconstructed"))
        profile_historical = sum(1 for item in profile_predictions if item.get("has_retro") and item.get("reconstructed"))
        profile_samples = max(profile_calibration, int(pst.get("calibration_samples") or 0))
        profile_metrics[target] = {
            "rubric_version": profile_rubric_version(target, state),
            "calibration_samples": profile_samples,
            "historical_sample_count": profile_historical,
            "confidence": confidence_label(profile_samples),
            "prediction_count": len(profile_predictions),
            "pending_retro_count": sum(1 for item in profile_predictions if not item.get("has_retro") and not item.get("reconstructed")),
            "benchmark_status": pst.get("benchmark_status") or "none",
        }
    return {
        "state": state,
        "status_text": read_text(STATUS_PATH),
        "rubric_text": profile_rubric_text("douyin_speech"),
        "rubrics": {target: profile_rubric_text(target) for target in CONTENT_PROFILES},
        "profiles": deepcopy(CONTENT_PROFILES),
        "workflow_text": read_text(WORKFLOW_PATH),
        "benchmark_text": read_text(BENCHMARK_PATH),
        "candidates": candidates,
        "scripts": scripts,
        "predictions": predictions,
        "wechat_samples": wechat_samples,
        "metrics": {
            "mode": "calibration" if sample_count >= 5 else "cold-start",
            "content_form": state.get("content_form") or "opinion-video",
            "rubric_version": state.get("rubric_version") or "v0",
            "calibration_samples": sample_count,
            "historical_sample_count": historical_samples,
            "confidence": confidence_label(sample_count),
            "candidate_count": len(active_candidates),
            "script_count": len(scripts),
            "prediction_count": len(predictions),
            "pending_retro_count": sum(1 for item in predictions if not item.get("has_retro") and not item.get("reconstructed")),
            "wechat_sample_count": len(wechat_samples),
            "buffer_count": len(state.get("shoots") or []),
            "benchmark_status": state.get("benchmark_status") or "none",
            "profiles": profile_metrics,
        },
    }


def create_cheat_script(body: dict[str, Any]) -> dict[str, Any]:
    target_form = canonical_target_form(body.get("target_form"), required=False)
    state = read_json(CHEAT_STATE_PATH, {})
    title = str(body.get("title") or "未命名稿子").strip()
    content = str(body.get("content") or "").strip()
    if not content:
        raise ValueError("稿子内容不能为空。")
    existing_fm, body_text = parse_front_matter(content)
    body_text = body_text.strip()
    script_hash = script_body_hash(body_text)
    base_filename = f"{datetime.now().strftime('%Y-%m-%d')}_{script_hash}_{sanitize_slug(title)}"
    filename = f"{base_filename}.md"
    SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
    path = SCRIPTS_DIR / filename
    suffix = 2
    while path.exists():
        path = SCRIPTS_DIR / f"{base_filename}-{suffix}.md"
        suffix += 1
    text = body_text if body_text.startswith("#") else f"# {title}\n\n{body_text}\n"
    front_matter = {
        **existing_fm,
        "target_form": target_form,
        "rubric_profile": target_form,
        "rubric_version": profile_rubric_version(target_form, state),
        "created_at": now_iso(),
    }
    text = render_front_matter(front_matter, text)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")
    scripts = list_cheat_scripts()
    return {"ok": True, "script": next((item for item in scripts if item.get("path") == relative_to_root(path)), scripts[0] if scripts else None), "path": relative_to_root(path)}


def resolve_local_markdown_path(path_text: str) -> Path:
    path_text = str(path_text or "").strip().strip('"')
    if not path_text:
        raise ValueError("请填写已有 Markdown 文件路径。")
    candidate = Path(path_text)
    if not candidate.is_absolute():
        candidate = (ROOT / path_text).resolve()
    else:
        candidate = candidate.resolve()
    if candidate.suffix.lower() != ".md":
        raise ValueError("只能导入 .md 文件。")
    if not candidate.exists() or not candidate.is_file():
        raise FileNotFoundError("Markdown 文件不存在。")
    return candidate


def parse_markdown_import_payload(body: dict[str, Any]) -> tuple[str, str, str]:
    inline_content = body.get("content")
    if inline_content is not None:
        text = str(inline_content).replace("\r\n", "\n").strip()
        if not text:
            raise ValueError("Markdown 文件为空。")
        filename = str(body.get("filename") or body.get("name") or "imported.md").strip() or "imported.md"
        title = str(body.get("title") or "").strip()
        return filename, title, text

    source_path = resolve_local_markdown_path(str(body.get("path") or body.get("file") or ""))
    text = source_path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").strip()
    if not text:
        raise ValueError("Markdown 文件为空。")
    filename = source_path.name
    title = str(body.get("title") or "").strip()
    return filename, title, text


def markdown_title_from_text(text: str, fallback: str) -> str:
    heading = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    if heading:
        return heading.group(1).strip()
    return fallback


def import_existing_script_markdown(body: dict[str, Any]) -> dict[str, Any]:
    target_form = canonical_target_form(body.get("target_form"), required=False)
    if body.get("content") is None:
        source_path = resolve_local_markdown_path(str(body.get("path") or body.get("file") or ""))
        try:
            source_path.relative_to(SCRIPTS_DIR.resolve())
            return {
                "ok": True,
                "path": relative_to_root(source_path),
                "script": next((item for item in list_cheat_scripts() if item.get("path") == relative_to_root(source_path)), None),
                "existing": True,
            }
        except ValueError:
            pass

    filename, desired_title, text = parse_markdown_import_payload(body)
    title = desired_title or markdown_title_from_text(text, Path(filename).stem)
    _fm, body_text = parse_front_matter(text)
    script_hash = script_body_hash(body_text)
    filename = f"{datetime.now().strftime('%Y-%m-%d')}_{script_hash}_{sanitize_slug(title)}.md"
    SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
    target_path = SCRIPTS_DIR / filename
    if not target_path.exists():
        state = read_json(CHEAT_STATE_PATH, {})
        target_path.write_text(render_front_matter({
            "target_form": target_form,
            "rubric_profile": target_form,
            "rubric_version": profile_rubric_version(target_form, state),
            "created_at": now_iso(),
        }, body_text), encoding="utf-8")
    scripts = list_cheat_scripts()
    return {
        "ok": True,
        "path": relative_to_root(target_path),
        "script": next((item for item in scripts if item.get("path") == relative_to_root(target_path)), scripts[0] if scripts else None),
        "existing": False,
    }


def import_candidate_markdown(body: dict[str, Any]) -> dict[str, Any]:
    filename, desired_title, text = parse_markdown_import_payload(body)
    title = desired_title or markdown_title_from_text(text, Path(filename).stem)
    inferred = infer_markdown_candidate_metadata(text, filename, title)
    note = str(body.get("note") or inferred["note"]).strip()
    result = append_candidate({
        "title": inferred["title"],
        "snapshot_text": inferred["snapshot"],
        "source": inferred["source"],
        "url": inferred["url"],
        "tier": str(body.get("tier") or "tier2"),
        "category": str(body.get("category") or inferred["category"]),
        "note": note,
        "body_text": text,
    })
    candidate = next((item for item in result.get("candidates") or [] if item.get("id") == result.get("candidate_id")), None)
    return {
        "ok": True,
        "candidate_id": result.get("candidate_id"),
        "candidate": candidate,
        "candidates": result.get("candidates") or [],
        "existing": False,
    }


def delete_cheat_script(path_text: str) -> dict[str, Any]:
    script_path = safe_project_path(path_text)
    try:
        script_path.relative_to(SCRIPTS_DIR.resolve())
    except ValueError:
        raise ValueError("脚本必须位于 scripts/ 目录。")
    if not script_path.exists() or not script_path.is_file():
        raise FileNotFoundError("脚本文件不存在。")

    relative_path = relative_to_root(script_path)
    linked_predictions = [
        item["path"]
        for item in list_cheat_predictions()
        if str(item.get("script_path") or "").strip() == relative_path
    ]
    if linked_predictions:
        raise ValueError("这篇最终稿已经被发布前预测引用，不能直接删除。请先处理对应预测记录。")

    script_path.unlink()
    return {"ok": True, "path": relative_path, "scripts": list_cheat_scripts()}


def append_candidate(body: dict[str, Any]) -> dict[str, Any]:
    title = str(body.get("title") or "").strip()
    if not title:
        raise ValueError("候选标题不能为空。")
    snapshot = str(body.get("snapshot_text") or title).strip()
    source = str(body.get("source") or "manual:smartdohub")
    url = str(body.get("url") or "").strip()
    candidate_id = candidate_id_from_payload(title, source, url)
    if candidate_id in read_text(CANDIDATES_PATH):
        raise ValueError("候选池里已经有同 id 项。")

    CANDIDATES_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not CANDIDATES_PATH.exists():
        CANDIDATES_PATH.write_text("# 候选池\n\n", encoding="utf-8")
    tier = str(body.get("tier") or "tier2")
    category = str(body.get("category") or "").strip()
    note = str(body.get("note") or "").strip()
    body_text = str(body.get("body_text") or "").strip()
    entry = [
        "",
        f"### [{tier}] {title}",
        f"- **id**: {candidate_id}",
        f"- **source**: {source}",
        f"- **snapshot_at**: {datetime.now().date().isoformat()}",
        f"- **category**: {category}",
        "- **composite (v0)**:",
        "- **predicted bucket**:",
        f"- **note**: {note}",
        "",
        f"> {snapshot.replace(chr(10), ' ')}",
        "",
        body_text if body_text else "",
        "",
    ]
    with CANDIDATES_PATH.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(entry))
    return {"ok": True, "candidate_id": candidate_id, "candidates": parse_candidates_md()}


def candidate_id_from_payload(title: str, source: str, url: str) -> str:
    raw_id = f"{source.split(':')[0]}|{title.lower().replace(' ', '')}|{url.split('?')[0].rstrip('/')}"
    return hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:12]


def save_prediction(body: dict[str, Any]) -> dict[str, Any]:
    target_form = canonical_target_form(body.get("target_form"))
    profile = get_profile(target_form)
    if not body.get("blind_confirmed"):
        raise ValueError("必须确认预测写入前没有看过实际播放、点赞、评论等后验数据。")
    script_path = safe_project_path(str(body.get("script_path") or ""))
    try:
        script_path.relative_to(SCRIPTS_DIR.resolve())
    except ValueError:
        raise ValueError("预测脚本必须位于 scripts/ 目录。")
    if not script_path.exists() or not script_path.is_file():
        raise FileNotFoundError("脚本文件不存在。")

    script_payload = get_script_payload(relative_to_root(script_path))
    if script_payload.get("target_form") and script_payload.get("target_form") != target_form and not script_payload.get("legacy_inferred"):
        raise api_error("TARGET_FORM_CONFLICT", "预测 target_form 与稿件 target_form 不一致。", {"script_target_form": script_payload.get("target_form"), "request_target_form": target_form})
    script_text = script_payload["text"]
    title = str(body.get("title") or script_path.stem).strip()
    scores = coerce_profile_scores(target_form, body.get("scores") or {})
    composite = composite_from_profile_scores(target_form, scores)
    bucket = str(body.get("bucket") or "基础盘").strip()
    if bucket not in profile["bucket_labels"]:
        raise DimensionMismatchError("预测档位不属于当前 profile。", {"bucket": bucket, "allowed": profile["bucket_labels"]})
    reason = str(body.get("reason") or "").strip()
    probability_map = validate_prediction_probabilities(body.get("probabilities") or [], list(profile["bucket_labels"]))
    factors = str(body.get("factors") or "N/A").strip()
    anchors = str(body.get("anchors") or "校准池样本不足，锚点对比 N/A。").strip()
    counterfactuals = str(body.get("counterfactuals") or "N/A").strip()
    hypothesis = str(body.get("hypothesis") or "无可对照样本，先记录本次核心赌注。").strip()
    state = read_json(CHEAT_STATE_PATH, {})
    rubric_version = profile_rubric_version(target_form, state)
    script_hash = script_body_hash(script_text)
    prediction_name = f"{datetime.now().strftime('%Y-%m-%d')}_{script_hash}_{sanitize_slug(title)}.md"
    PREDICTIONS_DIR.mkdir(parents=True, exist_ok=True)
    prediction_path = PREDICTIONS_DIR / prediction_name
    if prediction_path.exists():
        raise FileExistsError(f"预测文件已存在: {relative_to_root(prediction_path)}")

    probability_lines = [f"- `{label}` -> {probability_map[label]}%" for label in profile["bucket_labels"]]

    sample_count = int(profile_state(state, target_form).get("calibration_samples") or 0)
    prediction_text = f"""# {title} — 预测日志

**Article ID**: {script_hash}
**Title**: {title}
**Platform**: {profile["platform"]}
**Target Form**: {target_form}
**Rubric Profile**: {target_form}
**Rubric Version**: **{rubric_version}**
**预测时间**: {datetime.now().date().isoformat()}（基于最终稿）
**Script Path**: {relative_to_root(script_path)}
**Script Hash**: {script_hash}
**Target Duration (s)**: {state.get("typical_duration_seconds") or "unknown"}
**Actual Script Length**: {len(script_text)} 字
**Calibration Samples (at predict time)**: {sample_count}
**Confidence**: {confidence_label(sample_count)}
**Prediction Basis**: pre_shoot
**Scored By**: human+smartdohub
**BlindScored By**: smartdohub-ui
**BlindScore Disagreement**: []
**User Override**: none
**预测时数据状态**: **blind**（未看任何平台实际播放数据）

## 输入快照

**分数 ({target_form}:{rubric_version})**: {profile_score_string(target_form, scores)} -> composite=**{composite}**

**用户改写要点 vs Claude 草稿（如有）**:
- SmartDohub 前端登记；如有改写来源，请在复盘时补充。

## 预测 v1

**Bucket**: `{bucket}`

**内心概率分布**:
{chr(10).join(probability_lines)}

**一句话 reason**:
> {reason or "未填写。"}

## 推理因素

{factors}

## 锚点对比

{anchors}

## 反事实场景

{counterfactuals}

## 关键校准假设

{hypothesis}

## 复盘

（待填——T+3d 后在 SmartDohub 的发布/复盘页追加。）
"""
    prediction_path.write_text(render_front_matter({
        "target_form": target_form,
        "platform": profile["platform"],
        "rubric_profile": target_form,
        "rubric_version": rubric_version,
        "script_path": relative_to_root(script_path),
        "script_hash": script_hash,
        "created_at": now_iso(),
    }, prediction_text), encoding="utf-8")
    state["in_progress_session"] = {
        "type": "prediction",
        "file": relative_to_root(prediction_path),
        "video_folder": None,
        "started_at": now_iso(),
        "target_form": target_form,
        "rubric_version": rubric_version,
    }
    CHEAT_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "prediction": parse_prediction(prediction_path)}


def append_retro(body: dict[str, Any]) -> dict[str, Any]:
    requested_target = body.get("target_form")
    prediction_path = safe_project_path(str(body.get("prediction_path") or ""))
    try:
        prediction_path.relative_to(PREDICTIONS_DIR.resolve())
    except ValueError:
        raise ValueError("复盘文件必须位于 predictions/ 目录。")
    if not prediction_path.exists() or not prediction_path.is_file():
        raise FileNotFoundError("预测文件不存在。")

    prediction_meta = parse_prediction(prediction_path)
    target_form = canonical_target_form(requested_target or prediction_meta.get("target_form"), required=False)
    profile = get_profile(target_form)
    actual = body.get("actual") or {}
    top_comments = str(body.get("top_comments") or "").strip()
    verified = str(body.get("verified") or "").strip()
    disproved = str(body.get("disproved") or "").strip()
    new_observations = str(body.get("new_observations") or "").strip()
    publish_url = str(body.get("publish_url") or "").strip()
    data_source = str(body.get("data_source") or "manual:smartdohub")
    actual_lines = [
        f"- {field['label']}（{field['id']}）：{actual.get(field['id']) if actual.get(field['id']) not in (None, '') else '-'}"
        for field in profile["retro_fields"]
    ]
    retro_block = f"""

### 复盘记录 — {datetime.now().date().isoformat()}

**抓取时间**: {now_iso()}
**数据来源**: {data_source}
**发布链接**: {publish_url or "-"}
**Target Form**: {target_form}

#### 实绩数据
{chr(10).join(actual_lines)}

#### Top 评论 / 观众接收点
{top_comments or "-"}

#### 哪些预测被验证
{verified or "-"}

#### 哪些预测被推翻
{disproved or "-"}

#### 需要写进 rubric_notes.md 的新观察
{new_observations or "-"}
"""
    with prediction_path.open("a", encoding="utf-8") as handle:
        handle.write(retro_block)

    state = read_json(CHEAT_STATE_PATH, {})
    state["last_retro_at"] = now_iso()
    pst = profile_state(state, target_form)
    profile_count = sum(1 for item in list_cheat_predictions() if item.get("target_form") == target_form and item.get("has_retro") and not item.get("reconstructed"))
    pst["calibration_samples"] = max(int(pst.get("calibration_samples") or 0), profile_count)
    if state.get("in_progress_session", {}).get("file") == relative_to_root(prediction_path):
        state["in_progress_session"] = None
    CHEAT_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "prediction": parse_prediction(prediction_path)}


def next_rubric_version(current: str) -> str:
    match = re.fullmatch(r"v(\d+)", str(current or "v0"))
    return f"v{int(match.group(1)) + 1}" if match else "v1"


def expire_profile_score_cache(target_form: str, old_version: str) -> int:
    cache = read_script_score_cache()
    expired = 0
    for entry in cache.values():
        if not isinstance(entry, dict):
            continue
        profiles = entry.get("profiles") if isinstance(entry.get("profiles"), dict) else {}
        item = profiles.get(target_form)
        if isinstance(item, dict) and item.get("rubric_version") == old_version:
            item["expired"] = True
            item["expired_at"] = now_iso()
            expired += 1
    if expired:
        SCRIPT_SCORE_CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2, default=json_default), encoding="utf-8")
    return expired


def rubric_bump_profile(target_form: Any, body: dict[str, Any] | None = None) -> dict[str, Any]:
    target = canonical_target_form(target_form)
    profile = get_profile(target)
    state = read_json(CHEAT_STATE_PATH, {})
    pst = profile_state(state, target)
    current = int(pst.get("calibration_samples") or 0)
    required = int(profile.get("bump_min_calibration_samples") or 10)
    if current < required:
        raise api_error(
            "RUBRIC_BUMP_NOT_READY",
            "当前 profile 校准样本不足，不能升级 rubric。",
            {"required": required, "current": current, "remaining": required - current},
            409,
        )
    old_version = profile_rubric_version(target, state)
    new_version = next_rubric_version(old_version)
    note = str((body or {}).get("note") or "SmartDohub profile bump").strip()
    rubric_path = RUBRICS_DIR / str(profile["rubric_file"])
    current_text = read_text(rubric_path).rstrip()
    addition = f"\n\n## {new_version}\n\nBumped at {now_iso()} for {target}.\n\n- {note}\n"
    rubric_path.write_text(current_text + addition, encoding="utf-8")
    pst["rubric_version"] = new_version
    pst["last_rubric_bump_at"] = now_iso()
    state.setdefault("profiles", {})[target] = pst
    expired = expire_profile_score_cache(target, old_version)
    CHEAT_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2, default=json_default), encoding="utf-8")
    return {"ok": True, "target_form": target, "old_version": old_version, "rubric_version": new_version, "expired_cache_entries": expired}


def douyin_post_lab_payload(sec_user_id: str, aweme_id: str) -> dict[str, Any]:
    author_dir, post = get_post_record(sec_user_id, aweme_id)
    video_dir = author_dir / "videos" / str(aweme_id)
    copy_data = read_post_copy(video_dir)
    transcript_text = str(copy_data.get("text") or "").strip()
    stats = post.get("statistics") or {}
    hashtags = [
        f"#{tag.get('hashtag_name')}"
        for tag in (post.get("hashtags") or [])
        if isinstance(tag, dict) and tag.get("hashtag_name")
    ]
    title = (str(post.get("desc") or "").strip().splitlines() or [str(aweme_id)])[0][:80] or str(aweme_id)
    content_lines = [
        f"# {title}",
        "",
        "## 来源",
        "",
        f"- 平台：抖音",
        f"- aweme_id：{aweme_id}",
        f"- sec_user_id：{sec_user_id}",
        f"- URL：{post.get('url') or f'https://www.douyin.com/video/{aweme_id}'}",
        f"- 本地视频：{post.get('download_path') or '-'}",
        "",
        "## 公开表现",
        "",
        f"- 点赞：{stats.get('digg_count') or 0}",
        f"- 评论：{stats.get('comment_count') or 0}",
        f"- 收藏：{stats.get('collect_count') or 0}",
        f"- 转发：{stats.get('share_count') or 0}",
        f"- 发布时间：{post.get('create_time') or '-'}",
        f"- 时长秒：{post.get('duration_sec') or '-'}",
        "",
        "## Metadata 文案",
        "",
        str(post.get("desc") or "-"),
        "",
        "## 标签",
        "",
        " ".join(hashtags) if hashtags else "-",
        "",
        "## 口播转写",
        "",
        transcript_text or "暂无 transcript.md。先在单视频详情里下载并转写，再搬入脚本池。",
        "",
    ]
    return {
        "title": title,
        "content": "\n".join(content_lines),
        "has_transcript": bool(transcript_text),
        "post": post,
        "transcript_source": copy_data.get("source"),
    }


def move_douyin_post_to_candidate(sec_user_id: str, aweme_id: str) -> dict[str, Any]:
    payload = douyin_post_lab_payload(sec_user_id, aweme_id)
    result = append_candidate({
        "title": payload["title"],
        "snapshot_text": payload["content"],
        "tier": "tier1" if payload["has_transcript"] else "tier2",
        "source": "smartdohub:douyin-cookie",
    })
    result["material"] = {
        "title": payload["title"],
        "has_transcript": payload["has_transcript"],
        "transcript_source": payload["transcript_source"],
    }
    return result


def move_douyin_post_to_script(sec_user_id: str, aweme_id: str) -> dict[str, Any]:
    payload = douyin_post_lab_payload(sec_user_id, aweme_id)
    result = create_cheat_script({
        "title": payload["title"],
        "content": payload["content"],
        "target_form": "douyin_speech",
    })
    result["material"] = {
        "title": payload["title"],
        "has_transcript": payload["has_transcript"],
        "transcript_source": payload["transcript_source"],
    }
    return result


def get_post_record(sec_user_id: str, aweme_id: str) -> tuple[Path, dict[str, Any]]:
    author_dir = safe_author_dir(sec_user_id)
    if not author_dir.exists():
        raise FileNotFoundError("Author not found")
    posts = read_json(author_dir / "posts_index.json", [])
    post = next((item for item in posts if str(item.get("aweme_id")) == str(aweme_id)), None)
    if not post:
        raise FileNotFoundError("Post not found")
    return author_dir, post


def resolve_video_file(author_dir: Path, post: dict[str, Any]) -> Path | None:
    aweme_id = str(post.get("aweme_id") or "")
    candidates = []
    if post.get("download_path"):
        candidates.append(author_dir / str(post["download_path"]))
    if aweme_id:
        candidates.append(author_dir / "videos" / aweme_id / "source_01.mp4")

    author_root = author_dir.resolve()
    for candidate in candidates:
        resolved = candidate.resolve()
        try:
            resolved.relative_to(author_root)
        except ValueError:
            continue
        if resolved.exists() and resolved.is_file():
            return resolved
    return None


def transcript_paths(video_dir: Path) -> dict[str, Path]:
    return {
        "markdown": video_dir / "transcript.md",
        "json": video_dir / "transcript.json",
        "status": video_dir / "transcript_status.json",
    }


def read_transcript_status(video_dir: Path) -> dict[str, Any]:
    status = read_json(transcript_paths(video_dir)["status"], {})
    if not status:
        return {
            "state": "not_started",
            "message": "尚未转写",
            "updated_at": None,
        }
    return status


def write_transcript_status(video_dir: Path, status: dict[str, Any]) -> dict[str, Any]:
    video_dir.mkdir(parents=True, exist_ok=True)
    next_status = {
        **status,
        "updated_at": now_iso(),
    }
    transcript_paths(video_dir)["status"].write_text(
        json.dumps(next_status, ensure_ascii=False, indent=2, default=json_default),
        encoding="utf-8",
    )
    return next_status


def seconds_from_timestamp(value: str) -> float:
    hours, minutes, seconds = value.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def parse_transcript_markdown(path: Path) -> tuple[str, list[dict[str, Any]], dict[str, str]]:
    content = path.read_text(encoding="utf-8")
    lines = content.splitlines()
    meta: dict[str, str] = {}
    body_lines: list[str] = []
    segments: list[dict[str, Any]] = []
    in_body = False
    in_segments = False

    for line in lines:
        meta_match = re.fullmatch(r"\*\*([^*]+)\*\*:\s*(.*)", line)
        if meta_match and not in_body:
            meta[meta_match.group(1).strip()] = meta_match.group(2).strip()
            continue
        if line.strip() == "---":
            if not in_body:
                in_body = True
                continue
            if not in_segments:
                in_segments = True
                continue
        if not in_body:
            continue
        if in_segments:
            segment_match = re.fullmatch(r"- \[([0-9:.]+) - ([0-9:.]+)\]\s*(.*)", line.strip())
            if segment_match:
                segments.append({
                    "start": seconds_from_timestamp(segment_match.group(1)),
                    "end": seconds_from_timestamp(segment_match.group(2)),
                    "text": segment_match.group(3).strip(),
                })
            continue
        body_lines.append(line)

    text = "\n".join(body_lines).strip()
    return text, segments, meta


def write_transcript_json(video_dir: Path, sec_user_id: str, post: dict[str, Any], media_file: Path) -> dict[str, Any]:
    paths = transcript_paths(video_dir)
    text, segments, meta = parse_transcript_markdown(paths["markdown"])
    data = {
        "schema_version": 1,
        "aweme_id": str(post.get("aweme_id") or ""),
        "sec_user_id": sec_user_id,
        "source_media": media_file.name,
        "source_media_path": str(media_file),
        "engine": meta.get("Engine") or "faster-whisper",
        "model": (meta.get("Engine") or "").split("/")[-1].strip() or None,
        "language": meta.get("Language") or "zh",
        "created_at": now_iso(),
        "duration_sec": post.get("duration_sec"),
        "text": text,
        "segments": segments,
        "word_count": len(re.findall(r"\S+", text)),
        "char_count": len(text),
    }
    paths["json"].write_text(json.dumps(data, ensure_ascii=False, indent=2, default=json_default), encoding="utf-8")
    return data


def read_post_copy(video_dir: Path) -> dict[str, Any]:
    path = transcript_paths(video_dir)["markdown"]
    if path.exists() and path.is_file():
        return {
            "text": path.read_text(encoding="utf-8"),
            "source": "transcript.md",
            "path": str(path),
        }

    return {
        "text": "",
        "source": None,
        "path": None,
    }


def get_active_transcribe_job(sec_user_id: str, aweme_id: str) -> dict[str, Any] | None:
    with TRANSCRIBE_LOCK:
        for job in TRANSCRIBE_JOBS.values():
            if (
                job.get("sec_user_id") == sec_user_id
                and job.get("aweme_id") == aweme_id
                and job.get("state") in {"queued", "transcribing", "saving"}
            ):
                return job.copy()
    return None


def get_post_detail(sec_user_id: str, aweme_id: str) -> dict[str, Any]:
    author_dir, post = get_post_record(sec_user_id, aweme_id)
    video_dir = author_dir / "videos" / str(aweme_id)
    media_file = resolve_video_file(author_dir, post)
    copy_data = read_post_copy(video_dir)
    paths = transcript_paths(video_dir)
    transcript_data = read_json(paths["json"], None)
    transcript_status = read_transcript_status(video_dir)
    active_job = get_active_transcribe_job(sec_user_id, aweme_id)
    if active_job:
        transcript_status = active_job

    media_url = None
    if media_file:
        media_url = f"/api/media/{sec_user_id}/{aweme_id}"

    detail = {
        "post": post,
        "media": {
            "exists": bool(media_file),
            "url": media_url,
            "audio_url": media_url,
            "path": str(media_file) if media_file else None,
            "content_type": mimetypes.guess_type(str(media_file))[0] if media_file else None,
        },
        "copy": copy_data,
        "transcript": {
            "exists": paths["markdown"].exists(),
            "markdown_path": str(paths["markdown"]),
            "json_path": str(paths["json"]),
            "status_path": str(paths["status"]),
            "status": transcript_status,
            "data": transcript_data,
        },
    }
    try:
        provider_detail = asyncio.run(get_provider_router().call("video_detail", {
            "aweme_id": aweme_id,
            "url": post.get("url") or f"https://www.douyin.com/video/{aweme_id}",
        }))
        detail["provider_detail"] = {
            "provider": provider_detail.get("_provider"),
            "latency_ms": provider_detail.get("_latency_ms"),
            "post": provider_detail.get("post"),
        }
    except Exception as exc:
        detail["provider_detail"] = {"error": str(exc)}

    try:
        provider_comments = asyncio.run(get_provider_router().call("comments", {
            "aweme_id": aweme_id,
            "cursor": 0,
            "count": 20,
        }))
        detail["provider_comments"] = {
            "provider": provider_comments.get("_provider"),
            "latency_ms": provider_comments.get("_latency_ms"),
            "comments": provider_comments.get("comments") or [],
            "comment_count": provider_comments.get("comment_count"),
            "cursor": provider_comments.get("cursor"),
            "has_more": provider_comments.get("has_more"),
        }
    except Exception as exc:
        detail["provider_comments"] = {"error": str(exc)}
    return detail


def update_job(job_id: str, fields: dict[str, Any], video_dir: Path | None = None) -> dict[str, Any]:
    with TRANSCRIBE_LOCK:
        current = TRANSCRIBE_JOBS.get(job_id, {"job_id": job_id})
        current.update(fields)
        current["updated_at"] = now_iso()
        TRANSCRIBE_JOBS[job_id] = current
        snapshot = current.copy()
    if video_dir is not None:
        write_transcript_status(video_dir, snapshot)
    return snapshot


def run_transcribe_job(job_id: str) -> None:
    job = TRANSCRIBE_JOBS[job_id].copy()
    sec_user_id = str(job["sec_user_id"])
    aweme_id = str(job["aweme_id"])
    model = str(job.get("model") or "medium")
    language = str(job.get("language") or "zh")
    device = str(job.get("device") or "cuda")
    compute_type = str(job.get("compute_type") or "float16")
    overwrite = bool(job.get("overwrite"))

    try:
        author_dir, post = get_post_record(sec_user_id, aweme_id)
        video_dir = author_dir / "videos" / aweme_id
        media_file = resolve_video_file(author_dir, post)
        if not media_file:
            raise FileNotFoundError("本地视频不存在，请先下载视频。")
        if not TRANSCRIBE_ADAPTER.exists():
            raise FileNotFoundError(f"转写 adapter 不存在: {TRANSCRIBE_ADAPTER}")

        paths = transcript_paths(video_dir)
        if paths["markdown"].exists() and not overwrite:
            data = write_transcript_json(video_dir, sec_user_id, post, media_file)
            update_job(job_id, {
                "state": "completed",
                "message": "已存在转写结果。",
                "transcript_path": str(paths["markdown"]),
                "transcript_json_path": str(paths["json"]),
                "char_count": data["char_count"],
            }, video_dir)
            return

        update_job(job_id, {"state": "transcribing", "message": "正在识别音频文字。"}, video_dir)
        command = [
            sys.executable,
            str(TRANSCRIBE_ADAPTER),
            str(media_file),
            str(video_dir),
            "--lang",
            language,
            "--model",
            model,
            "--device",
            device,
            "--compute-type",
            compute_type,
        ]
        result = subprocess.run(
            command,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError((result.stderr or result.stdout or f"转写失败，退出码 {result.returncode}").strip())
        if not paths["markdown"].exists():
            raise FileNotFoundError("转写进程结束，但没有生成 transcript.md。")

        update_job(job_id, {"state": "saving", "message": "正在保存结构化转写结果。"}, video_dir)
        data = write_transcript_json(video_dir, sec_user_id, post, media_file)
        update_job(job_id, {
            "state": "completed",
            "message": "转写完成。",
            "transcript_path": str(paths["markdown"]),
            "transcript_json_path": str(paths["json"]),
            "char_count": data["char_count"],
            "segment_count": len(data["segments"]),
            "stdout_tail": result.stdout[-2000:],
        }, video_dir)
    except Exception as exc:
        try:
            author_dir, _post = get_post_record(sec_user_id, aweme_id)
            video_dir = author_dir / "videos" / aweme_id
        except Exception:
            video_dir = None
        update_job(job_id, {
            "state": "failed",
            "message": "转写失败。",
            "error": str(exc),
        }, video_dir)


def start_transcribe(sec_user_id: str, aweme_id: str, body: dict[str, Any]) -> dict[str, Any]:
    author_dir, post = get_post_record(sec_user_id, aweme_id)
    video_dir = author_dir / "videos" / str(aweme_id)
    media_file = resolve_video_file(author_dir, post)
    if not media_file:
        raise FileNotFoundError("本地视频不存在，请先下载视频。")

    active_job = get_active_transcribe_job(sec_user_id, aweme_id)
    if active_job:
        return active_job

    job_id = uuid.uuid4().hex
    job = {
        "job_id": job_id,
        "sec_user_id": sec_user_id,
        "aweme_id": aweme_id,
        "state": "queued",
        "message": "转写任务已排队。",
        "model": str(body.get("model") or "medium"),
        "language": str(body.get("language") or "zh"),
        "device": str(body.get("device") or "cuda"),
        "compute_type": str(body.get("compute_type") or "float16"),
        "overwrite": bool(body.get("overwrite")),
        "media_path": str(media_file),
        "created_at": now_iso(),
    }
    update_job(job_id, job, video_dir)
    thread = threading.Thread(target=run_transcribe_job, args=(job_id,), daemon=True)
    thread.start()
    return job


def get_transcribe_job(job_id: str) -> dict[str, Any]:
    with TRANSCRIBE_LOCK:
        job = TRANSCRIBE_JOBS.get(job_id)
        if not job:
            raise FileNotFoundError("Transcribe job not found")
        return job.copy()


class Handler(BaseHTTPRequestHandler):
    def relay_wechat_login_response(self, response: httpx.Response) -> None:
        body = response.content
        content_type = response.headers.get("content-type") or "application/octet-stream"
        self.send_response(response.status_code)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        cache_control = response.headers.get("cache-control")
        if cache_control:
            self.send_header("Cache-Control", cache_control)
        for cookie in response.headers.get_list("set-cookie"):
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False, default=json_default).encode("utf-8")
        self.send_response(status)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.end_headers()

    def do_GET(self) -> None:
        try:
            parsed = urlparse(self.path)
            if parsed.path == "/api/wechat/config":
                self.send_json(public_wechat_config())
                return
            if parsed.path == "/api/wechat/engine/status":
                self.send_json(public_wechat_sidecar_status())
                return
            if parsed.path == "/api/wechat/engine/logs":
                self.send_json({
                    "log_path": str(WECHAT_SIDECAR_LOG_PATH),
                    "tail": tail_wechat_sidecar_log(),
                })
                return
            if parsed.path == "/api/wechat/status":
                self.send_json(asyncio.run(wechat_status()))
                return
            if parsed.path == "/api/wechat/login/qrcode":
                response = asyncio.run(proxy_wechat_login_request(
                    "GET",
                    "/api/login/getqrcode",
                    cookie_header=self.headers.get("Cookie", ""),
                    params={"rnd": datetime.now().timestamp()},
                ))
                self.relay_wechat_login_response(response)
                return
            if parsed.path == "/api/wechat/login/scan":
                response = asyncio.run(proxy_wechat_login_request(
                    "GET",
                    "/api/login/scan",
                    cookie_header=self.headers.get("Cookie", ""),
                ))
                self.relay_wechat_login_response(response)
                return
            if parsed.path == "/api/wechat/search":
                params = parse_qs(parsed.query)
                query = (params.get("query") or [""])[0]
                self.send_json(asyncio.run(search_wechat_accounts(query)))
                return
            if parsed.path == "/api/wechat/accounts":
                self.send_json({"accounts": list_wechat_accounts()})
                return
            wechat_article_match = re.fullmatch(r"/api/wechat/accounts/([^/]+)/articles/([^/]+)", parsed.path)
            if wechat_article_match:
                self.send_json(get_wechat_article_detail(unquote(wechat_article_match.group(1)), unquote(wechat_article_match.group(2))))
                return
            wechat_account_match = re.fullmatch(r"/api/wechat/accounts/([^/]+)", parsed.path)
            if wechat_account_match:
                self.send_json(get_wechat_account(unquote(wechat_account_match.group(1))))
                return
            if parsed.path == "/api/authors":
                self.send_json({"authors": list_authors()})
                return
            if parsed.path == "/api/cheat/dashboard":
                self.send_json(cheat_dashboard())
                return
            if parsed.path == "/api/cheat/profiles":
                self.send_json(public_profiles())
                return
            profile_rubric_match = re.fullmatch(r"/api/cheat/profiles/([^/]+)/rubric", parsed.path)
            if profile_rubric_match:
                target_form = canonical_target_form(unquote(profile_rubric_match.group(1)))
                self.send_json({
                    "target_form": target_form,
                    "rubric_profile": target_form,
                    "rubric_version": profile_rubric_version(target_form),
                    "rubric_text": profile_rubric_text(target_form),
                })
                return
            if parsed.path == "/api/cheat/scripts":
                self.send_json({"scripts": list_cheat_scripts()})
                return
            script_match = re.fullmatch(r"/api/cheat/scripts/(.+)", parsed.path)
            if script_match:
                self.send_json(get_cheat_script_detail(unquote(script_match.group(1))))
                return
            if parsed.path == "/api/cheat/predictions":
                self.send_json({"predictions": list_cheat_predictions()})
                return
            if parsed.path == "/api/cheat/llm-config":
                self.send_json(read_llm_config())
                return
            if parsed.path == "/api/cookie-status":
                self.send_json(asyncio.run(check_cookie_status()))
                return
            if parsed.path.startswith("/api/transcribe/"):
                job_id = unquote(parsed.path.split("/", 3)[3])
                self.send_json(get_transcribe_job(job_id))
                return
            if parsed.path.startswith("/api/media/"):
                _, _, _, sec_user_id, aweme_id = parsed.path.split("/", 4)
                self.serve_media(unquote(sec_user_id), unquote(aweme_id))
                return
            post_match = re.fullmatch(r"/api/authors/([^/]+)/posts/([^/]+)", parsed.path)
            if post_match:
                self.send_json(get_post_detail(unquote(post_match.group(1)), unquote(post_match.group(2))))
                return
            if parsed.path.startswith("/api/authors/"):
                sec_user_id = unquote(parsed.path.split("/", 3)[3])
                self.send_json(get_author(sec_user_id))
                return
            if parsed.path.startswith("/api/"):
                self.send_json({"error": "Not found"}, 404)
                return
            self.serve_static(parsed.path)
        except FileNotFoundError as exc:
            self.send_json({"error": str(exc)}, 404)
        except CheatApiError as exc:
            self.send_json({"ok": False, "error": str(exc), "code": exc.code, "detail": exc.detail}, exc.status)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
        except Exception as exc:
            self.send_json({"error": str(exc)}, 500)

    def do_POST(self) -> None:
        try:
            parsed = urlparse(self.path)
            body = self.read_body()
            if parsed.path == "/api/wechat/config":
                update_wechat_config(body)
                self.send_json(public_wechat_config())
                return
            if parsed.path == "/api/wechat/engine/start":
                self.send_json(start_wechat_sidecar())
                return
            if parsed.path == "/api/wechat/engine/stop":
                self.send_json(stop_wechat_sidecar())
                return
            wechat_login_session_match = re.fullmatch(r"/api/wechat/login/session/([^/]+)", parsed.path)
            if wechat_login_session_match:
                response = asyncio.run(proxy_wechat_login_request(
                    "POST",
                    f"/api/login/session/{unquote(wechat_login_session_match.group(1))}",
                    cookie_header=self.headers.get("Cookie", ""),
                ))
                self.relay_wechat_login_response(response)
                return
            if parsed.path == "/api/wechat/login/bizlogin":
                response = asyncio.run(proxy_wechat_login_request(
                    "POST",
                    "/api/login/bizlogin",
                    cookie_header=self.headers.get("Cookie", ""),
                    json_body=body,
                ))
                self.relay_wechat_login_response(response)
                return
            if parsed.path == "/api/wechat/accounts/collect":
                self.send_json(asyncio.run(collect_wechat_articles(body)), 201)
                return
            if parsed.path == "/api/wechat/articles/import-url":
                self.send_json(asyncio.run(import_wechat_article_url(body)), 201)
                return
            wechat_metrics_match = re.fullmatch(r"/api/wechat/accounts/([^/]+)/metrics/refresh", parsed.path)
            if wechat_metrics_match:
                self.send_json(asyncio.run(refresh_wechat_account_metrics(unquote(wechat_metrics_match.group(1)))))
                return
            wechat_fetch_match = re.fullmatch(r"/api/wechat/accounts/([^/]+)/articles/([^/]+)/fetch", parsed.path)
            if wechat_fetch_match:
                self.send_json(
                    asyncio.run(fetch_wechat_article_content(unquote(wechat_fetch_match.group(1)), unquote(wechat_fetch_match.group(2))))
                )
                return
            wechat_move_match = re.fullmatch(r"/api/wechat/accounts/([^/]+)/articles/([^/]+)/(candidate|script)", parsed.path)
            if wechat_move_match:
                fakeid = unquote(wechat_move_match.group(1))
                article_id = unquote(wechat_move_match.group(2))
                target = wechat_move_match.group(3)
                if target == "candidate":
                    self.send_json(move_wechat_article_to_candidate(fakeid, article_id), 201)
                else:
                    self.send_json(move_wechat_article_to_script(fakeid, article_id), 201)
                return
            wechat_retro_match = re.fullmatch(r"/api/wechat/accounts/([^/]+)/articles/([^/]+)/retro", parsed.path)
            if wechat_retro_match:
                self.send_json(create_wechat_article_retro_sample(unquote(wechat_retro_match.group(1)), unquote(wechat_retro_match.group(2))), 201)
                return
            if parsed.path == "/api/collect":
                result = asyncio.run(collect_author_metadata(body.get("input", ""), body.get("limit", 30)))
                self.send_json(result)
                return
            if parsed.path == "/api/download":
                result = asyncio.run(download_author_video(body.get("sec_user_id", ""), body.get("aweme_id", "")))
                self.send_json(result)
                return
            if parsed.path == "/api/transcribe":
                result = start_transcribe(str(body.get("sec_user_id") or ""), str(body.get("aweme_id") or ""), body)
                self.send_json(result, 202)
                return
            move_match = re.fullmatch(r"/api/authors/([^/]+)/posts/([^/]+)/(candidate|script)", parsed.path)
            if move_match:
                sec_user_id = unquote(move_match.group(1))
                aweme_id = unquote(move_match.group(2))
                target = move_match.group(3)
                if target == "candidate":
                    self.send_json(move_douyin_post_to_candidate(sec_user_id, aweme_id), 201)
                else:
                    self.send_json(move_douyin_post_to_script(sec_user_id, aweme_id), 201)
                return
            if parsed.path == "/api/cheat/scripts":
                self.send_json(create_cheat_script(body), 201)
                return
            if parsed.path == "/api/cheat/scripts/import-md":
                self.send_json(import_existing_script_markdown(body), 201)
                return
            if parsed.path == "/api/cheat/candidates":
                self.send_json(append_candidate(body), 201)
                return
            if parsed.path == "/api/cheat/candidates/import-md":
                self.send_json(import_candidate_markdown(body), 201)
                return
            if parsed.path == "/api/cheat/candidates/ai-score-batch":
                self.send_json(asyncio.run(ai_score_candidates_batch(body)))
                return
            if parsed.path == "/api/cheat/candidates/compose-script":
                self.send_json(asyncio.run(compose_script_from_candidates(body)), 201)
                return
            candidate_ai_score_match = re.fullmatch(r"/api/cheat/candidates/([^/]+)/ai-score", parsed.path)
            if candidate_ai_score_match:
                self.send_json(asyncio.run(ai_score_candidate(unquote(candidate_ai_score_match.group(1)), body.get("target_form"), llm_selection=body.get("llm"))))
                return
            candidate_score_match = re.fullmatch(r"/api/cheat/candidates/([^/]+)/score", parsed.path)
            if candidate_score_match:
                self.send_json(update_candidate_score(unquote(candidate_score_match.group(1)), body))
                return
            if parsed.path == "/api/cheat/predictions":
                self.send_json(save_prediction(body), 201)
                return
            if parsed.path == "/api/cheat/ai-score":
                self.send_json(asyncio.run(ai_score_script(body)))
                return
            if parsed.path == "/api/cheat/ai-revision":
                self.send_json(asyncio.run(ai_revise_script_by_dimensions(body)))
                return
            if parsed.path == "/api/cheat/ai-prediction":
                self.send_json(asyncio.run(ai_prediction_draft(body)))
                return
            rubric_bump_match = re.fullmatch(r"/api/cheat/profiles/([^/]+)/rubric-bump", parsed.path)
            if rubric_bump_match:
                self.send_json(rubric_bump_profile(unquote(rubric_bump_match.group(1)), body))
                return
            if parsed.path == "/api/cheat/llm-config":
                self.send_json(update_llm_config(body))
                return
            if parsed.path == "/api/cheat/retro":
                self.send_json(append_retro(body), 201)
                return
            if parsed.path == "/api/cookie-webhook":
                if body.get("service") != "douyin":
                    raise ValueError("仅支持 service=douyin。")
                if body.get("test"):
                    self.send_json({
                        "ok": True,
                        "message": "Webhook 测试成功。测试请求不会写入 Cookie 配置。",
                        "test": True,
                        "received_at": now_iso(),
                    })
                    return
                state = update_douyin_cookie(body.get("cookie", ""), "extension_webhook")
                self.send_json({
                    "ok": True,
                    "message": "已收到浏览器扩展同步的抖音 Cookie。",
                    "sync_state": state,
                })
                return
            if parsed.path == "/api/update-cookie":
                state = update_douyin_cookie(body.get("cookie", ""), "manual_paste")
                self.send_json({
                    "ok": True,
                    "message": "已手动更新抖音 Cookie。",
                    "sync_state": state,
                })
                return
            if parsed.path == "/api/open-extension-setup":
                self.send_json(open_extension_setup(str(body.get("mode") or "quick")))
                return
            self.send_json({"error": "Not found"}, 404)
        except FileNotFoundError as exc:
            self.send_json({"error": str(exc)}, 404)
        except CheatApiError as exc:
            self.send_json({"ok": False, "error": str(exc), "code": exc.code, "detail": exc.detail}, exc.status)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
        except Exception as exc:
            traceback.print_exc()
            self.send_json({"error": str(exc)}, 500)

    def do_DELETE(self) -> None:
        try:
            parsed = urlparse(self.path)
            candidate_match = re.fullmatch(r"/api/cheat/candidates/([^/]+)", parsed.path)
            if candidate_match:
                self.send_json(delete_candidate(unquote(candidate_match.group(1))))
                return
            script_match = re.fullmatch(r"/api/cheat/scripts/(.+)", parsed.path)
            if script_match:
                self.send_json(delete_cheat_script(unquote(script_match.group(1))))
                return
            prediction_match = re.fullmatch(r"/api/cheat/predictions/(.+)", parsed.path)
            if prediction_match:
                self.send_json(delete_prediction_record(unquote(prediction_match.group(1))))
                return
            self.send_json({"error": "Not found"}, 404)
        except FileNotFoundError as exc:
            self.send_json({"error": str(exc)}, 404)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
        except Exception as exc:
            traceback.print_exc()
            self.send_json({"error": str(exc)}, 500)

    def serve_media(self, sec_user_id: str, aweme_id: str) -> None:
        author_dir, post = get_post_record(sec_user_id, aweme_id)
        file_path = resolve_video_file(author_dir, post)
        if not file_path:
            self.send_error(404)
            return

        file_size = file_path.stat().st_size
        content_type = mimetypes.guess_type(str(file_path))[0] or "video/mp4"
        start = 0
        end = file_size - 1
        status = 200
        range_header = self.headers.get("Range")
        if range_header:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
            if not match:
                self.send_error(416)
                return
            start_text, end_text = match.groups()
            if start_text:
                start = int(start_text)
                end = int(end_text) if end_text else end
            else:
                suffix_length = int(end_text or 0)
                start = max(file_size - suffix_length, 0)
            if start > end or start >= file_size:
                self.send_error(416)
                return
            status = 206

        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.end_headers()

        with file_path.open("rb") as handle:
            handle.seek(start)
            remaining = length
            while remaining > 0:
                chunk = handle.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def serve_static(self, path: str) -> None:
        static_root = DIST_ROOT if DIST_ROOT.exists() else STATIC_ROOT
        is_app_shell = False
        if path in {"", "/"}:
            file_path = static_root / "index.html"
            is_app_shell = True
        else:
            file_path = (static_root / path.lstrip("/")).resolve()
            if not str(file_path).startswith(str(static_root.resolve())):
                self.send_error(403)
                return
            if not file_path.exists() and static_root == DIST_ROOT:
                file_path = static_root / "index.html"
                is_app_shell = True
        if not file_path.exists() or not file_path.is_file():
            self.send_error(404)
            return
        body = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(str(file_path))[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        if is_app_shell:
            self.send_header("Cache-Control", "no-store, max-age=0")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        print("%s - %s" % (self.address_string(), format % args))


def main() -> None:
    validate_startup()
    server = ThreadingHTTPServer(("127.0.0.1", 8765), Handler)
    print("SmartDohub running at http://127.0.0.1:8765")
    server.serve_forever()


if __name__ == "__main__":
    main()
