# part 04zz_publish_retro.py
from difflib import SequenceMatcher
from math import isfinite

PRODUCTION_EVENT_SCHEMA = "production-event.v1"
PUBLISH_EVENT_SCHEMA = "publish-event.v1"
PERFORMANCE_SNAPSHOT_SCHEMA = "performance-snapshot.v1"
RETRO_DRAFT_SCHEMA = "retro-draft.v1"
RETRO_SCHEMA = "retro.v1"
OBSERVATION_SCHEMA = "retro-observation.v1"
MATERIAL_CHANGE_THRESHOLD = 0.30
PERFORMANCE_SOURCES = {"wechat_backend", "douyin", "manual", "import"}
DATA_QUALITIES = {"high", "medium", "low", "unusable"}
RATE_FIELDS = {"completion_rate", "finish_read_rate"}
COUNT_FIELDS = {"views", "likes", "comments", "collects", "shares", "read_subscribe_user"}


def _lifecycle_storage(path: Path) -> CollectorStorage:
    return CollectorStorage(path)


def _event_path(directory: Path, event_id: str, prefix: str) -> Path:
    if not re.fullmatch(rf"{re.escape(prefix)}_[a-f0-9]{{24}}", str(event_id or "")):
        raise ValueError("生命周期事件 ID 无效。")
    return directory / f"{event_id}.json"


def _new_event_id(prefix: str, seed: str | None = None) -> str:
    material = seed or f"{uuid.uuid4().hex}|{now_iso()}"
    return f"{prefix}_" + hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]


