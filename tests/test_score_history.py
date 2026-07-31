from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

import server.service as service


def save_body(preview_id: str = "preview-fixture-001", *, model: str = "fixture-a", content: str = "一篇用于验证历史评分的稿件。") -> dict:
    dimensions = {
        dim_id: {"score": 2 + (index % 3), "confidence": "high", "reason": f"证据 {dim_id}"}
        for index, dim_id in enumerate(service.profile_dimensions("douyin_speech"))
    }
    scores = {dim_id: item["score"] for dim_id, item in dimensions.items()}
    return {
        "preview_id": preview_id,
        "draft_snapshot": {"title": "历史评分测试", "content": content},
        "content_identity": {"content_id": "fixture-content", "script_path": None},
        "source": {"kind": "original", "parent_run_id": None},
        "score_result": {
            "target_form": "douyin_speech",
            "rubric_version": "v0",
            "draft_hash": hashlib.sha256(content.encode("utf-8")).hexdigest()[:12],
            "dimensions": dimensions,
            "composite": service.composite_from_profile_scores("douyin_speech", scores),
            "summary": "结构判断摘要。",
            "revision_notes": ["补一个具体转折。"],
            "llm": {"model": model, "profile_name": model, "base_url": "https://fixture.invalid/v1"},
        },
        "llm_profile_id": model,
    }


class ScoreHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.globals = service.save_score_run.__globals__
        self.original_dir = self.globals["SCORE_RUNS_DIR"]
        self.globals["SCORE_RUNS_DIR"] = Path(self.temp.name) / "score-runs"

    def tearDown(self):
        self.globals["SCORE_RUNS_DIR"] = self.original_dir
        self.temp.cleanup()

    def test_preview_save_is_explicit_and_idempotent(self):
        first = service.save_score_run(save_body())
        second = service.save_score_run(save_body())
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(first["run"]["id"], second["run"]["id"])
        self.assertEqual(1, len(list((Path(self.temp.name) / "score-runs").glob("*.json"))))
        self.assertEqual("original", first["run"]["source"]["kind"])
        self.assertEqual("temporary_preview", "temporary_preview")

    def test_override_is_append_only_and_recomputes_composite(self):
        run = service.save_score_run(save_body())["run"]
        dimension_id = next(iter(run["ai_result"]["dimensions"]))
        original = run["ai_result"]["dimensions"][dimension_id]["score"]
        updated = service.append_score_override(run["id"], {"dimension_id": dimension_id, "score": 5, "reason": "我认为开头更强。"})["run"]
        updated = service.append_score_override(run["id"], {"dimension_id": dimension_id, "score": 4, "reason": "复看后调整。"})["run"]
        self.assertEqual(original, updated["ai_result"]["dimensions"][dimension_id]["score"])
        self.assertEqual(2, len(updated["overrides"]))
        self.assertEqual(4, updated["effective_scores"][dimension_id])
        self.assertNotEqual(updated["ai_result"]["composite"], updated["effective_composite"])

    def test_void_requires_confirmation_and_preserves_audit(self):
        run = service.save_score_run(save_body())["run"]
        with self.assertRaisesRegex(ValueError, "明确确认"):
            service.void_score_run(run["id"], {"confirm": False, "reason": ""})
        voided = service.void_score_run(run["id"], {"confirm": True, "reason": "误存"})["run"]
        self.assertTrue(voided["is_voided"])
        self.assertEqual("误存", voided["void_reason"])
        self.assertEqual(0, service.list_score_runs()["count"])
        self.assertEqual(1, service.list_score_runs({"include_voided": "true"})["count"])

    def test_filters_comparison_fields_and_sample_guarded_insights(self):
        first = service.save_score_run(save_body("preview-fixture-101", model="fixture-a"))["run"]
        second_body = save_body("preview-fixture-102", model="fixture-b")
        first_dim = next(iter(second_body["score_result"]["dimensions"]))
        second_body["score_result"]["dimensions"][first_dim]["score"] = 5
        scores = {key: value["score"] for key, value in second_body["score_result"]["dimensions"].items()}
        second_body["score_result"]["composite"] = service.composite_from_profile_scores("douyin_speech", scores)
        second = service.save_score_run(second_body)["run"]
        filtered = service.list_score_runs({"content_id": first["content_id"], "model": "fixture-b"})
        self.assertEqual([second["id"]], [item["id"] for item in filtered["runs"]])
        insights = service.score_run_insights("douyin_speech")
        self.assertEqual("sample_insufficient", insights["weaknesses"]["status"])
        self.assertEqual([], insights["weaknesses"]["items"])
        self.assertEqual("ready", insights["model_divergence"]["status"])

    def test_save_rejects_tampered_composite_and_hash(self):
        bad_composite = save_body("preview-fixture-201")
        bad_composite["score_result"]["composite"] = 9.99
        with self.assertRaisesRegex(ValueError, "后端公式"):
            service.save_score_run(bad_composite)
        bad_hash = save_body("preview-fixture-202")
        bad_hash["score_result"]["draft_hash"] = "000000000000"
        with self.assertRaisesRegex(ValueError, "稿件快照"):
            service.save_score_run(bad_hash)

    def test_preview_id_conflict_cannot_overwrite_existing_run(self):
        service.save_score_run(save_body("preview-conflict-001", content="第一版内容。"))
        conflicting = save_body("preview-conflict-001", content="第二版内容。")
        with self.assertRaisesRegex(ValueError, "不同评分"):
            service.save_score_run(conflicting)


if __name__ == "__main__":
    unittest.main()
