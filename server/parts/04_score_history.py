# part 04_score_history.py
SCORE_RUN_SCHEMA_VERSION = "score-run.v1"
SCORE_RUN_SOURCE_KINDS = {"original", "revision"}
SCORE_RUN_MIN_INSIGHT_SAMPLES = 3


def _score_run_storage() -> CollectorStorage:
    return CollectorStorage(SCORE_RUNS_DIR)


def _score_run_path(run_id: str) -> Path:
    if not re.fullmatch(r"sr_[a-f0-9]{24}", str(run_id or "")):
        raise ValueError("评分记录 ID 无效。")
    return SCORE_RUNS_DIR / f"{run_id}.json"


def _score_run_effective_scores(run: dict[str, Any]) -> dict[str, int]:
    scores = {dim_id: int(item["score"]) for dim_id, item in run["ai_result"]["dimensions"].items()}
    for event in run.get("overrides") or []:
        scores[str(event["dimension_id"])] = int(event["score"])
    return scores


def _public_score_run(run: dict[str, Any], *, include_snapshot: bool = False) -> dict[str, Any]:
    result = deepcopy(run)
    if not include_snapshot:
        snapshot = result.pop("draft_snapshot", {})
        result["snapshot"] = {
            "title": str(snapshot.get("title") or ""),
            "char_count": len(str(snapshot.get("content") or "")),
        }
    effective_scores = _score_run_effective_scores(run)
    result["effective_scores"] = effective_scores
    result["effective_composite"] = composite_from_profile_scores(run["target_form"], effective_scores, run.get("rubric_version"))
    result["has_overrides"] = bool(run.get("overrides"))
    result["is_voided"] = bool(run.get("voided_at"))
    return result