def _parse_event_time(value: Any, label: str) -> datetime:
    text_value = str(value or "").strip()
    if not text_value:
        raise ValueError(f"{label} 不能为空。")
    try:
        parsed = datetime.fromisoformat(text_value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{label} 必须是 ISO 8601 时间。") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _read_events(directory: Path, schema: str) -> list[dict[str, Any]]:
    if not directory.exists():
        return []
    result: list[dict[str, Any]] = []
    for path in directory.glob("*.json"):
        item = _lifecycle_storage(directory).read_json(path, None)
        if isinstance(item, dict) and item.get("schema_version") == schema:
            result.append(item)
    result.sort(key=lambda item: str(item.get("created_at") or ""))
    return result


def _active_append_only_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    superseded = {str(item.get("supersedes_event_id")) for item in events if item.get("supersedes_event_id")}
    return [item for item in events if str(item.get("id")) not in superseded]


def _prediction_record_and_version(prediction_id: Any, version_id: Any, *, require_latest: bool = True) -> tuple[dict[str, Any], dict[str, Any]]:
    prediction_id_text = str(prediction_id or "").strip()
    version_id_text = str(version_id or "").strip()
    record = _formal_prediction_storage().read_json(_prediction_record_path(prediction_id_text), None)
    if not isinstance(record, dict):
        raise FileNotFoundError("正式预测不存在。")
    if record.get("voided_at"):
        raise ValueError("已作废的正式预测不能登记制作、发布或复盘。")
    versions = _read_prediction_versions(record)
    version = next((item for item in versions if item.get("id") == version_id_text), None)
    if not isinstance(version, dict):
        raise FileNotFoundError("正式预测版本不存在。")
    if require_latest and versions[-1].get("id") != version_id_text:
        raise ValueError("只能推进当前最新预测版本。旧版本永久保留，但不能套用到新的制作或发布事件。")
    return record, version


def _normalized_script(title: Any, content: Any) -> str:
    title_text = re.sub(r"\s+", " ", str(title or "").strip())
    content_text = re.sub(r"\s+", " ", str(content or "").replace("\r\n", "\n").strip())
    return f"{title_text}\n{content_text}".strip()


def _script_diff(prediction_version: dict[str, Any], final_title: str, final_content: str) -> dict[str, Any]:
    predicted = prediction_version.get("draft_snapshot") or {}
    before = _normalized_script(predicted.get("title"), predicted.get("content"))
    after = _normalized_script(final_title, final_content)
    ratio = SequenceMatcher(None, before, after, autojunk=False).ratio() if before or after else 1.0
    changed_ratio = round(1.0 - ratio, 4)
    return {
        "strategy": "normalized_character_sequence_matcher.v1",
        "normalization": "trim + collapse all whitespace + title/body join",
        "similarity_ratio": round(ratio, 4),
        "changed_ratio": changed_ratio,
        "threshold": MATERIAL_CHANGE_THRESHOLD,
        "material_change": changed_ratio >= MATERIAL_CHANGE_THRESHOLD,
        "predicted_hash": str(predicted.get("hash") or hashlib.sha256(str(predicted.get("content") or "").encode("utf-8")).hexdigest()[:12]),
        "final_hash": hashlib.sha256(final_content.encode("utf-8")).hexdigest()[:12],
    }


def _active_production_for_version(prediction_id: str, version_id: str) -> dict[str, Any] | None:
    events = [item for item in _read_events(PRODUCTION_EVENTS_DIR, PRODUCTION_EVENT_SCHEMA) if item.get("prediction_id") == prediction_id and item.get("prediction_version_id") == version_id]
    active = _active_append_only_events(events)
    return active[-1] if active else None


def register_production_event(body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"prediction_id", "prediction_version_id", "occurred_at", "final_title", "final_content", "source", "supersedes_event_id", "correction_reason"}, "制作/成稿确认事件")
    record, version = _prediction_record_and_version(body.get("prediction_id"), body.get("prediction_version_id"))
    occurred_at = _parse_event_time(body.get("occurred_at"), "拍摄/成稿确认时间").isoformat()
    final_title = _require_text(body.get("final_title"), "最终标题", max_length=500)
    final_content = _require_text(body.get("final_content"), "最终内容", max_length=200000)
    target_form = canonical_target_form(record.get("target_form"))
    event_type = "shoot" if target_form == "douyin_speech" else "publication_copy_confirmation"
    diff = _script_diff(version, final_title, final_content)
    current = _active_production_for_version(record["id"], version["id"])
    supersedes = str(body.get("supersedes_event_id") or "").strip() or None
    correction_reason = str(body.get("correction_reason") or "").strip() or None
    payload_signature = {"occurred_at": occurred_at, "final_title": final_title, "final_content": final_content, "source": str(body.get("source") or "manual_ui")}
    if current and not supersedes:
        current_signature = {key: current.get(key) for key in payload_signature}
        if current_signature == payload_signature:
            return {"ok": True, "created": False, "idempotent": True, "event": deepcopy(current)}
        raise api_error("PRODUCTION_EVENT_CONFLICT", "这个预测版本已有制作/成稿确认。纠错必须明确引用当前事件并填写原因。", {"active_event_id": current["id"]}, 409)
    if supersedes:
        if not current or current.get("id") != supersedes:
            raise api_error("SUPERSEDE_TARGET_CONFLICT", "只能 supersede 当前有效的制作/成稿确认事件。", {"active_event_id": current.get("id") if current else None}, 409)
        correction_reason = _require_text(correction_reason, "纠错原因", max_length=1000)
    created_at = now_iso()
    event_id = _new_event_id("prod")
    event = {
        "schema_version": PRODUCTION_EVENT_SCHEMA, "id": event_id, "event_type": event_type,
        "prediction_id": record["id"], "prediction_version_id": version["id"], "version_number": version["version_number"],
        "target_form": target_form, "platform": get_profile(target_form)["platform"], "occurred_at": occurred_at,
        "final_title": final_title, "final_content": final_content, "final_hash": diff["final_hash"], "diff": diff,
        "requires_prediction_redo": diff["material_change"], "source": payload_signature["source"],
        "supersedes_event_id": supersedes, "correction_reason": correction_reason, "created_at": created_at,
        "audit": {"actor": "local_user", "events": [{"event": "production_registered", "at": created_at}, *([{"event": "production_superseded", "at": created_at, "supersedes": supersedes, "reason": correction_reason}] if supersedes else [])]},
    }
    _lifecycle_storage(PRODUCTION_EVENTS_DIR).write_json(_event_path(PRODUCTION_EVENTS_DIR, event_id, "prod"), event)
    return {"ok": True, "created": True, "idempotent": False, "event": deepcopy(event)}


def _active_publish_events() -> list[dict[str, Any]]:
    return _active_append_only_events(_read_events(PUBLISH_EVENTS_DIR, PUBLISH_EVENT_SCHEMA))


def _active_publish_for_version(prediction_id: str, version_id: str) -> dict[str, Any] | None:
    return next((item for item in reversed(_active_publish_events()) if item.get("prediction_id") == prediction_id and item.get("prediction_version_id") == version_id), None)


def _publish_signature(body: dict[str, Any], published_at: str, platform: str) -> dict[str, Any]:
    return {"platform": platform, "url": str(body.get("url") or "").strip(), "external_content_id": str(body.get("external_content_id") or "").strip() or None, "published_at": published_at, "source": str(body.get("source") or "manual_ui")}


