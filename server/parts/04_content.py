# part 04_content.py
def get_script_payload(script_path_text: str) -> dict[str, Any]:
    script_path = safe_project_path(script_path_text)
    try:
        script_path.relative_to(SCRIPTS_DIR.resolve())
    except ValueError:
        raise ValueError("脚本必须位于 scripts/ 目录。")
    if not script_path.exists() or not script_path.is_file():
        raise FileNotFoundError("脚本文件不存在。")
    full_text = read_text(script_path)
    front_matter, script_text = parse_front_matter(full_text)
    target_form = infer_script_target_form(front_matter, full_text)
    rubric_version = front_matter.get("rubric_version") if front_matter else None
    body_hash = script_body_hash(script_text)
    return {
        "path": relative_to_root(script_path),
        "title": script_path.stem,
        "text": script_text,
        "content": script_text,
        "front_matter": front_matter,
        "target_form": target_form,
        "rubric_profile": target_form,
        "rubric_version": rubric_version,
        "legacy_inferred": not bool(front_matter.get("target_form")),
        "hash": body_hash,
        "body_hash": body_hash,
        "full_hash": hashlib.sha256(full_text.encode("utf-8")).hexdigest()[:12],
        "char_count": len(script_text),
    }


def read_script_score_cache() -> dict[str, Any]:
    cache = read_json(SCRIPT_SCORE_CACHE_PATH, {})
    return cache if isinstance(cache, dict) else {}


def cached_script_score(relative_path: str, script_hash: str | None = None, target_form: Any = "douyin_speech") -> dict[str, Any] | None:
    item = read_script_score_cache().get(relative_path)
    if not isinstance(item, dict):
        return None
    target = canonical_target_form(target_form, required=False)
    if "profiles" in item:
        item = item.get("profiles", {}).get(target)
        if not isinstance(item, dict):
            return None
    elif item.get("scores"):
        if target != "douyin_speech":
            return None
        item = {**item, "legacy_dimensions": True, "target_form": "douyin_speech", "rubric_profile": "douyin_speech"}
    current_version = profile_rubric_version(target)
    if item.get("rubric_version") and item.get("rubric_version") != current_version:
        return None
    if script_hash and item.get("script_hash") and item.get("script_hash") != script_hash:
        return None
    return item


def save_script_score_cache(script: dict[str, Any], score_result: dict[str, Any], target_form: Any = "douyin_speech") -> dict[str, Any]:
    relative_path = str(script.get("path") or "")
    if not relative_path:
        return score_result
    target = canonical_target_form(target_form, required=False)
    state = read_json(CHEAT_STATE_PATH, {})
    cache = read_script_score_cache()
    existing = cache.get(relative_path)
    if not isinstance(existing, dict) or "profiles" not in existing:
        existing = {"profiles": {}}
    entry = {
        "scores": score_result.get("scores") or {},
        "composite": score_result.get("composite"),
        "reasons": score_result.get("reasons") if isinstance(score_result.get("reasons"), dict) else {},
        "summary": str(score_result.get("summary") or ""),
        "revision_notes": score_result.get("revision_notes") if isinstance(score_result.get("revision_notes"), list) else [],
        "llm": score_result.get("llm"),
        "script_hash": script.get("hash"),
        "target_form": target,
        "rubric_profile": target,
        "rubric_version": profile_rubric_version(target, state),
        "updated_at": now_iso(),
    }
    existing["profiles"][target] = entry
    cache[relative_path] = existing
    SCRIPT_SCORE_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCRIPT_SCORE_CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2, default=json_default), encoding="utf-8")
    return entry


async def ai_score_script(body: dict[str, Any]) -> dict[str, Any]:
    target_form = canonical_target_form(body.get("target_form"))
    script = get_script_payload(str(body.get("script_path") or ""))
    state = read_json(CHEAT_STATE_PATH, {})
    prompt = load_profile_prompt(target_form, "score_script")
    system_prompt = prompt["system"]
    result = await call_llm_json(
        system_prompt,
        {
            "task": "score_script",
            "target_form": target_form,
            "rubric_profile": target_form,
            "dimensions": profile_dimension_labels(target_form),
            "profile_dimensions": profile_dimensions(target_form),
            "rubric_version": profile_rubric_version(target_form, state),
            "rubric_text": profile_rubric_text(target_form)[:18000],
            "script_path": script["path"],
            "script_text": script["text"],
            "required_json_schema": prompt["required_json_schema"],
        },
        llm_selection=body.get("llm"),
    )
    scores = coerce_profile_scores(target_form, result.get("scores"))
    response = {
        "ok": True,
        "target_form": target_form,
        "scores": scores,
        "composite": composite_from_profile_scores(target_form, scores),
        "reasons": result.get("reasons") if isinstance(result.get("reasons"), dict) else {},
        "summary": str(result.get("summary") or ""),
        "revision_notes": result.get("revision_notes") if isinstance(result.get("revision_notes"), list) else [],
        "llm": result.get("_llm"),
    }
    save_script_score_cache(script, response, target_form)
    return response


async def ai_revise_script_by_dimensions(body: dict[str, Any]) -> dict[str, Any]:
    target_form = canonical_target_form(body.get("target_form"))
    script = get_script_payload(str(body.get("script_path") or ""))
    state = read_json(CHEAT_STATE_PATH, {})
    profile = get_profile(target_form)
    dims = profile_dimensions(target_form)
    scores = coerce_profile_scores(target_form, body.get("scores"))

    raw_dimensions = body.get("target_dimensions")
    target_dimensions: list[str] = []
    if isinstance(raw_dimensions, list):
        for value in raw_dimensions:
            dim = str(value or "").strip()
            if dim in dims and dim not in target_dimensions:
                target_dimensions.append(dim)
    if not target_dimensions:
        target_dimensions = [dim for dim, conf in dims.items() if int(scores.get(dim, 0) or 0) <= int(conf["weakness_threshold"])]
    if not target_dimensions:
        target_dimensions = sorted(dims, key=lambda dim: int(scores.get(dim, 0) or 0))[:2]

    script_text = str(body.get("script_text") or script["text"]).strip()
    if not script_text:
        raise ValueError("修订稿内容不能为空。")

    prompt = load_profile_prompt(target_form, "revise_by_dimensions")
    system_prompt = prompt["system"]
    result = await call_llm_json(
        system_prompt,
        {
            "task": "revise_script_by_weak_dimensions",
            "target_form": target_form,
            "script_path": script["path"],
            "title": body.get("title") or script["title"],
            "rubric_version": profile_rubric_version(target_form, state),
            "dimensions": profile_dimension_labels(target_form),
            "profile_dimensions": dims,
            "target_dimensions": target_dimensions,
            "current_scores": scores,
            "score_reasons": body.get("score_reasons") if isinstance(body.get("score_reasons"), dict) else {},
            "rubric_text": profile_rubric_text(target_form)[:12000],
            "script_text": script_text,
            "revision_rules": profile["revision_rules"],
            "revision_actions": profile["revision_actions"],
            "required_json_schema": prompt["required_json_schema"],
        },
        max_tokens=2800,
        timeout_override=180,
        llm_selection=body.get("llm"),
    )

    revised_markdown = str(result.get("revised_text") or result.get("revised_markdown") or "").strip()
    if not revised_markdown:
        raise ValueError("AI 没有返回可用修订稿。")

    returned_dimensions = result.get("target_dimensions")
    if not isinstance(returned_dimensions, list):
        returned_dimensions = target_dimensions

    return {
        "ok": True,
        "target_form": target_form,
        "title": str(result.get("title") or body.get("title") or script["title"]).strip(),
        "target_dimensions": [str(dim) for dim in returned_dimensions if str(dim) in dims],
        "changed_dimensions": [str(dim) for dim in (result.get("changed_dimensions") or returned_dimensions) if str(dim) in dims],
        "change_plan": result.get("change_plan") if isinstance(result.get("change_plan"), list) else [],
        "dimension_targets": result.get("dimension_targets") if isinstance(result.get("dimension_targets"), dict) else {},
        "risk_notes": result.get("risk_notes") if isinstance(result.get("risk_notes"), list) else [],
        "revised_markdown": revised_markdown,
        "revised_text": revised_markdown,
        "source_path": script["path"],
        "llm": result.get("_llm"),
    }


async def ai_score_candidate(candidate_id: str, target_form: Any, llm_selection: Any = None) -> dict[str, Any]:
    target_form = canonical_target_form(target_form)
    candidate = get_candidate_payload(candidate_id)
    state = read_json(CHEAT_STATE_PATH, {})
    prompt = load_profile_prompt(target_form, "score_candidate")
    system_prompt = prompt["system"]
    source_platform = candidate_source_platform(candidate)
    result = await call_llm_json(
        system_prompt,
        {
            "task": "score_candidate_material",
            "target_form": target_form,
            "rubric_profile": target_form,
            "dimensions": profile_dimension_labels(target_form),
            "profile_dimensions": profile_dimensions(target_form),
            "rubric_version": profile_rubric_version(target_form, state),
            "rubric_text": profile_rubric_text(target_form)[:18000],
            "source_platform": source_platform,
            "source_type": candidate.get("category") or source_platform,
            "candidate": {
                "id": candidate.get("id"),
                "title": candidate.get("title"),
                "tier": candidate.get("tier"),
                "source": candidate.get("source"),
                "category": candidate.get("category"),
                "note": candidate.get("note"),
                "body": str(candidate.get("body") or "")[:18000],
            },
            "required_json_schema": prompt["required_json_schema"],
        },
        llm_selection=llm_selection,
    )
    scores = coerce_profile_scores(target_form, result.get("scores"))
    return {
        "ok": True,
        "target_form": target_form,
        "candidate_id": candidate.get("id"),
        "scores": scores,
        "composite": composite_from_profile_scores(target_form, scores),
        "reasons": result.get("reasons") if isinstance(result.get("reasons"), dict) else {},
        "summary": str(result.get("summary") or ""),
        "fit_reason": str(result.get("fit_reason") or result.get("summary") or ""),
        "revision_notes": result.get("revision_notes") if isinstance(result.get("revision_notes"), list) else [],
        "llm": result.get("_llm"),
    }


