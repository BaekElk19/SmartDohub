# part 03_wechat.py
WECHAT_JOB_MANAGER_INSTANCE = None

def read_wechat_config() -> dict[str, Any]:
    saved = read_json(WECHAT_CONFIG_PATH, {})
    timeout = float(saved.get("timeout") or os.environ.get("SMARTDOHUB_WECHAT_API_TIMEOUT") or "45")
    return {"mode": "inline", "timeout": max(5, min(180, timeout)), "config_path": str(WECHAT_CONFIG_PATH)}


def update_wechat_config(body: dict[str, Any]) -> dict[str, Any]:
    current = read_json(WECHAT_CONFIG_PATH, {})
    if "timeout" in body:
        current["timeout"] = max(5, min(180, float(body.get("timeout") or 45)))
    current.pop("base_url", None)
    current.pop("port", None)
    WECHAT_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    WECHAT_CONFIG_PATH.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    return read_wechat_config()


def public_wechat_config() -> dict[str, Any]:
    return {**read_wechat_config(), "managed": False}


async def wechat_backend_request(client: httpx.AsyncClient, method: str, url: str, **kwargs: Any) -> httpx.Response:
    try:
        response = await wechat_request_policy.request(client, method, url, retries=2, **kwargs)
    except httpx.TimeoutException:
        raise WechatUpstreamTimeout("WeChat metrics request timed out.", capability=Capability.REFRESH_METRICS) from None
    except httpx.TransportError:
        raise WechatNetworkUnavailable("WeChat metrics endpoint is not reachable.", capability=Capability.REFRESH_METRICS) from None
    if response.status_code == 429:
        retry_text = response.headers.get("retry-after") or ""
        raise WechatRateLimited(
            "WeChat rate limited the metrics request.",
            capability=Capability.REFRESH_METRICS,
            retry_after=int(retry_text) if retry_text.isdigit() else None,
        )
    if response.status_code >= 400:
        raise WechatPlatformError(
            f"WeChat metrics endpoint returned HTTP {response.status_code}.",
            capability=Capability.REFRESH_METRICS,
        )
    return response


def unwrap_wechat_data(payload: Any) -> Any:
    if isinstance(payload, dict):
        if "data" in payload and isinstance(payload.get("data"), (dict, list)):
            return payload["data"]
        if "result" in payload and isinstance(payload.get("result"), (dict, list)):
            return payload["result"]
    return payload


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
    payload = await collector_runtime.wechat_api_call("GET", "/api/public/searchbiz", params={"query": query})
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
    availability = str(item.get("availability") or "unknown").strip().lower()
    if availability not in {
        "available",
        "unknown",
        "privacy_restricted",
        "deleted",
        "violated",
        "verification_required",
        "parse_failed",
        "network_failed",
    }:
        availability = "unknown"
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
        "availability": availability,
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
    by_msgid = {
        msgid: str(item.get("article_id"))
        for item in existing
        for msgid in [wechat_metric_msgid(item)]
        if msgid and item.get("article_id")
    }
    for article in incoming:
        incoming_id = str(article.get("article_id") or "")
        msgid = wechat_metric_msgid(article)
        existing_id = by_msgid.get(msgid) if msgid else ""
        canonical_id = existing_id or incoming_id
        old = by_id.get(canonical_id) or {}
        merged = {**old, **article, "article_id": canonical_id}
        if article.get("availability") in {None, "", "unknown"} and old.get("availability"):
            merged["availability"] = old.get("availability")
        if isinstance(old.get("raw"), dict) and isinstance(article.get("raw"), dict):
            merged["raw"] = {**old["raw"], **article["raw"]}
        if old.get("content_fetched"):
            merged["content_fetched"] = True
            merged["content_path"] = old.get("content_path")
            merged["plain_content_path"] = old.get("plain_content_path")
            merged["content_fetched_at"] = old.get("content_fetched_at")
        by_id[canonical_id] = merged
        if msgid:
            by_msgid[msgid] = canonical_id
    return sorted(
        by_id.values(),
        key=wechat_article_sort_value,
        reverse=True,
    )


