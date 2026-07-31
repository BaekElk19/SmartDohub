# part 04zzz_rubric_evolution.py
RUBRIC_DEFINITION_SCHEMA = "rubric-definition.v1"
BUMP_PROPOSAL_SCHEMA = "bump-proposal.v1"
RESCORE_JOB_SCHEMA = "rescore-job.v1"
RESCORE_RESULT_SCHEMA = "rescore-result.v1"
RANK_VALIDATION_SCHEMA = "rank-validation.v1"
CROSS_MODEL_AUDIT_SCHEMA = "cross-model-audit.v1"
RUBRIC_ACTIVATION_SCHEMA = "rubric-version-activation.v1"
RUBRIC_MEMO_SCHEMA = "rubric-memo.v1"
RUBRIC_OBSERVATION_DISPOSITION_SCHEMA = "rubric-observation-disposition.v1"
RANK_THRESHOLD = 0.8
RANK_DELTA_TOLERANCE = 1.0
MAX_RESCORE_ATTEMPTS = 3
CHANNEL_B_PAYLOAD_KEYS = {
    "task", "draft_snapshot", "content_form", "target_form",
    "candidate_rubric_definition", "required_json_schema", "model_selection",
}
_EVOLUTION_WORKERS: dict[str, threading.Thread] = {}
_EVOLUTION_WORKERS_LOCK = threading.Lock()


def _evolution_storage(root: Path = RUBRIC_EVOLUTION_DIR) -> CollectorStorage:
    return CollectorStorage(root)


def _evolution_id(prefix: str, seed: str | None = None) -> str:
    material = seed or f"{now_iso()}|{uuid.uuid4().hex}"
    return f"{prefix}_" + hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]


def _checked_id(value: Any, prefix: str, label: str) -> str:
    text = str(value or "")
    if not re.fullmatch(rf"{re.escape(prefix)}_[a-f0-9]{{24}}", text):
        raise ValueError(f"{label} ID 无效。")
    return text


def _proposal_path(proposal_id: str) -> Path:
    return BUMP_PROPOSALS_DIR / f"{_checked_id(proposal_id, 'bp', 'proposal')}.json"


def _candidate_path(proposal_id: str, revision: int) -> Path:
    return CANDIDATE_RUBRICS_DIR / proposal_id / f"revision-{int(revision)}.json"


def _job_path(job_id: str) -> Path:
    return RESCORE_JOBS_DIR / f"{_checked_id(job_id, 'rj', 'rescore job')}.json"


def _result_path(job_id: str, sample_key: str) -> Path:
    if not re.fullmatch(r"rs_[a-f0-9]{24}", sample_key):
        raise ValueError("rescore sample key 无效。")
    return RESCORE_RESULTS_DIR / job_id / f"{sample_key}.json"


def _validation_path(validation_id: str) -> Path:
    return RANK_VALIDATIONS_DIR / f"{_checked_id(validation_id, 'rv', 'validation')}.json"


def _audit_path(audit_id: str) -> Path:
    return CROSS_MODEL_AUDITS_DIR / f"{_checked_id(audit_id, 'ca', 'audit')}.json"


def _load_required(path: Path, label: str) -> dict[str, Any]:
    item = _evolution_storage(path.parent).read_json(path, None)
    if not isinstance(item, dict):
        raise FileNotFoundError(f"{label}不存在。")
    return item


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _definition_hash(value: dict[str, Any]) -> str:
    clean = {key: value[key] for key in ("profile", "guidance", "dimensions", "formula", "buckets") if key in value}
    return hashlib.sha256(_canonical_json(clean).encode("utf-8")).hexdigest()


def _next_formal_version(current: str) -> str:
    match = re.fullmatch(r"v(\d+)", str(current or "v0"))
    return f"v{int(match.group(1)) + 1}" if match else f"v1"


def _legacy_definition(target_form: str, rubric_version: str) -> dict[str, Any]:
    dimensions = {}
    for dim_id, config in get_profile(target_form)["dimensions"].items():
        dimensions[dim_id] = {
            "id": dim_id,
            "label": str(config["label"]),
            "description": str(config["description"]),
            "min": int(config["min"]),
            "max": int(config["max"]),
            "weakness_threshold": int(config["weakness_threshold"]),
            "weight": 1.0,
        }
    guidance = re.sub(rf"(?m)^##\s+{re.escape(rubric_version)}\s*$", "", profile_rubric_text(target_form, rubric_version)).strip()
    item = {
        "schema_version": RUBRIC_DEFINITION_SCHEMA,
        "profile": target_form,
        "rubric_version": rubric_version,
        "base_version": None,
        "guidance": guidance,
        "dimensions": dimensions,
        "formula": {"type": "weighted_mean_scaled", "scale": 2.0},
        "buckets": list(get_profile(target_form)["bucket_labels"]),
        "source": "legacy_markdown_read_only_migration",
        "created_at": now_iso(),
        "immutable": True,
    }
    item["rubric_hash"] = _definition_hash(item)
    return item


def _ensure_base_rubric(target_form: str, rubric_version: str) -> dict[str, Any]:
    existing = formal_rubric_version(target_form, rubric_version)
    if existing:
        return existing
    item = _legacy_definition(target_form, rubric_version)
    path = RUBRIC_VERSIONS_DIR / target_form / f"{rubric_version}.json"
    with _path_lock(path):
        current = _evolution_storage(RUBRIC_VERSIONS_DIR).read_json(path, None)
        if isinstance(current, dict):
            return current
        _evolution_storage(RUBRIC_VERSIONS_DIR).write_json(path, item)
    return item


def _known_sample_titles(target_form: str) -> list[str]:
    titles: list[str] = []
    for retro in _read_events(RETROS_DIR, RETRO_SCHEMA):
        if retro.get("target_form") != target_form:
            continue
        try:
            prediction = get_formal_prediction(str(retro.get("prediction_id") or ""))
        except Exception:
            continue
        for version in prediction.get("version_records") or []:
            if version.get("id") == retro.get("prediction_version_id"):
                title = str((version.get("draft_snapshot") or {}).get("title") or "").strip()
                if len(title) >= 2:
                    titles.append(title)
    return sorted(set(titles))


def _rubric_leaks(target_form: str, definition: dict[str, Any]) -> list[str]:
    text_fields = [str(definition.get("guidance") or "")]
    for dim in (definition.get("dimensions") or {}).values():
        text_fields.extend([str(dim.get("label") or ""), str(dim.get("description") or "")])
    text_fields.extend(str(item) for item in definition.get("buckets") or [])
    text = "\n".join(text_fields)
    hits: list[str] = []
    patterns = {
        "url": r"https?://|www\.",
        "posterior_metric": r"实绩|实际表现|actual[_ ]?(views|rank|metric)|(?:播放|阅读量|点赞|评论|转发)\s*[:=为]?\s*\d+|\b\d+(?:\.\d+)?\s*(?:万|w|k|m)\b",
        "retro_reference": r"RetroObservation|复盘记录|评论区|后台截图",
        "credential": r"api[_-]?key|authorization|bearer\s+|cookie=|session[_-]?id",
    }
    for label, pattern in patterns.items():
        if re.search(pattern, text, flags=re.IGNORECASE):
            hits.append(label)
    for title in _known_sample_titles(target_form):
        if title.casefold() in text.casefold():
            hits.append(f"sample_title:{title[:40]}")
    return sorted(set(hits))


