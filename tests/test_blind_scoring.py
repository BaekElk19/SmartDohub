from __future__ import annotations

import asyncio
import json
import unittest

import server.service as service


def score_body(target_form: str = "douyin_speech") -> dict:
    return {
        "draft_snapshot": {
            "title": "为什么越忙越容易做错事",
            "content": "你有没有发现，越忙的时候越容易把最重要的事做错？我上周就犯了这个错误。",
        },
        "content_form": target_form,
        "target_form": target_form,
        "llm": {"profile_id": "fixture-model"},
    }


def valid_model_result(target_form: str = "douyin_speech") -> dict:
    dimensions = service.profile_dimensions(target_form)
    return {
        "dimensions": {
            dim_id: {
                "score": index % 6,
                "confidence": "high" if index % 2 == 0 else "medium",
                "reason": f"稿件中的具体证据 {dim_id}",
            }
            for index, dim_id in enumerate(dimensions)
        },
        "summary": "开头有明确问题，但中段推进和可执行细节仍可加强。",
        "revision_notes": ["在中段增加一次具体转折。", "把结尾改成可执行动作。"],
    }


class BlindScoringBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.globals = service.blind_score_snapshot.__globals__
        self.original_call = self.globals["call_llm_json"]

    def tearDown(self):
        self.globals["call_llm_json"] = self.original_call

    def test_outbound_payload_has_only_blind_allowlist(self):
        captured: dict = {}

        async def fake_call(system_prompt, user_payload, **kwargs):
            captured["system_prompt"] = system_prompt
            captured["user_payload"] = user_payload
            captured["kwargs"] = kwargs
            return {
                **valid_model_result(),
                "_llm": {"model": "fixture", "profile_name": "Fixture model"},
            }

        self.globals["call_llm_json"] = fake_call
        result = asyncio.run(service.blind_score_snapshot(score_body()))

        self.assertEqual(service.BLIND_SCORE_PAYLOAD_KEYS, set(captured["user_payload"]))
        self.assertEqual({"profile_id": "fixture-model"}, captured["user_payload"]["model_selection"])
        self.assertEqual({"profile_id": "fixture-model"}, captured["kwargs"]["llm_selection"])
        serialized = json.dumps(captured["user_payload"], ensure_ascii=False).lower()
        for forbidden in ("calibration_samples", "predictions", "retros", "comments", "persona", "benchmark", "post_publish", "score_runs", "overrides", "insights"):
            self.assertNotIn(forbidden, serialized)
        self.assertNotIn("composite", captured["user_payload"]["required_json_schema"]["properties"])
        self.assertEqual("content_structure_quality_only", result["assessment_scope"])
        self.assertEqual({"saved": False, "kind": "temporary_preview"}, result["persistence"])

    def test_actual_llm_http_request_carries_only_the_allowlisted_user_payload(self):
        provider_globals = self.original_call.__globals__
        original_resolve = provider_globals["resolve_llm_config"]
        original_client = provider_globals["httpx"].AsyncClient
        captured: dict = {}

        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {"choices": [{"message": {"content": json.dumps(valid_model_result(), ensure_ascii=False)}}]}

        class FakeClient:
            def __init__(self, **_kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return None

            async def post(self, url, **kwargs):
                captured["url"] = url
                captured["payload"] = kwargs["json"]
                return FakeResponse()

        provider_globals["resolve_llm_config"] = lambda _selection: {
            "api_key": "fixture-key",
            "base_url": "https://fixture.invalid/v1",
            "model": "fixture-model",
            "timeout": 3,
            "profile_id": "fixture-model",
            "profile_name": "Fixture model",
        }
        provider_globals["httpx"].AsyncClient = FakeClient
        try:
            result = asyncio.run(service.blind_score_snapshot(score_body()))
        finally:
            provider_globals["resolve_llm_config"] = original_resolve
            provider_globals["httpx"].AsyncClient = original_client

        self.assertEqual("https://fixture.invalid/v1/chat/completions", captured["url"])
        self.assertEqual("fixture-model", captured["payload"]["model"])
        self.assertEqual({"type": "json_object"}, captured["payload"]["response_format"])
        outbound_user_payload = json.loads(captured["payload"]["messages"][1]["content"])
        self.assertEqual(service.BLIND_SCORE_PAYLOAD_KEYS, set(outbound_user_payload))
        self.assertEqual(score_body()["draft_snapshot"], outbound_user_payload["draft_snapshot"])
        serialized = json.dumps(outbound_user_payload, ensure_ascii=False).lower()
        for forbidden in ("score_runs", "overrides", "insights", "predictions", "retros", "comments", "persona", "benchmark", "post_publish"):
            self.assertNotIn(forbidden, serialized)
        self.assertEqual("content_structure_quality_only", result["assessment_scope"])

    def test_composite_is_computed_from_validated_integer_scores(self):
        model_result = valid_model_result()
        expected_scores = {dim_id: item["score"] for dim_id, item in model_result["dimensions"].items()}

        async def fake_call(*_args, **_kwargs):
            return {**model_result, "_llm": {"model": "fixture"}}

        self.globals["call_llm_json"] = fake_call
        result = asyncio.run(service.blind_score_snapshot(score_body()))
        self.assertEqual(expected_scores, result["scores"])
        self.assertEqual(service.composite_from_profile_scores("douyin_speech", expected_scores), result["composite"])
        self.assertEqual(2, len(result["weakest_dimensions"]))

    def test_strict_output_rejects_missing_confidence_and_model_composite(self):
        missing_confidence = valid_model_result()
        first_dimension = next(iter(missing_confidence["dimensions"]))
        missing_confidence["dimensions"][first_dimension].pop("confidence")
        with self.assertRaisesRegex(ValueError, "字段不完整"):
            service._validate_blind_score_result("douyin_speech", missing_confidence)

        with_model_composite = {**valid_model_result(), "composite": 9.99}
        with self.assertRaisesRegex(ValueError, "unexpected=.*composite"):
            service._validate_blind_score_result("douyin_speech", with_model_composite)

    def test_request_rejects_any_context_outside_allowlist(self):
        contaminated = score_body()
        contaminated["history"] = {"actual_views": 100000}
        with self.assertRaisesRegex(ValueError, "unexpected=.*history"):
            service.build_blind_score_request(contaminated)

        mismatched = score_body()
        mismatched["content_form"] = "wechat_article"
        with self.assertRaisesRegex(ValueError, "必须一致"):
            service.build_blind_score_request(mismatched)

    def test_each_profile_requires_its_complete_dimension_set(self):
        for target_form in ("douyin_speech", "wechat_article"):
            validated = service._validate_blind_score_result(target_form, valid_model_result(target_form))
            self.assertEqual(set(service.profile_dimensions(target_form)), set(validated["dimensions"]))

    def test_legacy_prediction_helper_no_longer_persists_preview_scores(self):
        helper_globals = service.ai_score_script.__globals__
        originals = {
            name: helper_globals[name]
            for name in ("get_script_payload", "read_json", "call_llm_json")
        }

        async def fake_call(*_args, **_kwargs):
            dimensions = service.profile_dimensions("douyin_speech")
            return {
                "scores": {dim_id: 3 for dim_id in dimensions},
                "reasons": {dim_id: f"证据 {dim_id}" for dim_id in dimensions},
                "summary": "临时预测准备评分。",
                "revision_notes": ["补充一个转折。"],
                "_llm": {"model": "fixture"},
            }

        helper_globals["get_script_payload"] = lambda _path: {
            "path": "scripts/fixture.md",
            "text": "fixture content",
            "hash": "fixture-hash",
        }
        helper_globals["read_json"] = lambda *_args: {}
        helper_globals["call_llm_json"] = fake_call
        try:
            result = asyncio.run(service.ai_score_script({
                "script_path": "scripts/fixture.md",
                "target_form": "douyin_speech",
                "llm": {"profile_id": "fixture"},
            }))
        finally:
            for name, value in originals.items():
                helper_globals[name] = value

        self.assertNotIn("save_script_score_cache", helper_globals)
        self.assertEqual({"saved": False, "kind": "temporary_prediction_helper"}, result["persistence"])


if __name__ == "__main__":
    unittest.main()