async def ai_score_candidates_batch(body: dict[str, Any]) -> dict[str, Any]:
    target_form = canonical_target_form(body.get("target_form"))
    raw_ids = body.get("candidate_ids")
    if not isinstance(raw_ids, list):
        raise ValueError("candidate_ids 必须是数组。")

    candidate_ids: list[str] = []
    for value in raw_ids:
        candidate_id = str(value or "").strip()
        if candidate_id and candidate_id not in candidate_ids:
            candidate_ids.append(candidate_id)

    if not candidate_ids:
        raise ValueError("请至少选择 1 篇素材。")

    llm_selection = body.get("llm")
    settled = await asyncio.gather(*(ai_score_candidate(candidate_id, target_form, llm_selection=llm_selection) for candidate_id in candidate_ids), return_exceptions=True)
    successes: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []

    for candidate_id, item in zip(candidate_ids, settled):
        if isinstance(item, Exception):
            failures.append({"candidate_id": candidate_id, "error": str(item)})
            continue
        try:
            saved = update_candidate_score(candidate_id, {"scores": item.get("scores") or {}, "target_form": target_form})
            successes.append({
                "candidate_id": candidate_id,
                "title": (saved.get("candidate") or {}).get("title"),
                "scores": item.get("scores") or {},
                "composite": saved.get("composite"),
                "summary": item.get("summary") or "",
                "revision_notes": item.get("revision_notes") or [],
                "llm": item.get("llm"),
            })
        except Exception as exc:
            failures.append({"candidate_id": candidate_id, "error": str(exc)})

    return {
        "ok": True,
        "target_form": target_form,
        "success_count": len(successes),
        "failure_count": len(failures),
        "results": successes,
        "failures": failures,
        "candidates": parse_candidates_md(),
    }


def _compose_candidate_material(candidate: dict[str, Any], max_body_chars: int = 1000) -> dict[str, Any]:
    source_platform = candidate_source_platform(candidate)
    summary = str(
        candidate.get("snapshot_text")
        or extract_markdown_summary(str(candidate.get("body") or ""), str(candidate.get("title") or ""))
    ).strip()
    body = extract_candidate_compose_excerpt(candidate, max_body_chars)
    return {
        "id": candidate.get("id"),
        "title": candidate.get("title"),
        "tier": candidate.get("tier"),
        "source": candidate.get("source"),
        "source_platform": source_platform,
        "source_type": candidate.get("category") or source_platform,
        "category": candidate.get("category"),
        "note": candidate.get("note"),
        "composite_score": candidate.get("composite_score"),
        "dimension_scores": candidate.get("dimension_scores") or {},
        "summary": summary,
        "body": body,
    }


def candidate_source_platform(candidate: dict[str, Any]) -> str:
    text = " ".join(str(candidate.get(key) or "") for key in ("source", "category", "body", "snapshot_text")).lower()
    if "wechat" in text or "mp.weixin" in text or "公众号" in text:
        return "wechat"
    if "douyin" in text or "抖音" in text:
        return "douyin"
    if "manual" in text:
        return "manual"
    return "markdown"


def append_derivation(candidate_id: str, record: dict[str, Any]) -> dict[str, Any]:
    candidate_id = sanitize_slug(candidate_id, "candidate")
    DERIVATIONS_DIR.mkdir(parents=True, exist_ok=True)
    path = DERIVATIONS_DIR / f"{candidate_id}.json"
    with DERIVATION_LOCK:
        payload = read_json(path, {})
        if not isinstance(payload, dict):
            payload = {}
        records = payload.setdefault("derivations", [])
        if not isinstance(records, list):
            records = []
            payload["derivations"] = records
        records.append({**record, "id": uuid.uuid4().hex[:12]})
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=json_default), encoding="utf-8")
    return payload


async def compose_script_from_candidates(body: dict[str, Any]) -> dict[str, Any]:
    target_form = canonical_target_form(body.get("target_form"))
    raw_ids = body.get("candidate_ids")
    if not isinstance(raw_ids, list):
        raise ValueError("candidate_ids 必须是数组。")

    candidate_ids: list[str] = []
    for value in raw_ids:
        candidate_id = str(value or "").strip()
        if candidate_id and candidate_id not in candidate_ids:
            candidate_ids.append(candidate_id)

    if len(candidate_ids) < 2:
        raise ValueError("至少选择 2 篇素材，建议 3 到 4 篇。")
    if len(candidate_ids) > 4:
        raise ValueError("一次最多综合 4 篇素材，避免主题被稀释。")

    candidates = [get_candidate_payload(candidate_id) for candidate_id in candidate_ids]
    state = read_json(CHEAT_STATE_PATH, {})
    profile = get_profile(target_form)
    desired_title = str(body.get("title") or "").strip()
    goal = str(body.get("goal") or "").strip()

    prompt = load_profile_prompt(target_form, "compose")
    system_prompt = prompt["system"]
    result = await call_llm_json(
        system_prompt,
        {
            "task": "compose_script_from_candidates",
            "target_form": target_form,
            "rubric_profile": target_form,
            "rubric_version": profile_rubric_version(target_form, state),
            "dimensions": profile_dimension_labels(target_form),
            "profile_dimensions": profile_dimensions(target_form),
            "rubric_text": profile_rubric_text(target_form)[:4000],
            "compose_requirements": profile["compose_requirements"],
            "goal": goal,
            "desired_title": desired_title,
            "candidate_count": len(candidates),
            "selected_candidates": [_compose_candidate_material(candidate) for candidate in candidates],
            "required_json_schema": prompt["required_json_schema"],
        },
        max_tokens=1800,
        timeout_override=180,
        llm_selection=body.get("llm"),
    )

    resolved_title = str(result.get("title") or desired_title or "综合稿").strip() or "综合稿"
    draft_markdown = str(result.get("script_text") or result.get("draft_markdown") or "").strip()
    if not draft_markdown:
        raise ValueError("AI 没有返回可保存的稿件内容。")

    created = create_cheat_script({
        "title": resolved_title,
        "content": draft_markdown,
        "target_form": target_form,
    })
    for candidate_id in candidate_ids:
        append_derivation(candidate_id, {
            "target_form": target_form,
            "script_path": created.get("path"),
            "title": resolved_title,
            "created_at": now_iso(),
            "source_candidate_ids": candidate_ids,
        })
    return {
        "ok": True,
        "target_form": target_form,
        "script": created.get("script"),
        "path": created.get("path"),
        "title": resolved_title,
        "candidate_ids": candidate_ids,
        "angle": str(result.get("angle") or ""),
        "outline": result.get("outline") if isinstance(result.get("outline"), list) else [],
        "dimension_targets": result.get("dimension_targets") if isinstance(result.get("dimension_targets"), dict) else {},
        "llm": result.get("_llm"),
    }


async def ai_prediction_draft(body: dict[str, Any]) -> dict[str, Any]:
    target_form = canonical_target_form(body.get("target_form"))
    script = get_script_payload(str(body.get("script_path") or ""))
    state = read_json(CHEAT_STATE_PATH, {})
    profile = get_profile(target_form)
    scores = coerce_profile_scores(target_form, body.get("scores"))
    prompt = load_profile_prompt(target_form, "prediction_draft")
    system_prompt = prompt["system"]
    result = await call_llm_json(
        system_prompt,
        {
            "task": "prediction_draft",
            "target_form": target_form,
            "dimensions": profile_dimension_labels(target_form),
            "profile_dimensions": profile_dimensions(target_form),
            "scores": scores,
            "composite": composite_from_profile_scores(target_form, scores),
            "state": {
                "rubric_version": profile_rubric_version(target_form, state),
                "target_form": target_form,
                "calibration_samples": profile_state(state, target_form).get("calibration_samples") or 0,
                "confidence": confidence_label(int(profile_state(state, target_form).get("calibration_samples") or 0)),
                "baseline_plays": state.get("baseline_plays"),
                "benchmark_status": profile_state(state, target_form).get("benchmark_status"),
                "benchmark_name": profile_state(state, target_form).get("benchmark_name"),
                "cold_start_strategy": profile["cold_start_strategy"],
            },
            "bucket_labels": profile["bucket_labels"],
            "retro_fields": profile["retro_fields"],
            "rubric_text": profile_rubric_text(target_form)[:16000],
            "benchmark_text": profile_benchmark_text(target_form)[:8000],
            "script_path": script["path"],
            "script_text": script["text"],
            "required_json_schema": prompt["required_json_schema"],
        },
        max_tokens=2600,
        llm_selection=body.get("llm"),
    )
    clean_probability_map = validate_prediction_probabilities(result.get("probabilities"), list(profile["bucket_labels"]))
    clean_probabilities = [{"label": label, "value": clean_probability_map[label]} for label in profile["bucket_labels"]]

    return {
        "ok": True,
        "target_form": target_form,
        "title": str(result.get("title") or script["title"]),
        "bucket": str(result.get("bucket") or "基础盘"),
        "probabilities": clean_probabilities,
        "reason": str(result.get("reason") or ""),
        "factors": str(result.get("factors") or ""),
        "anchors": str(result.get("anchors") or ""),
        "counterfactuals": str(result.get("counterfactuals") or ""),
        "hypothesis": str(result.get("hypothesis") or ""),
        "llm": result.get("_llm"),
    }


