from __future__ import annotations

import asyncio
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import server.service as service


class RubricEvolutionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=service.ROOT)
        self.root = Path(self.temp.name)
        self.globals = service.create_bump_proposal.__globals__
        self.profile_globals = service.formal_rubric_version.__globals__
        self.blind_globals = service.blind_score_snapshot.__globals__
        self.prediction_globals = service.get_formal_prediction.__globals__
        self.cache_globals = service.expire_profile_score_cache.__globals__
        self.paths = {
            "CHEAT_STATE_PATH": self.root / ".cheat-state.json",
            "SCRIPT_SCORE_CACHE_PATH": self.root / "script-score-cache.json",
            "FORMAL_PREDICTIONS_DIR": self.root / "formal-predictions",
            "RETROS_DIR": self.root / "retros",
            "PERFORMANCE_SNAPSHOTS_DIR": self.root / "snapshots",
            "RETRO_OBSERVATIONS_DIR": self.root / "observations",
            "RUBRIC_EVOLUTION_DIR": self.root / "rubric-evolution",
            "RUBRIC_VERSIONS_DIR": self.root / "rubric-evolution" / "versions",
            "BUMP_PROPOSALS_DIR": self.root / "rubric-evolution" / "proposals",
            "CANDIDATE_RUBRICS_DIR": self.root / "rubric-evolution" / "candidate-rubrics",
            "RESCORE_JOBS_DIR": self.root / "rubric-evolution" / "rescore-jobs",
            "RESCORE_RESULTS_DIR": self.root / "rubric-evolution" / "rescore-results",
            "RANK_VALIDATIONS_DIR": self.root / "rubric-evolution" / "rank-validations",
            "CROSS_MODEL_AUDITS_DIR": self.root / "rubric-evolution" / "cross-model-audits",
            "RUBRIC_ACTIVATIONS_DIR": self.root / "rubric-evolution" / "activations",
            "RUBRIC_MEMOS_DIR": self.root / "rubric-evolution" / "memos",
            "RUBRIC_OBSERVATION_LIFECYCLE_DIR": self.root / "rubric-evolution" / "observation-lifecycle",
        }
        for path in self.paths.values():
            (path if path.suffix == "" else path.parent).mkdir(parents=True, exist_ok=True)
        self.paths["CHEAT_STATE_PATH"].write_text(json.dumps({"profiles": {"douyin_speech": {"rubric_version": "v0", "calibration_samples": 5}}}), encoding="utf-8")
        self.paths["SCRIPT_SCORE_CACHE_PATH"].write_text(json.dumps({"x": {"profiles": {"douyin_speech": {"rubric_version": "v0", "evidence": "keep"}}}}), encoding="utf-8")
        names = list(self.paths)
        self.originals = {name: self.globals[name] for name in names}
        for name, value in self.paths.items():
            self.globals[name] = value
        self.profile_originals = {name: self.profile_globals[name] for name in ("RUBRIC_VERSIONS_DIR", "CHEAT_STATE_PATH")}
        self.profile_globals["RUBRIC_VERSIONS_DIR"] = self.paths["RUBRIC_VERSIONS_DIR"]
        self.profile_globals["CHEAT_STATE_PATH"] = self.paths["CHEAT_STATE_PATH"]
        self.blind_original = self.blind_globals["CHEAT_STATE_PATH"]
        self.blind_globals["CHEAT_STATE_PATH"] = self.paths["CHEAT_STATE_PATH"]
        self.prediction_original = self.prediction_globals["FORMAL_PREDICTIONS_DIR"]
        self.prediction_globals["FORMAL_PREDICTIONS_DIR"] = self.paths["FORMAL_PREDICTIONS_DIR"]
        self.cache_original = self.cache_globals["SCRIPT_SCORE_CACHE_PATH"]
        self.cache_globals["SCRIPT_SCORE_CACHE_PATH"] = self.paths["SCRIPT_SCORE_CACHE_PATH"]
        self.profile = service.CONTENT_PROFILES["douyin_speech"]
        self.original_min = self.profile["bump_min_calibration_samples"]
        self.profile["bump_min_calibration_samples"] = 5
        self.original_spawn = self.globals["_spawn_rescore_worker"]
        self.original_resolve = self.globals["resolve_llm_config"]
        self.original_call = self.globals["call_llm_json"]
        self.globals["_spawn_rescore_worker"] = lambda _job_id: None
        self.globals["resolve_llm_config"] = self.resolve_model
        for index in range(5):
            self.add_sample(index)

    def tearDown(self):
        self.profile["bump_min_calibration_samples"] = self.original_min
        self.globals["_spawn_rescore_worker"] = self.original_spawn
        self.globals["resolve_llm_config"] = self.original_resolve
        self.globals["call_llm_json"] = self.original_call
        for name, value in self.originals.items():
            self.globals[name] = value
        for name, value in self.profile_originals.items():
            self.profile_globals[name] = value
        self.blind_globals["CHEAT_STATE_PATH"] = self.blind_original
        self.prediction_globals["FORMAL_PREDICTIONS_DIR"] = self.prediction_original
        self.cache_globals["SCRIPT_SCORE_CACHE_PATH"] = self.cache_original
        self.temp.cleanup()

    @staticmethod
    def resolve_model(selection):
        profile_id = selection.get("profile_id")
        if profile_id == "audit":
            return {"api_key": "audit-key", "base_url": "https://audit.invalid/v1", "model": "independent-model", "profile_id": "audit", "profile_name": "Independent"}
        return {"api_key": "score-key", "base_url": "https://score.invalid/v1", "model": "blind-model", "profile_id": "score", "profile_name": "Blind"}

    def add_sample(self, index: int, *, eligibility=True, quality="high", views=None, reconstructed=False, voided=False):
        prediction_id = "pr_" + f"{index + 1:024x}"
        version_id = "pv_" + f"{index + 101:024x}"
        snapshot_id = "ps_" + f"{index + 201:024x}"
        retro_id = "retro_" + f"{index + 301:024x}"
        observation_id = "obs_" + f"{index + 401:024x}"
        content = f"受控样本 {index}。完整正文包含开头、论证、转折与结尾。"
        version = {
            "schema_version": "prediction-version.v1", "id": version_id, "prediction_id": prediction_id, "version_number": 1, "target_form": "douyin_speech",
            "draft_snapshot": {"title": f"受控样本 {index}", "content": content, "hash": hashlib.sha256(content.encode()).hexdigest()[:12]},
            "score_evidence": {"rubric_version": "v0", "effective_composite": 10 - index, "effective_scores": {key: max(1, 5 - index) for key in service.get_profile("douyin_speech")["dimensions"]}},
            "blind_status": "confirmed_unpublished_no_data_seen", "prediction_basis": "reconstructed_post_publish" if reconstructed else "pre_shoot", "reconstructed": reconstructed,
        }
        folder = self.paths["FORMAL_PREDICTIONS_DIR"] / prediction_id
        (folder / "versions").mkdir(parents=True, exist_ok=True)
        (folder / "versions" / f"{version_id}.json").write_text(json.dumps(version, ensure_ascii=False), encoding="utf-8")
        record = {"schema_version": "prediction-record.v1", "id": prediction_id, "content_id": f"ct_{index}", "target_form": "douyin_speech", "created_at": service.now_iso(), "updated_at": service.now_iso(), "voided_at": service.now_iso() if voided else None, "versions": [{"id": version_id, "version_number": 1}], "audit": {"events": []}}
        (folder / "record.json").write_text(json.dumps(record), encoding="utf-8")
        metrics = {} if views is None and index >= 100 else {"views": views if views is not None else 5000 - index * 1000}
        snapshot = {"schema_version": "performance-snapshot.v1", "id": snapshot_id, "target_form": "douyin_speech", "metrics": metrics, "data_quality": quality, "snapshot_at": service.now_iso()}
        (self.paths["PERFORMANCE_SNAPSHOTS_DIR"] / f"{snapshot_id}.json").write_text(json.dumps(snapshot), encoding="utf-8")
        retro = {"schema_version": "retro.v1", "id": retro_id, "prediction_id": prediction_id, "prediction_version_id": version_id, "publish_event_id": f"pub_{index}", "target_form": "douyin_speech", "primary_snapshot_id": snapshot_id, "reviewed_retro": {"actual_bucket": "命中", "new_observations": f"观察 {index}"}, "eligibility": {"calibration_eligible": eligibility, "weight": 1.0 if quality == "high" else 0.8, "reasons": [] if eligibility else ["phase4_not_eligible"], "early_retro": False}, "created_at": service.now_iso()}
        (self.paths["RETROS_DIR"] / f"{retro_id}.json").write_text(json.dumps(retro, ensure_ascii=False), encoding="utf-8")
        observation = {"schema_version": "retro-observation.v1", "id": observation_id, "retro_id": retro_id, "prediction_id": prediction_id, "prediction_version_id": version_id, "target_form": "douyin_speech", "text": f"通用观察 {index}", "status": "candidate", "eligible_for_future_bump": eligibility, "blind_scorer_visible": False, "created_at": service.now_iso(), "immutable": True}
        (self.paths["RETRO_OBSERVATIONS_DIR"] / f"{observation_id}.json").write_text(json.dumps(observation, ensure_ascii=False), encoding="utf-8")
        return observation_id

    def candidate(self):
        return {
            "guidance": "按内容结构、表达清晰度和可执行性逐维判断。",
            "dimensions": {dim_id: {"label": config["label"], "description": config["description"], "min": 0, "max": 5, "weakness_threshold": 3, "weight": 1.2 if dim_id == "hook" else 1.0} for dim_id, config in service.get_profile("douyin_speech")["dimensions"].items()},
            "formula": {"type": "weighted_mean_scaled", "scale": 2},
            "buckets": list(service.get_profile("douyin_speech")["bucket_labels"]),
        }

    def create_proposal(self):
        return service.create_bump_proposal({"target_form": "douyin_speech", "observation_ids": ["obs_" + f"{401:024x}"], "hypothesis": "提高开头权重会改善真实排序。", "candidate_definition": self.candidate(), "created_by": "test"})["proposal"]

    async def scoring_model(self, _system, payload, **_kwargs):
        index = int(payload["draft_snapshot"]["title"].rsplit(" ", 1)[1])
        score = max(1, 5 - index)
        return {"dimensions": {dim_id: {"score": score, "confidence": "high", "reason": f"正文证据 {dim_id}"} for dim_id in payload["candidate_rubric_definition"]["dimensions"]}, "summary": "已重新审阅全文", "_llm": {"model": "blind-model", "base_url": "https://score.invalid/v1", "profile_id": "score", "profile_name": "Blind"}}

    def complete_rescore(self, proposal):
        self.globals["call_llm_json"] = self.scoring_model
        job = service.start_rescore_job(proposal["id"], {"llm_profile_id": "score", "confirm_cost": True})["job"]
        service.run_rescore_job(job["id"])
        return service._proposal_with_evidence(service._load_required(service._proposal_path(proposal["id"]), "proposal"))

    def test_insufficient_samples_only_save_draft_and_old_api_is_blocked(self):
        self.profile["bump_min_calibration_samples"] = 6
        proposal = self.create_proposal()
        self.assertEqual("draft_insufficient_samples", proposal["status"])
        with self.assertRaisesRegex(Exception, "样本不足"):
            service.start_rescore_job(proposal["id"], {"llm_profile_id": "score", "confirm_cost": True})
        with self.assertRaisesRegex(Exception, "旧 rubric-bump"):
            service.rubric_bump_profile("douyin_speech", {"note": "bypass"})

    def test_pool_excludes_reconstructed_low_quality_and_missing_primary_metric(self):
        self.add_sample(100, reconstructed=True, views=100)
        self.add_sample(101, quality="low", views=100)
        self.add_sample(102, views=None)
        pool = service._calibration_pool("douyin_speech")
        self.assertEqual(5, len(pool["eligible"]))
        reasons = {reason for item in pool["excluded"] for reason in item["reasons"]}
        self.assertIn("reconstructed", reasons)
        self.assertIn("data_quality_below_threshold", reasons)
        self.assertIn("missing_primary_metric", reasons)

    def test_channel_b_http_payload_is_post_publish_free_and_every_dimension_is_rescored(self):
        captured = []

        async def capture(system, payload, **kwargs):
            captured.append(json.loads(json.dumps(payload)))
            return await self.scoring_model(system, payload, **kwargs)

        proposal = self.create_proposal()
        self.globals["call_llm_json"] = capture
        job = service.start_rescore_job(proposal["id"], {"llm_profile_id": "score", "confirm_cost": True})["job"]
        completed = service.run_rescore_job(job["id"])
        self.assertEqual("completed", completed["status"])
        self.assertEqual(5, len(captured))
        expected = set(self.candidate()["dimensions"])
        for payload in captured:
            self.assertEqual(service.CHANNEL_B_PAYLOAD_KEYS, set(payload))
            serialized = json.dumps(payload, ensure_ascii=False).lower()
            for forbidden in ("actual_value", "actual_rank", "retro", "comment", "observation", "persona", "benchmark", "top_comments"):
                self.assertNotIn(forbidden, serialized)
            self.assertEqual(expected, set(payload["required_json_schema"]["properties"]["dimensions"]["required"]))
        detail = service._proposal_with_evidence(service._load_required(service._proposal_path(proposal["id"]), "proposal"))
        self.assertTrue(detail["rank_validation"]["passed"])
        self.assertEqual(1.0, detail["rank_validation"]["spearman"])
        self.assertTrue(all(result.get("content_evidence", {}).get("reviewed_full_content") for result in detail["rescore_results"]))

    def test_failed_sample_pauses_and_is_not_silently_skipped(self):
        proposal = self.create_proposal()

        async def fail_one(system, payload, **kwargs):
            if payload["draft_snapshot"]["title"].endswith("2"):
                raise ValueError("fixture score failure")
            return await self.scoring_model(system, payload, **kwargs)

        self.globals["call_llm_json"] = fail_one
        job = service.start_rescore_job(proposal["id"], {"llm_profile_id": "score", "confirm_cost": True})["job"]
        paused = service.run_rescore_job(job["id"])
        self.assertEqual("paused_recoverable_failure", paused["status"])
        self.assertLess(paused["progress"]["succeeded"], paused["progress"]["total"])
        with self.assertRaisesRegex(Exception, "未完成"):
            service.validate_rank_gate(proposal["id"], {"job_id": job["id"]})

    def test_pairwise_regression_and_fixed_threshold_reject(self):
        proposal = self.create_proposal()

        async def reverse(system, payload, **kwargs):
            result = await self.scoring_model(system, payload, **kwargs)
            index = int(payload["draft_snapshot"]["title"].rsplit(" ", 1)[1])
            score = index + 1
            for item in result["dimensions"].values():
                item["score"] = score
            return result

        self.globals["call_llm_json"] = reverse
        job = service.start_rescore_job(proposal["id"], {"llm_profile_id": "score", "confirm_cost": True})["job"]
        service.run_rescore_job(job["id"])
        detail = service._proposal_with_evidence(service._load_required(service._proposal_path(proposal["id"]), "proposal"))
        validation = detail["rank_validation"]
        self.assertFalse(validation["passed"])
        self.assertTrue(validation["pairwise_regressions"])
        self.assertEqual(0.8, validation["thresholds"]["rank_consistency"])
        self.assertEqual("rank_rejected", detail["status"])

    def test_revision_invalidates_old_rescore_and_audit(self):
        proposal = self.complete_rescore(self.create_proposal())
        revised = service.revise_bump_proposal(proposal["id"], {"candidate_definition": self.candidate(), "hypothesis": "修订后的通用假设", "reason": "外审要求修改"})["proposal"]
        self.assertEqual(2, revised["revision"])
        self.assertIsNone(revised["active_rescore_job_id"])
        self.assertIsNone(revised["rank_validation_id"])
        self.assertIsNone(revised["cross_model_audit_id"])
        self.assertTrue(revised["invalidated_evidence"])

    def test_same_revision_reuses_paused_job_instead_of_splicing_jobs(self):
        proposal = self.create_proposal()

        async def fail_once(_system, _payload, **_kwargs):
            raise ValueError("temporary provider failure")

        self.globals["call_llm_json"] = fail_once
        first = service.start_rescore_job(proposal["id"], {"llm_profile_id": "score", "confirm_cost": True})["job"]
        service.run_rescore_job(first["id"])
        second = service.start_rescore_job(proposal["id"], {"llm_profile_id": "score", "confirm_cost": True})["job"]
        self.assertEqual(first["id"], second["id"])
        self.assertEqual("paused_recoverable_failure", second["status"])

    def test_channel_c_revise_verdict_cannot_be_overwritten_without_new_revision(self):
        proposal = self.complete_rescore(self.create_proposal())

        async def revise_model(_system, _payload, **_kwargs):
            return {"verdict": "revise", "rationale": "请补充稳健性说明后重新全量重打。", "objections": ["样本仍有限"], "limitations": [], "_llm": {"model": "independent-model", "base_url": "https://audit.invalid/v1", "profile_id": "audit", "profile_name": "Independent"}}

        self.globals["call_llm_json"] = revise_model
        audited = asyncio.run(service.run_cross_model_audit(proposal["id"], {"llm_profile_id": "audit"}))["proposal"]
        self.assertEqual("audit_revision_required", audited["status"])
        with self.assertRaisesRegex(Exception, "不可覆盖"):
            asyncio.run(service.run_cross_model_audit(proposal["id"], {"llm_profile_id": "audit"}))

    def test_old_worker_cannot_write_new_revision_state(self):
        proposal = self.create_proposal()
        self.globals["call_llm_json"] = self.scoring_model
        job = service.start_rescore_job(proposal["id"], {"llm_profile_id": "score", "confirm_cost": True})["job"]
        revised = service.revise_bump_proposal(proposal["id"], {"candidate_definition": self.candidate(), "hypothesis": "新的假设", "reason": "旧证据失效"})["proposal"]
        self.assertEqual(2, revised["revision"])
        stale = service.run_rescore_job(job["id"])
        self.assertEqual("stale", stale["status"])
        current = service._load_required(service._proposal_path(proposal["id"]), "proposal")
        self.assertEqual(2, current["revision"])
        self.assertEqual("ready_to_rescore", current["status"])

    def test_channel_c_required_leak_guard_and_atomic_activation_preserve_history(self):
        proposal = self.complete_rescore(self.create_proposal())
        with self.assertRaisesRegex(Exception, "不同模型"):
            asyncio.run(service.run_cross_model_audit(proposal["id"], {"llm_profile_id": "score"}))
        with self.assertRaisesRegex(Exception, "必须同时通过"):
            service.activate_rubric_version(proposal["id"], {"user_confirmed": True, "expected_revision": 1, "observation_dispositions": []})
        contaminated = self.candidate()
        contaminated["guidance"] = "真实样本实绩 12.8w"
        with self.assertRaisesRegex(Exception, "后验"):
            service._normalize_candidate_definition("douyin_speech", contaminated, "v0")

        async def audit_model(_system, payload, **_kwargs):
            self.assertNotIn("credentials", json.dumps(payload, ensure_ascii=False).lower())
            return {"verdict": "pass", "rationale": "独立检查确认固定统计门槛、通用规则与排序证据一致。", "objections": [], "limitations": ["样本量仍有限"], "_llm": {"model": "independent-model", "base_url": "https://audit.invalid/v1", "profile_id": "audit", "profile_name": "Independent"}}

        self.globals["call_llm_json"] = audit_model
        audited = asyncio.run(service.run_cross_model_audit(proposal["id"], {"llm_profile_id": "audit"}))["proposal"]
        self.assertEqual("ready_to_activate", audited["status"])
        repeated = service.validate_rank_gate(proposal["id"], {"job_id": audited["active_rescore_job_id"]})
        self.assertFalse(repeated["created"])
        self.assertEqual(audited["cross_model_audit_id"], repeated["proposal"]["cross_model_audit_id"])
        historical_path = self.paths["FORMAL_PREDICTIONS_DIR"] / ("pr_" + f"{1:024x}") / "versions" / ("pv_" + f"{101:024x}.json")
        history_bytes = historical_path.read_bytes()
        activated = service.activate_rubric_version(proposal["id"], {"user_confirmed": True, "expected_revision": 1, "observation_dispositions": [{"observation_id": "obs_" + f"{401:024x}", "disposition": "absorbed", "reason": "已吸收为通用规则"}]})
        self.assertEqual("v1", activated["rubric"]["rubric_version"])
        state = json.loads(self.paths["CHEAT_STATE_PATH"].read_text(encoding="utf-8"))
        self.assertEqual("v1", state["profiles"]["douyin_speech"]["rubric_version"])
        self.assertTrue((self.paths["RUBRIC_VERSIONS_DIR"] / "douyin_speech" / "v0.json").exists())
        self.assertTrue((self.paths["RUBRIC_VERSIONS_DIR"] / "douyin_speech" / "v1.json").exists())
        self.assertEqual(history_bytes, historical_path.read_bytes())
        cache = json.loads(self.paths["SCRIPT_SCORE_CACHE_PATH"].read_text(encoding="utf-8"))
        self.assertTrue(cache["x"]["profiles"]["douyin_speech"]["expired"])
        self.assertEqual("evidence", next(key for key in cache["x"]["profiles"]["douyin_speech"] if key == "evidence"))
        blind_payload, _ = service.build_blind_score_request({"draft_snapshot": {"title": "新版本", "content": "只含发布前正文。"}, "content_form": "douyin_speech", "target_form": "douyin_speech", "llm": {"profile_id": "score"}})
        self.assertEqual("v1", blind_payload["rubric_version"])
        self.assertEqual(set(self.candidate()["dimensions"]), set(blind_payload["rubric_definition"]["dimensions"]))
        serialized = json.dumps(blind_payload, ensure_ascii=False).lower()
        for forbidden in ("retro", "actual", "observation", "comment"):
            self.assertNotIn(forbidden, serialized)
        old_scores = {key: 3 for key in self.candidate()["dimensions"]}
        self.assertEqual(6.0, service.composite_from_profile_scores("douyin_speech", old_scores, "v0"))


if __name__ == "__main__":
    unittest.main()
