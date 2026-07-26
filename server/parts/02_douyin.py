# part 02_douyin.py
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