def sanitize_slug(value: str, fallback: str = "draft") -> str:
    slug = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", (value or "").strip(), flags=re.UNICODE)
    slug = re.sub(r"_+", "_", slug).strip("_")
    return (slug or fallback)[:32]


def parse_profile_dimension_scores(target_form: Any, text: str) -> dict[str, int]:
    dims = profile_dimensions(target_form)
    scores: dict[str, int] = {}
    if not text:
        return scores
    dim_pattern = "|".join(re.escape(dim_id) for dim_id in sorted(dims, key=len, reverse=True))
    if not dim_pattern:
        return scores
    for match in re.finditer(rf"(?<![A-Za-z0-9_])({dim_pattern})\s*=\s*(-?\d+)(?![A-Za-z0-9_])", text):
        dim = match.group(1)
        value = int(match.group(2))
        if int(dims[dim]["min"]) <= value <= int(dims[dim]["max"]):
            scores[dim] = value
    return scores


def parse_dimension_scores(text: str, target_form: Any = "douyin_speech") -> dict[str, int]:
    return parse_profile_dimension_scores(target_form, text)


def collapse_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def extract_markdown_section(text: str, headings: list[str]) -> str:
    for heading in headings:
        match = re.search(rf"(?ms)^##\s*{re.escape(heading)}\s*$([\s\S]*?)(?=^##\s+|\Z)", text or "")
        if match:
            return match.group(1).strip()
    return ""


def extract_markdown_field(text: str, field_name: str) -> str:
    match = re.search(rf"(?m)^\s*[-*]?\s*{re.escape(field_name)}[:：]\s*(.+?)\s*$", text or "")
    return collapse_whitespace(match.group(1)) if match else ""


def extract_markdown_summary(text: str, fallback_title: str) -> str:
    summary_section = extract_markdown_section(text, ["摘要", "Summary"])
    if summary_section:
        summary_lines = [collapse_whitespace(re.sub(r"^[-*]\s*", "", line)) for line in summary_section.splitlines() if line.strip()]
        summary = collapse_whitespace(" ".join(summary_lines[:4]))
        if summary and summary not in {"-", "N/A"}:
            return summary[:240]

    body_section = extract_markdown_section(text, ["正文", "内容"])
    if body_section:
        paragraphs = [collapse_whitespace(line) for line in re.split(r"\n\s*\n", body_section) if collapse_whitespace(line)]
        for paragraph in paragraphs:
            if len(paragraph) >= 12:
                return paragraph[:240]

    compact_text = collapse_whitespace((text or "").replace("\n", " "))
    for marker in ["## 摘要", "## 正文", "## 内容"]:
        if marker in compact_text:
            compact_section = compact_text.split(marker, 1)[1]
            compact_section = re.split(r"\s+##\s+", compact_section, maxsplit=1)[0]
            compact_section = collapse_whitespace(compact_section)
            compact_section = re.sub(r"^[-:：\s]+", "", compact_section).strip()
            if compact_section and compact_section != fallback_title:
                return compact_section[:240]

    plain_lines = []
    for line in text.splitlines():
        if re.match(r"^\s*-\s+\*\*[^*]+\*\*:", line):
            continue
        clean = collapse_whitespace(re.sub(r"^[>*\-\s]+", "", line))
        if not clean or clean.startswith("#"):
            continue
        if any(token in clean for token in ["平台：", "类型：", "URL：", "作者：", "发布时间："]):
            continue
        if "## 正文" in clean:
            clean = collapse_whitespace(clean.split("## 正文", 1)[1])
        elif "## 摘要" in clean:
            clean = collapse_whitespace(clean.split("## 摘要", 1)[1])
        clean = re.sub(r"^[-:：\s]+", "", clean).strip()
        if not clean:
            continue
        plain_lines.append(clean)
    summary = collapse_whitespace(" ".join(plain_lines[:3]))
    return (summary or fallback_title)[:240]


def infer_markdown_candidate_metadata(text: str, filename: str, title: str) -> dict[str, str]:
    url = extract_markdown_field(text, "URL")
    author = extract_markdown_field(text, "作者")
    platform = extract_markdown_field(text, "平台")
    article_type = extract_markdown_field(text, "类型")
    content_lower = (text or "").lower()
    category = "markdown"
    source = "imported-md"
    note = f"来源文件：{filename}"

    if "mp.weixin.qq.com" in content_lower or "微信公众号" in platform:
        category = "wechat"
        source = "imported-md:wechat"
        note = f"公众号：{author}" if author else "来源：微信公众号"
    elif "douyin.com" in content_lower or platform == "抖音":
        category = "douyin"
        source = "imported-md:douyin"
        note = f"作者：{author}" if author else "来源：抖音"
    elif platform:
        category = sanitize_slug(platform, "markdown").lower()
        source = f"imported-md:{category}"
        note = f"来源：{platform}"
    elif article_type:
        note = article_type

    return {
        "title": title,
        "snapshot": extract_markdown_summary(text, title),
        "category": category,
        "source": source,
        "note": note,
        "url": url or filename,
    }


def extract_candidate_compose_excerpt(candidate: dict[str, Any], max_chars: int = 2200) -> str:
    body = str(candidate.get("body") or "").strip()
    title = str(candidate.get("title") or "").strip()
    summary = str(candidate.get("snapshot_text") or "").strip()

    body_section = extract_markdown_section(body, ["正文", "内容"])
    source_text = body_section or body
    source_text = re.sub(r"(?m)^\s*-\s+\*\*[^*]+\*\*:\s*.*$", "", source_text)
    source_text = re.sub(r"(?m)^\s*>\s?", "", source_text)
    source_text = collapse_whitespace(source_text)
    if title and source_text.startswith(title):
        source_text = collapse_whitespace(source_text[len(title):])
    if summary and source_text.startswith(summary):
        source_text = collapse_whitespace(source_text[len(summary):])
    if not source_text:
        source_text = summary or title
    return source_text[:max_chars].rstrip()


def parse_candidates_md() -> list[dict[str, Any]]:
    content = read_text(CANDIDATES_PATH)
    if not content.strip():
        return []

    entries: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    body_lines: list[str] = []
    snapshot_lines: list[str] = []

    def flush() -> None:
        nonlocal current, body_lines, snapshot_lines
        if current is None:
            return
        current["body"] = "\n".join(body_lines).strip()
        current["snapshot_text"] = collapse_whitespace(" ".join(snapshot_lines))
        if not current["snapshot_text"] or "## 来源" in current["snapshot_text"] or current["snapshot_text"].startswith("#"):
            current["snapshot_text"] = extract_markdown_summary(current["body"], current.get("title") or "")
        entries.append(current)
        current = None
        body_lines = []
        snapshot_lines = []

    for line in content.splitlines():
        match = re.match(r"^###\s+\[([^\]]+)\]\s+(.+)$", line)
        if match:
            flush()
            current = {
                "tier": match.group(1).strip(),
                "title": match.group(2).strip(),
                "id": None,
                "source": None,
                "category": None,
                "composite_score": None,
                "dimension_scores": {},
                "predicted_bucket": None,
                "note": "",
                "snapshot_text": "",
            }
            continue
        if current is None:
            continue

        body_lines.append(line)
        quote_match = re.match(r"^>\s?(.*)$", line)
        if quote_match:
            quote_text = collapse_whitespace(quote_match.group(1))
            if quote_text:
                snapshot_lines.append(quote_text)
        field = re.match(r"^-\s+\*\*([^*]+)\*\*:\s*(.*)$", line)
        if not field:
            continue
        key = field.group(1).strip().lower()
        value = field.group(2).strip()
        if key == "id":
            current["id"] = value
        elif key == "source":
            current["source"] = value
        elif key == "category":
            current["category"] = value
        elif key.startswith("composite"):
            score_match = re.search(r"([0-9]+(?:\.[0-9]+)?)", value)
            current["composite_score"] = float(score_match.group(1)) if score_match else None
            profile_match = re.search(r"\((douyin_speech|wechat_article):([^)\s]+)\)", line)
            parsed_target = profile_match.group(1) if profile_match else "douyin_speech"
            current["dimension_scores"] = parse_dimension_scores(value, parsed_target)
            if profile_match:
                scores_by_profile = current.setdefault("scores_by_profile", {})
                scores_by_profile[profile_match.group(1)] = {
                    "rubric_version": profile_match.group(2),
                    "composite": current["composite_score"],
                    "scores": parse_profile_dimension_scores(profile_match.group(1), value),
                }
        elif key == "predicted bucket":
            current["predicted_bucket"] = value
        elif key == "note":
            current["note"] = value
    flush()
    return entries


