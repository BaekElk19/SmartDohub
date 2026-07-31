# part 04z_prediction_records.py
PREDICTION_RECORD_SCHEMA = "prediction-record.v1"
PREDICTION_VERSION_SCHEMA = "prediction-version.v1"
PREDICTION_DRAFT_SCHEMA = "prediction-draft.v1"
PREDICTION_CALIBRATION_THRESHOLD = 5
PREDICTION_BASES = {"pre_shoot", "post_shoot_pre_publish"}

_legacy_delete_cheat_script = delete_cheat_script
_score_history_append_override = append_score_override
_legacy_cheat_dashboard = cheat_dashboard


def _formal_prediction_storage() -> CollectorStorage:
    return CollectorStorage(FORMAL_PREDICTIONS_DIR)


def _prediction_draft_storage() -> CollectorStorage:
    return CollectorStorage(PREDICTION_DRAFTS_DIR)


def _formal_prediction_id(content_id: str) -> str:
    return "pr_" + hashlib.sha256(content_id.encode("utf-8")).hexdigest()[:24]


def _prediction_record_dir(prediction_id: str) -> Path:
    if not re.fullmatch(r"pr_[a-f0-9]{24}", str(prediction_id or "")):
        raise ValueError("正式预测 ID 无效。")
    return FORMAL_PREDICTIONS_DIR / prediction_id


def _prediction_record_path(prediction_id: str) -> Path:
    return _prediction_record_dir(prediction_id) / "record.json"


def _prediction_version_path(prediction_id: str, version_id: str) -> Path:
    if not re.fullmatch(r"pv_[a-f0-9]{24}", str(version_id or "")):
        raise ValueError("预测版本 ID 无效。")
    return _prediction_record_dir(prediction_id) / "versions" / f"{version_id}.json"


def _prediction_draft_path(draft_id: str) -> Path:
    if not re.fullmatch(r"pd_[a-f0-9]{24}", str(draft_id or "")):
        raise ValueError("预测草稿 ID 无效。")
    return PREDICTION_DRAFTS_DIR / f"{draft_id}.json"


def _read_score_run_raw(run_id: str) -> dict[str, Any]:
    score_globals = save_score_run.__globals__
    score_dir = score_globals["SCORE_RUNS_DIR"]
    path = score_dir / f"{run_id}.json"
    run = CollectorStorage(score_dir).read_json(path, None)
    if not isinstance(run, dict):
        raise FileNotFoundError("评分记录不存在。")
    return run


def _score_run_path_for_write(run_id: str) -> Path:
    _score_run_path(run_id)
    return save_score_run.__globals__["SCORE_RUNS_DIR"] / f"{run_id}.json"


def _score_run_effective_snapshot(run: dict[str, Any]) -> tuple[dict[str, int], list[dict[str, Any]]]:
    effective = {dim_id: int(item["score"]) for dim_id, item in run["ai_result"]["dimensions"].items()}
    overrides = deepcopy(run.get("overrides") or [])
    for event in overrides:
        effective[str(event["dimension_id"])] = int(event["score"])
    return effective, overrides


