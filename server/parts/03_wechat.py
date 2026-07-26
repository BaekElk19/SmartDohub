# part 03_wechat.py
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
    if collector_runtime.wechat_mode() == "inline":
        return collector_runtime.wechat_engine_status()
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
        "mode": status.get("mode") or "legacy",
        "pid": status.get("pid"),
        "port": status.get("port"),
    }
    if status.get("log_tail"):
        public["log_tail"] = redact_wechat_internal_details(str(status.get("log_tail") or ""))
    return public


def start_wechat_sidecar() -> dict[str, Any]:
    if collector_runtime.wechat_mode() == "inline":
        return collector_runtime.start_wechat_engine()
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
    if collector_runtime.wechat_mode() == "inline":
        return collector_runtime.stop_wechat_engine()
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
    if collector_runtime.wechat_mode() == "inline":
        return await collector_runtime.wechat_api_call(method, path, params=params, json_body=json_body)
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
    if collector_runtime.wechat_mode() == "inline":
        return await collector_runtime.wechat_login_request(
            method,
            path,
            cookie_header=cookie_header,
            params=params,
            json_body=json_body,
        )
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
    if collector_runtime.wechat_mode() == "inline":
        return await collector_runtime.wechat_status()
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
    if collector_runtime.wechat_mode() == "inline":
        collector = collector_runtime._wechat()
        credentials = collector.client.credentials.load()
        if not credentials.configured or credentials.expired:
            raise ValueError("公众号后台未登录，请先扫码登录。")
        return {
            "token": credentials.token,
            "cookie": credentials.cookie,
            "fakeid": credentials.fakeid,
            "nickname": credentials.nickname,
        }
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


async def refresh_wechat_account_metrics_direct(fakeid: str) -> dict[str, Any]:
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


async def refresh_wechat_account_metrics(fakeid: str) -> dict[str, Any]:
    if collector_runtime.wechat_mode() == "inline":
        collector = collector_runtime._wechat()
        result = await collector.refresh_metrics(fakeid)
        return {
            "account": read_json(safe_wechat_account_dir(fakeid) / "account_metadata.json", {"fakeid": fakeid}),
            "articles": [
                {
                    "article_id": item.external_id,
                    "title": item.title,
                    "url": item.source_url,
                    "author": item.author,
                    "publish_time": item.published_at,
                    "metrics": item.metrics,
                }
                for item in result.items
            ],
            "run_state": {"metrics_last_run_at": result.refreshed_at},
            "metrics": result.metadata.get("metrics") or {},
            "raw_snapshot_path": result.raw_snapshot_path,
        }
    return await refresh_wechat_account_metrics_direct(fakeid)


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