def _normalize_candidate_definition(target_form: str, value: Any, base_version: str) -> dict[str, Any]:
    data = _exact_object(value, {"guidance", "dimensions", "formula", "buckets"}, "candidate rubric")
    guidance = _require_text(data.get("guidance"), "通用 rubric guidance", max_length=20000)
    if re.search(r"(?m)^##\s+v[^\s]+", guidance):
        raise ValueError("candidate guidance 不能嵌入版本段标题。")
    raw_dimensions = data.get("dimensions")
    if not isinstance(raw_dimensions, dict) or not 2 <= len(raw_dimensions) <= 16:
        raise ValueError("candidate rubric 必须包含 2 到 16 个维度。")
    dimensions: dict[str, Any] = {}
    for raw_id, raw_config in raw_dimensions.items():
        dim_id = str(raw_id or "").strip()
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,39}", dim_id):
            raise ValueError(f"维度 ID 无效：{dim_id}")
        config = _exact_object(raw_config, {"label", "description", "min", "max", "weakness_threshold", "weight"}, f"dimension {dim_id}")
        minimum, maximum = config.get("min"), config.get("max")
        threshold, weight = config.get("weakness_threshold"), config.get("weight")
        if type(minimum) is not int or type(maximum) is not int or minimum != 0 or maximum != 5:
            raise ValueError("当前评分 schema 固定为 0 到 5 整数。")
        if type(threshold) is not int or not minimum <= threshold <= maximum:
            raise ValueError(f"维度 {dim_id} weakness_threshold 无效。")
        if not isinstance(weight, (int, float)) or not math.isfinite(float(weight)) or not 0.05 <= float(weight) <= 10:
            raise ValueError(f"维度 {dim_id} weight 必须在 0.05 到 10。")
        dimensions[dim_id] = {
            "id": dim_id,
            "label": _require_text(config.get("label"), f"{dim_id} label", max_length=80),
            "description": _require_text(config.get("description"), f"{dim_id} description", max_length=1000),
            "min": minimum,
            "max": maximum,
            "weakness_threshold": threshold,
            "weight": round(float(weight), 4),
        }
    formula = _exact_object(data.get("formula"), {"type", "scale"}, "formula")
    if formula.get("type") != "weighted_mean_scaled":
        raise ValueError("当前只支持可审计的 weighted_mean_scaled 公式。")
    scale = formula.get("scale")
    if not isinstance(scale, (int, float)) or not math.isfinite(float(scale)) or not 0.1 <= float(scale) <= 10:
        raise ValueError("formula.scale 必须在 0.1 到 10。")
    buckets = data.get("buckets")
    if not isinstance(buckets, list) or [str(item) for item in buckets] != list(get_profile(target_form)["bucket_labels"]):
        raise ValueError("Phase 5 完整 bump 必须保留当前 profile bucket；bucket-only 重校不在本阶段实现。")
    candidate = {
        "schema_version": "candidate-rubric-definition.v1",
        "profile": target_form,
        "base_version": base_version,
        "guidance": guidance,
        "dimensions": dimensions,
        "formula": {"type": "weighted_mean_scaled", "scale": round(float(scale), 4)},
        "buckets": [str(item) for item in buckets],
    }
    leaks = _rubric_leaks(target_form, candidate)
    if leaks:
        raise api_error("RUBRIC_LEAK_GUARD", "候选干净 rubric 含后验或样本特征，拒绝保存。", {"hits": leaks}, 409)
    candidate["rubric_hash"] = _definition_hash(candidate)
    return candidate


def _active_retros(target_form: str) -> list[dict[str, Any]]:
    items = [item for item in _read_events(RETROS_DIR, RETRO_SCHEMA) if item.get("target_form") == target_form]
    superseded = {str(item.get("supersedes_retro_id")) for item in items if item.get("supersedes_retro_id")}
    active = [item for item in items if item.get("id") not in superseded]
    return sorted(active, key=lambda item: str(item.get("created_at") or ""))


def _calibration_pool(target_form: str) -> dict[str, Any]:
    snapshots = {item["id"]: item for item in _read_events(PERFORMANCE_SNAPSHOTS_DIR, PERFORMANCE_SNAPSHOT_SCHEMA)}
    eligible: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for retro in _active_retros(target_form):
        reasons: list[str] = []
        eligibility = retro.get("eligibility") or {}
        if not eligibility.get("calibration_eligible"):
            reasons.extend(str(item) for item in eligibility.get("reasons") or ["phase4_not_eligible"])
        snapshot = snapshots.get(str(retro.get("primary_snapshot_id") or ""))
        if not snapshot or snapshot.get("metrics", {}).get("views") is None:
            reasons.append("missing_primary_metric")
        elif snapshot.get("data_quality") not in {"high", "medium"}:
            reasons.append("data_quality_below_threshold")
        try:
            prediction = get_formal_prediction(str(retro.get("prediction_id") or ""))
            version = next((item for item in prediction.get("version_records") or [] if item.get("id") == retro.get("prediction_version_id")), None)
        except Exception:
            prediction, version = {}, None
        if not version:
            reasons.append("prediction_version_missing")
        else:
            if prediction.get("voided_at"):
                reasons.append("prediction_voided")
            if not str(version.get("blind_status") or "").startswith("confirmed_"):
                reasons.append("not_genuinely_blind")
            if version.get("reconstructed") or str(version.get("prediction_basis") or "").startswith("reconstructed"):
                reasons.append("reconstructed")
            if (version.get("score_evidence") or {}).get("effective_composite") is None:
                reasons.append("missing_old_composite")
        if reasons:
            excluded.append({"retro_id": retro.get("id"), "prediction_id": retro.get("prediction_id"), "reasons": sorted(set(reasons))})
            continue
        evidence = version.get("score_evidence") or {}
        content = str((version.get("draft_snapshot") or {}).get("content") or "")
        title = str((version.get("draft_snapshot") or {}).get("title") or "")
        sample_key = _evolution_id("rs", f"{retro['id']}|{version['id']}")
        eligible.append({
            "sample_key": sample_key,
            "retro_id": retro["id"],
            "prediction_id": prediction["id"],
            "prediction_version_id": version["id"],
            "title": title,
            "content_snapshot": {"title": title, "content": content, "hash": (version.get("draft_snapshot") or {}).get("hash") or hashlib.sha256(content.encode("utf-8")).hexdigest()[:12]},
            "old_rubric_version": evidence.get("rubric_version") or "unknown",
            "old_composite": float(evidence["effective_composite"]),
            "actual_metric": "views",
            "actual_value": float(snapshot["metrics"]["views"]),
            "actual_bucket": (retro.get("reviewed_retro") or {}).get("actual_bucket"),
            "weight": float(eligibility.get("weight") or 0),
            "early_retro": bool(eligibility.get("early_retro")),
            "data_quality": snapshot.get("data_quality"),
        })
    digest_source = [{key: item[key] for key in ("sample_key", "prediction_version_id", "weight", "actual_value")} for item in eligible]
    return {"eligible": eligible, "excluded": excluded, "digest": hashlib.sha256(_canonical_json(digest_source).encode("utf-8")).hexdigest()}


def _public_sample(item: dict[str, Any]) -> dict[str, Any]:
    return {key: deepcopy(item.get(key)) for key in ("sample_key", "retro_id", "prediction_id", "prediction_version_id", "title", "old_rubric_version", "old_composite", "actual_metric", "actual_value", "actual_bucket", "weight", "early_retro", "data_quality")}


