from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import server.service as service


class PublishRetroLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=service.ROOT)
        self.root = Path(self.temp.name)
        self.formal_dir = self.root / "formal-predictions"
        self.state_path = self.root / ".cheat-state.json"
        self.state_path.write_text(json.dumps({"profiles": {"douyin_speech": {"calibration_samples": 0}}}), encoding="utf-8")
        self.lifecycle_globals = service.register_production_event.__globals__
        self.prediction_globals = service.save_prediction.__globals__
        names = ["PRODUCTION_EVENTS_DIR", "PUBLISH_EVENTS_DIR", "PERFORMANCE_SNAPSHOTS_DIR", "RETRO_DRAFTS_DIR", "RETROS_DIR", "RETRO_OBSERVATIONS_DIR", "CHEAT_STATE_PATH"]
        self.originals = {name: self.lifecycle_globals[name] for name in names}
        self.originals["formal"] = self.prediction_globals["FORMAL_PREDICTIONS_DIR"]
        for name in names[:-1]:
            directory = self.root / name.lower()
            directory.mkdir(parents=True)
            self.lifecycle_globals[name] = directory
        self.lifecycle_globals["CHEAT_STATE_PATH"] = self.state_path
        self.prediction_globals["FORMAL_PREDICTIONS_DIR"] = self.formal_dir
        self.prediction_id = "pr_" + "1" * 24
        self.version_id = "pv_" + "2" * 24
        self.title = "生命周期测试"
        self.content = "第一句说明问题。第二句给出证据。第三句完成结论。"
        self.version_path = self.formal_dir / self.prediction_id / "versions" / f"{self.version_id}.json"
        self.version_path.parent.mkdir(parents=True)
        version = {
            "schema_version": "prediction-version.v1", "id": self.version_id, "prediction_id": self.prediction_id,
            "version_number": 1, "target_form": "douyin_speech", "draft_snapshot": {"title": self.title, "content": self.content, "hash": hashlib.sha256(self.content.encode()).hexdigest()[:12]},
            "score_evidence": {"effective_composite": 7.2, "effective_scores": {key: 3 for key in service.profile_dimensions("douyin_speech")}},
            "bucket": "命中", "probabilities": {"底部": 10, "基础盘": 20, "命中": 40, "小爆": 20, "大爆": 10},
            "reason": "方向性预测", "anchors": "N/A", "counterfactuals": "更高则低估 hook", "hypothesis": "测试 hook",
            "blind_status": "confirmed_unpublished_no_data_seen", "prediction_basis": "pre_shoot", "created_at": service.now_iso(),
        }
        self.version_path.write_text(json.dumps(version, ensure_ascii=False), encoding="utf-8")
        self.record_path = self.formal_dir / self.prediction_id / "record.json"
        self.record_path.write_text(json.dumps({
            "schema_version": "prediction-record.v1", "id": self.prediction_id, "content_id": "ct_test", "target_form": "douyin_speech",
            "created_at": service.now_iso(), "updated_at": service.now_iso(), "voided_at": None, "versions": [{"id": self.version_id, "version_number": 1}], "audit": {"events": []},
        }), encoding="utf-8")

    def tearDown(self):
        for name, value in self.originals.items():
            if name == "formal":
                self.prediction_globals["FORMAL_PREDICTIONS_DIR"] = value
            else:
                self.lifecycle_globals[name] = value
        self.temp.cleanup()

    def production_body(self, content: str | None = None) -> dict:
        return {"prediction_id": self.prediction_id, "prediction_version_id": self.version_id, "occurred_at": "2026-07-30T10:00:00+00:00", "final_title": self.title, "final_content": content or self.content, "source": "manual_ui", "supersedes_event_id": None, "correction_reason": None}

    def publish_body(self, production_id: str, *, published_at: str = "2026-07-30T11:00:00+00:00") -> dict:
        return {"prediction_id": self.prediction_id, "prediction_version_id": self.version_id, "production_event_id": production_id, "platform": "douyin", "url": "https://www.douyin.com/video/123", "external_content_id": "123", "published_at": published_at, "source": "manual_ui", "supersedes_event_id": None, "correction_reason": None}

    def manual_metrics(self) -> dict:
        return {"views": 1000, "likes": 100, "comments": 20, "collects": 15, "shares": 8, "completion_rate": 0.42}

    def reviewed_retro(self) -> dict:
        return {"actual_bucket": "基础盘", "outcome": "T+0 播放 1000", "verified": "开头获得基本曝光", "disproved": "未达到命中档", "key_deviations": "播放低于预测档位", "audience_reception": "评论认可问题定义", "new_observations": "候选观察：开头清晰仍不足以保证留存", "review_notes": "已人工逐项检查"}

    def prepare_publish(self, *, published_at: str = "2026-07-30T11:00:00+00:00") -> dict:
        production = service.register_production_event(self.production_body())["event"]
        return service.register_publish_event(self.publish_body(production["id"], published_at=published_at))["event"]

    def test_voided_prediction_and_missing_production_cannot_publish(self):
        with self.assertRaisesRegex(ValueError, "发布前必须先完成"):
            service.register_publish_event(self.publish_body("prod_" + "0" * 24))
        record = json.loads(self.record_path.read_text(encoding="utf-8"))
        record["voided_at"] = service.now_iso()
        self.record_path.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "已作废"):
            service.register_publish_event(self.publish_body("prod_" + "0" * 24))

    def test_material_change_is_auditable_and_blocks_publish(self):
        event = service.register_production_event(self.production_body("完全不同的新稿，主题、论证和结论均已改变。"))["event"]
        self.assertTrue(event["requires_prediction_redo"])
        self.assertGreaterEqual(event["diff"]["changed_ratio"], 0.30)
        with self.assertRaisesRegex(Exception, "prediction v2/redo"):
            service.register_publish_event(self.publish_body(event["id"]))

    def test_publish_is_idempotent_and_conflicting_duplicate_is_rejected(self):
        production = service.register_production_event(self.production_body())["event"]
        body = self.publish_body(production["id"])
        first = service.register_publish_event(body)
        second = service.register_publish_event(body)
        self.assertTrue(second["idempotent"])
        self.assertEqual(first["event"]["id"], second["event"]["id"])
        changed = {**body, "url": "https://www.douyin.com/video/456"}
        with self.assertRaisesRegex(Exception, "supersede"):
            service.register_publish_event(changed)

    def test_due_at_and_waiting_due_overdue_states(self):
        event = self.prepare_publish()
        due = datetime.fromisoformat(event["due_at"])
        self.assertEqual("waiting", service.lifecycle_status(event, due - timedelta(seconds=1)))
        self.assertEqual("due", service.lifecycle_status(event, due + timedelta(hours=1)))
        self.assertEqual("overdue", service.lifecycle_status(event, due + timedelta(days=1)))

    def test_manual_schema_is_strict_and_early_retro_requires_confirmation(self):
        publish = self.prepare_publish(published_at=(datetime.now(timezone.utc) - timedelta(hours=1)).isoformat())
        snapshot_body = {"prediction_id": self.prediction_id, "prediction_version_id": self.version_id, "publish_event_id": publish["id"], "snapshot_at": service.now_iso(), "metrics": {**self.manual_metrics(), "unexpected": 1}, "evidence_ref": "后台截图 screenshot-1", "data_quality": "high"}
        with self.assertRaises(service.DimensionMismatchError):
            service.create_manual_performance_snapshot(snapshot_body)
        snapshot_body["metrics"] = self.manual_metrics()
        snapshot = service.create_manual_performance_snapshot(snapshot_body)["snapshot"]
        retro_body = {"prediction_id": self.prediction_id, "prediction_version_id": self.version_id, "publish_event_id": publish["id"], "snapshot_ids": [snapshot["id"]], "snapshot_basis": "selected_by_user", "draft_id": None, "top_comments": "评论 A", "audience_notes": "受众反馈", "early_retro_confirmed": False, "user_review_confirmed": True, "reviewed_retro": self.reviewed_retro(), "supersedes_retro_id": None, "correction_reason": None}
        with self.assertRaisesRegex(Exception, "提前复盘"):
            service.save_retro(retro_body)
        prediction_bytes = self.version_path.read_bytes()
        saved = service.save_retro({**retro_body, "early_retro_confirmed": True})["retro"]
        self.assertTrue(saved["early_retro"])
        self.assertEqual(0.5, saved["eligibility"]["weight"])
        self.assertEqual(prediction_bytes, self.version_path.read_bytes())

    def test_snapshot_basis_must_match_saved_snapshot_history(self):
        now = datetime.now(timezone.utc)
        publish = self.prepare_publish(published_at=(now - timedelta(days=10)).isoformat())
        snapshots = []
        for offset, evidence in ((4, "T+6 后台截图"), (2, "T+8 后台截图")):
            snapshots.append(service.create_manual_performance_snapshot({
                "prediction_id": self.prediction_id,
                "prediction_version_id": self.version_id,
                "publish_event_id": publish["id"],
                "snapshot_at": (now - timedelta(days=offset)).isoformat(),
                "metrics": self.manual_metrics(),
                "evidence_ref": evidence,
                "data_quality": "high",
            })["snapshot"])
        body = {
            "prediction_id": self.prediction_id,
            "prediction_version_id": self.version_id,
            "publish_event_id": publish["id"],
            "snapshot_ids": [snapshots[0]["id"]],
            "snapshot_basis": "latest_available",
            "draft_id": None,
            "top_comments": "评论 A",
            "audience_notes": "受众反馈",
            "early_retro_confirmed": False,
            "user_review_confirmed": True,
            "reviewed_retro": self.reviewed_retro(),
            "supersedes_retro_id": None,
            "correction_reason": None,
        }
        with self.assertRaisesRegex(ValueError, "最新可用"):
            service.save_retro(body)

    def test_latest_at_or_after_due_requires_due_snapshot(self):
        now = datetime.now(timezone.utc)
        publish = self.prepare_publish(published_at=(now - timedelta(hours=1)).isoformat())
        snapshot = service.create_manual_performance_snapshot({
            "prediction_id": self.prediction_id,
            "prediction_version_id": self.version_id,
            "publish_event_id": publish["id"],
            "snapshot_at": now.isoformat(),
            "metrics": self.manual_metrics(),
            "evidence_ref": "T+0 后台截图",
            "data_quality": "high",
        })["snapshot"]
        body = {
            "prediction_id": self.prediction_id,
            "prediction_version_id": self.version_id,
            "publish_event_id": publish["id"],
            "snapshot_ids": [snapshot["id"]],
            "snapshot_basis": "latest_at_or_after_due",
            "draft_id": None,
            "top_comments": "评论 A",
            "audience_notes": "受众反馈",
            "early_retro_confirmed": True,
            "user_review_confirmed": True,
            "reviewed_retro": self.reviewed_retro(),
            "supersedes_retro_id": None,
            "correction_reason": None,
        }
        with self.assertRaisesRegex(ValueError, "尚无到期后"):
            service.save_retro(body)

    def test_wrong_wechat_identity_cannot_write_snapshot(self):
        record = json.loads(self.record_path.read_text(encoding="utf-8"))
        record["target_form"] = "wechat_article"
        self.record_path.write_text(json.dumps(record), encoding="utf-8")
        version = json.loads(self.version_path.read_text(encoding="utf-8"))
        version["target_form"] = "wechat_article"
        self.version_path.write_text(json.dumps(version), encoding="utf-8")
        production = service.register_production_event(self.production_body())["event"]
        pub_body = self.publish_body(production["id"])
        pub_body.update({"platform": "wechat", "url": "https://mp.weixin.qq.com/s/test", "external_content_id": "article-1"})
        publish = service.register_publish_event(pub_body)["event"]
        original = service.collector_runtime.wechat_credentials
        service.collector_runtime.wechat_credentials = lambda: {"fakeid": "fixture-account-090f1fa678fc"}
        try:
            before = list(self.lifecycle_globals["PERFORMANCE_SNAPSHOTS_DIR"].glob("*.json"))
            with self.assertRaisesRegex(ValueError, "无法确认"):
                service.create_wechat_performance_snapshot({"prediction_id": self.prediction_id, "prediction_version_id": self.version_id, "publish_event_id": publish["id"], "fakeid": "wrong-account", "article_id": "article-1", "snapshot_at": service.now_iso()})
            self.assertEqual(before, list(self.lifecycle_globals["PERFORMANCE_SNAPSHOTS_DIR"].glob("*.json")))
        finally:
            service.collector_runtime.wechat_credentials = original

    def test_wechat_uses_publication_copy_confirmation_semantics(self):
        record = json.loads(self.record_path.read_text(encoding="utf-8"))
        record["target_form"] = "wechat_article"
        self.record_path.write_text(json.dumps(record), encoding="utf-8")
        version = json.loads(self.version_path.read_text(encoding="utf-8"))
        version["target_form"] = "wechat_article"
        self.version_path.write_text(json.dumps(version), encoding="utf-8")
        event = service.register_production_event(self.production_body())["event"]
        self.assertEqual("publication_copy_confirmation", event["event_type"])
        self.assertEqual("wechat", event["platform"])

    def test_reconstructed_voided_and_low_quality_are_not_eligible(self):
        record = {"voided_at": None}
        version = {"blind_status": "confirmed_unpublished_no_data_seen", "prediction_basis": "pre_shoot"}
        snapshot = {"id": "ps_x", "data_quality": "low", "metrics": {"views": 10}}
        self.assertFalse(service._retro_eligibility(record, version, [snapshot], False)["calibration_eligible"])
        snapshot["data_quality"] = "high"
        version["prediction_basis"] = "reconstructed_post_publish"
        self.assertFalse(service._retro_eligibility(record, version, [snapshot], False)["calibration_eligible"])
        version["prediction_basis"] = "pre_shoot"
        record["voided_at"] = service.now_iso()
        self.assertFalse(service._retro_eligibility(record, version, [snapshot], False)["calibration_eligible"])

    def test_blind_score_payload_has_no_lifecycle_or_observation_data(self):
        payload, _selection = service.build_blind_score_request({"draft_snapshot": {"title": "盲区", "content": "只包含待评分稿件"}, "content_form": "douyin_speech", "target_form": "douyin_speech", "llm": {"profile_id": "fixture"}})
        serialized = json.dumps(payload, ensure_ascii=False).lower()
        for forbidden in ("publishevent", "performance", "retro", "comment", "observation", "production"):
            self.assertNotIn(forbidden, serialized)

    def test_legacy_markdown_retro_write_is_closed(self):
        with self.assertRaisesRegex(Exception, "只读兼容"):
            service.append_retro({})


if __name__ == "__main__":
    unittest.main()