def get_candidate_payload(candidate_id: str) -> dict[str, Any]:
    candidate_id = str(candidate_id or "").strip()
    candidate = next((item for item in parse_candidates_md() if item.get("id") == candidate_id), None)
    if not candidate:
        raise FileNotFoundError("没有找到这个候选。")
    return candidate


def update_candidate_score(candidate_id: str, body: dict[str, Any]) -> dict[str, Any]:
    candidate_id = str(candidate_id or "").strip()
    if not candidate_id:
        raise ValueError("缺少候选 id。")
    content = read_text(CANDIDATES_PATH)
    if not content.strip():
        raise FileNotFoundError("候选池为空。")

    target_form = canonical_target_form(body.get("target_form"))
    state = read_json(CHEAT_STATE_PATH, {})
    scores = coerce_profile_scores(target_form, body.get("scores") or {})
    composite = composite_from_profile_scores(target_form, scores)
    rubric_version = profile_rubric_version(target_form, state)
    composite_line = f"- **composite ({target_form}:{rubric_version})**: {composite} ({profile_score_string(target_form, scores)})"
    lines = content.splitlines()
    output: list[str] = []
    section: list[str] = []
    updated = False

    def flush_section() -> None:
        nonlocal section, updated
        if not section:
            return
        section_text = "\n".join(section)
        if re.search(rf"^-\s+\*\*id\*\*:\s*{re.escape(candidate_id)}\s*$", section_text, re.MULTILINE):
            replaced = False
            new_section: list[str] = []
            for line in section:
                if re.match(rf"^-\s+\*\*composite\s+\({re.escape(target_form)}:[^)]+\)\*\*:", line):
                    new_section.append(composite_line)
                    replaced = True
                else:
                    new_section.append(line)
            if not replaced:
                insert_at = next(
                    (index for index, line in enumerate(new_section) if re.match(r"^-\s+\*\*predicted bucket\*\*:", line)),
                    len(new_section),
                )
                new_section.insert(insert_at, composite_line)
            section = new_section
            updated = True
        output.extend(section)
        section = []

    for line in lines:
        if re.match(r"^###\s+\[[^\]]+\]\s+.+$", line):
            flush_section()
        section.append(line)
    flush_section()

    if not updated:
        raise FileNotFoundError("没有找到这个候选。")
    CANDIDATES_PATH.write_text("\n".join(output).rstrip() + "\n", encoding="utf-8")
    candidate = next((item for item in parse_candidates_md() if item.get("id") == candidate_id), None)
    return {"ok": True, "candidate": candidate, "composite": composite, "scores": scores, "candidates": parse_candidates_md()}


def delete_candidate(candidate_id: str) -> dict[str, Any]:
    candidate_id = str(candidate_id or "").strip()
    if not candidate_id:
        raise ValueError("缺少候选 id。")
    content = read_text(CANDIDATES_PATH)
    if not content.strip():
        raise FileNotFoundError("候选池为空。")

    lines = content.splitlines()
    output: list[str] = []
    section: list[str] = []
    removed = False

    def flush_section() -> None:
        nonlocal section, removed
        if not section:
            return
        section_text = "\n".join(section)
        if re.search(rf"^-\s+\*\*id\*\*:\s*{re.escape(candidate_id)}\s*$", section_text, re.MULTILINE):
            removed = True
            section = []
            return
        output.extend(section)
        section = []

    for line in lines:
        if re.match(r"^###\s+\[[^\]]+\]\s+.+$", line):
            flush_section()
        section.append(line)
    flush_section()

    if not removed:
        raise FileNotFoundError("没有找到这个候选。")

    next_text = "\n".join(output).rstrip()
    CANDIDATES_PATH.write_text((next_text + "\n") if next_text else "", encoding="utf-8")
    return {"ok": True, "candidate_id": candidate_id, "candidates": parse_candidates_md()}


def parse_prediction(path: Path) -> dict[str, Any]:
    full_text = read_text(path)
    front_matter, content = parse_front_matter(full_text)
    title = path.stem
    first_heading = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
    if first_heading:
        title = first_heading.group(1).replace("— 预测日志", "").strip()
    reconstructed = bool(re.search(r"Prediction Basis\*\*:\s*reconstructed_post_publish|预测时数据状态\*\*:\s*\*\*not_blind", content, re.IGNORECASE))
    composite_match = re.search(r"composite\s*=\s*\*\*?([0-9]+(?:\.[0-9]+)?)", content, re.IGNORECASE)
    bucket_match = re.search(r"\*\*Bucket\*\*:\s*`?([^`\n]+)`?", content)
    script_match = re.search(r"\*\*Script Path\*\*:\s*([^\n]+)", content)
    platform_match = re.search(r"\*\*Platform\*\*:\s*([^\n]+)", content)
    retro_match = re.search(r"^##\s+复盘\s*$([\s\S]*)", content, re.MULTILINE)
    retro_text = retro_match.group(1).strip() if retro_match else ""
    has_retro_data = bool(retro_text and "待填" not in retro_text[:80])
    warnings: list[str] = []
    body_target = canonical_target_form(platform_match.group(1), required=False) if platform_match else "douyin_speech"
    target_form = canonical_target_form(front_matter.get("target_form"), required=False) if front_matter.get("target_form") else body_target
    if front_matter.get("target_form") and platform_match and target_form != body_target:
        warnings.append("front_matter_target_form_overrode_body_platform")
    return {
        "path": relative_to_root(path),
        "name": path.name,
        "title": title,
        "bucket": bucket_match.group(1).strip() if bucket_match else None,
        "composite": float(composite_match.group(1)) if composite_match else None,
        "script_path": script_match.group(1).strip() if script_match else None,
        "target_form": target_form,
        "platform": get_profile(target_form)["platform"],
        "rubric_profile": front_matter.get("rubric_profile") or target_form,
        "rubric_version": front_matter.get("rubric_version"),
        "legacy_inferred": not bool(front_matter.get("target_form")),
        "warnings": warnings,
        "has_retro": has_retro_data,
        "reconstructed": reconstructed,
        "updated_at": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
    }


def list_cheat_scripts() -> list[dict[str, Any]]:
    if not SCRIPTS_DIR.exists():
        return []
    scripts = []
    for path in sorted(SCRIPTS_DIR.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True):
        full_text = read_text(path)
        front_matter, text = parse_front_matter(full_text)
        target_form = infer_script_target_form(front_matter, full_text)
        title = path.stem
        heading = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
        if heading:
            title = heading.group(1).strip()
        script_hash = script_body_hash(text)
        scripts.append({
            "path": relative_to_root(path),
            "name": path.name,
            "title": title,
            "char_count": len(text),
            "target_form": target_form,
            "rubric_profile": target_form,
            "rubric_version": front_matter.get("rubric_version"),
            "legacy_inferred": not bool(front_matter.get("target_form")),
            "hash": script_hash,
            "body_hash": script_hash,
            "full_hash": hashlib.sha256(full_text.encode("utf-8")).hexdigest()[:12],
            "score_cache": cached_script_score(relative_to_root(path), script_hash, target_form),
            "score_caches": {
                profile_id: cached_script_score(relative_to_root(path), script_hash, profile_id)
                for profile_id in CONTENT_PROFILES
            },
            "updated_at": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
        })
    return scripts


def get_cheat_script_detail(path_text: str) -> dict[str, Any]:
    script_path = safe_project_path(path_text)
    try:
        script_path.relative_to(SCRIPTS_DIR.resolve())
    except ValueError:
        raise ValueError("脚本必须位于 scripts/ 目录。")
    if not script_path.exists() or not script_path.is_file():
        raise FileNotFoundError("脚本文件不存在。")

    full_text = read_text(script_path)
    front_matter, text = parse_front_matter(full_text)
    target_form = infer_script_target_form(front_matter, full_text)
    title = script_path.stem
    heading = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    if heading:
        title = heading.group(1).strip()
    script_hash = script_body_hash(text)
    return {
        "path": relative_to_root(script_path),
        "name": script_path.name,
        "title": title,
        "content": text,
        "front_matter": front_matter,
        "target_form": target_form,
        "rubric_profile": target_form,
        "rubric_version": front_matter.get("rubric_version"),
        "legacy_inferred": not bool(front_matter.get("target_form")),
        "hash": script_hash,
        "body_hash": script_hash,
        "full_hash": hashlib.sha256(full_text.encode("utf-8")).hexdigest()[:12],
        "char_count": len(text),
        "score_cache": cached_script_score(relative_to_root(script_path), script_hash, target_form),
        "score_caches": {
            profile_id: cached_script_score(relative_to_root(script_path), script_hash, profile_id)
            for profile_id in CONTENT_PROFILES
        },
        "updated_at": datetime.fromtimestamp(script_path.stat().st_mtime, timezone.utc).isoformat(),
    }