def _proposal_with_evidence(proposal: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(proposal)
    candidate = _load_required(_candidate_path(proposal["id"], int(proposal["revision"])), "candidate rubric")
    result["candidate_definition"] = candidate
    job_id = proposal.get("active_rescore_job_id")
    if job_id:
        job = _reconcile_job_runtime(_load_required(_job_path(job_id), "rescore job"))
        result["rescore_job"] = job
        result["rescore_results"] = [_evolution_storage(RESCORE_RESULTS_DIR).read_json(path, {}) for path in sorted((RESCORE_RESULTS_DIR / job_id).glob("rs_*.json"))]
    if proposal.get("rank_validation_id"):
        result["rank_validation"] = _load_required(_validation_path(proposal["rank_validation_id"]), "rank validation")
    if proposal.get("cross_model_audit_id"):
        result["cross_model_audit"] = _load_required(_audit_path(proposal["cross_model_audit_id"]), "cross-model audit")
    return result


def _reconcile_job_runtime(job: dict[str, Any]) -> dict[str, Any]:
    if job.get("status") not in {"queued", "running"}:
        return job
    with _EVOLUTION_WORKERS_LOCK:
        worker = _EVOLUTION_WORKERS.get(job["id"])
        alive = bool(worker and worker.is_alive())
    if alive:
        return job
    job.update({"status": "paused_recoverable_failure", "error": "服务中断后未发现活动 worker；可从已完成样本之后续跑。", "updated_at": now_iso()})
    job.setdefault("audit", {}).setdefault("events", []).append({"event": "orphaned_worker_recovered_as_paused", "at": job["updated_at"]})
    _save_job(job)
    return job


def rubric_evolution_dashboard(target_form: Any) -> dict[str, Any]:
    target = canonical_target_form(target_form)
    state = read_json(CHEAT_STATE_PATH, {})
    current_version = profile_rubric_version(target, state)
    base = _ensure_base_rubric(target, current_version)
    pool = _calibration_pool(target)
    observations = [item for item in _read_events(RETRO_OBSERVATIONS_DIR, OBSERVATION_SCHEMA) if item.get("target_form") == target]
    dispositions = _read_events(RUBRIC_OBSERVATION_LIFECYCLE_DIR, RUBRIC_OBSERVATION_DISPOSITION_SCHEMA)
    current_disposition = {item.get("observation_id"): item for item in dispositions}
    proposals = []
    for path in sorted(BUMP_PROPOSALS_DIR.glob("bp_*.json"), reverse=True):
        item = _evolution_storage(BUMP_PROPOSALS_DIR).read_json(path, None)
        if isinstance(item, dict) and item.get("profile") == target:
            proposals.append(item)
    required = int(get_profile(target).get("bump_min_calibration_samples") or 10)
    return {
        "ok": True,
        "truth_source": "rubric_evolution_json_v1",
        "profile": target,
        "current_rubric": base,
        "readiness": {"required": required, "eligible": len(pool["eligible"]), "remaining": max(required - len(pool["eligible"]), 0), "ready": len(pool["eligible"]) >= required, "weight_total": round(sum(item["weight"] for item in pool["eligible"]), 2)},
        "eligible_samples": [_public_sample(item) for item in pool["eligible"]],
        "excluded_samples": pool["excluded"],
        "observations": [{**item, "workspace_status": (current_disposition.get(item.get("id")) or {}).get("disposition", item.get("status") or "candidate")} for item in observations],
        "proposals": proposals,
        "thresholds": {"rank_consistency": RANK_THRESHOLD, "spearman": RANK_THRESHOLD, "rank_delta_tolerance": RANK_DELTA_TOLERANCE, "editable": False},
        "compatibility": {"formal_versions": "single_mutable_truth", "legacy_markdown": "read_only_seed", "historical_bindings": "immutable"},
    }


def create_bump_proposal(body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"target_form", "observation_ids", "hypothesis", "candidate_definition", "created_by"}, "bump proposal")
    target = canonical_target_form(body.get("target_form"))
    observation_ids = body.get("observation_ids")
    if not isinstance(observation_ids, list) or not observation_ids:
        raise ValueError("必须显式选择至少一条 RetroObservation。")
    available = {item["id"]: item for item in _read_events(RETRO_OBSERVATIONS_DIR, OBSERVATION_SCHEMA) if item.get("target_form") == target}
    selected = []
    for observation_id in observation_ids:
        item = available.get(str(observation_id))
        if not item:
            raise ValueError("观察不存在或属于其他 profile。")
        if not item.get("eligible_for_future_bump"):
            raise ValueError("所选观察不来自合格 calibration 样本。")
        selected.append(item)
    state = read_json(CHEAT_STATE_PATH, {})
    base_version = profile_rubric_version(target, state)
    base = _ensure_base_rubric(target, base_version)
    candidate = _normalize_candidate_definition(target, body.get("candidate_definition"), base_version)
    proposal_id = _evolution_id("bp")
    candidate.update({"proposal_id": proposal_id, "revision": 1, "created_at": now_iso(), "immutable": True})
    _evolution_storage(CANDIDATE_RUBRICS_DIR).write_json(_candidate_path(proposal_id, 1), candidate)
    pool = _calibration_pool(target)
    required = int(get_profile(target).get("bump_min_calibration_samples") or 10)
    created_at = now_iso()
    proposal = {
        "schema_version": BUMP_PROPOSAL_SCHEMA,
        "id": proposal_id,
        "profile": target,
        "base_rubric_version": base_version,
        "base_rubric_hash": base["rubric_hash"],
        "candidate_rubric_hash": candidate["rubric_hash"],
        "revision": 1,
        "trigger_observation_ids": [item["id"] for item in selected],
        "hypothesis": _require_text(body.get("hypothesis"), "升级假设", max_length=8000),
        "status": "ready_to_rescore" if len(pool["eligible"]) >= required else "draft_insufficient_samples",
        "created_by": str(body.get("created_by") or "local_user")[:100],
        "created_at": created_at,
        "updated_at": created_at,
        "readiness_at_creation": {"required": required, "eligible": len(pool["eligible"]), "weight_total": round(sum(item["weight"] for item in pool["eligible"]), 2)},
        "active_rescore_job_id": None,
        "rank_validation_id": None,
        "cross_model_audit_id": None,
        "activation_id": None,
        "rejection_reason": None,
        "audit": {"events": [{"event": "proposal_created_by_user", "at": created_at}]},
    }
    _evolution_storage(BUMP_PROPOSALS_DIR).write_json(_proposal_path(proposal_id), proposal)
    return {"ok": True, "proposal": _proposal_with_evidence(proposal)}


def revise_bump_proposal(proposal_id: str, body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"candidate_definition", "hypothesis", "reason"}, "proposal revision")
    path = _proposal_path(proposal_id)
    with _path_lock(RUBRIC_EVOLUTION_DIR / ".activation.lock"), _path_lock(path):
        proposal = _load_required(path, "proposal")
        if proposal.get("status") == "activated":
            raise ValueError("已激活提案不能修订。")
        revision = int(proposal.get("revision") or 1) + 1
        candidate = _normalize_candidate_definition(proposal["profile"], body.get("candidate_definition"), proposal["base_rubric_version"])
        candidate.update({"proposal_id": proposal_id, "revision": revision, "created_at": now_iso(), "immutable": True, "supersedes_revision": revision - 1})
        _evolution_storage(CANDIDATE_RUBRICS_DIR).write_json(_candidate_path(proposal_id, revision), candidate)
        pool = _calibration_pool(proposal["profile"])
        required = int(get_profile(proposal["profile"]).get("bump_min_calibration_samples") or 10)
        invalidated = {"rescore_job_id": proposal.get("active_rescore_job_id"), "rank_validation_id": proposal.get("rank_validation_id"), "cross_model_audit_id": proposal.get("cross_model_audit_id")}
        if invalidated["rescore_job_id"]:
            old_job_path = _job_path(str(invalidated["rescore_job_id"]))
            with _path_lock(old_job_path):
                old_job = _load_required(old_job_path, "rescore job")
                if old_job.get("proposal_revision") == revision - 1 and old_job.get("status") not in {"completed", "stale", "cancelled"}:
                    old_job.update({"status": "stale", "cancel_requested": True, "error": "proposal 已修订，旧 revision 证据失效。", "updated_at": now_iso()})
                    _save_job(old_job)
        proposal.update({"revision": revision, "candidate_rubric_hash": candidate["rubric_hash"], "hypothesis": _require_text(body.get("hypothesis"), "升级假设", max_length=8000), "status": "ready_to_rescore" if len(pool["eligible"]) >= required else "draft_insufficient_samples", "active_rescore_job_id": None, "rank_validation_id": None, "cross_model_audit_id": None, "updated_at": now_iso()})
        proposal.setdefault("invalidated_evidence", []).append({"at": proposal["updated_at"], "reason": _require_text(body.get("reason"), "修订原因", max_length=1000), **invalidated})
        proposal["audit"]["events"].append({"event": "candidate_revised_full_rescore_required", "at": proposal["updated_at"], "revision": revision})
        _evolution_storage(BUMP_PROPOSALS_DIR).write_json(path, proposal)
    return {"ok": True, "proposal": _proposal_with_evidence(proposal)}


def _candidate_score_schema(candidate: dict[str, Any]) -> dict[str, Any]:
    dimensions = {}
    for dim_id, config in candidate["dimensions"].items():
        dimensions[dim_id] = {"type": "object", "required": ["score", "confidence", "reason"], "additionalProperties": False, "properties": {"score": {"type": "integer", "minimum": config["min"], "maximum": config["max"]}, "confidence": {"type": "string", "enum": ["high", "medium", "low"]}, "reason": {"type": "string", "minLength": 1}}}
    return {"type": "object", "required": ["dimensions", "summary"], "additionalProperties": False, "properties": {"dimensions": {"type": "object", "required": list(dimensions), "additionalProperties": False, "properties": dimensions}, "summary": {"type": "string", "minLength": 1}}}