def register_publish_event(body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"prediction_id", "prediction_version_id", "production_event_id", "platform", "url", "external_content_id", "published_at", "source", "supersedes_event_id", "correction_reason"}, "发布事件")
    record, version = _prediction_record_and_version(body.get("prediction_id"), body.get("prediction_version_id"))
    production = _active_production_for_version(record["id"], version["id"])
    if not production or production.get("id") != str(body.get("production_event_id") or ""):
        raise ValueError("发布前必须先完成当前预测版本的拍摄登记或发布成稿确认。")
    if production.get("requires_prediction_redo"):
        raise api_error("PREDICTION_REDO_REQUIRED", "最终稿相对预测快照发生实质变化，必须重新评分并追加 prediction v2/redo 后才能发布。", {"changed_ratio": production["diff"]["changed_ratio"], "threshold": production["diff"]["threshold"]}, 409)
    target_form = canonical_target_form(record.get("target_form"))
    expected_platform = get_profile(target_form)["platform"]
    platform = str(body.get("platform") or expected_platform).strip()
    if platform != expected_platform:
        raise ValueError("发布平台与当前 content profile 不一致。")
    published_at_dt = _parse_event_time(body.get("published_at"), "发布时间")
    published_at = published_at_dt.isoformat()
    signature = _publish_signature(body, published_at, platform)
    current = _active_publish_for_version(record["id"], version["id"])
    supersedes = str(body.get("supersedes_event_id") or "").strip() or None
    reason = str(body.get("correction_reason") or "").strip() or None
    if current and not supersedes:
        current_signature = {key: current.get(key) for key in signature}
        if current_signature == signature and current.get("production_event_id") == production["id"]:
            return {"ok": True, "created": False, "idempotent": True, "event": _public_publish_event(current)}
        raise api_error("PUBLISH_EVENT_CONFLICT", "这个预测版本已有发布登记。相同请求可幂等返回；纠错必须 supersede 当前事件并填写原因。", {"active_event_id": current["id"]}, 409)
    if supersedes:
        if not current or current.get("id") != supersedes:
            raise api_error("SUPERSEDE_TARGET_CONFLICT", "只能 supersede 当前有效发布事件。", {"active_event_id": current.get("id") if current else None}, 409)
        reason = _require_text(reason, "发布纠错原因", max_length=1000)
    window_days = int(get_profile(target_form).get("retro_window_days") or 3)
    due_at = (published_at_dt + timedelta(days=window_days)).isoformat()
    created_at = now_iso()
    event_id = _new_event_id("pub")
    event = {
        "schema_version": PUBLISH_EVENT_SCHEMA, "id": event_id, "prediction_id": record["id"], "prediction_version_id": version["id"],
        "version_number": version["version_number"], "production_event_id": production["id"], "target_form": target_form,
        **signature, "retro_window_days": window_days, "due_at": due_at, "supersedes_event_id": supersedes,
        "correction_reason": reason, "created_at": created_at,
        "audit": {"actor": "local_user", "events": [{"event": "publish_registered", "at": created_at}, *([{"event": "publish_superseded", "at": created_at, "supersedes": supersedes, "reason": reason}] if supersedes else [])]},
    }
    _lifecycle_storage(PUBLISH_EVENTS_DIR).write_json(_event_path(PUBLISH_EVENTS_DIR, event_id, "pub"), event)
    return {"ok": True, "created": True, "idempotent": False, "event": _public_publish_event(event)}


def _retros_for_publish(publish_event_id: str) -> list[dict[str, Any]]:
    return [item for item in _read_events(RETROS_DIR, RETRO_SCHEMA) if item.get("publish_event_id") == publish_event_id]