def _validated_prediction_score_run(run_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    run = _read_score_run_raw(run_id)
    if run.get("voided_at"):
        raise ValueError("已作废的评分记录不能进入正式预测。请重新评分并保存。")
    if run.get("prediction_link"):
        raise ValueError("这条评分已经绑定正式预测。合法重做必须使用新的已保存 ScoreRun。")
    source = run.get("source") or {}
    script_path = str(source.get("script_path") or "").strip()
    if not script_path:
        raise ValueError("正式预测必须绑定已保存的最终稿文件；粘贴稿请先另存为最终稿并重新评分。")
    script = get_script_payload(script_path)
    snapshot = run.get("draft_snapshot") or {}
    expected_hash = str(run.get("version_id") or "").removeprefix("dv_")
    actual_hash = script_body_hash(str(script.get("text") or ""))
    snapshot_hash = script_body_hash(str(snapshot.get("content") or ""))
    if expected_hash != snapshot_hash:
        raise ValueError("ScoreRun 自身的稿件版本证据不一致，拒绝创建正式预测。")
    if actual_hash != expected_hash:
        raise ValueError("当前最终稿与已保存 ScoreRun 的稿件 hash 不一致。请重新评分并保存新记录。")
    if canonical_target_form(run.get("target_form")) != canonical_target_form(script.get("target_form")):
        raise ValueError("ScoreRun 内容形态与当前最终稿不一致。")
    return run, script


def _validate_blind_confirmation(value: Any) -> str:
    data = _exact_object(value, {"confirmed", "target_published", "posterior_data_seen"}, "blind_confirmation")
    if data.get("confirmed") is not True:
        raise ValueError("必须明确确认尚未查看目标内容的任何后验数据。")
    published = data.get("target_published")
    seen = data.get("posterior_data_seen")
    if type(published) is not bool or type(seen) is not bool:
        raise ValueError("blind_confirmation 的发布和后验状态必须是布尔值。")
    if seen:
        raise ValueError("目标内容已经看过发布后数据，不能创建 blind prediction。未来可走 reconstructed retro，本阶段不实现。")
    return "confirmed_no_data_seen_after_publish" if published else "confirmed_unpublished_no_data_seen"


def _prediction_calibration(target_form: str) -> dict[str, Any]:
    state = read_json(CHEAT_STATE_PATH, {})
    sample_count = int(profile_state(state, target_form).get("calibration_samples") or 0)
    cold_start = sample_count < PREDICTION_CALIBRATION_THRESHOLD
    return {
        "sample_count": sample_count,
        "confidence": confidence_label(sample_count),
        "minimum_for_full_anchors": PREDICTION_CALIBRATION_THRESHOLD,
        "mode": "cold_start" if cold_start else "calibrated",
        "cold_start": cold_start,
    }


def _historical_anchor_context(target_form: str, excluded_script_hash: str) -> list[dict[str, Any]]:
    calibration = _prediction_calibration(target_form)
    if calibration["cold_start"]:
        return []
    anchors: list[dict[str, Any]] = []
    for item in list_cheat_predictions():
        if item.get("reconstructed") or not item.get("has_retro"):
            continue
        if canonical_target_form(item.get("target_form"), required=False) != target_form:
            continue
        if str(item.get("script_hash") or "") == excluded_script_hash:
            continue
        anchors.append({
            "title": str(item.get("title") or item.get("name") or "历史样本"),
            "bucket": item.get("bucket"),
            "composite": item.get("composite"),
        })
        if len(anchors) >= 4:
            break
    return anchors


def _require_text(value: Any, label: str, *, max_length: int = 12000) -> str:
    text_value = str(value or "").strip()
    if not text_value:
        raise ValueError(f"{label} 不能为空。")
    if len(text_value) > max_length:
        raise ValueError(f"{label} 过长。")
    return text_value


def _validate_reviewed_prediction(value: Any, target_form: str, calibration: dict[str, Any]) -> dict[str, Any]:
    data = _exact_object(
        value,
        {"title", "bucket", "probabilities", "reason", "factors", "anchors", "counterfactuals", "hypothesis"},
        "reviewed_prediction",
    )
    profile = get_profile(target_form)
    bucket = str(data.get("bucket") or "").strip()
    if bucket not in profile["bucket_labels"]:
        raise DimensionMismatchError("预测档位不属于当前 profile。", {"bucket": bucket, "allowed": profile["bucket_labels"]})
    probability_map = validate_prediction_probabilities(data.get("probabilities"), list(profile["bucket_labels"]))
    reason = _require_text(data.get("reason"), "reason", max_length=1600)
    factors = _require_text(data.get("factors"), "factors")
    anchors = _require_text(data.get("anchors"), "anchors")
    counterfactuals = _require_text(data.get("counterfactuals"), "counterfactuals")
    hypothesis = _require_text(data.get("hypothesis"), "hypothesis", max_length=4000)
    if calibration["cold_start"]:
        if "n/a" not in anchors.casefold():
            raise ValueError("校准样本不足时，anchors 必须显式写明 N/A 及原因。")
        if max(probability_map.values()) > 45 or sum(1 for value in probability_map.values() if value > 0) < 3:
            raise ValueError("cold-start 概率必须保持较平，最高档位不得超过 45%，且至少三个档位为非零。")
        precision_text = "\n".join([reason, factors, anchors, counterfactuals, hypothesis])
        if re.search(r"\d+(?:\.\d+)?\s*(?:万|w|播放|阅读)", precision_text, re.IGNORECASE):
            raise ValueError("cold-start 不允许制造精确流量数字；请保留方向性 bet 和低置信说明。")
    return {
        "title": _require_text(data.get("title"), "title", max_length=240),
        "bucket": bucket,
        "probabilities": [{"label": label, "value": probability_map[label]} for label in profile["bucket_labels"]],
        "reason": reason,
        "factors": factors,
        "anchors": anchors,
        "counterfactuals": counterfactuals,
        "hypothesis": hypothesis,
    }


async def ai_prediction_draft(body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"score_run_id", "blind_confirmation", "prediction_basis", "prediction_id", "llm"}, "预测草稿请求")
    run_id = str(body.get("score_run_id") or "").strip()
    run, script = _validated_prediction_score_run(run_id)
    blind_status = _validate_blind_confirmation(body.get("blind_confirmation"))
    basis = str(body.get("prediction_basis") or "")
    if basis not in PREDICTION_BASES:
        raise ValueError("prediction_basis 无效。")
    prediction_id = str(body.get("prediction_id") or "").strip() or None
    if prediction_id:
        record = _formal_prediction_storage().read_json(_prediction_record_path(prediction_id), None)
        if not isinstance(record, dict):
            raise FileNotFoundError("要重做的正式预测不存在。")
        if record.get("voided_at"):
            raise ValueError("已作废预测不能追加版本；请保留原记录并从新的内容身份开始。")
        if record.get("content_id") != run.get("content_id"):
            raise ValueError("新 ScoreRun 与要重做的 prediction content_id 不一致。")

    target_form = canonical_target_form(run.get("target_form"))
    calibration = _prediction_calibration(target_form)
    anchors = _historical_anchor_context(target_form, script["body_hash"])
    profile = get_profile(target_form)
    prompt = load_profile_prompt(target_form, "prediction_draft")
    effective_scores, override_events = _score_run_effective_snapshot(run)
    result = await call_llm_json(
        prompt["system"],
        {
            "task": "formal_pre_publish_prediction_draft",
            "target_form": target_form,
            "draft_snapshot": {"title": run["draft_snapshot"]["title"], "content": run["draft_snapshot"]["content"]},
            "score_evidence": {
                "score_run_id": run_id,
                "rubric_version": run["rubric_version"],
                "ai_dimensions": run["ai_result"]["dimensions"],
                "ai_composite": run["ai_result"]["composite"],
                "effective_scores": effective_scores,
                "effective_composite": composite_from_profile_scores(target_form, effective_scores, run.get("rubric_version")),
                "override_count": len(override_events),
            },
            "calibration": calibration,
            "allowed_historical_anchors": anchors,
            "bucket_labels": profile["bucket_labels"],
            "cold_start_rules": {
                "no_precise_traffic_numbers": calibration["cold_start"],
                "anchors_must_be_na_when_empty": not bool(anchors),
                "maximum_single_bucket_probability": 45 if calibration["cold_start"] else 65,
            },
            "required_json_schema": {
                "type": "object",
                "required": ["title", "bucket", "probabilities", "reason", "factors", "anchors", "counterfactuals", "hypothesis"],
                "additionalProperties": False,
                "properties": {
                    "title": {"type": "string"}, "bucket": {"type": "string"}, "probabilities": {"type": "object"},
                    "reason": {"type": "string"}, "factors": {"type": "string"}, "anchors": {"type": "string"},
                    "counterfactuals": {"type": "string"}, "hypothesis": {"type": "string"},
                },
            },
        },
        max_tokens=2800,
        llm_selection=body.get("llm"),
    )
    clean = _validate_reviewed_prediction({key: result.get(key) for key in ("title", "bucket", "probabilities", "reason", "factors", "anchors", "counterfactuals", "hypothesis")}, target_form, calibration)
    draft_id = "pd_" + uuid.uuid4().hex[:24]
    created_at = now_iso()
    draft_record = {
        "schema_version": PREDICTION_DRAFT_SCHEMA,
        "id": draft_id,
        "score_run_id": run_id,
        "prediction_id": prediction_id,
        "target_form": target_form,
        "draft_hash": script["body_hash"],
        "blind_status": blind_status,
        "prediction_basis": basis,
        "calibration": calibration,
        "ai_raw": clean,
        "prediction_model": result.get("_llm") or {},
        "created_at": created_at,
        "consumed_at": None,
    }
    _prediction_draft_storage().write_json(_prediction_draft_path(draft_id), draft_record)
    return {
        "ok": True,
        "draft_id": draft_id,
        "draft": clean,
        "score_run_id": run_id,
        "score_basis": {
            "ai_composite": run["ai_result"]["composite"],
            "effective_composite": composite_from_profile_scores(target_form, effective_scores, run.get("rubric_version")),
            "override_count": len(override_events),
        },
        "calibration": calibration,
        "blind_status": blind_status,
        "prediction_model": draft_record["prediction_model"],
        "persistence": {"saved": False, "kind": "review_draft"},
    }


