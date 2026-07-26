# part 01_core.py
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


def ensure_data_dirs() -> None:
    for path in (DATA_ROOT, RUBRICS_DIR, PROMPTS_DIR, DERIVATIONS_DIR, SCRIPTS_DIR, PREDICTIONS_DIR):
        path.mkdir(parents=True, exist_ok=True)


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
    inline_state = collector_runtime.update_douyin_cookie(cookie, source)
    if inline_state is not None:
        return inline_state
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