def lifecycle_status(event: dict[str, Any], at: datetime | None = None) -> str:
    if _retros_for_publish(str(event.get("id") or "")):
        return "retrospected"
    now_value = (at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    due = _parse_event_time(event.get("due_at"), "due_at")
    if now_value < due:
        return "waiting"
    if now_value.date() == due.date():
        return "due"
    return "overdue"


def _public_publish_event(event: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(event)
    result["status"] = lifecycle_status(event)
    result["immutable"] = True
    return result


def _require_active_publish(body: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    record, version = _prediction_record_and_version(body.get("prediction_id"), body.get("prediction_version_id"), require_latest=False)
    event_id = str(body.get("publish_event_id") or "").strip()
    event = next((item for item in _active_publish_events() if item.get("id") == event_id), None)
    if not event or event.get("prediction_id") != record["id"] or event.get("prediction_version_id") != version["id"]:
        raise ValueError("发布事件不存在、已被 supersede，或与预测版本不匹配。")
    return record, version, event


def _validate_metric_value(field_id: str, value: Any) -> int | float:
    if isinstance(value, bool):
        raise ValueError(f"{field_id} 必须是数值。")
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_id} 必须是数值。") from exc
    if not isfinite(numeric) or numeric < 0:
        raise ValueError(f"{field_id} 必须是非负有限数值。")
    if field_id in RATE_FIELDS and numeric > 1:
        raise ValueError(f"{field_id} 必须使用 0 到 1 的比例。")
    if field_id in COUNT_FIELDS:
        if not numeric.is_integer():
            raise ValueError(f"{field_id} 必须是整数。")
        return int(numeric)
    return numeric


def _snapshot_record(record: dict[str, Any], version: dict[str, Any], publish: dict[str, Any], *, source: str, metrics: dict[str, Any], snapshot_at: str, evidence_ref: str, quality: str, availability: str, missing_fields: list[str], raw_evidence: dict[str, Any]) -> dict[str, Any]:
    if source not in PERFORMANCE_SOURCES:
        raise ValueError("实绩来源无效。")
    if quality not in DATA_QUALITIES:
        raise ValueError("数据质量无效。")
    snapshot_dt = _parse_event_time(snapshot_at, "snapshot_at")
    publish_dt = _parse_event_time(publish["published_at"], "published_at")
    t_plus_days = max(0, (snapshot_dt.date() - publish_dt.date()).days)
    seed = json.dumps({"publish": publish["id"], "source": source, "snapshot_at": snapshot_dt.isoformat(), "metrics": metrics}, ensure_ascii=False, sort_keys=True)
    snapshot_id = _new_event_id("ps", seed)
    path = _event_path(PERFORMANCE_SNAPSHOTS_DIR, snapshot_id, "ps")
    existing = _lifecycle_storage(PERFORMANCE_SNAPSHOTS_DIR).read_json(path, None)
    if isinstance(existing, dict):
        return existing
    created_at = now_iso()
    item = {
        "schema_version": PERFORMANCE_SNAPSHOT_SCHEMA, "id": snapshot_id, "prediction_id": record["id"],
        "prediction_version_id": version["id"], "publish_event_id": publish["id"], "target_form": record["target_form"],
        "profile_id": record["target_form"], "metrics": metrics, "snapshot_at": snapshot_dt.isoformat(), "t_plus_days": t_plus_days,
        "source": source, "evidence_ref": evidence_ref, "raw_evidence": raw_evidence, "availability": availability,
        "missing_fields": missing_fields, "data_quality": quality, "quality_flags": [f"source:{source}", f"availability:{availability}"],
        "created_at": created_at, "audit": {"actor": "local_user" if source in {"manual", "import"} else "collector", "events": [{"event": "performance_snapshot_saved", "at": created_at}]},
        "immutable": True,
    }
    _lifecycle_storage(PERFORMANCE_SNAPSHOTS_DIR).write_json(path, item)
    return item


def create_manual_performance_snapshot(body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"prediction_id", "prediction_version_id", "publish_event_id", "snapshot_at", "metrics", "evidence_ref", "data_quality"}, "手工实绩快照")
    record, version, publish = _require_active_publish(body)
    fields = [field["id"] for field in get_profile(record["target_form"])["retro_fields"]]
    metrics_raw = body.get("metrics")
    if not isinstance(metrics_raw, dict) or set(metrics_raw) != set(fields):
        raise DimensionMismatchError("手工实绩字段必须与当前 profile 完全一致。", {"expected_keys": fields, "missing_keys": sorted(set(fields) - set(metrics_raw or {})), "unexpected_keys": sorted(set(metrics_raw or {}) - set(fields))})
    metrics = {field_id: _validate_metric_value(field_id, metrics_raw[field_id]) for field_id in fields}
    evidence_ref = _require_text(body.get("evidence_ref"), "原始证据引用", max_length=4000)
    quality = str(body.get("data_quality") or "").strip()
    if quality not in {"high", "medium", "low"}:
        raise ValueError("手工数据质量必须选择 high / medium / low。")
    item = _snapshot_record(record, version, publish, source="manual", metrics=metrics, snapshot_at=str(body.get("snapshot_at")), evidence_ref=evidence_ref, quality=quality, availability="complete", missing_fields=[], raw_evidence={"kind": "manual_reference", "reference": evidence_ref})
    return {"ok": True, "snapshot": deepcopy(item)}


def create_wechat_performance_snapshot(body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"prediction_id", "prediction_version_id", "publish_event_id", "fakeid", "article_id", "snapshot_at"}, "微信后台实绩回收")
    record, version, publish = _require_active_publish(body)
    if record.get("target_form") != "wechat_article":
        raise ValueError("当前预测不是微信文章。")
    fakeid = _require_text(body.get("fakeid"), "fakeid", max_length=300)
    article_id = _require_text(body.get("article_id"), "article_id", max_length=300)
    creds = collector_runtime.wechat_credentials()
    own_fakeid = str(creds.get("fakeid") or "").strip()
    if not own_fakeid or own_fakeid != fakeid:
        raise ValueError("无法确认这是当前后台登录账号；拒绝把不确定身份写成实绩快照。")
    account_dir, article, _articles = get_wechat_article_record(fakeid, article_id)
    account_meta = read_json(account_dir / "account_metadata.json", {})
    if str(account_meta.get("identity_validated_fakeid") or "") != fakeid:
        raise ValueError("公众号身份尚未通过准确校验；拒绝写入 snapshot。")
    if str(publish.get("external_content_id") or "") != article_id:
        raise ValueError("发布登记的 external content id 与微信文章身份不一致；不做模糊匹配。")
    metrics_raw = article.get("metrics")
    if not isinstance(metrics_raw, dict) or not str(metrics_raw.get("source") or "").startswith("mp_backend"):
        raise ValueError("没有可验证的微信后台指标。请先刷新表现，或改用手工录入。")
    mapped = wechat_metric_actuals(metrics_raw)
    fields = [field["id"] for field in get_profile("wechat_article")["retro_fields"]]
    metrics = {field_id: mapped.get(field_id) for field_id in fields}
    missing = [field_id for field_id, value in metrics.items() if value is None]
    available = {field_id: _validate_metric_value(field_id, value) for field_id, value in metrics.items() if value is not None}
    if "views" not in available:
        raise ValueError("微信后台快照缺少准确阅读指标，拒绝保存不可用 snapshot。")
    item = _snapshot_record(record, version, publish, source="wechat_backend", metrics={**metrics, **available}, snapshot_at=str(body.get("snapshot_at") or metrics_raw.get("fetched_at") or now_iso()), evidence_ref=f"wechat_account:{fakeid}/article:{article_id}", quality="high" if not missing else "medium", availability="complete" if not missing else "partial", missing_fields=missing, raw_evidence={"fakeid": fakeid, "article_id": article_id, "metric_source": metrics_raw.get("source"), "fetched_at": metrics_raw.get("fetched_at")})
    return {"ok": True, "snapshot": deepcopy(item)}