def list_cheat_predictions() -> list[dict[str, Any]]:
    if not PREDICTIONS_DIR.exists():
        return []
    return [
        parse_prediction(path)
        for path in sorted(PREDICTIONS_DIR.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
        if path.name != ".gitkeep"
    ]


def delete_prediction_record(path_text: str) -> dict[str, Any]:
    prediction_path = safe_project_path(path_text)
    try:
        prediction_path.relative_to(PREDICTIONS_DIR.resolve())
    except ValueError:
        raise ValueError("预测记录必须位于 predictions/ 目录。")
    if not prediction_path.exists() or not prediction_path.is_file():
        raise FileNotFoundError("预测记录不存在。")

    relative_path = relative_to_root(prediction_path)
    prediction_path.unlink()

    remaining_predictions = list_cheat_predictions()
    state = read_json(CHEAT_STATE_PATH, {})
    calibration_by_profile = {
        target: sum(1 for item in remaining_predictions if item.get("target_form") == target and item.get("has_retro") and not item.get("reconstructed"))
        for target in CONTENT_PROFILES
    }
    historical_by_profile = {
        target: sum(1 for item in remaining_predictions if item.get("target_form") == target and item.get("has_retro") and item.get("reconstructed"))
        for target in CONTENT_PROFILES
    }
    for target in CONTENT_PROFILES:
        pst = profile_state(state, target)
        pst["calibration_samples"] = calibration_by_profile[target]
        pst["historical_samples"] = historical_by_profile[target]
    state["calibration_samples"] = sum(calibration_by_profile.values())
    state["historical_samples"] = sum(1 for item in remaining_predictions if item.get("has_retro") and item.get("reconstructed"))
    if state.get("in_progress_session", {}).get("file") == relative_path:
        state["in_progress_session"] = None
    CHEAT_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "path": relative_path, "predictions": remaining_predictions}


def cheat_dashboard() -> dict[str, Any]:
    state = read_json(CHEAT_STATE_PATH, {})
    predictions = list_cheat_predictions()
    candidates = parse_candidates_md()
    scripts = list_cheat_scripts()
    wechat_samples = list_wechat_metric_samples()
    calibration_samples = sum(1 for item in predictions if item.get("has_retro") and not item.get("reconstructed"))
    historical_samples = sum(1 for item in predictions if item.get("has_retro") and item.get("reconstructed"))
    state_samples = int(state.get("calibration_samples") or 0)
    sample_count = max(calibration_samples, state_samples)
    active_candidates = [item for item in candidates if item.get("tier") not in {"skip", "done"}]
    profile_metrics: dict[str, Any] = {}
    for target in CONTENT_PROFILES:
        pst = profile_state(state, target)
        profile_predictions = [item for item in predictions if item.get("target_form") == target]
        profile_calibration = sum(1 for item in profile_predictions if item.get("has_retro") and not item.get("reconstructed"))
        profile_historical = sum(1 for item in profile_predictions if item.get("has_retro") and item.get("reconstructed"))
        profile_samples = max(profile_calibration, int(pst.get("calibration_samples") or 0))
        profile_metrics[target] = {
            "rubric_version": profile_rubric_version(target, state),
            "calibration_samples": profile_samples,
            "historical_sample_count": profile_historical,
            "confidence": confidence_label(profile_samples),
            "prediction_count": len(profile_predictions),
            "pending_retro_count": sum(1 for item in profile_predictions if not item.get("has_retro") and not item.get("reconstructed")),
            "benchmark_status": pst.get("benchmark_status") or "none",
        }
    return {
        "state": state,
        "status_text": read_text(STATUS_PATH),
        "rubric_text": profile_rubric_text("douyin_speech"),
        "rubrics": {target: profile_rubric_text(target) for target in CONTENT_PROFILES},
        "profiles": deepcopy(CONTENT_PROFILES),
        "workflow_text": read_text(WORKFLOW_PATH),
        "benchmark_text": read_text(BENCHMARK_PATH),
        "candidates": candidates,
        "scripts": scripts,
        "predictions": predictions,
        "wechat_samples": wechat_samples,
        "metrics": {
            "mode": "calibration" if sample_count >= 5 else "cold-start",
            "content_form": state.get("content_form") or "opinion-video",
            "rubric_version": state.get("rubric_version") or "v0",
            "calibration_samples": sample_count,
            "historical_sample_count": historical_samples,
            "confidence": confidence_label(sample_count),
            "candidate_count": len(active_candidates),
            "script_count": len(scripts),
            "prediction_count": len(predictions),
            "pending_retro_count": sum(1 for item in predictions if not item.get("has_retro") and not item.get("reconstructed")),
            "wechat_sample_count": len(wechat_samples),
            "buffer_count": len(state.get("shoots") or []),
            "benchmark_status": state.get("benchmark_status") or "none",
            "profiles": profile_metrics,
        },
    }


def create_cheat_script(body: dict[str, Any]) -> dict[str, Any]:
    target_form = canonical_target_form(body.get("target_form"), required=False)
    state = read_json(CHEAT_STATE_PATH, {})
    title = str(body.get("title") or "未命名稿子").strip()
    content = str(body.get("content") or "").strip()
    if not content:
        raise ValueError("稿子内容不能为空。")
    existing_fm, body_text = parse_front_matter(content)
    body_text = body_text.strip()
    script_hash = script_body_hash(body_text)
    base_filename = f"{datetime.now().strftime('%Y-%m-%d')}_{script_hash}_{sanitize_slug(title)}"
    filename = f"{base_filename}.md"
    SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
    path = SCRIPTS_DIR / filename
    suffix = 2
    while path.exists():
        path = SCRIPTS_DIR / f"{base_filename}-{suffix}.md"
        suffix += 1
    text = body_text if body_text.startswith("#") else f"# {title}\n\n{body_text}\n"
    front_matter = {
        **existing_fm,
        "target_form": target_form,
        "rubric_profile": target_form,
        "rubric_version": profile_rubric_version(target_form, state),
        "created_at": now_iso(),
    }
    text = render_front_matter(front_matter, text)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")
    scripts = list_cheat_scripts()
    return {"ok": True, "script": next((item for item in scripts if item.get("path") == relative_to_root(path)), scripts[0] if scripts else None), "path": relative_to_root(path)}


def resolve_local_markdown_path(path_text: str) -> Path:
    path_text = str(path_text or "").strip().strip('"')
    if not path_text:
        raise ValueError("请填写已有 Markdown 文件路径。")
    candidate = Path(path_text)
    if not candidate.is_absolute():
        candidate = (ROOT / path_text).resolve()
    else:
        candidate = candidate.resolve()
    if candidate.suffix.lower() != ".md":
        raise ValueError("只能导入 .md 文件。")
    if not candidate.exists() or not candidate.is_file():
        raise FileNotFoundError("Markdown 文件不存在。")
    return candidate


def parse_markdown_import_payload(body: dict[str, Any]) -> tuple[str, str, str]:
    inline_content = body.get("content")
    if inline_content is not None:
        text = str(inline_content).replace("\r\n", "\n").strip()
        if not text:
            raise ValueError("Markdown 文件为空。")
        filename = str(body.get("filename") or body.get("name") or "imported.md").strip() or "imported.md"
        title = str(body.get("title") or "").strip()
        return filename, title, text

    source_path = resolve_local_markdown_path(str(body.get("path") or body.get("file") or ""))
    text = source_path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").strip()
    if not text:
        raise ValueError("Markdown 文件为空。")
    filename = source_path.name
    title = str(body.get("title") or "").strip()
    return filename, title, text


def markdown_title_from_text(text: str, fallback: str) -> str:
    heading = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    if heading:
        return heading.group(1).strip()
    return fallback


def import_existing_script_markdown(body: dict[str, Any]) -> dict[str, Any]:
    target_form = canonical_target_form(body.get("target_form"), required=False)
    if body.get("content") is None:
        source_path = resolve_local_markdown_path(str(body.get("path") or body.get("file") or ""))
        try:
            source_path.relative_to(SCRIPTS_DIR.resolve())
            return {
                "ok": True,
                "path": relative_to_root(source_path),
                "script": next((item for item in list_cheat_scripts() if item.get("path") == relative_to_root(source_path)), None),
                "existing": True,
            }
        except ValueError:
            pass

    filename, desired_title, text = parse_markdown_import_payload(body)
    title = desired_title or markdown_title_from_text(text, Path(filename).stem)
    _fm, body_text = parse_front_matter(text)
    script_hash = script_body_hash(body_text)
    filename = f"{datetime.now().strftime('%Y-%m-%d')}_{script_hash}_{sanitize_slug(title)}.md"
    SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
    target_path = SCRIPTS_DIR / filename
    if not target_path.exists():
        state = read_json(CHEAT_STATE_PATH, {})
        target_path.write_text(render_front_matter({
            "target_form": target_form,
            "rubric_profile": target_form,
            "rubric_version": profile_rubric_version(target_form, state),
            "created_at": now_iso(),
        }, body_text), encoding="utf-8")
    scripts = list_cheat_scripts()
    return {
        "ok": True,
        "path": relative_to_root(target_path),
        "script": next((item for item in scripts if item.get("path") == relative_to_root(target_path)), scripts[0] if scripts else None),
        "existing": False,
    }


def import_candidate_markdown(body: dict[str, Any]) -> dict[str, Any]:
    filename, desired_title, text = parse_markdown_import_payload(body)
    title = desired_title or markdown_title_from_text(text, Path(filename).stem)
    inferred = infer_markdown_candidate_metadata(text, filename, title)
    note = str(body.get("note") or inferred["note"]).strip()
    result = append_candidate({
        "title": inferred["title"],
        "snapshot_text": inferred["snapshot"],
        "source": inferred["source"],
        "url": inferred["url"],
        "tier": str(body.get("tier") or "tier2"),
        "category": str(body.get("category") or inferred["category"]),
        "note": note,
        "body_text": text,
    })
    candidate = next((item for item in result.get("candidates") or [] if item.get("id") == result.get("candidate_id")), None)
    return {
        "ok": True,
        "candidate_id": result.get("candidate_id"),
        "candidate": candidate,
        "candidates": result.get("candidates") or [],
        "existing": False,
    }