def write_wechat_account_files(account_dir: Path, account_meta: dict[str, Any], articles: list[dict[str, Any]], run_state: dict[str, Any]) -> None:
    account_dir.mkdir(parents=True, exist_ok=True)
    storage = CollectorStorage(account_dir)
    with _path_lock(account_dir / "account_snapshot.json"):
        current_meta = storage.read_json(account_dir / "account_metadata.json", {}) or {}
        current_articles = storage.read_json(account_dir / "articles_index.json", []) or []
        current_run_state = storage.read_json(account_dir / "run_state.json", {}) or {}
        merged_meta = {**current_meta, **account_meta}
        merged_articles = merge_wechat_articles(current_articles, articles)
        merged_run_state = {**current_run_state, **run_state}
        storage.write_json(account_dir / "account_metadata.json", merged_meta)
        storage.write_json(account_dir / "articles_index.json", merged_articles)
        storage.write_json(account_dir / "run_state.json", merged_run_state)
        storage.write_json(
            account_dir / "account_snapshot.json",
            {
                "schema_version": 1,
                "committed_at": now_iso(),
                "account": merged_meta,
                "articles": merged_articles,
                "run_state": merged_run_state,
            },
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


async def validate_wechat_collection_account(
    fakeid: str,
    nickname: str,
    existing_meta: dict[str, Any],
) -> dict[str, Any]:
    """Bind article-list requests to a credential-owned or search-verified account."""
    credentials = collector_runtime.wechat_credentials()
    credential_fakeid = str(credentials.get("fakeid") or "").strip()
    if fakeid == credential_fakeid:
        return {
            "fakeid": fakeid,
            "nickname": nickname or str(credentials.get("nickname") or existing_meta.get("nickname") or fakeid),
            "alias": str(existing_meta.get("alias") or ""),
            "identity_source": "owned_credential",
            "identity_validated_fakeid": fakeid,
            "identity_validated_at": now_iso(),
        }

    if (
        str(existing_meta.get("identity_validated_fakeid") or "") == fakeid
        and str(existing_meta.get("identity_source") or "") == "searchbiz"
    ):
        return existing_meta

    query = nickname or str(existing_meta.get("nickname") or "").strip()
    if not query or query == fakeid:
        raise WechatInvalidAccount("The selected WeChat account identity could not be verified.")
    search = await search_wechat_accounts(query)
    match = next(
        (
            item
            for item in search.get("accounts") or []
            if str(item.get("fakeid") or "") == fakeid
        ),
        None,
    )
    if not match:
        raise WechatInvalidAccount("The selected WeChat account identity could not be verified.")
    return {
        **existing_meta,
        "fakeid": fakeid,
        "nickname": str(match.get("nickname") or query),
        "alias": str(match.get("alias") or existing_meta.get("alias") or ""),
        "identity_source": "searchbiz",
        "identity_validated_fakeid": fakeid,
        "identity_validated_at": now_iso(),
    }


async def collect_wechat_articles(body: dict[str, Any]) -> dict[str, Any]:
    fakeid = str(body.get("fakeid") or "").strip()
    if not fakeid:
        raise ValueError("缺少公众号 fakeid。")
    nickname = str(body.get("nickname") or "").strip()
    alias = str(body.get("alias") or "").strip()
    keyword = str(body.get("keyword") or "").strip()
    begin = max(0, int(body.get("begin") or 0))
    count = max(1, min(int(body.get("count") or 20), 100))
    account_dir = safe_wechat_account_dir(fakeid)
    existing_meta = read_json(account_dir / "account_metadata.json", {})
    verified_meta = await validate_wechat_collection_account(fakeid, nickname, existing_meta)
    params: dict[str, Any] = {"fakeid": fakeid, "begin": begin, "count": count}
    if keyword:
        params["keyword"] = keyword
    payload = await collector_runtime.wechat_api_call("GET", "/api/public/articles", params=params)
    incoming = [normalize_wechat_article(item) for item in extract_wechat_list(payload, ("list", "articles", "items", "app_msg_list"))]

    existing = read_json(account_dir / "articles_index.json", [])
    articles = merge_wechat_articles(existing, incoming)
    account_meta = {
        **verified_meta,
        "fakeid": fakeid,
        "nickname": str(verified_meta.get("nickname") or nickname or fakeid),
        "alias": alias or str(verified_meta.get("alias") or ""),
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
    return {
        "account": account_meta,
        "articles": articles,
        "page_articles": incoming,
        "total": int(payload.get("total") or len(articles)),
        "next_begin": int(payload.get("next_begin") or (begin + len(incoming))),
        "run_state": run_state,
    }


def wechat_job_manager():
    global WECHAT_JOB_MANAGER_INSTANCE
    if WECHAT_JOB_MANAGER_INSTANCE is None:
        from server.wechat_jobs import WechatJobManager

        async def history_page(account_id: str, cursor: int, page_size: int) -> dict[str, Any]:
            result = await collect_wechat_articles({"fakeid": account_id, "begin": cursor, "count": page_size})
            return {
                "articles": result["page_articles"],
                "total": result["total"],
                "next_begin": result["next_begin"],
            }

        WECHAT_JOB_MANAGER_INSTANCE = WechatJobManager(
            DATA_ROOT / "wechat_jobs",
            history_page,
            fetch_wechat_article_content,
        )
    return WECHAT_JOB_MANAGER_INSTANCE


def list_wechat_jobs(account_id: str = "") -> dict[str, Any]:
    return {"jobs": wechat_job_manager().list(account_id)}


def get_wechat_job(job_id: str) -> dict[str, Any]:
    return wechat_job_manager().get(job_id)


def start_wechat_history_job(body: dict[str, Any]) -> dict[str, Any]:
    fakeid = str(body.get("fakeid") or "").strip()
    if not fakeid:
        raise ValueError("缺少公众号 fakeid。")
    return wechat_job_manager().start_history(fakeid, page_size=int(body.get("page_size") or 100))


def start_wechat_content_job(body: dict[str, Any]) -> dict[str, Any]:
    fakeid = str(body.get("fakeid") or "").strip()
    if not fakeid:
        raise ValueError("缺少公众号 fakeid。")
    requested = [str(value) for value in (body.get("article_ids") or []) if value]
    if not requested:
        account_dir = safe_wechat_account_dir(fakeid)
        requested = [
            str(item.get("article_id"))
            for item in read_json(account_dir / "articles_index.json", [])
            if item.get("article_id")
            and not item.get("content_fetched")
            and item.get("availability") not in {"deleted", "violated", "privacy_restricted"}
        ]
    return wechat_job_manager().start_content(fakeid, requested)


def cancel_wechat_job(job_id: str) -> dict[str, Any]:
    return wechat_job_manager().cancel(job_id)


def resume_wechat_job(job_id: str) -> dict[str, Any]:
    return wechat_job_manager().resume(job_id)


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


def wechat_rich_fields(detail: dict[str, Any]) -> dict[str, Any]:
    return {
        "content_html": str(detail.get("content_html") or detail.get("content") or ""),
        "content_type": str(detail.get("content_type") or "article"),
        "images": [str(value) for value in (detail.get("images") or []) if value],
        "audios": [dict(value) for value in (detail.get("audios") or []) if isinstance(value, dict)],
        "media": [dict(value) for value in (detail.get("media") or []) if isinstance(value, dict)],
        "biz": str(detail.get("biz") or detail.get("__biz") or ""),
        "mid": str(detail.get("mid") or ""),
        "idx": str(detail.get("idx") or ""),
        "sn": str(detail.get("sn") or ""),
        "identity": str(detail.get("identity") or ""),
    }


def render_wechat_article_markdown(
    *,
    title: str,
    source_lines: list[str],
    digest: str,
    plain_text: str,
    detail: dict[str, Any],
) -> str:
    rich = wechat_rich_fields(detail)
    lines = [f"# {title}", "", "## 来源", "", *source_lines, "", "## 摘要", "", digest or "-", ""]
    if rich["content_html"]:
        lines.extend(["## 富媒体正文", "", rich["content_html"], ""])
    lines.extend(["## 纯文本", "", plain_text or "未提取到纯文本正文。", ""])
    if rich["media"]:
        lines.extend(["## 媒体清单", ""])
        for index, media in enumerate(rich["media"], 1):
            if media.get("type") == "image":
                lines.append(f"{index}. ![图片 {index}]({media.get('url') or ''})")
            else:
                lines.append(f"{index}. [{media.get('name') or f'音频 {index}'}]({media.get('url') or ''})")
        lines.append("")
    return "\n".join(lines)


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
        "availability": "unknown",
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


async def resolve_wechat_article_source(fakeid: str, article: dict[str, Any]) -> tuple[dict[str, Any] | None, int, int]:
    msgid = wechat_metric_msgid(article)
    if not msgid:
        return None, 0, 0
    begin = 0
    scanned_count = 0
    total_count = 0
    seen_page_keys: set[tuple[str, ...]] = set()
    for _page in range(1000):
        payload = await collector_runtime.wechat_api_call(
            "GET",
            "/api/public/articles",
            params={"fakeid": fakeid, "begin": begin, "count": 100},
        )
        incoming = [
            normalize_wechat_article(item)
            for item in extract_wechat_list(payload, ("list", "articles", "items", "app_msg_list"))
        ]
        page_key = tuple(str(item.get("article_id") or item.get("url") or "") for item in incoming)
        if not incoming or page_key in seen_page_keys:
            break
        seen_page_keys.add(page_key)
        scanned_count += len(incoming)
        try:
            total_count = max(total_count, int(payload.get("total") or 0), scanned_count)
        except (TypeError, ValueError):
            total_count = max(total_count, scanned_count)
        resolved = next(
            (item for item in incoming if wechat_metric_msgid(item) == msgid and str(item.get("url") or "").strip()),
            None,
        )
        if resolved:
            return resolved, scanned_count, max(total_count, scanned_count)
        try:
            next_begin = int(payload.get("next_begin") or 0)
        except (TypeError, ValueError):
            next_begin = 0
        if next_begin <= begin:
            next_begin = begin + len(incoming)
        if total_count and next_begin >= total_count:
            break
        begin = next_begin
    return None, scanned_count, total_count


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
    response = await wechat_backend_request(client, "GET", "https://mp.weixin.qq.com/misc/appmsganalysis", params=params, headers=headers)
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
    creds = collector_runtime.wechat_credentials()
    end_ts = int(time.time())
    begin_ts = end_ts - max(1, min(days, 1095)) * 86400
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": "https://mp.weixin.qq.com/",
        "Cookie": str(creds["cookie"]),
    }
    metrics: dict[str, dict[str, Any]] = {}

    timeout = read_wechat_config()["timeout"]
    runtime_key = credential_key(str(creds.get("fakeid") or ""), str(creds.get("token") or ""))
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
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
                response = await wechat_backend_request(client, "GET", "https://mp.weixin.qq.com/misc/appmsganalysis", params=params, headers=headers)
                payload = response.json()
                base_resp = payload.get("base_resp") or {}
                if int(base_resp.get("ret") or 0) != 0:
                    message = str(base_resp.get("err_msg") or "")
                    if "verify" in message.lower() or "验证" in message:
                        wechat_runtime_state.record_error(runtime_key, "WECHAT_VERIFICATION_REQUIRED")
                        raise WechatVerificationRequired("WeChat requires verification before metrics can continue.", capability=Capability.REFRESH_METRICS)
                    raise WechatPlatformError("WeChat metrics endpoint returned a platform error.", capability=Capability.REFRESH_METRICS)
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
                response = await wechat_backend_request(client, "POST", "https://mp.weixin.qq.com/misc/datacubequery", data=data, headers=headers)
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

    wechat_runtime_state.record_success(runtime_key)
    return metrics


async def refresh_wechat_account_metrics(fakeid: str) -> dict[str, Any]:
    account_dir = safe_wechat_account_dir(fakeid)
    if not account_dir.exists():
        raise FileNotFoundError("WeChat account not found")
    account_meta = read_json(account_dir / "account_metadata.json", {"fakeid": fakeid})
    creds = collector_runtime.wechat_credentials()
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
        resolved, scanned_count, total_count = await resolve_wechat_article_source(fakeid, article)
        if resolved:
            preserved_article_id = article.get("article_id")
            preserved_metrics = article.get("metrics")
            preserved_raw = article.get("raw") if isinstance(article.get("raw"), dict) else {}
            article.update({
                **resolved,
                "article_id": preserved_article_id,
                "metrics": preserved_metrics,
                "raw": {**preserved_raw, **(resolved.get("raw") or {})},
            })
            url = str(article.get("url") or "").strip()
            account_meta = read_json(account_dir / "account_metadata.json", {"fakeid": fakeid})
            account_meta["updated_at"] = now_iso()
            write_wechat_account_files(
                account_dir,
                account_meta,
                articles,
                read_json(account_dir / "run_state.json", {}),
            )
        if not url:
            raise ValueError(
                f"这篇后台表现记录尚未关联原文链接；已检查最近 {scanned_count} 篇发布记录"
                f"（公众号共 {total_count} 篇），仍未找到对应文章。"
            )
    try:
        payload = await collector_runtime.wechat_api_call(
            "POST",
            "/api/article",
            json_body={"url": url, "account_id": fakeid},
        )
    except CollectorError as exc:
        availability = str((exc.detail or {}).get("availability") or "")
        if availability in {"privacy_restricted", "deleted", "violated"}:
            for item in articles:
                if str(item.get("article_id")) == article_id:
                    item["availability"] = availability
                    item["availability_checked_at"] = now_iso()
                    break
            account_meta = read_json(account_dir / "account_metadata.json", {"fakeid": fakeid})
            account_meta["updated_at"] = now_iso()
            write_wechat_account_files(account_dir, account_meta, articles, read_json(account_dir / "run_state.json", {}))
        raise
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
    markdown = render_wechat_article_markdown(
        title=title,
        source_lines=[
        f"- 平台：微信公众号",
        f"- 公众号：{read_json(account_dir / 'account_metadata.json', {}).get('nickname') or fakeid}",
        f"- fakeid：{fakeid}",
        f"- URL：{url}",
        f"- 发布时间：{detail.get('publish_time') or article.get('publish_time') or '-'}",
        ],
        digest=str(article.get("digest") or "-"),
        plain_text=plain_text,
        detail=detail,
    )
    (article_dir / "article.md").write_text(markdown, encoding="utf-8")

    for item in articles:
        if str(item.get("article_id")) == article_id:
            item.update({
                "title": title,
                "author": detail.get("author") or item.get("author") or "",
                "publish_time": detail.get("publish_time") or item.get("publish_time"),
                "availability": detail.get("availability") or "available",
                "availability_checked_at": now_iso(),
                "content_fetched": True,
                "content_path": str((article_dir / "article.json").relative_to(account_dir)),
                "plain_content_path": str((article_dir / "article.md").relative_to(account_dir)),
                "content_fetched_at": now_iso(),
                **wechat_rich_fields(detail),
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

    payload = await collector_runtime.wechat_api_call("POST", "/api/article", json_body={"url": url})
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
        **wechat_rich_fields(detail),
    }
    (article_dir / "article.json").write_text(
        json.dumps({"source": article, "detail": detail, "raw": payload}, ensure_ascii=False, indent=2, default=json_default),
        encoding="utf-8",
    )
    markdown = render_wechat_article_markdown(
        title=title,
        source_lines=[
        "- 平台：微信公众号",
        "- 类型：本地参考",
        f"- URL：{url}",
        f"- 作者：{author or '-'}",
        f"- 发布时间：{publish_time or '-'}",
        ],
        digest=digest,
        plain_text=plain_text,
        detail=detail,
    )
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
    creds = collector_runtime.wechat_credentials()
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


