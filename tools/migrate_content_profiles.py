#!/usr/bin/env python
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402


def classify_prediction(path: Path) -> dict:
    meta = app.parse_prediction(path)
    full_text = app.read_text(path)
    front_matter, _body = app.parse_front_matter(full_text)
    required = ["target_form", "platform", "rubric_profile", "rubric_version"]
    missing = [key for key in required if not front_matter.get(key)]
    return {
        "path": app.relative_to_root(path),
        "target_form": meta.get("target_form"),
        "safe_to_rewrite": bool(missing),
        "existing_fields": sorted(front_matter.keys()),
        "missing_fields": missing,
    }


def migrate_prediction(path: Path) -> None:
    full_text = app.read_text(path)
    front_matter, body = app.parse_front_matter(full_text)
    meta = app.parse_prediction(path)
    target_form = app.canonical_target_form(meta.get("target_form"), required=False)
    state = app.read_json(app.CHEAT_STATE_PATH, {})
    front_matter.update({
        "target_form": target_form,
        "platform": app.get_profile(target_form)["platform"],
        "rubric_profile": target_form,
        "rubric_version": front_matter.get("rubric_version") or app.profile_rubric_version(target_form, state),
        "legacy_inferred": meta.get("legacy_inferred", False),
        "migrated_by": "migrate_content_profiles.py",
        "migrated_at": app.now_iso(),
    })
    path.write_text(app.render_front_matter(front_matter, body), encoding="utf-8")


def migrate_cache(dry_run: bool) -> dict:
    cache = app.read_script_score_cache()
    migrated = []
    output = {}
    changed = False
    for script_path, entry in cache.items():
        if isinstance(entry, dict) and "profiles" in entry:
            output[script_path] = entry
            continue
        if isinstance(entry, dict) and entry.get("scores"):
            output[script_path] = {
                "profiles": {
                    "douyin_speech": {
                        **entry,
                        "target_form": "douyin_speech",
                        "rubric_profile": "douyin_speech",
                        "rubric_version": entry.get("rubric_version") or app.profile_rubric_version("douyin_speech"),
                        "legacy_dimensions": True,
                        "migrated": True,
                    }
                }
            }
            migrated.append(script_path)
            changed = True
        else:
            output[script_path] = entry
    if changed and not dry_run:
        app.SCRIPT_SCORE_CACHE_PATH.write_text(json.dumps(output, ensure_ascii=False, indent=2, default=app.json_default), encoding="utf-8")
    return {"migrated_cache_entries": migrated, "changed": changed}


def migrate_state(dry_run: bool) -> dict:
    state = app.read_json(app.CHEAT_STATE_PATH, {})
    if not isinstance(state, dict):
        state = {}
    original = json.dumps(state, ensure_ascii=False, sort_keys=True, default=app.json_default)

    old_rubric_version = str(state.get("rubric_version") or "v0")
    old_calibration_samples = int(state.get("calibration_samples") or 0)
    old_historical_samples = int(state.get("historical_samples") or 0)
    old_benchmark_status = state.get("benchmark_status") or "none"
    predictions = app.list_cheat_predictions()
    calibration_by_profile = {
        target: sum(1 for item in predictions if item.get("target_form") == target and item.get("has_retro") and not item.get("reconstructed"))
        for target in app.CONTENT_PROFILES
    }
    historical_by_profile = {
        target: sum(1 for item in predictions if item.get("target_form") == target and item.get("has_retro") and item.get("reconstructed"))
        for target in app.CONTENT_PROFILES
    }
    has_prediction_counts = any(calibration_by_profile.values()) or any(historical_by_profile.values())

    profiles = state.setdefault("profiles", {})
    douyin = profiles.setdefault("douyin_speech", {})
    douyin.setdefault("rubric_version", old_rubric_version)
    douyin["calibration_samples"] = max(int(douyin.get("calibration_samples") or 0), old_calibration_samples, calibration_by_profile["douyin_speech"])
    douyin["historical_samples"] = historical_by_profile["douyin_speech"] if has_prediction_counts else max(int(douyin.get("historical_samples") or 0), old_historical_samples)
    douyin.setdefault("benchmark_status", old_benchmark_status)
    if state.get("benchmark_name") and not douyin.get("benchmark_name"):
        douyin["benchmark_name"] = state.get("benchmark_name")

    wechat = profiles.setdefault("wechat_article", {})
    wechat.setdefault("rubric_version", "v0")
    wechat["calibration_samples"] = max(int(wechat.get("calibration_samples") or 0), calibration_by_profile["wechat_article"])
    wechat["historical_samples"] = historical_by_profile["wechat_article"] if has_prediction_counts else int(wechat.get("historical_samples") or 0)
    wechat.setdefault("benchmark_status", "none")

    state["active_profiles"] = list(app.CONTENT_PROFILES.keys())
    state["schema_version"] = "1.5"

    changed = json.dumps(state, ensure_ascii=False, sort_keys=True, default=app.json_default) != original
    if changed and not dry_run:
        app.CHEAT_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2, default=app.json_default), encoding="utf-8")
    return {
        "path": app.relative_to_root(app.CHEAT_STATE_PATH),
        "changed": changed,
        "schema_version": state.get("schema_version"),
        "profiles": {
            target: {
                "rubric_version": (profiles.get(target) or {}).get("rubric_version"),
                "calibration_samples": (profiles.get(target) or {}).get("calibration_samples"),
                "historical_samples": (profiles.get(target) or {}).get("historical_samples"),
            }
            for target in app.CONTENT_PROFILES
        },
    }


def build_report(dry_run: bool) -> dict:
    predictions = []
    manual = []
    if app.PREDICTIONS_DIR.exists():
        for path in sorted(app.PREDICTIONS_DIR.glob("*.md")):
            item = classify_prediction(path)
            predictions.append(item)
            if item["missing_fields"] and not item["safe_to_rewrite"]:
                manual.append(item)
            if item["safe_to_rewrite"] and not dry_run:
                migrate_prediction(path)
    cache_report = migrate_cache(dry_run)
    state_report = migrate_state(dry_run)
    return {
        "dry_run": dry_run,
        "prediction_files": predictions,
        "manual_review": manual,
        "cache": cache_report,
        "state": state_report,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    report = build_report(args.dry_run)
    print(json.dumps(report, ensure_ascii=False, indent=2, default=app.json_default))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