def delete_cheat_script(path_text: str) -> dict[str, Any]:
    script_path = safe_project_path(path_text)
    try:
        script_path.relative_to(SCRIPTS_DIR.resolve())
    except ValueError:
        raise ValueError("脚本必须位于 scripts/ 目录。")
    if not script_path.exists() or not script_path.is_file():
        raise FileNotFoundError("脚本文件不存在。")

    relative_path = relative_to_root(script_path)
    linked_predictions = [
        item["path"]
        for item in list_cheat_predictions()
        if str(item.get("script_path") or "").strip() == relative_path
    ]
    if linked_predictions:
        raise ValueError("这篇最终稿已经被发布前预测引用，不能直接删除。请先处理对应预测记录。")

    script_path.unlink()
    return {"ok": True, "path": relative_path, "scripts": list_cheat_scripts()}


def append_candidate(body: dict[str, Any]) -> dict[str, Any]:
    title = str(body.get("title") or "").strip()
    if not title:
        raise ValueError("候选标题不能为空。")
    snapshot = str(body.get("snapshot_text") or title).strip()
    source = str(body.get("source") or "manual:smartdohub")
    url = str(body.get("url") or "").strip()
    candidate_id = candidate_id_from_payload(title, source, url)
    if candidate_id in read_text(CANDIDATES_PATH):
        raise ValueError("候选池里已经有同 id 项。")

    CANDIDATES_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not CANDIDATES_PATH.exists():
        CANDIDATES_PATH.write_text("# 候选池\n\n", encoding="utf-8")
    tier = str(body.get("tier") or "tier2")
    category = str(body.get("category") or "").strip()
    note = str(body.get("note") or "").strip()
    body_text = str(body.get("body_text") or "").strip()
    entry = [
        "",
        f"### [{tier}] {title}",
        f"- **id**: {candidate_id}",
        f"- **source**: {source}",
        f"- **snapshot_at**: {datetime.now().date().isoformat()}",
        f"- **category**: {category}",
        "- **composite (v0)**:",
        "- **predicted bucket**:",
        f"- **note**: {note}",
        "",
        f"> {snapshot.replace(chr(10), ' ')}",
        "",
        body_text if body_text else "",
        "",
    ]
    with CANDIDATES_PATH.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(entry))
    return {"ok": True, "candidate_id": candidate_id, "candidates": parse_candidates_md()}


def candidate_id_from_payload(title: str, source: str, url: str) -> str:
    raw_id = f"{source.split(':')[0]}|{title.lower().replace(' ', '')}|{url.split('?')[0].rstrip('/')}"
    return hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:12]


def save_prediction(body: dict[str, Any]) -> dict[str, Any]:
    target_form = canonical_target_form(body.get("target_form"))
    profile = get_profile(target_form)
    if not body.get("blind_confirmed"):
        raise ValueError("必须确认预测写入前没有看过实际播放、点赞、评论等后验数据。")
    script_path = safe_project_path(str(body.get("script_path") or ""))
    try:
        script_path.relative_to(SCRIPTS_DIR.resolve())
    except ValueError:
        raise ValueError("预测脚本必须位于 scripts/ 目录。")
    if not script_path.exists() or not script_path.is_file():
        raise FileNotFoundError("脚本文件不存在。")

    script_payload = get_script_payload(relative_to_root(script_path))
    if script_payload.get("target_form") and script_payload.get("target_form") != target_form and not script_payload.get("legacy_inferred"):
        raise api_error("TARGET_FORM_CONFLICT", "预测 target_form 与稿件 target_form 不一致。", {"script_target_form": script_payload.get("target_form"), "request_target_form": target_form})
    script_text = script_payload["text"]
    title = str(body.get("title") or script_path.stem).strip()
    scores = coerce_profile_scores(target_form, body.get("scores") or {})
    composite = composite_from_profile_scores(target_form, scores)
    bucket = str(body.get("bucket") or "基础盘").strip()
    if bucket not in profile["bucket_labels"]:
        raise DimensionMismatchError("预测档位不属于当前 profile。", {"bucket": bucket, "allowed": profile["bucket_labels"]})
    reason = str(body.get("reason") or "").strip()
    probability_map = validate_prediction_probabilities(body.get("probabilities") or [], list(profile["bucket_labels"]))
    factors = str(body.get("factors") or "N/A").strip()
    anchors = str(body.get("anchors") or "校准池样本不足，锚点对比 N/A。").strip()
    counterfactuals = str(body.get("counterfactuals") or "N/A").strip()
    hypothesis = str(body.get("hypothesis") or "无可对照样本，先记录本次核心赌注。").strip()
    state = read_json(CHEAT_STATE_PATH, {})
    rubric_version = profile_rubric_version(target_form, state)
    script_hash = script_body_hash(script_text)
    prediction_name = f"{datetime.now().strftime('%Y-%m-%d')}_{script_hash}_{sanitize_slug(title)}.md"
    PREDICTIONS_DIR.mkdir(parents=True, exist_ok=True)
    prediction_path = PREDICTIONS_DIR / prediction_name
    if prediction_path.exists():
        raise FileExistsError(f"预测文件已存在: {relative_to_root(prediction_path)}")

    probability_lines = [f"- `{label}` -> {probability_map[label]}%" for label in profile["bucket_labels"]]

    sample_count = int(profile_state(state, target_form).get("calibration_samples") or 0)
    prediction_text = f"""# {title} — 预测日志

**Article ID**: {script_hash}
**Title**: {title}
**Platform**: {profile["platform"]}
**Target Form**: {target_form}
**Rubric Profile**: {target_form}
**Rubric Version**: **{rubric_version}**
**预测时间**: {datetime.now().date().isoformat()}（基于最终稿）
**Script Path**: {relative_to_root(script_path)}
**Script Hash**: {script_hash}
**Target Duration (s)**: {state.get("typical_duration_seconds") or "unknown"}
**Actual Script Length**: {len(script_text)} 字
**Calibration Samples (at predict time)**: {sample_count}
**Confidence**: {confidence_label(sample_count)}
**Prediction Basis**: pre_shoot
**Scored By**: human+smartdohub
**BlindScored By**: smartdohub-ui
**BlindScore Disagreement**: []
**User Override**: none
**预测时数据状态**: **blind**（未看任何平台实际播放数据）

## 输入快照

**分数 ({target_form}:{rubric_version})**: {profile_score_string(target_form, scores)} -> composite=**{composite}**

**用户改写要点 vs Claude 草稿（如有）**:
- SmartDohub 前端登记；如有改写来源，请在复盘时补充。

## 预测 v1

**Bucket**: `{bucket}`

**内心概率分布**:
{chr(10).join(probability_lines)}

**一句话 reason**:
> {reason or "未填写。"}

## 推理因素

{factors}

## 锚点对比

{anchors}

## 反事实场景

{counterfactuals}

## 关键校准假设

{hypothesis}

## 复盘

（待填——T+3d 后在 SmartDohub 的发布/复盘页追加。）
"""
    prediction_path.write_text(render_front_matter({
        "target_form": target_form,
        "platform": profile["platform"],
        "rubric_profile": target_form,
        "rubric_version": rubric_version,
        "script_path": relative_to_root(script_path),
        "script_hash": script_hash,
        "created_at": now_iso(),
    }, prediction_text), encoding="utf-8")
    state["in_progress_session"] = {
        "type": "prediction",
        "file": relative_to_root(prediction_path),
        "video_folder": None,
        "started_at": now_iso(),
        "target_form": target_form,
        "rubric_version": rubric_version,
    }
    CHEAT_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "prediction": parse_prediction(prediction_path)}


def append_retro(body: dict[str, Any]) -> dict[str, Any]:
    requested_target = body.get("target_form")
    prediction_path = safe_project_path(str(body.get("prediction_path") or ""))
    try:
        prediction_path.relative_to(PREDICTIONS_DIR.resolve())
    except ValueError:
        raise ValueError("复盘文件必须位于 predictions/ 目录。")
    if not prediction_path.exists() or not prediction_path.is_file():
        raise FileNotFoundError("预测文件不存在。")

    prediction_meta = parse_prediction(prediction_path)
    target_form = canonical_target_form(requested_target or prediction_meta.get("target_form"), required=False)
    profile = get_profile(target_form)
    actual = body.get("actual") or {}
    top_comments = str(body.get("top_comments") or "").strip()
    verified = str(body.get("verified") or "").strip()
    disproved = str(body.get("disproved") or "").strip()
    new_observations = str(body.get("new_observations") or "").strip()
    publish_url = str(body.get("publish_url") or "").strip()
    data_source = str(body.get("data_source") or "manual:smartdohub")
    actual_lines = [
        f"- {field['label']}（{field['id']}）：{actual.get(field['id']) if actual.get(field['id']) not in (None, '') else '-'}"
        for field in profile["retro_fields"]
    ]
    retro_block = f"""

### 复盘记录 — {datetime.now().date().isoformat()}

**抓取时间**: {now_iso()}
**数据来源**: {data_source}
**发布链接**: {publish_url or "-"}
**Target Form**: {target_form}

#### 实绩数据
{chr(10).join(actual_lines)}

#### Top 评论 / 观众接收点
{top_comments or "-"}

#### 哪些预测被验证
{verified or "-"}

#### 哪些预测被推翻
{disproved or "-"}

#### 需要写进 rubric_notes.md 的新观察
{new_observations or "-"}
"""
    with prediction_path.open("a", encoding="utf-8") as handle:
        handle.write(retro_block)

    state = read_json(CHEAT_STATE_PATH, {})
    state["last_retro_at"] = now_iso()
    pst = profile_state(state, target_form)
    profile_count = sum(1 for item in list_cheat_predictions() if item.get("target_form") == target_form and item.get("has_retro") and not item.get("reconstructed"))
    pst["calibration_samples"] = max(int(pst.get("calibration_samples") or 0), profile_count)
    if state.get("in_progress_session", {}).get("file") == relative_to_root(prediction_path):
        state["in_progress_session"] = None
    CHEAT_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "prediction": parse_prediction(prediction_path)}


