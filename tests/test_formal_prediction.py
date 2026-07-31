from __future__ import annotations

import asyncio
import hashlib
import json
import tempfile
import unittest
import uuid
from pathlib import Path

import server.service as service


def score_body(preview_id: str, script_path: str, content: str) -> dict:
    dimensions = {
        dim_id: {"score": 2 + (index % 3), "confidence": "high", "reason": f"稿件证据 {dim_id}"}
        for index, dim_id in enumerate(service.profile_dimensions("douyin_speech"))
    }
    scores = {dim_id: item["score"] for dim_id, item in dimensions.items()}
    return {
        "preview_id": preview_id,
        "draft_snapshot": {"title": "正式预测测试", "content": content},
        "content_identity": {"content_id": "", "script_path": script_path},
        "source": {"kind": "original", "parent_run_id": None},
        "score_result": {
            "target_form": "douyin_speech",
            "rubric_version": "v0",
            "draft_hash": hashlib.sha256(content.encode("utf-8")).hexdigest()[:12],
            "dimensions": dimensions,
            "composite": service.composite_from_profile_scores("douyin_speech", scores),
            "summary": "评分摘要。",
            "revision_notes": ["修订建议。"],
            "llm": {"model": "fixture-score", "profile_name": "fixture-score", "base_url": "https://fixture.invalid/v1"},
        },
        "llm_profile_id": "fixture-score",
    }


def blind_confirmation(*, confirmed: bool = True, published: bool = False, seen: bool = False) -> dict:
    return {"confirmed": confirmed, "target_published": published, "posterior_data_seen": seen}


def reviewed(probabilities: list[dict] | None = None, *, anchors: str = "N/A：校准样本不足，暂无可用历史锚点。") -> dict:
    return {
        "title": "正式预测测试",
        "bucket": "基础盘",
        "probabilities": probabilities or [
            {"label": "底部", "value": 25},
            {"label": "基础盘", "value": 30},
            {"label": "命中", "value": 20},
            {"label": "小爆", "value": 15},
            {"label": "大爆", "value": 10},
        ],
        "reason": "结构基本成立，但样本不足，只做方向性 bet。",
        "factors": "正向：开头明确；负向：留存节奏仍偏弱。",
        "anchors": anchors,
        "counterfactuals": "若进入更高档位，说明情绪代入权重被低估；若落底部，说明开头承诺不足。",
        "hypothesis": "本次测试开头明确度能否抵消中段节奏偏弱。",
    }


class FormalPredictionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=service.ROOT)
        self.root = Path(self.temp.name)
        self.scripts_dir = self.root / "scripts"
        self.score_runs_dir = self.root / "score-runs"
        self.formal_dir = self.root / "formal-predictions"
        self.drafts_dir = self.root / "prediction-drafts"
        self.state_path = self.root / ".cheat-state.json"
        self.scripts_dir.mkdir(parents=True)
        self.state_path.write_text(json.dumps({"profiles": {"douyin_speech": {"calibration_samples": 0}}}), encoding="utf-8")

        self.score_globals = service.save_score_run.__globals__
        self.prediction_globals = service.save_prediction.__globals__
        self.script_globals = service.get_script_payload.__globals__
        self.originals = {
            "score_runs": self.score_globals["SCORE_RUNS_DIR"],
            "formal": self.prediction_globals["FORMAL_PREDICTIONS_DIR"],
            "drafts": self.prediction_globals["PREDICTION_DRAFTS_DIR"],
            "state": self.prediction_globals["CHEAT_STATE_PATH"],
            "scripts_prediction": self.prediction_globals["SCRIPTS_DIR"],
            "scripts_content": self.script_globals["SCRIPTS_DIR"],
            "list_predictions": self.prediction_globals["list_cheat_predictions"],
            "call_llm": self.prediction_globals["call_llm_json"],
        }
        self.score_globals["SCORE_RUNS_DIR"] = self.score_runs_dir
        self.prediction_globals["FORMAL_PREDICTIONS_DIR"] = self.formal_dir
        self.prediction_globals["PREDICTION_DRAFTS_DIR"] = self.drafts_dir
        self.prediction_globals["CHEAT_STATE_PATH"] = self.state_path
        self.prediction_globals["SCRIPTS_DIR"] = self.scripts_dir
        self.script_globals["SCRIPTS_DIR"] = self.scripts_dir
        self.prediction_globals["list_cheat_predictions"] = lambda: []

        self.script_content = "# 正式预测测试\n\n第一句直接说明代价。中段给出一个具体转折。"
        self.script_path = self.scripts_dir / "final.md"
        self.script_path.write_text(self.script_content, encoding="utf-8")
        self.relative_script = self.script_path.relative_to(service.ROOT).as_posix()

    def tearDown(self):
        self.score_globals["SCORE_RUNS_DIR"] = self.originals["score_runs"]
        self.prediction_globals["FORMAL_PREDICTIONS_DIR"] = self.originals["formal"]
        self.prediction_globals["PREDICTION_DRAFTS_DIR"] = self.originals["drafts"]
        self.prediction_globals["CHEAT_STATE_PATH"] = self.originals["state"]
        self.prediction_globals["SCRIPTS_DIR"] = self.originals["scripts_prediction"]
        self.script_globals["SCRIPTS_DIR"] = self.originals["scripts_content"]
        self.prediction_globals["list_cheat_predictions"] = self.originals["list_predictions"]
        self.prediction_globals["call_llm_json"] = self.originals["call_llm"]
        self.temp.cleanup()

    def save_run(self, preview_id: str = "preview-formal-001", content: str | None = None) -> dict:
        return service.save_score_run(score_body(preview_id, self.relative_script, content or self.script_content))["run"]

    def create_draft_receipt(self, run: dict, *, prediction_id: str | None = None, value: dict | None = None) -> str:
        draft_id = "pd_" + uuid.uuid4().hex[:24]
        payload = {
            "schema_version": "prediction-draft.v1",
            "id": draft_id,
            "score_run_id": run["id"],
            "prediction_id": prediction_id,
            "target_form": "douyin_speech",
            "draft_hash": service.script_body_hash(self.script_content),
            "blind_status": "confirmed_unpublished_no_data_seen",
            "prediction_basis": "pre_shoot",
            "calibration": {"sample_count": 0, "confidence": "极低", "minimum_for_full_anchors": 5, "mode": "cold_start", "cold_start": True},
            "ai_raw": value or reviewed(),
            "prediction_model": {"model": "fixture-predict"},
            "created_at": service.now_iso(),
            "consumed_at": None,
        }
        service.CollectorStorage(self.drafts_dir).write_json(self.drafts_dir / f"{draft_id}.json", payload)
        return draft_id

    def save_prediction(self, run: dict, draft_id: str, *, prediction_id: str | None = None, value: dict | None = None) -> dict:
        return service.save_prediction({
            "draft_id": draft_id,
            "score_run_id": run["id"],
            "prediction_id": prediction_id,
            "prediction_basis": "pre_shoot",
            "blind_confirmation": blind_confirmation(),
            "review_confirmed": True,
            "reviewed_prediction": value or reviewed(),
        })

    def test_temporary_preview_cannot_create_formal_prediction(self):
        with self.assertRaisesRegex(FileNotFoundError, "评分记录不存在"):
            service.save_prediction({
                "draft_id": "pd_" + "0" * 24,
                "score_run_id": "sr_" + "0" * 24,
                "prediction_id": None,
                "prediction_basis": "pre_shoot",
                "blind_confirmation": blind_confirmation(),
                "review_confirmed": True,
                "reviewed_prediction": reviewed(),
            })

    def test_hash_mismatch_blocks_before_ai_generation(self):
        run = self.save_run()
        self.script_path.write_text(self.script_content + "发布前又改了一句。", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "hash 不一致"):
            asyncio.run(service.ai_prediction_draft({
                "score_run_id": run["id"], "prediction_id": None, "prediction_basis": "pre_shoot",
                "blind_confirmation": blind_confirmation(), "llm": {"profile_id": "fixture"},
            }))

    def test_blind_confirmation_is_enforced_before_generation(self):
        run = self.save_run()
        with self.assertRaisesRegex(ValueError, "明确确认"):
            asyncio.run(service.ai_prediction_draft({
                "score_run_id": run["id"], "prediction_id": None, "prediction_basis": "pre_shoot",
                "blind_confirmation": blind_confirmation(confirmed=False), "llm": {"profile_id": "fixture"},
            }))
        with self.assertRaisesRegex(ValueError, "已经看过"):
            asyncio.run(service.ai_prediction_draft({
                "score_run_id": run["id"], "prediction_id": None, "prediction_basis": "pre_shoot",
                "blind_confirmation": blind_confirmation(seen=True), "llm": {"profile_id": "fixture"},
            }))

    def test_probability_schema_and_cold_start_honesty_are_strict(self):
        run = self.save_run()
        draft_id = self.create_draft_receipt(run)
        bad_total = reviewed([
            {"label": "底部", "value": 25}, {"label": "基础盘", "value": 25}, {"label": "命中", "value": 25},
            {"label": "小爆", "value": 25}, {"label": "大爆", "value": 5},
        ])
        with self.assertRaisesRegex(Exception, "合计 100"):
            self.save_prediction(run, draft_id, value=bad_total)
        too_sharp = reviewed([
            {"label": "底部", "value": 5}, {"label": "基础盘", "value": 60}, {"label": "命中", "value": 20},
            {"label": "小爆", "value": 10}, {"label": "大爆", "value": 5},
        ])
        with self.assertRaisesRegex(ValueError, "概率必须保持较平"):
            self.save_prediction(run, draft_id, value=too_sharp)
        with self.assertRaisesRegex(ValueError, "anchors 必须"):
            self.save_prediction(run, draft_id, value=reviewed(anchors="暂无锚点"))

    def test_saved_commitment_cannot_be_deleted_overwritten_or_mutated_through_score_run(self):
        run = self.save_run()
        result = self.save_prediction(run, self.create_draft_receipt(run))
        version = result["version"]
        version_path = self.formal_dir / result["prediction"]["id"] / "versions" / f"{version['id']}.json"
        original_bytes = version_path.read_bytes()
        with self.assertRaisesRegex(ValueError, "禁止硬删除"):
            service.delete_prediction_record(result["prediction"]["id"])
        with self.assertRaisesRegex(ValueError, "绑定正式预测"):
            service.append_score_override(run["id"], {"dimension_id": "hook", "score": 5, "reason": "事后修改"})
        with self.assertRaisesRegex(ValueError, "预测闭环"):
            service.void_score_run(run["id"], {"confirm": True, "reason": "想改依据"})
        voided = service.void_formal_prediction(result["prediction"]["id"], {"confirm": True, "reason": "方向改变"})["prediction"]
        self.assertTrue(voided["is_voided"])
        self.assertEqual(original_bytes, version_path.read_bytes())

    def test_redo_appends_new_version_and_preserves_v1(self):
        first_run = self.save_run("preview-formal-v1")
        first = self.save_prediction(first_run, self.create_draft_receipt(first_run))
        prediction_id = first["prediction"]["id"]
        v1_path = self.formal_dir / prediction_id / "versions" / f"{first['version']['id']}.json"
        v1_bytes = v1_path.read_bytes()

        second_run = self.save_run("preview-formal-v2")
        second = self.save_prediction(second_run, self.create_draft_receipt(second_run, prediction_id=prediction_id), prediction_id=prediction_id)
        self.assertEqual(2, second["version"]["version_number"])
        self.assertEqual(2, len(second["prediction"]["version_records"]))
        self.assertEqual(v1_bytes, v1_path.read_bytes())


if __name__ == "__main__":
    unittest.main()