def _public_prediction_version(version: dict[str, Any]) -> dict[str, Any]:
    return deepcopy(version)


def _read_prediction_versions(record: dict[str, Any]) -> list[dict[str, Any]]:
    versions: list[dict[str, Any]] = []
    for item in record.get("versions") or []:
        version = _formal_prediction_storage().read_json(_prediction_version_path(record["id"], item["id"]), None)
        if isinstance(version, dict):
            versions.append(_public_prediction_version(version))
    return versions


def _public_formal_prediction(record: dict[str, Any], *, include_versions: bool = True) -> dict[str, Any]:
    result = deepcopy(record)
    if include_versions:
        result["version_records"] = _read_prediction_versions(record)
    result["is_voided"] = bool(record.get("voided_at"))
    result["immutable"] = True
    result["truth_source"] = "formal_prediction_json"
    return result


def save_prediction(body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"draft_id", "score_run_id", "prediction_id", "prediction_basis", "blind_confirmation", "review_confirmed", "reviewed_prediction"}, "保存正式预测请求")
    if body.get("review_confirmed") is not True:
        raise ValueError("正式预测必须经过用户 review 并显式确认保存。")
    run_id = str(body.get("score_run_id") or "").strip()
    run, script = _validated_prediction_score_run(run_id)
    blind_status = _validate_blind_confirmation(body.get("blind_confirmation"))
    basis = str(body.get("prediction_basis") or "")
    if basis not in PREDICTION_BASES:
        raise ValueError("prediction_basis 无效。")
    draft_id = str(body.get("draft_id") or "").strip()
    draft_path = _prediction_draft_path(draft_id)
    draft = _prediction_draft_storage().read_json(draft_path, None)
    if not isinstance(draft, dict) or draft.get("consumed_at"):
        raise ValueError("预测草稿不存在或已被保存过。请重新生成草稿。")
    if draft.get("score_run_id") != run_id or draft.get("draft_hash") != script["body_hash"]:
        raise ValueError("预测草稿与当前 ScoreRun / 最终稿版本不一致。请重新生成。")
    if draft.get("blind_status") != blind_status or draft.get("prediction_basis") != basis:
        raise ValueError("保存时 blind 状态或 prediction basis 已变化，请重新生成草稿。")
    target_form = canonical_target_form(run.get("target_form"))
    calibration = draft.get("calibration") or _prediction_calibration(target_form)
    reviewed = _validate_reviewed_prediction(body.get("reviewed_prediction"), target_form, calibration)
    requested_prediction_id = str(body.get("prediction_id") or "").strip() or None
    prediction_id = requested_prediction_id or _formal_prediction_id(run["content_id"])
    if draft.get("prediction_id") != requested_prediction_id:
        raise ValueError("草稿的版本目标与保存请求不一致。")

    record_path = _prediction_record_path(prediction_id)
    formal_storage = _formal_prediction_storage()
    score_path = _score_run_path_for_write(run_id)
    score_storage = CollectorStorage(score_path.parent)
    with _path_lock(record_path), _path_lock(score_path):
        record = formal_storage.read_json(record_path, None)
        if requested_prediction_id:
            if not isinstance(record, dict):
                raise FileNotFoundError("要追加版本的正式预测不存在。")
            if record.get("voided_at"):
                raise ValueError("已作废预测不能追加版本。")
            if record.get("content_id") != run.get("content_id"):
                raise ValueError("新 ScoreRun 与原 prediction content_id 不一致。")
            version_number = len(record.get("versions") or []) + 1
        else:
            if isinstance(record, dict):
                raise ValueError("该内容已经有正式预测。重做必须创建新的 ScoreRun 并从“新版本”入口追加。")
            created_at = now_iso()
            record = {
                "schema_version": PREDICTION_RECORD_SCHEMA,
                "id": prediction_id,
                "content_id": run["content_id"],
                "target_form": target_form,
                "created_at": created_at,
                "updated_at": created_at,
                "voided_at": None,
                "void_reason": None,
                "versions": [],
                "audit": {"events": [{"event": "prediction_created", "at": created_at}]},
            }
            version_number = 1
        version_seed = f"{prediction_id}|{version_number}|{run_id}|{script['body_hash']}"
        version_id = "pv_" + hashlib.sha256(version_seed.encode("utf-8")).hexdigest()[:24]
        version_path = _prediction_version_path(prediction_id, version_id)
        if version_path.exists():
            raise ValueError("预测版本已经存在，拒绝覆盖。")
        effective_scores, override_events = _score_run_effective_snapshot(run)
        created_at = now_iso()
        version = {
            "schema_version": PREDICTION_VERSION_SCHEMA,
            "id": version_id,
            "prediction_id": prediction_id,
            "version_number": version_number,
            "content_id": run["content_id"],
            "draft_identity": {"version_id": run["version_id"], "script_path": run["source"]["script_path"]},
            "draft_snapshot": {
                "title": run["draft_snapshot"]["title"],
                "content": run["draft_snapshot"]["content"],
                "hash": script["body_hash"],
                "char_count": len(run["draft_snapshot"]["content"]),
            },
            "score_evidence": {
                "score_run_id": run_id,
                "rubric_version": run["rubric_version"],
                "scoring_model": deepcopy(run["model"]),
                "ai_dimensions": deepcopy(run["ai_result"]["dimensions"]),
                "ai_composite": run["ai_result"]["composite"],
                "override_events": override_events,
                "effective_scores": effective_scores,
                "effective_composite": composite_from_profile_scores(target_form, effective_scores, run.get("rubric_version")),
                "user_override_applied": bool(override_events),
            },
            "target_form": target_form,
            "prediction_model": deepcopy(draft.get("prediction_model") or {}),
            "ai_raw_prediction_draft": deepcopy(draft.get("ai_raw") or {}),
            "reviewed_prediction": reviewed,
            "bucket": reviewed["bucket"],
            "probabilities": reviewed["probabilities"],
            "reason": reviewed["reason"],
            "factors": reviewed["factors"],
            "anchors": reviewed["anchors"],
            "counterfactuals": reviewed["counterfactuals"],
            "hypothesis": reviewed["hypothesis"],
            "calibration": calibration,
            "prediction_basis": basis,
            "blind_status": blind_status,
            "created_at": created_at,
            "audit": {"events": [
                {"event": "ai_draft_generated", "at": draft["created_at"], "draft_id": draft_id},
                {"event": "user_review_confirmed", "at": created_at},
                {"event": "prediction_version_saved", "at": created_at},
            ]},
        }
        formal_storage.write_json(version_path, version)
        record["versions"].append({"id": version_id, "version_number": version_number, "created_at": created_at, "score_run_id": run_id, "draft_hash": script["body_hash"]})
        record["updated_at"] = created_at
        record["audit"].setdefault("events", []).append({"event": "prediction_version_appended", "at": created_at, "version_id": version_id})
        formal_storage.write_json(record_path, record)
        run["prediction_link"] = {"prediction_id": prediction_id, "prediction_version_id": version_id, "version_number": version_number, "linked_at": created_at}
        run["audit"]["updated_at"] = created_at
        run["audit"].setdefault("events", []).append({"event": "prediction_bound", "at": created_at, "prediction_id": prediction_id, "prediction_version_id": version_id})
        score_storage.write_json(score_path, run)
        draft["consumed_at"] = created_at
        draft["prediction_version_id"] = version_id
        _prediction_draft_storage().write_json(draft_path, draft)
    return {"ok": True, "prediction": _public_formal_prediction(record), "version": _public_prediction_version(version)}