def next_rubric_version(current: str) -> str:
    match = re.fullmatch(r"v(\d+)", str(current or "v0"))
    return f"v{int(match.group(1)) + 1}" if match else "v1"


def expire_profile_score_cache(target_form: str, old_version: str) -> int:
    cache = read_script_score_cache()
    expired = 0
    for entry in cache.values():
        if not isinstance(entry, dict):
            continue
        profiles = entry.get("profiles") if isinstance(entry.get("profiles"), dict) else {}
        item = profiles.get(target_form)
        if isinstance(item, dict) and item.get("rubric_version") == old_version:
            item["expired"] = True
            item["expired_at"] = now_iso()
            expired += 1
    if expired:
        SCRIPT_SCORE_CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2, default=json_default), encoding="utf-8")
    return expired


def rubric_bump_profile(target_form: Any, body: dict[str, Any] | None = None) -> dict[str, Any]:
    target = canonical_target_form(target_form)
    profile = get_profile(target)
    state = read_json(CHEAT_STATE_PATH, {})
    pst = profile_state(state, target)
    current = int(pst.get("calibration_samples") or 0)
    required = int(profile.get("bump_min_calibration_samples") or 10)
    if current < required:
        raise api_error(
            "RUBRIC_BUMP_NOT_READY",
            "当前 profile 校准样本不足，不能升级 rubric。",
            {"required": required, "current": current, "remaining": required - current},
            409,
        )
    old_version = profile_rubric_version(target, state)
    new_version = next_rubric_version(old_version)
    note = str((body or {}).get("note") or "SmartDohub profile bump").strip()
    rubric_path = RUBRICS_DIR / str(profile["rubric_file"])
    current_text = read_text(rubric_path).rstrip()
    addition = f"\n\n## {new_version}\n\nBumped at {now_iso()} for {target}.\n\n- {note}\n"
    rubric_path.write_text(current_text + addition, encoding="utf-8")
    pst["rubric_version"] = new_version
    pst["last_rubric_bump_at"] = now_iso()
    state.setdefault("profiles", {})[target] = pst
    expired = expire_profile_score_cache(target, old_version)
    CHEAT_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2, default=json_default), encoding="utf-8")
    return {"ok": True, "target_form": target, "old_version": old_version, "rubric_version": new_version, "expired_cache_entries": expired}


def douyin_post_lab_payload(sec_user_id: str, aweme_id: str) -> dict[str, Any]:
    author_dir, post = get_post_record(sec_user_id, aweme_id)
    video_dir = author_dir / "videos" / str(aweme_id)
    copy_data = read_post_copy(video_dir)
    transcript_text = str(copy_data.get("text") or "").strip()
    stats = post.get("statistics") or {}
    hashtags = [
        f"#{tag.get('hashtag_name')}"
        for tag in (post.get("hashtags") or [])
        if isinstance(tag, dict) and tag.get("hashtag_name")
    ]
    title = (str(post.get("desc") or "").strip().splitlines() or [str(aweme_id)])[0][:80] or str(aweme_id)
    content_lines = [
        f"# {title}",
        "",
        "## 来源",
        "",
        f"- 平台：抖音",
        f"- aweme_id：{aweme_id}",
        f"- sec_user_id：{sec_user_id}",
        f"- URL：{post.get('url') or f'https://www.douyin.com/video/{aweme_id}'}",
        f"- 本地视频：{post.get('download_path') or '-'}",
        "",
        "## 公开表现",
        "",
        f"- 点赞：{stats.get('digg_count') or 0}",
        f"- 评论：{stats.get('comment_count') or 0}",
        f"- 收藏：{stats.get('collect_count') or 0}",
        f"- 转发：{stats.get('share_count') or 0}",
        f"- 发布时间：{post.get('create_time') or '-'}",
        f"- 时长秒：{post.get('duration_sec') or '-'}",
        "",
        "## Metadata 文案",
        "",
        str(post.get("desc") or "-"),
        "",
        "## 标签",
        "",
        " ".join(hashtags) if hashtags else "-",
        "",
        "## 口播转写",
        "",
        transcript_text or "暂无 transcript.md。先在单视频详情里下载并转写，再搬入脚本池。",
        "",
    ]
    return {
        "title": title,
        "content": "\n".join(content_lines),
        "has_transcript": bool(transcript_text),
        "post": post,
        "transcript_source": copy_data.get("source"),
    }


def move_douyin_post_to_candidate(sec_user_id: str, aweme_id: str) -> dict[str, Any]:
    payload = douyin_post_lab_payload(sec_user_id, aweme_id)
    result = append_candidate({
        "title": payload["title"],
        "snapshot_text": payload["content"],
        "tier": "tier1" if payload["has_transcript"] else "tier2",
        "source": "smartdohub:douyin-cookie",
    })
    result["material"] = {
        "title": payload["title"],
        "has_transcript": payload["has_transcript"],
        "transcript_source": payload["transcript_source"],
    }
    return result


def move_douyin_post_to_script(sec_user_id: str, aweme_id: str) -> dict[str, Any]:
    payload = douyin_post_lab_payload(sec_user_id, aweme_id)
    result = create_cheat_script({
        "title": payload["title"],
        "content": payload["content"],
        "target_form": "douyin_speech",
    })
    result["material"] = {
        "title": payload["title"],
        "has_transcript": payload["has_transcript"],
        "transcript_source": payload["transcript_source"],
    }
    return result


def get_post_record(sec_user_id: str, aweme_id: str) -> tuple[Path, dict[str, Any]]:
    author_dir = safe_author_dir(sec_user_id)
    if not author_dir.exists():
        raise FileNotFoundError("Author not found")
    posts = read_json(author_dir / "posts_index.json", [])
    post = next((item for item in posts if str(item.get("aweme_id")) == str(aweme_id)), None)
    if not post:
        raise FileNotFoundError("Post not found")
    return author_dir, post


def resolve_video_file(author_dir: Path, post: dict[str, Any]) -> Path | None:
    aweme_id = str(post.get("aweme_id") or "")
    candidates = []
    if post.get("download_path"):
        candidates.append(author_dir / str(post["download_path"]))
    if aweme_id:
        candidates.append(author_dir / "videos" / aweme_id / "source_01.mp4")

    author_root = author_dir.resolve()
    for candidate in candidates:
        resolved = candidate.resolve()
        try:
            resolved.relative_to(author_root)
        except ValueError:
            continue
        if resolved.exists() and resolved.is_file():
            return resolved
    return None


def transcript_paths(video_dir: Path) -> dict[str, Path]:
    return {
        "markdown": video_dir / "transcript.md",
        "json": video_dir / "transcript.json",
        "status": video_dir / "transcript_status.json",
    }


def read_transcript_status(video_dir: Path) -> dict[str, Any]:
    status = read_json(transcript_paths(video_dir)["status"], {})
    if not status:
        return {
            "state": "not_started",
            "message": "尚未转写",
            "updated_at": None,
        }
    return status


def write_transcript_status(video_dir: Path, status: dict[str, Any]) -> dict[str, Any]:
    video_dir.mkdir(parents=True, exist_ok=True)
    next_status = {
        **status,
        "updated_at": now_iso(),
    }
    transcript_paths(video_dir)["status"].write_text(
        json.dumps(next_status, ensure_ascii=False, indent=2, default=json_default),
        encoding="utf-8",
    )
    return next_status


def seconds_from_timestamp(value: str) -> float:
    hours, minutes, seconds = value.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def parse_transcript_markdown(path: Path) -> tuple[str, list[dict[str, Any]], dict[str, str]]:
    content = path.read_text(encoding="utf-8")
    lines = content.splitlines()
    meta: dict[str, str] = {}
    body_lines: list[str] = []
    segments: list[dict[str, Any]] = []
    in_body = False
    in_segments = False

    for line in lines:
        meta_match = re.fullmatch(r"\*\*([^*]+)\*\*:\s*(.*)", line)
        if meta_match and not in_body:
            meta[meta_match.group(1).strip()] = meta_match.group(2).strip()
            continue
        if line.strip() == "---":
            if not in_body:
                in_body = True
                continue
            if not in_segments:
                in_segments = True
                continue
        if not in_body:
            continue
        if in_segments:
            segment_match = re.fullmatch(r"- \[([0-9:.]+) - ([0-9:.]+)\]\s*(.*)", line.strip())
            if segment_match:
                segments.append({
                    "start": seconds_from_timestamp(segment_match.group(1)),
                    "end": seconds_from_timestamp(segment_match.group(2)),
                    "text": segment_match.group(3).strip(),
                })
            continue
        body_lines.append(line)

    text = "\n".join(body_lines).strip()
    return text, segments, meta