def create_douyin_performance_snapshot(body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"prediction_id", "prediction_version_id", "publish_event_id", "sec_user_id", "aweme_id", "snapshot_at"}, "抖音采集实绩回收")
    record, version, publish = _require_active_publish(body)
    if record.get("target_form") != "douyin_speech":
        raise ValueError("当前预测不是抖音口播。")
    sec_user_id = _require_text(body.get("sec_user_id"), "sec_user_id", max_length=300)
    aweme_id = _require_text(body.get("aweme_id"), "aweme_id", max_length=100)
    if str(publish.get("external_content_id") or "") != aweme_id:
        raise ValueError("发布登记的 external content id 与抖音作品身份不一致；不做模糊匹配。")
    _author_dir, post = get_post_record(sec_user_id, aweme_id)
    stats = post.get("statistics") or {}
    raw_map = {"views": stats.get("play_count"), "likes": stats.get("digg_count"), "comments": stats.get("comment_count"), "collects": stats.get("collect_count"), "shares": stats.get("share_count"), "completion_rate": stats.get("completion_rate")}
    fields = [field["id"] for field in get_profile("douyin_speech")["retro_fields"]]
    metrics = {field_id: raw_map.get(field_id) for field_id in fields}
    missing = [field_id for field_id, value in metrics.items() if value is None]
    available = {field_id: _validate_metric_value(field_id, value) for field_id, value in metrics.items() if value is not None}
    if "views" not in available:
        raise ValueError("本地抖音 collector 没有播放指标，不能伪装成自动回收完成。请使用手工录入。")
    item = _snapshot_record(record, version, publish, source="douyin", metrics={**metrics, **available}, snapshot_at=str(body.get("snapshot_at") or now_iso()), evidence_ref=f"douyin_author:{sec_user_id}/aweme:{aweme_id}", quality="medium" if missing else "high", availability="partial" if missing else "complete", missing_fields=missing, raw_evidence={"sec_user_id": sec_user_id, "aweme_id": aweme_id, "collector": "local_posts_index"})
    return {"ok": True, "snapshot": deepcopy(item)}


def _snapshots_for_publish(publish_event_id: str) -> list[dict[str, Any]]:
    items = [item for item in _read_events(PERFORMANCE_SNAPSHOTS_DIR, PERFORMANCE_SNAPSHOT_SCHEMA) if item.get("publish_event_id") == publish_event_id]
    items.sort(key=lambda item: str(item.get("snapshot_at") or ""))
    return items


def _validate_snapshot_selection(publish: dict[str, Any], snapshot_ids: Any) -> list[dict[str, Any]]:
    if not isinstance(snapshot_ids, list) or not snapshot_ids:
        raise ValueError("复盘至少选择一个 PerformanceSnapshot。")
    if len(set(str(item) for item in snapshot_ids)) != len(snapshot_ids):
        raise ValueError("PerformanceSnapshot 不能重复选择。")
    available = {item["id"]: item for item in _snapshots_for_publish(publish["id"])}
    selected: list[dict[str, Any]] = []
    for snapshot_id in snapshot_ids:
        item = available.get(str(snapshot_id))
        if not item:
            raise ValueError("复盘选择了不存在或不属于本次发布的 snapshot。")
        selected.append(item)
    selected.sort(key=lambda item: str(item.get("snapshot_at") or ""))
    return selected