def list_formal_predictions(filters: dict[str, str] | None = None) -> dict[str, Any]:
    filters = filters or {}
    records: list[dict[str, Any]] = []
    if FORMAL_PREDICTIONS_DIR.exists():
        for path in FORMAL_PREDICTIONS_DIR.glob("pr_*/record.json"):
            record = _formal_prediction_storage().read_json(path, None)
            if isinstance(record, dict) and record.get("schema_version") == PREDICTION_RECORD_SCHEMA:
                records.append(record)
    target_form = str(filters.get("target_form") or "").strip()
    if target_form:
        target_form = canonical_target_form(target_form)
        records = [record for record in records if record.get("target_form") == target_form]
    if str(filters.get("include_voided") or "").lower() not in {"1", "true", "yes"}:
        records = [record for record in records if not record.get("voided_at")]
    records.sort(key=lambda item: str(item.get("updated_at") or ""), reverse=True)
    return {
        "predictions": [_public_formal_prediction(record) for record in records],
        "count": len(records),
        "legacy_markdown": {
            "truth_source": "read_only_compatibility",
            "items": list_cheat_predictions(),
        },
    }


def cheat_dashboard() -> dict[str, Any]:
    """Keep the existing dashboard counts honest without mixing retro data into formal truth."""
    dashboard = _legacy_cheat_dashboard()
    formal = list_formal_predictions({"include_voided": "false"})["predictions"]
    formal_summaries = []
    for record in formal:
        versions = record.get("version_records") or []
        if not versions:
            continue
        latest = versions[-1]
        prediction = latest.get("reviewed_prediction") or {}
        formal_summaries.append({
            "path": f"formal:{record['id']}",
            "name": record["id"],
            "title": prediction.get("title") or record.get("content_id"),
            "bucket": prediction.get("bucket"),
            "composite": (latest.get("score_evidence") or {}).get("effective_composite"),
            "script_path": (latest.get("draft_identity") or {}).get("script_path"),
            "target_form": record.get("target_form"),
            "rubric_version": (latest.get("score_evidence") or {}).get("rubric_version"),
            "has_retro": False,
            "reconstructed": False,
            "formal": True,
            "prediction_id": record.get("id"),
            "version_number": latest.get("version_number"),
            "updated_at": record.get("updated_at") or record.get("created_at"),
        })
    dashboard["predictions"] = formal_summaries + list(dashboard.get("predictions") or [])
    dashboard.setdefault("metrics", {})["formal_prediction_count"] = len(formal_summaries)
    dashboard["metrics"]["prediction_count"] = len(dashboard["predictions"])
    return dashboard


