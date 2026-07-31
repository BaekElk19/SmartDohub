# part 04_blind_scoring.py
BLIND_SCORE_SYSTEM_PROMPT = """你是 SmartDohub 的隔离盲评分器。只能依据本次请求中的稿件快照、内容形态和 rubric 定义判断内容结构质量。不得推测或引用历史表现、流量、评论、复盘、Persona、benchmark 或任何发布后信息。逐维引用稿件中的具体证据，严格返回符合 required_json_schema 的 JSON；不要返回 composite。"""

BLIND_SCORE_REQUEST_KEYS = {"draft_snapshot", "content_form", "target_form", "llm"}
BLIND_SCORE_PAYLOAD_KEYS = {
    "draft_snapshot",
    "content_form",
    "target_form",
    "rubric_version",
    "rubric_definition",
    "required_json_schema",
    "model_selection",
}
BLIND_CONFIDENCE_VALUES = {"high", "medium", "low"}


def _exact_object(value: Any, expected_keys: set[str], label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} 必须是对象。")
    actual = set(str(key) for key in value)
    if actual != expected_keys:
        missing = sorted(expected_keys - actual)
        unexpected = sorted(actual - expected_keys)
        raise ValueError(f"{label} 字段不完整。missing={missing}, unexpected={unexpected}")
    return value


def _active_clean_rubric(target_form: str) -> dict[str, Any]:
    """Build the blind rubric only from tracked profile definitions and rubric text."""
    profile = get_profile(target_form)
    requested_version = profile_rubric_version(target_form)
    rubric_text = profile_rubric_text(target_form, requested_version)
    sections = list(re.finditer(r"(?ms)^##\s+(v[^\s]+)\s*$\s*(.*?)(?=^##\s+v|\Z)", rubric_text))
    if not sections:
        raise ValueError(f"{target_form} rubric 缺少版本段。")
    active = next((section for section in sections if section.group(1).strip() == requested_version), sections[-1])
    rubric_version = active.group(1).strip()
    guidance = active.group(2).strip()
    if not guidance:
        raise ValueError(f"{target_form} rubric {rubric_version} 为空。")
    dimensions = {
        dim_id: {
            "label": str(config["label"]),
            "description": str(config["description"]),
            "minimum": int(config["min"]),
            "maximum": int(config["max"]),
            "weakness_threshold": int(config["weakness_threshold"]),
        }
        for dim_id, config in profile_dimensions(target_form, rubric_version).items()
    }
    return {
        "rubric_version": rubric_version,
        "definition": {
            "dimensions": dimensions,
            "guidance": guidance,
        },
    }


def _blind_score_schema(target_form: str, rubric_version: str | None = None) -> dict[str, Any]:
    dimension_properties = {
        dim_id: {
            "type": "object",
            "required": ["score", "confidence", "reason"],
            "additionalProperties": False,
            "properties": {
                "score": {"type": "integer", "minimum": int(config["min"]), "maximum": int(config["max"])},
                "confidence": {"type": "string", "enum": sorted(BLIND_CONFIDENCE_VALUES)},
                "reason": {"type": "string", "minLength": 1, "description": "引用稿件具体词句、结构或场景的理由"},
            },
        }
        for dim_id, config in profile_dimensions(target_form, rubric_version).items()
    }
    return {
        "type": "object",
        "required": ["dimensions", "summary", "revision_notes"],
        "additionalProperties": False,
        "properties": {
            "dimensions": {
                "type": "object",
                "required": list(dimension_properties),
                "additionalProperties": False,
                "properties": dimension_properties,
            },
            "summary": {"type": "string", "minLength": 1},
            "revision_notes": {
                "type": "array",
                "minItems": 1,
                "maxItems": 6,
                "items": {"type": "string", "minLength": 1},
            },
        },
    }