def _validate_snapshot_basis(publish: dict[str, Any], snapshots: list[dict[str, Any]], basis: Any) -> str:
    basis_text = str(basis or "").strip()
    if basis_text not in {"latest_available", "latest_at_or_after_due", "selected_by_user"}:
        raise ValueError("snapshot_basis 无效。")
    if basis_text == "selected_by_user":
        return basis_text
    available = _snapshots_for_publish(publish["id"])
    if basis_text == "latest_at_or_after_due":
        due = _parse_event_time(publish["due_at"], "due_at")
        available = [item for item in available if _parse_event_time(item.get("snapshot_at"), "snapshot_at") >= due]
        if not available:
            raise ValueError("尚无到期后的 PerformanceSnapshot，不能使用“到期后最新”依据。")
    expected = available[-1] if available else None
    if not expected or snapshots[-1]["id"] != expected["id"]:
        label = "到期后最新" if basis_text == "latest_at_or_after_due" else "最新可用"
        raise ValueError(f"snapshot 选择与“{label}”依据不一致。")
    return basis_text


def _validate_reviewed_retro(value: Any, target_form: str) -> dict[str, Any]:
    data = _exact_object(value, {"actual_bucket", "outcome", "verified", "disproved", "key_deviations", "audience_reception", "new_observations", "review_notes"}, "复盘 review")
    bucket = str(data.get("actual_bucket") or "").strip()
    if bucket not in get_profile(target_form)["bucket_labels"]:
        raise ValueError("实际表现档位不属于当前 profile。")
    return {
        "actual_bucket": bucket,
        "outcome": _require_text(data.get("outcome"), "实际结果", max_length=2000),
        "verified": _require_text(data.get("verified"), "被验证的预测", max_length=8000),
        "disproved": _require_text(data.get("disproved"), "被推翻的预测", max_length=8000),
        "key_deviations": _require_text(data.get("key_deviations"), "关键偏差", max_length=8000),
        "audience_reception": _require_text(data.get("audience_reception"), "受众接收点", max_length=12000),
        "new_observations": _require_text(data.get("new_observations"), "新观察", max_length=12000),
        "review_notes": _require_text(data.get("review_notes"), "用户 review", max_length=4000),
    }


async def ai_retro_draft(body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"prediction_id", "prediction_version_id", "publish_event_id", "snapshot_ids", "snapshot_basis", "top_comments", "audience_notes", "llm"}, "AI 复盘草稿请求")
    record, version, publish = _require_active_publish(body)
    snapshots = _validate_snapshot_selection(publish, body.get("snapshot_ids"))
    basis = _validate_snapshot_basis(publish, snapshots, body.get("snapshot_basis"))
    top_comments = str(body.get("top_comments") or "").strip()
    audience_notes = str(body.get("audience_notes") or "").strip()
    result = await call_llm_json(
        "你是内容发布后复盘助手。只对照不可变预测和提供的实绩，直接指出被验证与被推翻之处。不要修改、重写或合理化原预测。新观察只能作为未来 rubric bump 的候选，不得宣称已修改 rubric。输出严格 JSON。",
        {
            "task": "post_publish_retro_draft",
            "immutable_prediction": {
                "id": version["id"],
                "scores": version.get("score_evidence"),
                "bucket": version.get("bucket"),
                "probabilities": version.get("probabilities"),
                "reason": version.get("reason"),
                "anchors": version.get("anchors"),
                "counterfactuals": version.get("counterfactuals"),
                "hypothesis": version.get("hypothesis"),
            },
            "performance_snapshots": snapshots,
            "snapshot_basis": basis,
            "top_comments": top_comments,
            "audience_notes": audience_notes,
            "bucket_labels": get_profile(record["target_form"])["bucket_labels"],
            "required_json_schema": {
                "type": "object",
                "required": ["actual_bucket", "outcome", "verified", "disproved", "key_deviations", "audience_reception", "new_observations", "review_notes"],
                "additionalProperties": False,
                "properties": {key: {"type": "string"} for key in ["actual_bucket", "outcome", "verified", "disproved", "key_deviations", "audience_reception", "new_observations", "review_notes"]},
            },
        },
        max_tokens=2600, llm_selection=body.get("llm"),
    )
    clean = _validate_reviewed_retro({key: result.get(key) for key in ("actual_bucket", "outcome", "verified", "disproved", "key_deviations", "audience_reception", "new_observations", "review_notes")}, record["target_form"])
    draft_id = _new_event_id("rd")
    created_at = now_iso()
    draft = {"schema_version": RETRO_DRAFT_SCHEMA, "id": draft_id, "prediction_id": record["id"], "prediction_version_id": version["id"], "publish_event_id": publish["id"], "snapshot_ids": [item["id"] for item in snapshots], "snapshot_basis": basis, "ai_raw": clean, "model": result.get("_llm") or {}, "created_at": created_at, "consumed_at": None}
    _lifecycle_storage(RETRO_DRAFTS_DIR).write_json(_event_path(RETRO_DRAFTS_DIR, draft_id, "rd"), draft)
    return {"ok": True, "draft_id": draft_id, "draft": clean, "model": draft["model"]}