def build_channel_b_rescore_request(sample: dict[str, Any], candidate: dict[str, Any], profile_id: str) -> dict[str, Any]:
    clean_definition = {key: deepcopy(candidate[key]) for key in ("profile", "guidance", "dimensions", "formula", "buckets", "rubric_hash")}
    payload = {
        "task": "channel_b_full_rubric_rescore",
        "draft_snapshot": deepcopy(sample["content_snapshot"]),
        "content_form": candidate["profile"],
        "target_form": candidate["profile"],
        "candidate_rubric_definition": clean_definition,
        "required_json_schema": _candidate_score_schema(candidate),
        "model_selection": {"profile_id": profile_id},
    }
    if set(payload) != CHANNEL_B_PAYLOAD_KEYS:
        raise RuntimeError("Channel B payload allowlist 被意外修改。")
    return payload


def _validate_candidate_score(candidate: dict[str, Any], raw: Any) -> dict[str, Any]:
    result = _exact_object(raw, {"dimensions", "summary"}, "candidate score")
    dimensions = _exact_object(result.get("dimensions"), set(candidate["dimensions"]), "candidate dimensions")
    clean = {}
    for dim_id, config in candidate["dimensions"].items():
        item = _exact_object(dimensions.get(dim_id), {"score", "confidence", "reason"}, f"candidate dimensions.{dim_id}")
        score = item.get("score")
        if type(score) is not int or not config["min"] <= score <= config["max"]:
            raise ValueError(f"{dim_id} 必须是完整的 0 到 5 整数评分。")
        confidence = str(item.get("confidence") or "")
        reason = str(item.get("reason") or "").strip()
        if confidence not in BLIND_CONFIDENCE_VALUES or not reason:
            raise ValueError(f"{dim_id} 缺少 confidence 或稿件理由。")
        clean[dim_id] = {"score": score, "confidence": confidence, "reason": reason}
    summary = _require_text(result.get("summary"), "rescore summary", max_length=4000)
    return {"dimensions": clean, "summary": summary}


def _candidate_composite(candidate: dict[str, Any], scores: dict[str, int]) -> float:
    weights = {dim_id: float(config["weight"]) for dim_id, config in candidate["dimensions"].items()}
    total = sum(weights.values())
    return round(sum(scores[dim_id] * weights[dim_id] for dim_id in weights) / total * float(candidate["formula"]["scale"]), 2)


def _save_job(job: dict[str, Any]) -> None:
    _evolution_storage(RESCORE_JOBS_DIR).write_json(_job_path(job["id"]), job)


def _job_proposal_matches(proposal: dict[str, Any], job: dict[str, Any]) -> bool:
    """Return whether a job is still the sole active evidence producer."""
    return (
        proposal.get("id") == job.get("proposal_id")
        and int(proposal.get("revision") or 0) == int(job.get("proposal_revision") or 0)
        and proposal.get("active_rescore_job_id") == job.get("id")
        and proposal.get("status") not in {"rejected_by_user", "activated"}
    )


def _mark_job_stale(job: dict[str, Any], reason: str) -> dict[str, Any]:
    job.update({"status": "stale", "error": reason, "updated_at": now_iso()})
    _save_job(job)
    return job


def start_rescore_job(proposal_id: str, body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"llm_profile_id", "confirm_cost"}, "start rescore")
    if body.get("confirm_cost") is not True:
        raise ValueError("全量重打会逐样本调用模型，必须显式确认成本。")
    proposal_path = _proposal_path(proposal_id)
    with _path_lock(proposal_path):
        proposal = _load_required(proposal_path, "proposal")
        pool = _calibration_pool(proposal["profile"])
        required = int(get_profile(proposal["profile"]).get("bump_min_calibration_samples") or 10)
        if len(pool["eligible"]) < required:
            proposal["status"] = "draft_insufficient_samples"
            proposal["updated_at"] = now_iso()
            _evolution_storage(BUMP_PROPOSALS_DIR).write_json(proposal_path, proposal)
            raise api_error("RUBRIC_BUMP_NOT_READY", "合格 calibration 样本不足，只能保留草稿。", {"required": required, "current": len(pool["eligible"]), "remaining": required - len(pool["eligible"])}, 409)
        if proposal.get("base_rubric_version") != profile_rubric_version(proposal["profile"]):
            raise api_error("BASE_RUBRIC_CHANGED", "当前正式 rubric 已变化，请基于新版本创建提案。", status=409)
        profile_id = _require_text(body.get("llm_profile_id"), "Channel B 模型", max_length=80)
        resolved = resolve_llm_config({"profile_id": profile_id})
        if not resolved.get("api_key"):
            raise ValueError("Channel B 模型预设未配置凭据。")
        existing_id = proposal.get("active_rescore_job_id")
        if existing_id:
            existing = _load_required(_job_path(existing_id), "rescore job")
            same_revision = (
                existing.get("proposal_id") == proposal_id
                and existing.get("proposal_revision") == proposal.get("revision")
                and existing.get("candidate_rubric_hash") == proposal.get("candidate_rubric_hash")
                and existing.get("eligibility_digest") == pool["digest"]
            )
            if same_revision and existing.get("status") in {
                "queued", "running", "completed", "paused_recoverable_failure", "rescore_queued", "rescore_running",
            }:
                return {"ok": True, "created": False, "job": existing}
            if same_revision and existing.get("status") not in {"stale", "cancelled"}:
                raise api_error("RESCORE_JOB_CONFLICT", "当前 revision 已有不可替代的重打 job，请先处理现有 job。", status=409)
        job_id = _evolution_id("rj")
        prompt_chars = sum(len(item["content_snapshot"]["content"]) for item in pool["eligible"])
        created_at = now_iso()
        job = {
            "schema_version": RESCORE_JOB_SCHEMA, "id": job_id, "proposal_id": proposal_id, "proposal_revision": proposal["revision"], "profile": proposal["profile"],
            "candidate_rubric_hash": proposal["candidate_rubric_hash"], "eligibility_digest": pool["digest"], "sample_keys": [item["sample_key"] for item in pool["eligible"]],
            "model_selection": {"profile_id": profile_id}, "model_intent": {"model": resolved["model"], "base_url": resolved["base_url"], "profile_name": resolved["profile_name"]},
            "status": "queued", "progress": {"total": len(pool["eligible"]), "succeeded": 0, "failed": 0, "remaining": len(pool["eligible"])}, "cancel_requested": False,
            "cost_notice": {"calls": len(pool["eligible"]), "estimated_input_tokens": math.ceil(prompt_chars / 4), "pricing": "provider_specific", "risk": "每个样本重新审阅全文；失败会暂停，不会静默排除。"},
            "created_at": created_at, "started_at": None, "completed_at": None, "updated_at": created_at, "audit": {"events": [{"event": "rescore_cost_confirmed", "at": created_at}]},
        }
        _save_job(job)
        proposal.update({"active_rescore_job_id": job_id, "rank_validation_id": None, "cross_model_audit_id": None, "status": "rescore_queued", "updated_at": created_at})
        proposal["audit"]["events"].append({"event": "full_rescore_started", "at": created_at, "job_id": job_id})
        _evolution_storage(BUMP_PROPOSALS_DIR).write_json(proposal_path, proposal)
    _spawn_rescore_worker(job_id)
    return {"ok": True, "created": True, "job": job}


def _spawn_rescore_worker(job_id: str) -> None:
    with _EVOLUTION_WORKERS_LOCK:
        current = _EVOLUTION_WORKERS.get(job_id)
        if current and current.is_alive():
            return
        worker = threading.Thread(target=run_rescore_job, args=(job_id,), name=f"rubric-rescore-{job_id[-8:]}", daemon=True)
        _EVOLUTION_WORKERS[job_id] = worker
        worker.start()