def _validate_score_run_save(body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(
        body,
        {"preview_id", "draft_snapshot", "content_identity", "source", "score_result", "llm_profile_id"},
        "保存评分请求",
    )
    preview_id = str(body.get("preview_id") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", preview_id):
        raise ValueError("preview_id 无效。")

    snapshot = _exact_object(body.get("draft_snapshot"), {"title", "content"}, "draft_snapshot")
    title = str(snapshot.get("title") or "").strip()
    content = str(snapshot.get("content") or "").strip()
    if not content or len(content) > 60000:
        raise ValueError("评分快照正文必须为 1 到 60000 字。")

    identity = _exact_object(body.get("content_identity"), {"content_id", "script_path"}, "content_identity")
    source = _exact_object(body.get("source"), {"kind", "parent_run_id"}, "source")
    source_kind = str(source.get("kind") or "")
    if source_kind not in SCORE_RUN_SOURCE_KINDS:
        raise ValueError("source.kind 必须是 original 或 revision。")
    parent_run_id = str(source.get("parent_run_id") or "").strip() or None
    if parent_run_id:
        _score_run_path(parent_run_id)

    score_result = _exact_object(
        body.get("score_result"),
        {"target_form", "rubric_version", "draft_hash", "dimensions", "composite", "summary", "revision_notes", "llm"},
        "score_result",
    )
    target_form = canonical_target_form(score_result.get("target_form"))
    rubric_version = str(score_result.get("rubric_version") or "").strip()
    validated = _validate_blind_score_result(target_form, {
        "dimensions": score_result.get("dimensions"),
        "summary": score_result.get("summary"),
        "revision_notes": score_result.get("revision_notes"),
    }, rubric_version)
    scores = {dim_id: item["score"] for dim_id, item in validated["dimensions"].items()}
    composite = composite_from_profile_scores(target_form, scores, rubric_version)
    supplied_composite = score_result.get("composite")
    if not isinstance(supplied_composite, (int, float)) or abs(float(supplied_composite) - composite) > 0.001:
        raise ValueError("score_result.composite 与后端公式不一致。")
    draft_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()[:12]
    if str(score_result.get("draft_hash") or "") != draft_hash:
        raise ValueError("score_result.draft_hash 与稿件快照不一致。")

    script_path = str(identity.get("script_path") or "").strip() or None
    requested_content_id = str(identity.get("content_id") or "").strip()
    identity_seed = f"client:{requested_content_id}" if requested_content_id else f"script:{script_path.casefold()}"
    if not script_path and not requested_content_id:
        raise ValueError("粘贴稿保存评分时必须提供稳定 content_id。")
    content_id = "ct_" + hashlib.sha256(identity_seed.encode("utf-8")).hexdigest()[:20]

    llm = score_result.get("llm") if isinstance(score_result.get("llm"), dict) else {}
    llm_profile_id = str(body.get("llm_profile_id") or "").strip()
    if not llm_profile_id:
        raise ValueError("llm_profile_id 不能为空。")
    provider_url = str(llm.get("base_url") or "")
    provider = urlparse(provider_url).hostname or "unknown"
    if not rubric_version:
        raise ValueError("rubric_version 不能为空。")

    request_digest = hashlib.sha256(json.dumps({
        "draft_snapshot": {"title": title, "content": content},
        "content_id": content_id,
        "version_id": "dv_" + draft_hash,
        "source_kind": source_kind,
        "parent_run_id": parent_run_id,
        "target_form": target_form,
        "rubric_version": rubric_version,
        "dimensions": validated["dimensions"],
        "composite": composite,
        "model": {"profile_id": llm_profile_id, "model": str(llm.get("model") or "unknown")},
    }, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    return {
        "preview_id": preview_id,
        "draft_snapshot": {"title": title, "content": content},
        "content_id": content_id,
        "version_id": "dv_" + draft_hash,
        "script_path": script_path,
        "source_kind": source_kind,
        "parent_run_id": parent_run_id,
        "target_form": target_form,
        "rubric_version": rubric_version,
        "dimensions": validated["dimensions"],
        "composite": composite,
        "summary": validated["summary"],
        "revision_notes": validated["revision_notes"],
        "model": {
            "profile_id": llm_profile_id,
            "profile_name": str(llm.get("profile_name") or llm_profile_id),
            "model": str(llm.get("model") or "unknown"),
            "provider": provider,
        },
        "request_digest": request_digest,
    }


def save_score_run(body: dict[str, Any]) -> dict[str, Any]:
    clean = _validate_score_run_save(body)
    run_id = "sr_" + hashlib.sha256(clean["preview_id"].encode("utf-8")).hexdigest()[:24]
    path = _score_run_path(run_id)
    storage = _score_run_storage()
    with _path_lock(path):
        existing = storage.read_json(path, None)
        if isinstance(existing, dict):
            if str((existing.get("audit") or {}).get("request_digest") or "") != clean["request_digest"]:
                raise ValueError("preview_id 已用于不同评分，拒绝覆盖已有记录。")
            return {"ok": True, "created": False, "run": _public_score_run(existing, include_snapshot=True)}
        created_at = now_iso()
        run = {
            "schema_version": SCORE_RUN_SCHEMA_VERSION,
            "id": run_id,
            "content_id": clean["content_id"],
            "version_id": clean["version_id"],
            "draft_snapshot": clean["draft_snapshot"],
            "content_form": clean["target_form"],
            "target_form": clean["target_form"],
            "rubric_version": clean["rubric_version"],
            "model": clean["model"],
            "source": {
                "kind": clean["source_kind"],
                "script_path": clean["script_path"],
                "parent_run_id": clean["parent_run_id"],
            },
            "ai_result": {
                "dimensions": clean["dimensions"],
                "composite": clean["composite"],
                "summary": clean["summary"],
                "revision_notes": clean["revision_notes"],
            },
            "overrides": [],
            "voided_at": None,
            "void_reason": None,
            "prediction_link": None,
            "audit": {
                "preview_id": clean["preview_id"],
                "request_digest": clean["request_digest"],
                "created_at": created_at,
                "updated_at": created_at,
                "events": [{"event": "score_saved", "at": created_at}],
            },
        }
        storage.write_json(path, run)
    return {"ok": True, "created": True, "run": _public_score_run(run, include_snapshot=True)}


def get_score_run(run_id: str) -> dict[str, Any]:
    run = _score_run_storage().read_json(_score_run_path(run_id), None)
    if not isinstance(run, dict):
        raise FileNotFoundError("评分记录不存在。")
    return _public_score_run(run, include_snapshot=True)


def _all_score_runs() -> list[dict[str, Any]]:
    if not SCORE_RUNS_DIR.exists():
        return []
    storage = _score_run_storage()
    runs: list[dict[str, Any]] = []
    for path in SCORE_RUNS_DIR.glob("sr_*.json"):
        item = storage.read_json(path, None)
        if isinstance(item, dict) and item.get("schema_version") == SCORE_RUN_SCHEMA_VERSION:
            runs.append(item)
    return sorted(runs, key=lambda item: str((item.get("audit") or {}).get("created_at") or ""), reverse=True)


def list_score_runs(filters: dict[str, str] | None = None) -> dict[str, Any]:
    filters = filters or {}
    runs = _all_score_runs()
    for key in ("content_form", "content_id", "version_id", "rubric_version"):
        value = str(filters.get(key) or "").strip()
        if value:
            runs = [run for run in runs if str(run.get(key) or "") == value]
    model = str(filters.get("model") or "").strip()
    if model:
        runs = [run for run in runs if model in {str((run.get("model") or {}).get("model") or ""), str((run.get("model") or {}).get("profile_id") or "")}]
    if str(filters.get("include_voided") or "").lower() not in {"1", "true", "yes"}:
        runs = [run for run in runs if not run.get("voided_at")]
    return {"runs": [_public_score_run(run) for run in runs], "count": len(runs)}


def append_score_override(run_id: str, body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"dimension_id", "score", "reason"}, "评分纠偏请求")
    path = _score_run_path(run_id)
    storage = _score_run_storage()
    with _path_lock(path):
        run = storage.read_json(path, None)
        if not isinstance(run, dict):
            raise FileNotFoundError("评分记录不存在。")
        if run.get("voided_at"):
            raise ValueError("已作废评分不能继续纠偏。")
        dimension_id = str(body.get("dimension_id") or "").strip()
        dimensions = run["ai_result"]["dimensions"]
        if dimension_id not in dimensions:
            raise ValueError("纠偏维度不存在。")
        score = body.get("score")
        config = profile_dimensions(run["target_form"], run.get("rubric_version"))[dimension_id]
        if type(score) is not int or score < int(config["min"]) or score > int(config["max"]):
            raise ValueError("纠偏分数必须是 0 到 5 的整数。")
        at = now_iso()
        event = {
            "id": "ov_" + uuid.uuid4().hex[:20],
            "dimension_id": dimension_id,
            "score": score,
            "reason": str(body.get("reason") or "").strip() or None,
            "created_at": at,
        }
        run.setdefault("overrides", []).append(event)
        run["audit"]["updated_at"] = at
        run["audit"].setdefault("events", []).append({"event": "dimension_overridden", "at": at, "override_id": event["id"]})
        storage.write_json(path, run)
    return {"ok": True, "run": _public_score_run(run, include_snapshot=True)}


def void_score_run(run_id: str, body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"confirm", "reason"}, "作废评分请求")
    if body.get("confirm") is not True:
        raise ValueError("作废评分前必须明确确认。")
    path = _score_run_path(run_id)
    storage = _score_run_storage()
    with _path_lock(path):
        run = storage.read_json(path, None)
        if not isinstance(run, dict):
            raise FileNotFoundError("评分记录不存在。")
        if run.get("prediction_link"):
            raise ValueError("已进入预测闭环的评分记录不能在这里作废。")
        if not run.get("voided_at"):
            at = now_iso()
            run["voided_at"] = at
            run["void_reason"] = str(body.get("reason") or "用户主动作废").strip()
            run["audit"]["updated_at"] = at
            run["audit"].setdefault("events", []).append({"event": "score_voided", "at": at})
            storage.write_json(path, run)
    return {"ok": True, "run": _public_score_run(run, include_snapshot=True)}


def score_run_insights(content_form: str | None = None) -> dict[str, Any]:
    target = canonical_target_form(content_form) if content_form else None
    runs = [run for run in _all_score_runs() if not run.get("voided_at") and (not target or run.get("content_form") == target)]
    sample_count = len(runs)
    enough = sample_count >= SCORE_RUN_MIN_INSIGHT_SAMPLES
    dimension_stats: dict[str, dict[str, Any]] = {}
    weak_counts: dict[str, int] = {}
    correction_counts: dict[str, int] = {}
    for run in runs:
        effective = _score_run_effective_scores(run)
        configs = profile_dimensions(run["target_form"], run.get("rubric_version"))
        for dim_id, score in effective.items():
            key = f"{run['target_form']}:{dim_id}"
            stat = dimension_stats.setdefault(key, {"dimension_id": dim_id, "content_form": run["target_form"], "label": configs[dim_id]["label"], "total": 0, "count": 0})
            stat["total"] += score
            stat["count"] += 1
            if score <= int(configs[dim_id]["weakness_threshold"]):
                weak_counts[key] = weak_counts.get(key, 0) + 1
        for override in run.get("overrides") or []:
            key = f"{run['target_form']}:{override['dimension_id']}"
            correction_counts[key] = correction_counts.get(key, 0) + 1

    averages = sorted(({
        "dimension_id": stat["dimension_id"], "content_form": stat["content_form"], "label": stat["label"],
        "average": round(stat["total"] / stat["count"], 2), "sample_count": stat["count"],
    } for stat in dimension_stats.values()), key=lambda item: item["average"])
    weaknesses = sorted(({
        "dimension_id": dimension_stats[key]["dimension_id"], "content_form": dimension_stats[key]["content_form"],
        "label": dimension_stats[key]["label"], "count": count,
    } for key, count in weak_counts.items()), key=lambda item: (-item["count"], item["label"]))
    corrections = sorted(({
        "dimension_id": dimension_stats[key]["dimension_id"], "content_form": dimension_stats[key]["content_form"],
        "label": dimension_stats[key]["label"], "count": count,
    } for key, count in correction_counts.items() if key in dimension_stats), key=lambda item: (-item["count"], item["label"]))

    divergence: list[dict[str, Any]] = []
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for run in runs:
        grouped.setdefault((run["content_id"], run["version_id"], run["rubric_version"]), []).append(run)
    for (content_id, version_id, rubric_version), group in grouped.items():
        by_model = {str(run["model"]["model"]): run for run in group}
        if len(by_model) < 2:
            continue
        originals = [float(run["ai_result"]["composite"]) for run in by_model.values()]
        max_dim_gap = max(
            max(int(run["ai_result"]["dimensions"][dim]["score"]) for run in by_model.values()) - min(int(run["ai_result"]["dimensions"][dim]["score"]) for run in by_model.values())
            for dim in next(iter(by_model.values()))["ai_result"]["dimensions"]
        )
        composite_gap = round(max(originals) - min(originals), 2)
        if composite_gap >= 1 or max_dim_gap >= 2:
            divergence.append({"content_id": content_id, "version_id": version_id, "rubric_version": rubric_version, "models": sorted(by_model), "composite_gap": composite_gap, "max_dimension_gap": max_dim_gap})

    status = "ready" if enough else "sample_insufficient"
    return {
        "sample_count": sample_count,
        "minimum_samples": SCORE_RUN_MIN_INSIGHT_SAMPLES,
        "weaknesses": {"status": status, "items": weaknesses if enough else []},
        "averages": {"status": status, "items": averages if enough else []},
        "corrections": {"status": status, "items": corrections if enough else []},
        "model_divergence": {"status": "ready" if divergence else "sample_insufficient", "items": divergence},
        "scope": "saved_active_score_runs_only",
    }