def _retro_eligibility(record: dict[str, Any], version: dict[str, Any], snapshots: list[dict[str, Any]], early: bool) -> dict[str, Any]:
    primary = snapshots[-1]
    reasons: list[str] = []
    if record.get("voided_at"):
        reasons.append("prediction_voided")
    if not str(version.get("blind_status") or "").startswith("confirmed_"):
        reasons.append("not_genuinely_blind")
    if version.get("reconstructed") or str(version.get("prediction_basis") or "").startswith("reconstructed"):
        reasons.append("reconstructed")
    if primary.get("data_quality") not in {"high", "medium"} or primary.get("metrics", {}).get("views") is None:
        reasons.append("data_quality_below_threshold")
    eligible = not reasons
    weight = 0.0 if not eligible else (0.5 if early else 1.0) * (0.8 if primary.get("data_quality") == "medium" else 1.0)
    return {"calibration_eligible": eligible, "weight": round(weight, 2), "reasons": reasons, "early_retro": early, "primary_snapshot_id": primary["id"], "primary_snapshot_quality": primary.get("data_quality")}


def _write_observations(retro: dict[str, Any]) -> list[dict[str, Any]]:
    text_value = str((retro.get("reviewed_retro") or {}).get("new_observations") or "").strip()
    if not text_value:
        return []
    observation_id = _new_event_id("obs", f"{retro['id']}|{text_value}")
    item = {"schema_version": OBSERVATION_SCHEMA, "id": observation_id, "retro_id": retro["id"], "prediction_id": retro["prediction_id"], "prediction_version_id": retro["prediction_version_id"], "target_form": retro["target_form"], "text": text_value, "status": "candidate", "eligible_for_future_bump": bool(retro["eligibility"]["calibration_eligible"]), "blind_scorer_visible": False, "created_at": retro["created_at"], "immutable": True}
    _lifecycle_storage(RETRO_OBSERVATIONS_DIR).write_json(_event_path(RETRO_OBSERVATIONS_DIR, observation_id, "obs"), item)
    return [item]


def save_retro(body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"prediction_id", "prediction_version_id", "publish_event_id", "snapshot_ids", "snapshot_basis", "draft_id", "top_comments", "audience_notes", "early_retro_confirmed", "user_review_confirmed", "reviewed_retro", "supersedes_retro_id", "correction_reason"}, "保存复盘请求")
    if body.get("user_review_confirmed") is not True:
        raise ValueError("复盘草稿必须经过用户 review 才能保存。")
    record, version, publish = _require_active_publish(body)
    snapshots = _validate_snapshot_selection(publish, body.get("snapshot_ids"))
    now_value = datetime.now(timezone.utc)
    due = _parse_event_time(publish["due_at"], "due_at")
    early = now_value < due
    if early and body.get("early_retro_confirmed") is not True:
        raise api_error("EARLY_RETRO_CONFIRMATION_REQUIRED", "T+N 尚未到期。坚持提前复盘必须再次确认，并将样本标为 early_retro。", {"due_at": publish["due_at"]}, 409)
    basis = _validate_snapshot_basis(publish, snapshots, body.get("snapshot_basis"))
    reviewed = _validate_reviewed_retro(body.get("reviewed_retro"), record["target_form"])
    prior = _retros_for_publish(publish["id"])
    active_prior = _active_append_only_events([{**item, "supersedes_event_id": item.get("supersedes_retro_id")} for item in prior])
    supersedes = str(body.get("supersedes_retro_id") or "").strip() or None
    reason = str(body.get("correction_reason") or "").strip() or None
    if active_prior and not supersedes:
        raise api_error("RETRO_CONFLICT", "本次发布已有复盘。补充或纠错必须追加 superseding retro 并填写原因。", {"active_retro_id": active_prior[-1]["id"]}, 409)
    if supersedes:
        if not active_prior or active_prior[-1]["id"] != supersedes:
            raise api_error("SUPERSEDE_TARGET_CONFLICT", "只能 supersede 当前有效 retro。", {"active_retro_id": active_prior[-1]["id"] if active_prior else None}, 409)
        reason = _require_text(reason, "复盘纠错原因", max_length=1000)
    draft_id = str(body.get("draft_id") or "").strip() or None
    draft = None
    if draft_id:
        draft = _lifecycle_storage(RETRO_DRAFTS_DIR).read_json(_event_path(RETRO_DRAFTS_DIR, draft_id, "rd"), None)
        if not isinstance(draft, dict) or draft.get("consumed_at"):
            raise ValueError("AI 复盘草稿不存在或已经消费。")
        if draft.get("prediction_version_id") != version["id"] or draft.get("snapshot_ids") != [item["id"] for item in snapshots]:
            raise ValueError("AI 复盘草稿与当前预测版本或 snapshot 选择不一致。")
    created_at = now_iso()
    retro_id = _new_event_id("retro")
    eligibility = _retro_eligibility(record, version, snapshots, early)
    retro = {"schema_version": RETRO_SCHEMA, "id": retro_id, "prediction_id": record["id"], "prediction_version_id": version["id"], "publish_event_id": publish["id"], "target_form": record["target_form"], "snapshot_ids": [item["id"] for item in snapshots], "snapshot_basis": basis, "primary_snapshot_id": snapshots[-1]["id"], "prediction_comparison": {"score_evidence": deepcopy(version.get("score_evidence")), "bucket": version.get("bucket"), "probabilities": deepcopy(version.get("probabilities")), "reason": version.get("reason"), "anchors": version.get("anchors"), "counterfactuals": version.get("counterfactuals"), "hypothesis": version.get("hypothesis")}, "top_comments": str(body.get("top_comments") or "").strip(), "audience_notes": str(body.get("audience_notes") or "").strip(), "reviewed_retro": reviewed, "draft_id": draft_id, "model_review": deepcopy((draft or {}).get("model") or {}), "eligibility": eligibility, "early_retro": early, "supersedes_retro_id": supersedes, "correction_reason": reason, "created_at": created_at, "audit": {"actor": "local_user", "events": [{"event": "retro_user_reviewed", "at": created_at}, {"event": "retro_saved", "at": created_at}]}, "immutable": True}
    _lifecycle_storage(RETROS_DIR).write_json(_event_path(RETROS_DIR, retro_id, "retro"), retro)
    observations = _write_observations(retro)
    if draft:
        draft["consumed_at"] = created_at
        draft["retro_id"] = retro_id
        _lifecycle_storage(RETRO_DRAFTS_DIR).write_json(_event_path(RETRO_DRAFTS_DIR, draft_id, "rd"), draft)
    state = read_json(CHEAT_STATE_PATH, {})
    pst = profile_state(state, record["target_form"])
    if eligibility["calibration_eligible"] and not any(item.get("eligibility", {}).get("calibration_eligible") for item in prior):
        pst["calibration_samples"] = int(pst.get("calibration_samples") or 0) + 1
        pst["calibration_weight_total"] = round(float(pst.get("calibration_weight_total") or 0) + eligibility["weight"], 2)
    pst["last_retro_at"] = created_at
    CHEAT_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "retro": deepcopy(retro), "observations": observations}