def run_rescore_job(job_id: str) -> dict[str, Any]:
    job_path = _job_path(job_id)
    job = _load_required(job_path, "rescore job")
    proposal_path = _proposal_path(job["proposal_id"])
    with _path_lock(proposal_path):
        proposal = _load_required(proposal_path, "proposal")
        if not _job_proposal_matches(proposal, job):
            return _mark_job_stale(job, "proposal revision 或 active rescore job 已变化")
        candidate = _load_required(_candidate_path(proposal["id"], proposal["revision"]), "candidate rubric")
        if candidate.get("rubric_hash") != job.get("candidate_rubric_hash"):
            return _mark_job_stale(job, "candidate rubric hash 已变化")
    pool = _calibration_pool(proposal["profile"])
    by_key = {item["sample_key"]: item for item in pool["eligible"]}
    if pool["digest"] != job.get("eligibility_digest"):
        return _mark_job_stale(job, "eligible calibration pool changed")
    job.update({"status": "running", "started_at": job.get("started_at") or now_iso(), "updated_at": now_iso()})
    _save_job(job)
    with _path_lock(proposal_path):
        proposal = _load_required(proposal_path, "proposal")
        if not _job_proposal_matches(proposal, job):
            return _mark_job_stale(job, "proposal 在 worker 启动期间已变化")
        proposal.update({"status": "rescore_running", "updated_at": job["updated_at"]})
        _evolution_storage(BUMP_PROPOSALS_DIR).write_json(proposal_path, proposal)
    for sample_key in job["sample_keys"]:
        job = _load_required(job_path, "rescore job")
        if job.get("cancel_requested"):
            job.update({"status": "cancelled", "updated_at": now_iso()})
            _save_job(job)
            return job
        sample = by_key.get(sample_key)
        if not sample:
            job.update({"status": "stale", "error": "eligible sample missing", "updated_at": now_iso()})
            _save_job(job)
            return job
        result_path = _result_path(job_id, sample_key)
        prior = _evolution_storage(RESCORE_RESULTS_DIR).read_json(result_path, None)
        if isinstance(prior, dict) and prior.get("status") == "succeeded":
            continue
        attempts = int((prior or {}).get("attempts") or 0) + 1
        if attempts > MAX_RESCORE_ATTEMPTS:
            job.update({"status": "paused_recoverable_failure", "error": f"{sample_key} 已达到最大重试次数", "updated_at": now_iso()})
            _save_job(job)
            return job
        payload = build_channel_b_rescore_request(sample, candidate, job["model_selection"]["profile_id"])
        try:
            raw = asyncio.run(call_llm_json(
                "你是隔离的 Channel B rubric 重打评分器。只依据当前样本发布前内容快照和候选干净 rubric，重新审阅全文并对每一个维度独立打 0-5 整数分。不得使用历史维度分，不得猜测或请求实际表现、排名、复盘、评论、观察、Persona、benchmark 或其他样本。输出严格 JSON。",
                payload, max_tokens=max(2200, len(candidate["dimensions"]) * 260), timeout_override=240, llm_selection=job["model_selection"],
            ))
            model = raw.pop("_llm", {})
            clean = _validate_candidate_score(candidate, raw)
            scores = {dim_id: item["score"] for dim_id, item in clean["dimensions"].items()}
            result = {
                "schema_version": RESCORE_RESULT_SCHEMA, "id": _evolution_id("rr", f"{job_id}|{sample_key}"), "job_id": job_id, "proposal_id": proposal["id"], "proposal_revision": proposal["revision"], "sample_key": sample_key,
                "status": "succeeded", "attempts": attempts, "dimensions": clean["dimensions"], "summary": clean["summary"], "composite": _candidate_composite(candidate, scores),
                "content_evidence": {"snapshot_hash": sample["content_snapshot"]["hash"], "content_sha256": hashlib.sha256(sample["content_snapshot"]["content"].encode("utf-8")).hexdigest(), "reviewed_full_content": True},
                "rubric_hash": candidate["rubric_hash"], "model": model, "channel": "B", "self_scored_fallback": False,
                "request_evidence": {"payload_keys": sorted(payload), "payload_sha256": hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest(), "forbidden_context_included": False}, "created_at": now_iso(),
            }
            _evolution_storage(RESCORE_RESULTS_DIR).write_json(result_path, result)
        except Exception as exc:
            result = {"schema_version": RESCORE_RESULT_SCHEMA, "id": _evolution_id("rr", f"{job_id}|{sample_key}"), "job_id": job_id, "proposal_id": proposal["id"], "proposal_revision": proposal["revision"], "sample_key": sample_key, "status": "recoverable_failed", "attempts": attempts, "error": redact_text(exc), "rubric_hash": candidate["rubric_hash"], "channel": "B", "self_scored_fallback": False, "created_at": now_iso()}
            _evolution_storage(RESCORE_RESULTS_DIR).write_json(result_path, result)
            results = [_evolution_storage(RESCORE_RESULTS_DIR).read_json(path, {}) for path in (RESCORE_RESULTS_DIR / job_id).glob("rs_*.json")]
            succeeded = sum(item.get("status") == "succeeded" for item in results)
            job.update({"status": "paused_recoverable_failure", "error": str(result["error"]), "progress": {"total": len(job["sample_keys"]), "succeeded": succeeded, "failed": 1, "remaining": len(job["sample_keys"]) - succeeded}, "updated_at": now_iso()})
            _save_job(job)
            with _path_lock(proposal_path):
                current = _load_required(proposal_path, "proposal")
                if _job_proposal_matches(current, job):
                    current.update({"status": "rescore_paused", "updated_at": now_iso()})
                    _evolution_storage(BUMP_PROPOSALS_DIR).write_json(proposal_path, current)
                else:
                    return _mark_job_stale(job, "proposal 在失败回写前已变化")
            return job
        results = [_evolution_storage(RESCORE_RESULTS_DIR).read_json(path, {}) for path in (RESCORE_RESULTS_DIR / job_id).glob("rs_*.json")]
        succeeded = sum(item.get("status") == "succeeded" for item in results)
        job.update({"progress": {"total": len(job["sample_keys"]), "succeeded": succeeded, "failed": sum(item.get("status") != "succeeded" for item in results), "remaining": len(job["sample_keys"]) - succeeded}, "updated_at": now_iso()})
        _save_job(job)
    job.update({"status": "completed", "completed_at": now_iso(), "updated_at": now_iso(), "progress": {"total": len(job["sample_keys"]), "succeeded": len(job["sample_keys"]), "failed": 0, "remaining": 0}})
    job["audit"]["events"].append({"event": "all_samples_fully_rescored", "at": job["completed_at"]})
    _save_job(job)
    with _path_lock(proposal_path):
        current = _load_required(proposal_path, "proposal")
        if not _job_proposal_matches(current, job):
            return _mark_job_stale(job, "proposal 在完成回写前已变化")
        current.update({"status": "rescore_completed_pending_validation", "updated_at": job["completed_at"]})
        _evolution_storage(BUMP_PROPOSALS_DIR).write_json(proposal_path, current)
    try:
        validate_rank_gate(job["proposal_id"], {"job_id": job_id})
    except Exception:
        # A concurrent revision/rejection invalidates this worker; the job remains
        # an auditable completed artifact but must not change the new proposal state.
        current = _load_required(proposal_path, "proposal")
        if current.get("active_rescore_job_id") != job_id or current.get("revision") != job.get("proposal_revision"):
            return _mark_job_stale(job, "排序门禁提交时 proposal 已变化")
        raise
    return job


def cancel_rescore_job(job_id: str) -> dict[str, Any]:
    path = _job_path(job_id)
    with _path_lock(path):
        job = _load_required(path, "rescore job")
        if job.get("status") in {"completed", "cancelled", "stale"}:
            return {"ok": True, "job": job}
        job.update({"cancel_requested": True, "updated_at": now_iso()})
        job["audit"]["events"].append({"event": "cancel_requested", "at": job["updated_at"]})
        _save_job(job)
    return {"ok": True, "job": job}


def resume_rescore_job(job_id: str) -> dict[str, Any]:
    path = _job_path(job_id)
    with _path_lock(path):
        job = _load_required(path, "rescore job")
        if job.get("status") == "completed":
            return {"ok": True, "job": job}
        if job.get("status") not in {"paused_recoverable_failure", "cancelled", "queued"}:
            raise ValueError("当前 rescore job 不可续跑。")
        job.update({"status": "queued", "cancel_requested": False, "error": None, "updated_at": now_iso()})
        job["audit"]["events"].append({"event": "resume_requested", "at": job["updated_at"]})
        _save_job(job)
    _spawn_rescore_worker(job_id)
    return {"ok": True, "job": job}


def _descending_ranks(values: list[float]) -> list[float]:
    indexed = sorted(enumerate(values), key=lambda pair: pair[1], reverse=True)
    ranks = [0.0] * len(values)
    cursor = 0
    while cursor < len(indexed):
        end = cursor + 1
        while end < len(indexed) and indexed[end][1] == indexed[cursor][1]:
            end += 1
        average = ((cursor + 1) + end) / 2
        for position in range(cursor, end):
            ranks[indexed[position][0]] = average
        cursor = end
    return ranks


