#!/usr/bin/env python
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402


FAILURES: list[str] = []


def check(name: str, fn) -> None:
    try:
        fn()
        print(f"PASS: {name}")
    except Exception as exc:
        FAILURES.append(f"{name} - {exc}")
        print(f"FAIL: {name} - {exc}", file=sys.stderr)


def verify_profile_registry_and_prompts() -> None:
    app.validate_startup()
    profiles = app.public_profiles()["profiles"]
    assert {"douyin_speech", "wechat_article"}.issubset(profiles)
    for target, profile in profiles.items():
        assert len(profile["dimensions"]) >= 7
        for dim in profile["dimensions"].values():
            assert {"id", "label", "description", "min", "max", "weakness_threshold"}.issubset(dim)
        assert set(profile["prompts"]) == {"compose", "score_script", "score_candidate", "prediction_draft", "revise_by_dimensions"}
        for prompt in profile["prompts"].values():
            assert (app.DATA_ROOT / prompt).exists()
    douyin_schema = app.load_profile_prompt("douyin_speech", "score_script")["required_json_schema"]["properties"]
    assert douyin_schema["scores"]["required"] == list(app.profile_dimensions("douyin_speech").keys())
    assert douyin_schema["scores"]["additionalProperties"] is False
    assert douyin_schema["reasons"]["required"] == douyin_schema["scores"]["required"]
    wechat_schema = app.load_profile_prompt("wechat_article", "score_script")["required_json_schema"]["properties"]
    assert wechat_schema["scores"]["required"] == list(app.profile_dimensions("wechat_article").keys())
    pred_schema = app.load_profile_prompt("wechat_article", "prediction_draft")["required_json_schema"]["properties"]
    assert pred_schema["bucket"]["enum"] == app.get_profile("wechat_article")["bucket_labels"]
    assert pred_schema["predicted_actual"]["required"] == [field["id"] for field in app.get_profile("wechat_article")["retro_fields"]]
    assert app.profile_benchmark_text("wechat_article") == "暂无同 profile benchmark 数据。"


def verify_score_strictness() -> None:
    dims = app.profile_dimensions("douyin_speech")
    good = {dim: 3 for dim in dims}
    assert app.coerce_profile_scores("douyin_speech", good) == good
    for bad in ({**good, "ER": 3}, {key: 3 for key in list(dims)[:-1]}, {**good, "hook": 9}):
        try:
            app.coerce_profile_scores("douyin_speech", bad)
        except app.DimensionMismatchError:
            pass
        else:
            raise AssertionError("bad scores were accepted")


def verify_cache_isolation() -> None:
    with tempfile.TemporaryDirectory() as td:
        old_cache = app.SCRIPT_SCORE_CACHE_PATH
        app.SCRIPT_SCORE_CACHE_PATH = Path(td) / "script_score_cache.json"
        try:
            script = {"path": "scripts/demo.md", "hash": "abc"}
            d_scores = {dim: 3 for dim in app.profile_dimensions("douyin_speech")}
            w_scores = {dim: 4 for dim in app.profile_dimensions("wechat_article")}
            app.save_script_score_cache(script, {"scores": d_scores, "composite": 6}, "douyin_speech")
            app.save_script_score_cache(script, {"scores": w_scores, "composite": 8}, "wechat_article")
            assert app.cached_script_score("scripts/demo.md", "abc", "douyin_speech")["composite"] == 6
            assert app.cached_script_score("scripts/demo.md", "abc", "wechat_article")["composite"] == 8
            cache = app.read_script_score_cache()
            cache["scripts/demo.md"]["profiles"]["douyin_speech"]["rubric_version"] = "v999"
            app.SCRIPT_SCORE_CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
            assert app.cached_script_score("scripts/demo.md", "abc", "douyin_speech") is None
        finally:
            app.SCRIPT_SCORE_CACHE_PATH = old_cache


def verify_front_matter_and_hash() -> None:
    body = "# T\n\nhello"
    text = app.render_front_matter({"target_form": "douyin_speech", "rubric_version": "v0"}, body)
    fm, parsed_body = app.parse_front_matter(text)
    assert fm["target_form"] == "douyin_speech"
    assert app.strip_script_front_matter(text) == parsed_body
    assert app.script_body_hash(parsed_body) == app.script_body_hash(body)
    changed = app.render_front_matter({"target_form": "wechat_article", "rubric_version": "v1"}, body)
    _fm2, parsed_body2 = app.parse_front_matter(changed)
    assert app.script_body_hash(parsed_body2) == app.script_body_hash(body)


def verify_profile_dimension_parser() -> None:
    douyin = app.parse_profile_dimension_scores("douyin_speech", "hook=3 oral_flow=4 ER=5 title_promise=2")
    assert douyin == {"hook": 3, "oral_flow": 4}
    wechat = app.parse_profile_dimension_scores("wechat_article", "title_promise=5 opening_ease=3 hook=2")
    assert wechat == {"title_promise": 5, "opening_ease": 3}


def verify_prediction_contract() -> None:
    labels = app.get_profile("douyin_speech")["bucket_labels"]
    clean = app.validate_prediction_probabilities({label: 20 for label in labels}, labels)
    assert sum(clean.values()) == 100
    try:
        app.validate_prediction_probabilities({label: 1 for label in labels}, labels)
    except app.DimensionMismatchError:
        pass
    else:
        raise AssertionError("invalid probability total accepted")


def verify_migration_contract() -> None:
    proc = subprocess.run([sys.executable, str(ROOT / "tools" / "migrate_content_profiles.py"), "--dry-run"], cwd=ROOT, text=True, capture_output=True)
    assert proc.returncode == 0, proc.stderr
    assert '"dry_run": true' in proc.stdout
    report = json.loads(proc.stdout)
    assert report["state"]["schema_version"] == "1.5"
    assert {"douyin_speech", "wechat_article"}.issubset(report["state"]["profiles"])


def run_phase_0() -> None:
    check("profile registry and prompts", verify_profile_registry_and_prompts)
    check("strict profile score coercion", verify_score_strictness)
    check("per-profile score cache isolation", verify_cache_isolation)
    check("script front matter and body hash", verify_front_matter_and_hash)
    check("profile dimension parser", verify_profile_dimension_parser)
    check("prediction probability contract", verify_prediction_contract)
    check("migration dry-run contract", verify_migration_contract)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", default="0")
    args = parser.parse_args()
    if str(args.phase) != "0":
        raise SystemExit("only --phase 0 is implemented")
    run_phase_0()
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