def lifecycle_dashboard(filters: dict[str, str] | None = None) -> dict[str, Any]:
    filters = filters or {}
    target_filter = str(filters.get("target_form") or "").strip()
    if target_filter:
        target_filter = canonical_target_form(target_filter)
    predictions_result = list_formal_predictions({"target_form": target_filter, "include_voided": "true"})
    predictions = predictions_result["predictions"]
    production_events = _read_events(PRODUCTION_EVENTS_DIR, PRODUCTION_EVENT_SCHEMA)
    publish_events = [_public_publish_event(item) for item in _read_events(PUBLISH_EVENTS_DIR, PUBLISH_EVENT_SCHEMA)]
    snapshots = _read_events(PERFORMANCE_SNAPSHOTS_DIR, PERFORMANCE_SNAPSHOT_SCHEMA)
    retros = _read_events(RETROS_DIR, RETRO_SCHEMA)
    observations = _read_events(RETRO_OBSERVATIONS_DIR, OBSERVATION_SCHEMA)
    if target_filter:
        production_events = [item for item in production_events if item.get("target_form") == target_filter]
        publish_events = [item for item in publish_events if item.get("target_form") == target_filter]
        snapshots = [item for item in snapshots if item.get("target_form") == target_filter]
        retros = [item for item in retros if item.get("target_form") == target_filter]
        observations = [item for item in observations if item.get("target_form") == target_filter]
    active_publish_ids = {item["id"] for item in _active_publish_events()}
    queue = [item for item in publish_events if item["id"] in active_publish_ids]
    queue.sort(key=lambda item: (item["status"] == "retrospected", str(item.get("due_at") or "")))
    status_counts = {status: sum(1 for item in queue if item["status"] == status) for status in ("waiting", "due", "overdue", "retrospected")}
    return {"ok": True, "truth_source": "publish_retro_json_append_only", "predictions": predictions, "production_events": production_events, "publish_events": publish_events, "performance_snapshots": snapshots, "retros": retros, "observations": observations, "queue": queue, "status_counts": status_counts, "profiles": {key: {"platform": value["platform"], "retro_window_days": int(value.get("retro_window_days") or 3), "retro_fields": deepcopy(value["retro_fields"]), "bucket_labels": deepcopy(value["bucket_labels"])} for key, value in CONTENT_PROFILES.items()}, "legacy": {"markdown_truth": "read_only", "reconstructed_not_calibration": True, "count": len(predictions_result.get("legacy_markdown", {}).get("items") or [])}}