def _weighted_spearman(first: list[float], second: list[float], weights: list[float]) -> float | None:
    n = len(first)
    total_weight = sum(weights)
    if n < 2 or total_weight <= 0:
        return None
    denominator = total_weight * (n * n - 1)
    if denominator <= 0:
        return None
    return round(1 - (6 * sum(weight * ((a - b) ** 2) for a, b, weight in zip(first, second, weights)) / denominator), 6)


def validate_rank_gate(proposal_id: str, body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"job_id"}, "rank validation")
    proposal_path = _proposal_path(proposal_id)
    proposal = _load_required(proposal_path, "proposal")
    job = _load_required(_job_path(str(body.get("job_id") or "")), "rescore job")
    if job.get("proposal_id") != proposal_id or job.get("proposal_revision") != proposal.get("revision") or proposal.get("active_rescore_job_id") != job.get("id"):
        raise ValueError("rescore job 与当前 proposal revision 不一致。")
    if job.get("status") != "completed":
        raise api_error("RESCORE_INCOMPLETE", "全量 Channel B 重打未完成，不能计算排序门禁。", status=409)
    candidate = _load_required(_candidate_path(proposal_id, int(proposal["revision"])), "candidate rubric")
    if candidate.get("rubric_hash") != job.get("candidate_rubric_hash"):
        raise api_error("RUBRIC_EVIDENCE_MISMATCH", "排序门禁的 candidate rubric hash 与当前 job 不一致。", status=409)
    if proposal.get("rank_validation_id"):
        existing = _load_required(_validation_path(proposal["rank_validation_id"]), "rank validation")
        if existing.get("job_id") == job.get("id") and existing.get("proposal_revision") == proposal.get("revision"):
            # RankValidation is immutable; a repeated callback must not replace
            # evidence or clear an already recorded Channel C decision.
            return {"ok": True, "created": False, "validation": existing, "proposal": proposal}
    pool = _calibration_pool(proposal["profile"])
    if pool["digest"] != job.get("eligibility_digest") or set(job["sample_keys"]) != {item["sample_key"] for item in pool["eligible"]}:
        raise api_error("CALIBRATION_POOL_CHANGED", "合格样本池已变化，必须重新全量重打。", status=409)
    by_key = {item["sample_key"]: item for item in pool["eligible"]}
    results = []
    for sample_key in job["sample_keys"]:
        result = _evolution_storage(RESCORE_RESULTS_DIR).read_json(_result_path(job["id"], sample_key), None)
        if not isinstance(result, dict) or result.get("status") != "succeeded":
            raise api_error("RESCORE_INCOMPLETE", "存在未成功样本，排序门禁拒绝静默排除。", {"sample_key": sample_key}, 409)
        if (
            result.get("job_id") != job.get("id")
            or result.get("proposal_id") != proposal_id
            or result.get("proposal_revision") != proposal.get("revision")
            or result.get("rubric_hash") != job.get("candidate_rubric_hash")
            or not (result.get("content_evidence") or {}).get("reviewed_full_content")
        ):
            raise api_error("RESCORE_EVIDENCE_MISMATCH", "Channel B 结果未绑定到当前 job/revision/rubric。", {"sample_key": sample_key}, 409)
        results.append(result)
    samples = [by_key[key] for key in job["sample_keys"]]
    old_values = [item["old_composite"] for item in samples]
    new_values = [float(item["composite"]) for item in results]
    actual_values = [item["actual_value"] for item in samples]
    weights = [item["weight"] for item in samples]
    old_ranks, new_ranks, actual_ranks = _descending_ranks(old_values), _descending_ranks(new_values), _descending_ranks(actual_values)
    rows = []
    consistent_weight = 0.0
    for index, sample in enumerate(samples):
        delta = abs(new_ranks[index] - actual_ranks[index])
        if delta <= RANK_DELTA_TOLERANCE:
            consistent_weight += weights[index]
        rows.append({**_public_sample(sample), "old_rank": old_ranks[index], "new_composite": new_values[index], "new_rank": new_ranks[index], "actual_rank": actual_ranks[index], "delta": delta, "eligible_weight": weights[index]})
    pairwise_regressions = []
    for i in range(len(samples)):
        for j in range(i + 1, len(samples)):
            actual_direction = (actual_values[i] > actual_values[j]) - (actual_values[i] < actual_values[j])
            old_direction = (old_values[i] > old_values[j]) - (old_values[i] < old_values[j])
            new_direction = (new_values[i] > new_values[j]) - (new_values[i] < new_values[j])
            if actual_direction and old_direction == actual_direction and new_direction != actual_direction:
                pairwise_regressions.append({"first": samples[i]["sample_key"], "second": samples[j]["sample_key"], "pair_weight": min(weights[i], weights[j]), "reason": "old_correct_pair_reversed_or_tied"})
    weight_total = sum(weights)
    consistency = round(consistent_weight / weight_total, 6) if weight_total else 0.0
    spearman = _weighted_spearman(new_ranks, actual_ranks, weights)
    reasons = []
    if consistency < RANK_THRESHOLD:
        reasons.append("rank_consistency_below_fixed_threshold")
    if spearman is None or spearman < RANK_THRESHOLD:
        reasons.append("spearman_below_fixed_threshold_or_undetermined")
    if pairwise_regressions:
        reasons.append("pairwise_regression_detected")
    passed = not reasons
    validation_id = _evolution_id("rv", f"{job['id']}|{proposal['revision']}")
    item = {"schema_version": RANK_VALIDATION_SCHEMA, "id": validation_id, "proposal_id": proposal_id, "proposal_revision": proposal["revision"], "job_id": job["id"], "profile": proposal["profile"], "primary_metric": "views", "metric_scope": "same_profile_only", "sample_count": len(samples), "weight_total": round(weight_total, 4), "rows": rows, "spearman": spearman, "rank_consistency": consistency, "pairwise_regressions": pairwise_regressions, "thresholds": {"rank_consistency": RANK_THRESHOLD, "spearman": RANK_THRESHOLD, "delta_tolerance": RANK_DELTA_TOLERANCE, "fixed": True}, "passed": passed, "conclusion": "pass" if passed else "reject", "reasons": reasons, "created_at": now_iso(), "immutable": True}
    with _path_lock(proposal_path):
        current = _load_required(proposal_path, "proposal")
        if (
            current.get("revision") != proposal.get("revision")
            or current.get("active_rescore_job_id") != job.get("id")
            or current.get("candidate_rubric_hash") != job.get("candidate_rubric_hash")
        ):
            raise api_error("STALE_RANK_VALIDATION", "proposal 在排序计算期间已变化，拒绝拼接旧证据。", status=409)
        _evolution_storage(RANK_VALIDATIONS_DIR).write_json(_validation_path(validation_id), item)
        current.update({"rank_validation_id": validation_id, "cross_model_audit_id": None, "status": "waiting_external_audit" if passed else "rank_rejected", "updated_at": now_iso(), "rejection_reason": None if passed else ";".join(reasons)})
        current["audit"]["events"].append({"event": "rank_gate_passed" if passed else "rank_gate_rejected", "at": current["updated_at"], "validation_id": validation_id})
        _evolution_storage(BUMP_PROPOSALS_DIR).write_json(proposal_path, current)
        proposal = current
    return {"ok": True, "validation": item, "proposal": proposal}


def _redact_audit_text(value: str) -> str:
    value = re.sub(r"https?://\S+", "[URL REDACTED]", value)
    value = re.sub(r"(?i)(api[_-]?key|authorization|cookie|bearer)\s*[:=]\s*\S+", r"\1=[REDACTED]", value)
    return value[:12000]