def build_blind_score_request(body: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    _exact_object(body, BLIND_SCORE_REQUEST_KEYS, "blind score 请求")
    target_form = canonical_target_form(body.get("target_form"))
    content_form = canonical_target_form(body.get("content_form"))
    if content_form != target_form:
        raise ValueError("content_form 与 target_form 必须一致。")

    snapshot = _exact_object(body.get("draft_snapshot"), {"title", "content"}, "draft_snapshot")
    title = str(snapshot.get("title") or "").strip()
    content = str(snapshot.get("content") or "").strip()
    if not content:
        raise ValueError("稿件内容不能为空。")
    if len(content) > 60000:
        raise ValueError("稿件超过 60000 字，请拆分后评分。")

    llm_selection = _exact_object(body.get("llm"), {"profile_id"}, "llm")
    profile_id = str(llm_selection.get("profile_id") or "").strip()
    if not profile_id:
        raise ValueError("必须显式选择模型预设。")

    rubric = _active_clean_rubric(target_form)
    payload = {
        "draft_snapshot": {"title": title, "content": content},
        "content_form": content_form,
        "target_form": target_form,
        "rubric_version": rubric["rubric_version"],
        "rubric_definition": rubric["definition"],
        "required_json_schema": _blind_score_schema(target_form, rubric["rubric_version"]),
        "model_selection": {"profile_id": profile_id},
    }
    if set(payload) != BLIND_SCORE_PAYLOAD_KEYS:
        raise RuntimeError("blind scoring payload 边界被意外修改。")
    return payload, {"profile_id": profile_id}


def _validate_blind_score_result(target_form: str, value: Any, rubric_version: str | None = None) -> dict[str, Any]:
    result = _exact_object(value, {"dimensions", "summary", "revision_notes"}, "模型评分结果")
    expected_dimensions = set(profile_dimensions(target_form, rubric_version))
    raw_dimensions = _exact_object(result.get("dimensions"), expected_dimensions, "dimensions")
    dimensions: dict[str, dict[str, Any]] = {}
    for dim_id, config in profile_dimensions(target_form, rubric_version).items():
        raw = _exact_object(raw_dimensions.get(dim_id), {"score", "confidence", "reason"}, f"dimensions.{dim_id}")
        score = raw.get("score")
        if type(score) is not int or score < int(config["min"]) or score > int(config["max"]):
            raise ValueError(f"dimensions.{dim_id}.score 必须是 {config['min']} 到 {config['max']} 的整数。")
        confidence = str(raw.get("confidence") or "").strip()
        if confidence not in BLIND_CONFIDENCE_VALUES:
            raise ValueError(f"dimensions.{dim_id}.confidence 必须是 high / medium / low。")
        reason = str(raw.get("reason") or "").strip()
        if not reason:
            raise ValueError(f"dimensions.{dim_id}.reason 不能为空。")
        dimensions[dim_id] = {"score": score, "confidence": confidence, "reason": reason}

    summary = str(result.get("summary") or "").strip()
    if not summary:
        raise ValueError("summary 不能为空。")
    revision_notes = result.get("revision_notes")
    if not isinstance(revision_notes, list) or not 1 <= len(revision_notes) <= 6:
        raise ValueError("revision_notes 必须包含 1 到 6 条建议。")
    clean_notes = [str(item or "").strip() for item in revision_notes]
    if any(not item for item in clean_notes):
        raise ValueError("revision_notes 不能包含空项。")
    return {"dimensions": dimensions, "summary": summary, "revision_notes": clean_notes}


async def blind_score_snapshot(body: dict[str, Any]) -> dict[str, Any]:
    blind_payload, llm_selection = build_blind_score_request(body)
    raw = await call_llm_json(
        BLIND_SCORE_SYSTEM_PROMPT,
        blind_payload,
        max_tokens=2600,
        timeout_override=180,
        llm_selection=llm_selection,
    )
    llm = raw.pop("_llm", None)
    validated = _validate_blind_score_result(blind_payload["target_form"], raw, blind_payload["rubric_version"])
    scores = {dim_id: item["score"] for dim_id, item in validated["dimensions"].items()}
    composite = composite_from_profile_scores(blind_payload["target_form"], scores, blind_payload["rubric_version"])
    weakest = sorted(scores, key=lambda dim_id: (scores[dim_id], list(scores).index(dim_id)))[:2]
    content = blind_payload["draft_snapshot"]["content"]
    return {
        "ok": True,
        "preview_id": str(uuid.uuid4()),
        "assessment_scope": "content_structure_quality_only",
        "target_form": blind_payload["target_form"],
        "content_form": blind_payload["content_form"],
        "rubric_version": blind_payload["rubric_version"],
        "draft_hash": hashlib.sha256(content.encode("utf-8")).hexdigest()[:12],
        "dimensions": validated["dimensions"],
        "scores": scores,
        "composite": composite,
        "weakest_dimensions": weakest,
        "summary": validated["summary"],
        "revision_notes": validated["revision_notes"],
        "llm": llm,
        "persistence": {"saved": False, "kind": "temporary_preview"},
        "boundary": {
            "implementation": "native_blind_scoring",
            "input_fields": sorted(BLIND_SCORE_PAYLOAD_KEYS),
            "excluded": ["history", "predictions", "retros", "comments", "persona", "benchmark_performance", "post_publish_metrics"],
        },
    }


async def revise_scored_snapshot(body: dict[str, Any]) -> dict[str, Any]:
    allowed = {"draft_snapshot", "target_form", "target_dimensions", "scores", "score_reasons", "llm"}
    _exact_object(body, allowed, "blind revision 请求")
    target_form = canonical_target_form(body.get("target_form"))
    snapshot = _exact_object(body.get("draft_snapshot"), {"title", "content"}, "draft_snapshot")
    content = str(snapshot.get("content") or "").strip()
    if not content:
        raise ValueError("修订稿内容不能为空。")
    scores = coerce_profile_scores(target_form, body.get("scores"))
    dims = profile_dimensions(target_form)
    raw_targets = body.get("target_dimensions")
    if not isinstance(raw_targets, list):
        raise ValueError("target_dimensions 必须是数组。")
    targets = [str(item) for item in raw_targets if str(item) in dims]
    targets = list(dict.fromkeys(targets))
    if not targets:
        raise ValueError("请至少选择一个有效弱项。")
    reasons = body.get("score_reasons")
    if not isinstance(reasons, dict):
        raise ValueError("score_reasons 必须是对象。")
    clean_reasons = {dim_id: str(reasons.get(dim_id) or "") for dim_id in dims}
    llm_selection = _exact_object(body.get("llm"), {"profile_id"}, "llm")
    if not str(llm_selection.get("profile_id") or "").strip():
        raise ValueError("必须显式选择模型预设。")
    rubric = _active_clean_rubric(target_form)
    prompt = load_profile_prompt(target_form, "revise_by_dimensions")
    result = await call_llm_json(
        prompt["system"],
        {
            "task": "revise_temporary_snapshot_by_weak_dimensions",
            "target_form": target_form,
            "title": str(snapshot.get("title") or "").strip(),
            "script_text": content,
            "rubric_version": rubric["rubric_version"],
            "rubric_definition": rubric["definition"],
            "target_dimensions": targets,
            "current_scores": scores,
            "score_reasons": clean_reasons,
            "revision_rules": get_profile(target_form)["revision_rules"],
            "required_json_schema": prompt["required_json_schema"],
        },
        max_tokens=3200,
        timeout_override=180,
        llm_selection=llm_selection,
    )
    revised = str(result.get("revised_text") or result.get("revised_markdown") or "").strip()
    if not revised:
        raise ValueError("AI 没有返回可用修订稿。")
    return {
        "ok": True,
        "title": str(result.get("title") or snapshot.get("title") or "").strip(),
        "target_dimensions": targets,
        "change_plan": [str(item) for item in result.get("change_plan", []) if str(item).strip()] if isinstance(result.get("change_plan"), list) else [],
        "risk_notes": [str(item) for item in result.get("risk_notes", []) if str(item).strip()] if isinstance(result.get("risk_notes"), list) else [],
        "revised_markdown": revised,
        "llm": result.get("_llm"),
        "persistence": {"saved": False, "kind": "temporary_revision"},
    }
