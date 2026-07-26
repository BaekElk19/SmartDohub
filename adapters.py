from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _first_url(value: Any) -> str | None:
    if isinstance(value, dict):
        url_list = value.get("url_list") or []
        if isinstance(url_list, list) and url_list:
            return url_list[0]
        return value.get("url")
    if isinstance(value, list) and value:
        return value[0]
    if isinstance(value, str):
        return value
    return None


def normalize_post(item: dict[str, Any]) -> dict[str, Any]:
    stats = item.get("statistics") or {}
    author = item.get("author") or {}
    video = item.get("video") or {}
    duration_ms = video.get("duration")
    aweme_id = str(item.get("aweme_id") or item.get("video_id") or "")
    cover = _first_url(video.get("cover")) or _first_url(video.get("origin_cover"))
    playback_url = _first_url(video.get("play_addr")) or _first_url(video.get("play_addr_265"))
    return {
        "aweme_id": aweme_id,
        "url": f"https://www.douyin.com/video/{aweme_id}" if aweme_id else "",
        "desc": item.get("desc") or item.get("title") or "",
        "create_time": item.get("create_time"),
        "duration_ms": duration_ms,
        "duration_sec": round(duration_ms / 1000, 3) if isinstance(duration_ms, (int, float)) else None,
        "author": {
            "nickname": author.get("nickname"),
            "uid": author.get("uid"),
            "sec_uid": author.get("sec_uid"),
        },
        "statistics": {
            "digg_count": stats.get("digg_count"),
            "comment_count": stats.get("comment_count"),
            "collect_count": stats.get("collect_count"),
            "share_count": stats.get("share_count"),
            "play_count": stats.get("play_count"),
        },
        "hashtags": [
            {
                "hashtag_name": tag.get("hashtag_name"),
                "hashtag_id": tag.get("hashtag_id"),
            }
            for tag in item.get("text_extra", [])
            if isinstance(tag, dict) and tag.get("hashtag_name")
        ],
        "cover": cover,
        "playback_url": playback_url or "",
        "downloaded": False,
        "download_path": None,
        "fetched_at": _now_iso(),
    }


def adapt_author_posts(raw: dict[str, Any], args: dict[str, Any]) -> dict[str, Any]:
    items = raw.get("aweme_list") or []
    posts = [normalize_post(item) for item in items if isinstance(item, dict)]
    return {
        "posts": posts,
        "has_more": raw.get("has_more"),
        "cursor": raw.get("max_cursor"),
        "item_count": len(posts),
        "has_login_prompt": bool(raw.get("not_login_module")),
        "login_prompt": raw.get("not_login_module") or None,
        "raw": raw,
    }


def adapt_video_detail_web(raw: dict[str, Any], args: dict[str, Any]) -> dict[str, Any]:
    item = raw.get("aweme_detail") or raw.get("aweme") or raw
    post = normalize_post(item) if isinstance(item, dict) else None
    return {
        "post": post,
        "raw": raw,
        "aweme_id": (post or {}).get("aweme_id") or str(args.get("aweme_id") or ""),
    }


def adapt_video_detail_hybrid(raw: dict[str, Any], args: dict[str, Any]) -> dict[str, Any]:
    video_id = str(raw.get("video_id") or args.get("aweme_id") or "")
    stats = raw.get("statistics") or {}
    author = raw.get("author") or {}
    cover_data = raw.get("cover_data") or {}
    post = {
        "aweme_id": video_id,
        "url": f"https://www.douyin.com/video/{video_id}" if video_id else str(args.get("url") or ""),
        "desc": raw.get("desc") or "",
        "create_time": raw.get("create_time"),
        "duration_ms": None,
        "duration_sec": None,
        "author": {
            "nickname": author.get("nickname") if isinstance(author, dict) else None,
            "uid": author.get("uid") if isinstance(author, dict) else None,
            "sec_uid": author.get("sec_uid") if isinstance(author, dict) else None,
        },
        "statistics": {
            "digg_count": stats.get("digg_count"),
            "comment_count": stats.get("comment_count"),
            "collect_count": stats.get("collect_count"),
            "share_count": stats.get("share_count"),
            "play_count": stats.get("play_count"),
        },
        "hashtags": [
            {
                "hashtag_name": tag.get("hashtag_name"),
                "hashtag_id": tag.get("hashtag_id"),
            }
            for tag in (raw.get("hashtags") or [])
            if isinstance(tag, dict) and tag.get("hashtag_name")
        ],
        "cover": _first_url(cover_data.get("cover")),
        "downloaded": False,
        "download_path": None,
        "fetched_at": _now_iso(),
    }
    return {
        "post": post,
        "raw": raw,
        "aweme_id": video_id,
    }


def adapt_download_parse(raw: dict[str, Any], args: dict[str, Any]) -> dict[str, Any]:
    video_data = raw.get("video_data") or {}
    playback_url = video_data.get("nwm_video_url_HQ") or video_data.get("nwm_video_url")
    return {
        "playback_url": playback_url,
        "raw": raw,
    }


def normalize_comment(item: dict[str, Any]) -> dict[str, Any]:
    user = item.get("user") or {}
    return {
        "cid": str(item.get("cid") or item.get("comment_id") or ""),
        "text": item.get("text") or "",
        "create_time": item.get("create_time"),
        "digg_count": item.get("digg_count"),
        "reply_comment_total": item.get("reply_comment_total"),
        "user": {
            "nickname": user.get("nickname") if isinstance(user, dict) else None,
            "uid": user.get("uid") if isinstance(user, dict) else None,
            "sec_uid": user.get("sec_uid") if isinstance(user, dict) else None,
        },
    }


def adapt_comments(raw: dict[str, Any], args: dict[str, Any]) -> dict[str, Any]:
    raw_comments = raw.get("comments") or raw.get("comment_list") or []
    limit = max(1, min(int(args.get("count") or 20), 50))
    comments = [
        normalize_comment(item)
        for item in raw_comments[:limit]
        if isinstance(item, dict)
    ]
    return {
        "comments": comments,
        "cursor": raw.get("cursor"),
        "has_more": raw.get("has_more"),
        "comment_count": len(comments),
        "raw": raw,
    }