async def run_cross_model_audit(proposal_id: str, body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"llm_profile_id"}, "cross-model audit")
    proposal_path = _proposal_path(proposal_id)
    proposal = _load_required(proposal_path, "proposal")
    if not proposal.get("rank_validation_id"):
        raise api_error("RANK_GATE_REQUIRED", "排序门禁尚未完成。", status=409)
    if proposal.get("cross_model_audit_id") or proposal.get("status") in {"audit_revision_required", "ready_to_activate", "audit_rejected", "activated", "rejected_by_user"}:
        raise api_error("AUDIT_REVISION_REQUIRED", "当前 revision 已有不可覆盖的 Channel C 结论；必须先修订 proposal 才能重新审核。", {"status": proposal.get("status")}, 409)
    validation = _load_required(_validation_path(proposal["rank_validation_id"]), "rank validation")
    if not validation.get("passed"):
        raise api_error("RANK_GATE_REJECTED", "排序门禁未通过，不能发起 Channel C。", status=409)
    job = _load_required(_job_path(proposal["active_rescore_job_id"]), "rescore job")
    if (
        job.get("proposal_id") != proposal_id
        or job.get("proposal_revision") != proposal.get("revision")
        or validation.get("job_id") != job.get("id")
        or validation.get("proposal_revision") != proposal.get("revision")
        or job.get("candidate_rubric_hash") != proposal.get("candidate_rubric_hash")
    ):
        raise api_error("AUDIT_EVIDENCE_MISMATCH", "Channel C 输入未绑定到当前 proposal revision 的完整 Channel B 证据。", status=409)
    audit_profile = _require_text(body.get("llm_profile_id"), "Channel C 模型", max_length=80)
    audit_config = resolve_llm_config({"profile_id": audit_profile})
    if not audit_config.get("api_key"):
        raise ValueError("Channel C 模型预设未配置凭据；提案保持等待外部审核。")
    result_models = []
    for sample_key in job.get("sample_keys") or []:
        result = _evolution_storage(RESCORE_RESULTS_DIR).read_json(_result_path(job["id"], sample_key), None)
        if isinstance(result, dict) and result.get("status") == "succeeded" and isinstance(result.get("model"), dict):
            result_models.append(result["model"])
    channel_b_identity = deepcopy(result_models[0]) if result_models else deepcopy(job.get("model_intent") or {})
    channel_b_identity.setdefault("model", (job.get("model_intent") or {}).get("model"))
    channel_b_identity.setdefault("base_url", (job.get("model_intent") or {}).get("base_url"))
    if str(audit_config.get("model")) == str(channel_b_identity.get("model")) or str(audit_config.get("base_url")).rstrip("/") == str(channel_b_identity.get("base_url")).rstrip("/"):
        raise api_error("INDEPENDENT_MODEL_REQUIRED", "正式 Channel C 必须同时使用不同模型和不同提供商。当前提案保持等待外部审核。", {"channel_b_model": channel_b_identity.get("model"), "channel_b_base_url": channel_b_identity.get("base_url")}, 409)
    candidate = _load_required(_candidate_path(proposal_id, proposal["revision"]), "candidate rubric")
    observations = {item["id"]: item for item in _read_events(RETRO_OBSERVATIONS_DIR, OBSERVATION_SCHEMA)}
    audit_input = {
        "task": "independent_channel_c_rubric_audit",
        "candidate_clean_rubric": {key: candidate[key] for key in ("profile", "guidance", "dimensions", "formula", "buckets", "rubric_hash")},
        "anonymized_rank_evidence": [{"sample": row["sample_key"], "old_composite": row["old_composite"], "new_composite": row["new_composite"], "old_rank": row["old_rank"], "new_rank": row["new_rank"], "actual_rank": row["actual_rank"], "delta": row["delta"], "weight": row["eligible_weight"]} for row in validation["rows"]],
        "statistics": {"spearman": validation["spearman"], "rank_consistency": validation["rank_consistency"], "pairwise_regressions": validation["pairwise_regressions"], "fixed_thresholds": validation["thresholds"]},
        "observation_summaries": [_redact_audit_text(str((observations.get(item) or {}).get("text") or "")) for item in proposal["trigger_observation_ids"]],
        "limitations": ["Channel B 与 Channel C 都是模型判断。", "样本按 Phase 4 early/data-quality 权重进入统计。", "证据已移除 URL、凭据、评论原文和样本标题。"],
        "required_json_schema": {
            "type": "object",
            "required": ["verdict", "rationale", "objections", "limitations"],
            "additionalProperties": False,
            "properties": {
                "verdict": {"type": "string", "enum": ["pass", "reject", "revise"]},
                "rationale": {"type": "string"},
                "objections": {"type": "array", "items": {"type": "string"}},
                "limitations": {"type": "array", "items": {"type": "string"}},
            },
        },
    }
    raw = await call_llm_json("你是独立的 Channel C rubric 审核模型。核验候选规则是否通用、排序统计是否支持升级、pairwise 是否回归，并明确 PASS、REJECT 或 REVISE。你不参与 Channel B 打分，也不能修改证据。输出严格 JSON。", audit_input, max_tokens=2400, timeout_override=180, llm_selection={"profile_id": audit_profile})
    actual_model = raw.pop("_llm", {})
    verdict = str(raw.get("verdict") or "")
    if verdict not in {"pass", "reject", "revise"}:
        raise ValueError("Channel C 必须返回 pass / reject / revise。")
    rationale = _require_text(raw.get("rationale"), "Channel C rationale", max_length=12000)
    objections = raw.get("objections")
    limitations = raw.get("limitations")
    if not isinstance(objections, list) or not isinstance(limitations, list):
        raise ValueError("Channel C objections/limitations 必须是数组。")
    audit_id = _evolution_id("ca", f"{proposal_id}|{proposal['revision']}|{now_iso()}")
    item = {"schema_version": CROSS_MODEL_AUDIT_SCHEMA, "id": audit_id, "proposal_id": proposal_id, "proposal_revision": proposal["revision"], "rank_validation_id": validation["id"], "channel_b_identity": channel_b_identity, "channel_c_identity": actual_model, "independent": True, "input_evidence_hash": hashlib.sha256(_canonical_json(audit_input).encode("utf-8")).hexdigest(), "input_summary": {"sample_count": validation["sample_count"], "observation_count": len(audit_input["observation_summaries"]), "credentials_included": False}, "verdict": verdict, "rationale": rationale, "objections": [str(item) for item in objections], "limitations": [str(item) for item in limitations], "created_at": now_iso(), "immutable": True}
    with _path_lock(proposal_path):
        current = _load_required(proposal_path, "proposal")
        if (
            current.get("revision") != proposal.get("revision")
            or current.get("active_rescore_job_id") != job.get("id")
            or current.get("rank_validation_id") != validation.get("id")
            or current.get("cross_model_audit_id")
            or current.get("status") != "waiting_external_audit"
        ):
            raise api_error("STALE_AUDIT", "proposal 在 Channel C 请求期间已变化，拒绝覆盖新证据。", status=409)
        _evolution_storage(CROSS_MODEL_AUDITS_DIR).write_json(_audit_path(audit_id), item)
        current.update({"cross_model_audit_id": audit_id, "status": "ready_to_activate" if verdict == "pass" else ("audit_revision_required" if verdict == "revise" else "audit_rejected"), "updated_at": now_iso(), "rejection_reason": None if verdict == "pass" else f"channel_c_{verdict}"})
        current["audit"]["events"].append({"event": f"channel_c_{verdict}", "at": current["updated_at"], "audit_id": audit_id})
        _evolution_storage(BUMP_PROPOSALS_DIR).write_json(proposal_path, current)
        proposal = current
    return {"ok": True, "audit": item, "proposal": proposal}


def reject_bump_proposal(proposal_id: str, body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"reason"}, "reject proposal")
    path = _proposal_path(proposal_id)
    with _path_lock(RUBRIC_EVOLUTION_DIR / ".activation.lock"), _path_lock(path):
        proposal = _load_required(path, "proposal")
        if proposal.get("status") == "activated":
            raise ValueError("已激活提案不能拒绝。")
        proposal.update({"status": "rejected_by_user", "rejection_reason": _require_text(body.get("reason"), "拒绝原因", max_length=4000), "updated_at": now_iso()})
        proposal["audit"]["events"].append({"event": "proposal_rejected_by_user", "at": proposal["updated_at"], "reason": proposal["rejection_reason"]})
        _evolution_storage(BUMP_PROPOSALS_DIR).write_json(path, proposal)
    return {"ok": True, "proposal": proposal}