def write_transcript_json(video_dir: Path, sec_user_id: str, post: dict[str, Any], media_file: Path) -> dict[str, Any]:
    paths = transcript_paths(video_dir)
    text, segments, meta = parse_transcript_markdown(paths["markdown"])
    data = {
        "schema_version": 1,
        "aweme_id": str(post.get("aweme_id") or ""),
        "sec_user_id": sec_user_id,
        "source_media": media_file.name,
        "source_media_path": str(media_file),
        "engine": meta.get("Engine") or "faster-whisper",
        "model": (meta.get("Engine") or "").split("/")[-1].strip() or None,
        "language": meta.get("Language") or "zh",
        "created_at": now_iso(),
        "duration_sec": post.get("duration_sec"),
        "text": text,
        "segments": segments,
        "word_count": len(re.findall(r"\S+", text)),
        "char_count": len(text),
    }
    paths["json"].write_text(json.dumps(data, ensure_ascii=False, indent=2, default=json_default), encoding="utf-8")
    return data


def read_post_copy(video_dir: Path) -> dict[str, Any]:
    path = transcript_paths(video_dir)["markdown"]
    if path.exists() and path.is_file():
        return {
            "text": path.read_text(encoding="utf-8"),
            "source": "transcript.md",
            "path": str(path),
        }

    return {
        "text": "",
        "source": None,
        "path": None,
    }


def get_active_transcribe_job(sec_user_id: str, aweme_id: str) -> dict[str, Any] | None:
    with TRANSCRIBE_LOCK:
        for job in TRANSCRIBE_JOBS.values():
            if (
                job.get("sec_user_id") == sec_user_id
                and job.get("aweme_id") == aweme_id
                and job.get("state") in {"queued", "transcribing", "saving"}
            ):
                return job.copy()
    return None


def get_post_detail(sec_user_id: str, aweme_id: str) -> dict[str, Any]:
    author_dir, post = get_post_record(sec_user_id, aweme_id)
    video_dir = author_dir / "videos" / str(aweme_id)
    media_file = resolve_video_file(author_dir, post)
    copy_data = read_post_copy(video_dir)
    paths = transcript_paths(video_dir)
    transcript_data = read_json(paths["json"], None)
    transcript_status = read_transcript_status(video_dir)
    active_job = get_active_transcribe_job(sec_user_id, aweme_id)
    if active_job:
        transcript_status = active_job

    media_url = None
    if media_file:
        media_url = f"/api/media/{sec_user_id}/{aweme_id}"

    detail = {
        "post": post,
        "media": {
            "exists": bool(media_file),
            "url": media_url,
            "audio_url": media_url,
            "path": str(media_file) if media_file else None,
            "content_type": mimetypes.guess_type(str(media_file))[0] if media_file else None,
        },
        "copy": copy_data,
        "transcript": {
            "exists": paths["markdown"].exists(),
            "markdown_path": str(paths["markdown"]),
            "json_path": str(paths["json"]),
            "status_path": str(paths["status"]),
            "status": transcript_status,
            "data": transcript_data,
        },
    }
    try:
        if collector_runtime.douyin_mode() == "inline":
            provider_detail = asyncio.run(collector_runtime.douyin_provider_detail(aweme_id)) or {}
        else:
            provider_detail = asyncio.run(get_provider_router().call("video_detail", {
                "aweme_id": aweme_id,
                "url": post.get("url") or f"https://www.douyin.com/video/{aweme_id}",
            }))
        detail["provider_detail"] = {
            "provider": provider_detail.get("_provider"),
            "latency_ms": provider_detail.get("_latency_ms"),
            "post": provider_detail.get("post"),
        }
    except Exception as exc:
        detail["provider_detail"] = {"error": str(exc)}

    try:
        if collector_runtime.douyin_mode() == "inline":
            provider_comments = asyncio.run(collector_runtime.douyin_provider_comments(aweme_id, 20)) or {}
        else:
            provider_comments = asyncio.run(get_provider_router().call("comments", {
                "aweme_id": aweme_id,
                "cursor": 0,
                "count": 20,
            }))
        detail["provider_comments"] = {
            "provider": provider_comments.get("_provider"),
            "latency_ms": provider_comments.get("_latency_ms"),
            "comments": provider_comments.get("comments") or [],
            "comment_count": provider_comments.get("comment_count"),
            "cursor": provider_comments.get("cursor"),
            "has_more": provider_comments.get("has_more"),
        }
    except Exception as exc:
        detail["provider_comments"] = {"error": str(exc)}
    return detail


def update_job(job_id: str, fields: dict[str, Any], video_dir: Path | None = None) -> dict[str, Any]:
    with TRANSCRIBE_LOCK:
        current = TRANSCRIBE_JOBS.get(job_id, {"job_id": job_id})
        current.update(fields)
        current["updated_at"] = now_iso()
        TRANSCRIBE_JOBS[job_id] = current
        snapshot = current.copy()
    if video_dir is not None:
        write_transcript_status(video_dir, snapshot)
    return snapshot


def run_transcribe_job(job_id: str) -> None:
    job = TRANSCRIBE_JOBS[job_id].copy()
    sec_user_id = str(job["sec_user_id"])
    aweme_id = str(job["aweme_id"])
    model = str(job.get("model") or "medium")
    language = str(job.get("language") or "zh")
    device = str(job.get("device") or "cuda")
    compute_type = str(job.get("compute_type") or "float16")
    overwrite = bool(job.get("overwrite"))

    try:
        author_dir, post = get_post_record(sec_user_id, aweme_id)
        video_dir = author_dir / "videos" / aweme_id
        media_file = resolve_video_file(author_dir, post)
        if not media_file:
            raise FileNotFoundError("本地视频不存在，请先下载视频。")
        if not TRANSCRIBE_ADAPTER.exists():
            raise FileNotFoundError(f"转写 adapter 不存在: {TRANSCRIBE_ADAPTER}")

        paths = transcript_paths(video_dir)
        if paths["markdown"].exists() and not overwrite:
            data = write_transcript_json(video_dir, sec_user_id, post, media_file)
            update_job(job_id, {
                "state": "completed",
                "message": "已存在转写结果。",
                "transcript_path": str(paths["markdown"]),
                "transcript_json_path": str(paths["json"]),
                "char_count": data["char_count"],
            }, video_dir)
            return

        update_job(job_id, {"state": "transcribing", "message": "正在识别音频文字。"}, video_dir)
        command = [
            sys.executable,
            str(TRANSCRIBE_ADAPTER),
            str(media_file),
            str(video_dir),
            "--lang",
            language,
            "--model",
            model,
            "--device",
            device,
            "--compute-type",
            compute_type,
        ]
        result = subprocess.run(
            command,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError((result.stderr or result.stdout or f"转写失败，退出码 {result.returncode}").strip())
        if not paths["markdown"].exists():
            raise FileNotFoundError("转写进程结束，但没有生成 transcript.md。")

        update_job(job_id, {"state": "saving", "message": "正在保存结构化转写结果。"}, video_dir)
        data = write_transcript_json(video_dir, sec_user_id, post, media_file)
        update_job(job_id, {
            "state": "completed",
            "message": "转写完成。",
            "transcript_path": str(paths["markdown"]),
            "transcript_json_path": str(paths["json"]),
            "char_count": data["char_count"],
            "segment_count": len(data["segments"]),
            "stdout_tail": result.stdout[-2000:],
        }, video_dir)
    except Exception as exc:
        try:
            author_dir, _post = get_post_record(sec_user_id, aweme_id)
            video_dir = author_dir / "videos" / aweme_id
        except Exception:
            video_dir = None
        update_job(job_id, {
            "state": "failed",
            "message": "转写失败。",
            "error": str(exc),
        }, video_dir)


def start_transcribe(sec_user_id: str, aweme_id: str, body: dict[str, Any]) -> dict[str, Any]:
    author_dir, post = get_post_record(sec_user_id, aweme_id)
    video_dir = author_dir / "videos" / str(aweme_id)
    media_file = resolve_video_file(author_dir, post)
    if not media_file:
        raise FileNotFoundError("本地视频不存在，请先下载视频。")

    active_job = get_active_transcribe_job(sec_user_id, aweme_id)
    if active_job:
        return active_job

    job_id = uuid.uuid4().hex
    job = {
        "job_id": job_id,
        "sec_user_id": sec_user_id,
        "aweme_id": aweme_id,
        "state": "queued",
        "message": "转写任务已排队。",
        "model": str(body.get("model") or "medium"),
        "language": str(body.get("language") or "zh"),
        "device": str(body.get("device") or "cuda"),
        "compute_type": str(body.get("compute_type") or "float16"),
        "overwrite": bool(body.get("overwrite")),
        "media_path": str(media_file),
        "created_at": now_iso(),
    }
    update_job(job_id, job, video_dir)
    thread = threading.Thread(target=run_transcribe_job, args=(job_id,), daemon=True)
    thread.start()
    return job


def get_transcribe_job(job_id: str) -> dict[str, Any]:
    with TRANSCRIBE_LOCK:
        job = TRANSCRIBE_JOBS.get(job_id)
        if not job:
            raise FileNotFoundError("Transcribe job not found")
        return job.copy()