def get_formal_prediction(prediction_id: str) -> dict[str, Any]:
    record = _formal_prediction_storage().read_json(_prediction_record_path(prediction_id), None)
    if not isinstance(record, dict):
        raise FileNotFoundError("正式预测不存在。")
    return _public_formal_prediction(record)


def void_formal_prediction(prediction_id: str, body: dict[str, Any]) -> dict[str, Any]:
    _exact_object(body, {"confirm", "reason"}, "作废正式预测请求")
    if body.get("confirm") is not True:
        raise ValueError("作废正式预测前必须明确确认。")
    reason = _require_text(body.get("reason"), "作废原因", max_length=1000)
    path = _prediction_record_path(prediction_id)
    storage = _formal_prediction_storage()
    with _path_lock(path):
        record = storage.read_json(path, None)
        if not isinstance(record, dict):
            raise FileNotFoundError("正式预测不存在。")
        if not record.get("voided_at"):
            at = now_iso()
            record["voided_at"] = at
            record["void_reason"] = reason
            record["updated_at"] = at
            record["audit"].setdefault("events", []).append({"event": "prediction_voided", "at": at, "reason": reason})
            storage.write_json(path, record)
    return {"ok": True, "prediction": _public_formal_prediction(record)}


def append_score_override(run_id: str, body: dict[str, Any]) -> dict[str, Any]:
    run = _read_score_run_raw(run_id)
    if run.get("prediction_link"):
        raise ValueError("这条评分已经绑定正式预测，不能再纠偏改变历史依据。请重新评分并创建新的预测版本。")
    return _score_history_append_override(run_id, body)


def delete_prediction_record(path_text: str) -> dict[str, Any]:
    raise ValueError("正式预测与兼容 Markdown 均禁止硬删除。正式记录请使用带原因的作废；旧 Markdown 仅只读兼容。")


def delete_cheat_script(path_text: str) -> dict[str, Any]:
    relative_path = relative_to_root(safe_project_path(path_text))
    if FORMAL_PREDICTIONS_DIR.exists():
        for record_path in FORMAL_PREDICTIONS_DIR.glob("pr_*/record.json"):
            record = _formal_prediction_storage().read_json(record_path, None)
            if not isinstance(record, dict):
                continue
            for version in _read_prediction_versions(record):
                if str((version.get("draft_identity") or {}).get("script_path") or "") == relative_path:
                    raise ValueError("这篇最终稿已绑定不可变正式预测，不能删除。")
    return _legacy_delete_cheat_script(path_text)