def activate_rubric_version(proposal_id: str, body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"user_confirmed", "expected_revision", "observation_dispositions"}, "activate rubric")
    if body.get("user_confirmed") is not True:
        raise ValueError("正式激活必须由用户最终确认。")
    proposal_path = _proposal_path(proposal_id)
    with _path_lock(RUBRIC_EVOLUTION_DIR / ".activation.lock"):
        with _path_lock(proposal_path):
            proposal = _load_required(proposal_path, "proposal")
            if int(body.get("expected_revision") or 0) != int(proposal.get("revision") or 0):
                raise api_error("PROPOSAL_REVISION_CHANGED", "候选规则 revision 已变化，必须重新 review。", status=409)
            if proposal.get("status") != "ready_to_activate":
                raise api_error("ACTIVATION_GATES_INCOMPLETE", "全量重打、排序门禁、独立 Channel C 和用户确认必须同时通过。", {"status": proposal.get("status")}, 409)
            job = _load_required(_job_path(proposal["active_rescore_job_id"]), "rescore job")
            validation = _load_required(_validation_path(proposal["rank_validation_id"]), "rank validation")
            audit = _load_required(_audit_path(proposal["cross_model_audit_id"]), "cross-model audit")
            pool = _calibration_pool(proposal["profile"])
            evidence_bound = (
                job.get("status") == "completed"
                and pool["digest"] == job.get("eligibility_digest")
                and job.get("proposal_id") == proposal_id
                and job.get("proposal_revision") == proposal.get("revision")
                and job.get("candidate_rubric_hash") == proposal.get("candidate_rubric_hash")
                and validation.get("job_id") == job.get("id")
                and validation.get("proposal_revision") == proposal.get("revision")
                and validation.get("passed")
                and audit.get("proposal_id") == proposal_id
                and audit.get("proposal_revision") == proposal.get("revision")
                and audit.get("rank_validation_id") == validation.get("id")
                and audit.get("verdict") == "pass"
                and audit.get("independent")
            )
            if not evidence_bound:
                raise api_error("ACTIVATION_GATES_INCOMPLETE", "激活证据已失效或未全部通过。", status=409)
            candidate = _load_required(_candidate_path(proposal_id, proposal["revision"]), "candidate rubric")
            leaks = _rubric_leaks(proposal["profile"], candidate)
            if leaks:
                raise api_error("RUBRIC_LEAK_GUARD", "激活前 leak guard 拒绝污染 rubric。", {"hits": leaks}, 409)
            state = read_json(CHEAT_STATE_PATH, {})
            if profile_rubric_version(proposal["profile"], state) != proposal["base_rubric_version"]:
                raise api_error("BASE_RUBRIC_CHANGED", "正式 rubric 已变化，激活事务中止。", status=409)
            new_version = _next_formal_version(proposal["base_rubric_version"])
            version_path = RUBRIC_VERSIONS_DIR / proposal["profile"] / f"{new_version}.json"
            if version_path.exists():
                raise api_error("RUBRIC_VERSION_CONFLICT", "目标 RubricVersion 已存在，拒绝覆盖。", {"version": new_version}, 409)
        disposition_body = body.get("observation_dispositions")
        if not isinstance(disposition_body, list):
            raise ValueError("observation_dispositions 必须是数组。")
        allowed_observations = set(proposal["trigger_observation_ids"])
        dispositions = []
        for raw in disposition_body:
            item = _exact_object(raw, {"observation_id", "disposition", "reason"}, "observation disposition")
            observation_id = str(item.get("observation_id") or "")
            if observation_id not in allowed_observations or item.get("disposition") not in {"absorbed", "overturned", "still_open"}:
                raise ValueError("observation disposition 无效。")
            dispositions.append({"observation_id": observation_id, "disposition": item["disposition"], "reason": _require_text(item.get("reason"), "观察处理原因", max_length=1000)})
        activated_at = now_iso()
        formal = {"schema_version": RUBRIC_DEFINITION_SCHEMA, "profile": proposal["profile"], "rubric_version": new_version, "base_version": proposal["base_rubric_version"], "guidance": candidate["guidance"], "dimensions": candidate["dimensions"], "formula": candidate["formula"], "buckets": candidate["buckets"], "rubric_hash": candidate["rubric_hash"], "proposal_id": proposal_id, "proposal_revision": proposal["revision"], "activated_at": activated_at, "source": "phase5_gated_activation", "immutable": True}
        activation_id = _evolution_id("ra", f"{proposal_id}|{new_version}")
        memo_id = _evolution_id("rm", f"{proposal_id}|{new_version}")
        activation = {"schema_version": RUBRIC_ACTIVATION_SCHEMA, "id": activation_id, "proposal_id": proposal_id, "proposal_revision": proposal["revision"], "profile": proposal["profile"], "old_version": proposal["base_rubric_version"], "new_version": new_version, "rescore_job_id": job["id"], "rank_validation_id": validation["id"], "cross_model_audit_id": audit["id"], "memo_id": memo_id, "user_confirmed": True, "activated_at": activated_at, "status": "activated", "immutable": True}
        memo = {"schema_version": RUBRIC_MEMO_SCHEMA, "id": memo_id, "activation_id": activation_id, "profile": proposal["profile"], "old_version": proposal["base_rubric_version"], "new_version": new_version, "trigger_observation_ids": proposal["trigger_observation_ids"], "hypothesis": proposal["hypothesis"], "rank_evidence": validation, "channel_c_evidence": audit, "limitations": ["统计使用 Phase 4 eligibility weight。", "旧版本与历史绑定永久保留。", "真实证据只保存在 RubricMemo，不进入盲评分 rubric。"], "created_at": activated_at, "immutable": True}
        state_backup = CHEAT_STATE_PATH.read_bytes() if CHEAT_STATE_PATH.exists() else None
        cache_backup = SCRIPT_SCORE_CACHE_PATH.read_bytes() if SCRIPT_SCORE_CACHE_PATH.exists() else None
        created_paths: list[Path] = []
        try:
            _evolution_storage(RUBRIC_VERSIONS_DIR).write_json(version_path, formal); created_paths.append(version_path)
            memo_path = RUBRIC_MEMOS_DIR / f"{memo_id}.json"; _evolution_storage(RUBRIC_MEMOS_DIR).write_json(memo_path, memo); created_paths.append(memo_path)
            activation_path = RUBRIC_ACTIVATIONS_DIR / f"{activation_id}.json"; _evolution_storage(RUBRIC_ACTIVATIONS_DIR).write_json(activation_path, activation); created_paths.append(activation_path)
            pst = profile_state(state, proposal["profile"])
            pst.update({"rubric_version": new_version, "last_rubric_bump_at": activated_at, "last_bump_self_audited": False, "calibration_samples_at_last_bump": len(pool["eligible"])})
            state.setdefault("profiles", {})[proposal["profile"]] = pst
            _evolution_storage(CHEAT_STATE_PATH.parent).write_json(CHEAT_STATE_PATH, state)
            expired = expire_profile_score_cache(proposal["profile"], proposal["base_rubric_version"])
            for disposition in dispositions:
                disposition_id = _evolution_id("od", f"{activation_id}|{disposition['observation_id']}")
                item = {"schema_version": RUBRIC_OBSERVATION_DISPOSITION_SCHEMA, "id": disposition_id, "activation_id": activation_id, **disposition, "created_at": activated_at, "immutable": True}
                path = RUBRIC_OBSERVATION_LIFECYCLE_DIR / f"{disposition_id}.json"; _evolution_storage(RUBRIC_OBSERVATION_LIFECYCLE_DIR).write_json(path, item); created_paths.append(path)
            proposal.update({"status": "activated", "activation_id": activation_id, "updated_at": activated_at, "rejection_reason": None})
            proposal["audit"]["events"].append({"event": "rubric_version_activated_by_user", "at": activated_at, "activation_id": activation_id})
            _evolution_storage(BUMP_PROPOSALS_DIR).write_json(proposal_path, proposal)
        except Exception:
            if state_backup is None:
                if CHEAT_STATE_PATH.exists(): CHEAT_STATE_PATH.unlink()
            else:
                CHEAT_STATE_PATH.write_bytes(state_backup)
            if cache_backup is None:
                if SCRIPT_SCORE_CACHE_PATH.exists(): SCRIPT_SCORE_CACHE_PATH.unlink()
            else:
                SCRIPT_SCORE_CACHE_PATH.write_bytes(cache_backup)
            for path in reversed(created_paths):
                if path.exists(): path.unlink()
            raise
    return {"ok": True, "activation": activation, "rubric": formal, "expired_cache_entries": expired, "proposal": proposal}


def legacy_rubric_bump_blocked(target_form: Any, _body: dict[str, Any] | None = None) -> dict[str, Any]:
    target = canonical_target_form(target_form)
    raise api_error("RUBRIC_BUMP_GATE_REQUIRED", "旧 rubric-bump 已永久关闭。请使用规则进化提案、全量 Channel B 重打、固定排序门禁、独立 Channel C 与用户确认激活流程。", {"target_form": target, "migration_endpoint": f"/api/cheat/rubric-evolution?target_form={target}"}, 409)
