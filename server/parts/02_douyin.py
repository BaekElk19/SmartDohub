# part 02_douyin.py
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


