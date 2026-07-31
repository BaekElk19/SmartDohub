# part 05_handler.py
class Handler(BaseHTTPRequestHandler):
    def send_collector_error(self, exc: CollectorError) -> None:
        payload = exc.to_dict()
        payload["error"] = payload.get("message") or "Collector request failed."
        status = int(getattr(exc, "status", 502))
        self.send_json(payload, status)

    @staticmethod
    def log_unhandled_error(exc: Exception) -> None:
        print(redact_text(traceback.format_exc()))

    def relay_wechat_login_response(self, response: httpx.Response) -> None:
        body = response.content
        content_type = response.headers.get("content-type") or "application/octet-stream"
        self.send_response(response.status_code)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        cache_control = response.headers.get("cache-control")
        if cache_control:
            self.send_header("Cache-Control", cache_control)
        for cookie in response.headers.get_list("set-cookie"):
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False, default=json_default).encode("utf-8")
        self.send_response(status)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.end_headers()

    def do_GET(self) -> None:
        try:
            parsed = urlparse(self.path)
            if parsed.path == "/api/wechat/config":
                self.send_json(public_wechat_config())
                return
            if parsed.path == "/api/wechat/engine/status":
                self.send_json(collector_runtime.wechat_engine_status())
                return
            if parsed.path == "/api/wechat/engine/logs":
                self.send_json(collector_runtime.wechat_engine_logs())
                return
            if parsed.path == "/api/wechat/status":
                self.send_json(asyncio.run(collector_runtime.wechat_status()))
                return
            if parsed.path == "/api/wechat/login/qrcode":
                query = parse_qs(parsed.query)
                response = asyncio.run(collector_runtime.wechat_login_request(
                    "GET",
                    "/api/login/getqrcode",
                    cookie_header=self.headers.get("Cookie", ""),
                    params={"rnd": datetime.now().timestamp(), "session_id": (query.get("session_id") or [""])[0]},
                ))
                self.relay_wechat_login_response(response)
                return
            if parsed.path == "/api/wechat/login/scan":
                query = parse_qs(parsed.query)
                response = asyncio.run(collector_runtime.wechat_login_request(
                    "GET",
                    "/api/login/scan",
                    cookie_header=self.headers.get("Cookie", ""),
                    params={"session_id": (query.get("session_id") or [""])[0]},
                ))
                self.relay_wechat_login_response(response)
                return
            if parsed.path == "/api/wechat/search":
                params = parse_qs(parsed.query)
                query = (params.get("query") or [""])[0]
                self.send_json(asyncio.run(search_wechat_accounts(query)))
                return
            if parsed.path == "/api/wechat/accounts":
                self.send_json({"accounts": list_wechat_accounts()})
                return
            if parsed.path == "/api/wechat/jobs":
                query = parse_qs(parsed.query)
                self.send_json(list_wechat_jobs((query.get("account_id") or [""])[0]))
                return
            wechat_job_match = re.fullmatch(r"/api/wechat/jobs/([^/]+)", parsed.path)
            if wechat_job_match:
                self.send_json(get_wechat_job(unquote(wechat_job_match.group(1))))
                return
            wechat_article_match = re.fullmatch(r"/api/wechat/accounts/([^/]+)/articles/([^/]+)", parsed.path)
            if wechat_article_match:
                self.send_json(get_wechat_article_detail(unquote(wechat_article_match.group(1)), unquote(wechat_article_match.group(2))))
                return
            wechat_account_match = re.fullmatch(r"/api/wechat/accounts/([^/]+)", parsed.path)
            if wechat_account_match:
                self.send_json(get_wechat_account(unquote(wechat_account_match.group(1))))
                return
            if parsed.path == "/api/authors":
                self.send_json({"authors": list_authors()})
                return
            if parsed.path == "/api/cheat/dashboard":
                self.send_json(cheat_dashboard())
                return
            if parsed.path == "/api/cheat/profiles":
                self.send_json(public_profiles())
                return
            profile_rubric_match = re.fullmatch(r"/api/cheat/profiles/([^/]+)/rubric", parsed.path)
            if profile_rubric_match:
                target_form = canonical_target_form(unquote(profile_rubric_match.group(1)))
                self.send_json({
                    "target_form": target_form,
                    "rubric_profile": target_form,
                    "rubric_version": profile_rubric_version(target_form),
                    "rubric_text": profile_rubric_text(target_form),
                })
                return
            if parsed.path == "/api/cheat/scripts":
                self.send_json({"scripts": list_cheat_scripts()})
                return
            if parsed.path == "/api/cheat/score-runs":
                query = parse_qs(parsed.query)
                self.send_json(list_score_runs({key: values[0] for key, values in query.items() if values}))
                return
            if parsed.path == "/api/cheat/score-insights":
                query = parse_qs(parsed.query)
                self.send_json(score_run_insights((query.get("content_form") or [None])[0]))
                return
            score_run_match = re.fullmatch(r"/api/cheat/score-runs/([^/]+)", parsed.path)
            if score_run_match:
                self.send_json(get_score_run(unquote(score_run_match.group(1))))
                return
            script_match = re.fullmatch(r"/api/cheat/scripts/(.+)", parsed.path)
            if script_match:
                self.send_json(get_cheat_script_detail(unquote(script_match.group(1))))
                return
            if parsed.path == "/api/cheat/predictions":
                self.send_json({"predictions": list_cheat_predictions()})
                return
            if parsed.path == "/api/cheat/formal-predictions":
                query = parse_qs(parsed.query)
                self.send_json(list_formal_predictions({key: values[0] for key, values in query.items() if values}))
                return
            if parsed.path == "/api/cheat/lifecycle":
                query = parse_qs(parsed.query)
                self.send_json(lifecycle_dashboard({key: values[0] for key, values in query.items() if values}))
                return
            if parsed.path == "/api/cheat/rubric-evolution":
                query = parse_qs(parsed.query)
                self.send_json(rubric_evolution_dashboard((query.get("target_form") or [None])[0]))
                return
            evolution_proposal_match = re.fullmatch(r"/api/cheat/rubric-evolution/proposals/(bp_[a-f0-9]{24})", parsed.path)
            if evolution_proposal_match:
                proposal = _load_required(_proposal_path(evolution_proposal_match.group(1)), "proposal")
                self.send_json({"ok": True, "proposal": _proposal_with_evidence(proposal)})
                return
            evolution_job_match = re.fullmatch(r"/api/cheat/rubric-evolution/rescore-jobs/(rj_[a-f0-9]{24})", parsed.path)
            if evolution_job_match:
                self.send_json({"ok": True, "job": _reconcile_job_runtime(_load_required(_job_path(evolution_job_match.group(1)), "rescore job"))})
                return
            formal_prediction_match = re.fullmatch(r"/api/cheat/formal-predictions/(pr_[a-f0-9]{24})", parsed.path)
            if formal_prediction_match:
                self.send_json(get_formal_prediction(formal_prediction_match.group(1)))
                return
            if parsed.path == "/api/cheat/llm-config":
                self.send_json(read_llm_config())
                return
            if parsed.path == "/api/cookie-status":
                inline_status = collector_runtime.douyin_cookie_status()
                self.send_json(inline_status if inline_status is not None else asyncio.run(check_cookie_status()))
                return
            if parsed.path.startswith("/api/transcribe/"):
                job_id = unquote(parsed.path.split("/", 3)[3])
                self.send_json(get_transcribe_job(job_id))
                return
            if parsed.path.startswith("/api/media/"):
                _, _, _, sec_user_id, aweme_id = parsed.path.split("/", 4)
                self.serve_media(unquote(sec_user_id), unquote(aweme_id))
                return
            post_match = re.fullmatch(r"/api/authors/([^/]+)/posts/([^/]+)", parsed.path)
            if post_match:
                self.send_json(get_post_detail(unquote(post_match.group(1)), unquote(post_match.group(2))))
                return
            if parsed.path.startswith("/api/authors/"):
                sec_user_id = unquote(parsed.path.split("/", 3)[3])
                self.send_json(get_author(sec_user_id))
                return
            if parsed.path.startswith("/api/"):
                self.send_json({"error": "Not found"}, 404)
                return
            self.serve_static(parsed.path)
        except FileNotFoundError as exc:
            self.send_json({"error": redact_text(exc)}, 404)
        except CheatApiError as exc:
            self.send_json({"ok": False, "error": str(exc), "code": exc.code, "detail": exc.detail}, exc.status)
        except CollectorError as exc:
            self.send_collector_error(exc)
        except ValueError as exc:
            self.send_json({"error": redact_text(exc)}, 400)
        except Exception as exc:
            self.log_unhandled_error(exc)
            self.send_json({"error": "Internal server error."}, 500)

    def do_POST(self) -> None:
        try:
            parsed = urlparse(self.path)
            body = self.read_body()
            if parsed.path == "/api/wechat/config":
                update_wechat_config(body)
                self.send_json(public_wechat_config())
                return
            if parsed.path == "/api/wechat/engine/start":
                self.send_json(collector_runtime.start_wechat_engine())
                return
            if parsed.path == "/api/wechat/engine/stop":
                self.send_json(collector_runtime.stop_wechat_engine())
                return
            wechat_login_session_match = re.fullmatch(r"/api/wechat/login/session/([^/]+)", parsed.path)
            if wechat_login_session_match:
                response = asyncio.run(collector_runtime.wechat_login_request(
                    "POST",
                    f"/api/login/session/{unquote(wechat_login_session_match.group(1))}",
                    cookie_header=self.headers.get("Cookie", ""),
                ))
                self.relay_wechat_login_response(response)
                return
            if parsed.path == "/api/wechat/login/bizlogin":
                response = asyncio.run(collector_runtime.wechat_login_request(
                    "POST",
                    "/api/login/bizlogin",
                    cookie_header=self.headers.get("Cookie", ""),
                    json_body=body,
                ))
                self.relay_wechat_login_response(response)
                return
            if parsed.path == "/api/wechat/login/logout":
                response = asyncio.run(collector_runtime.wechat_login_request("POST", "/api/login/logout"))
                self.relay_wechat_login_response(response)
                return
            if parsed.path == "/api/wechat/accounts/collect":
                self.send_json(asyncio.run(collect_wechat_articles(body)), 201)
                return
            if parsed.path == "/api/wechat/jobs/history":
                self.send_json(start_wechat_history_job(body), 202)
                return
            if parsed.path == "/api/wechat/jobs/content":
                self.send_json(start_wechat_content_job(body), 202)
                return
            wechat_job_action_match = re.fullmatch(r"/api/wechat/jobs/([^/]+)/(cancel|resume)", parsed.path)
            if wechat_job_action_match:
                job_id = unquote(wechat_job_action_match.group(1))
                action = wechat_job_action_match.group(2)
                self.send_json(cancel_wechat_job(job_id) if action == "cancel" else resume_wechat_job(job_id), 202)
                return
            if parsed.path == "/api/wechat/articles/import-url":
                self.send_json(asyncio.run(import_wechat_article_url(body)), 201)
                return
            wechat_metrics_match = re.fullmatch(r"/api/wechat/accounts/([^/]+)/metrics/refresh", parsed.path)
            if wechat_metrics_match:
                self.send_json(asyncio.run(refresh_wechat_account_metrics(unquote(wechat_metrics_match.group(1)))))
                return
            wechat_fetch_match = re.fullmatch(r"/api/wechat/accounts/([^/]+)/articles/([^/]+)/fetch", parsed.path)
            if wechat_fetch_match:
                self.send_json(
                    asyncio.run(fetch_wechat_article_content(unquote(wechat_fetch_match.group(1)), unquote(wechat_fetch_match.group(2))))
                )
                return
            wechat_move_match = re.fullmatch(r"/api/wechat/accounts/([^/]+)/articles/([^/]+)/(candidate|script)", parsed.path)
            if wechat_move_match:
                fakeid = unquote(wechat_move_match.group(1))
                article_id = unquote(wechat_move_match.group(2))
                target = wechat_move_match.group(3)
                if target == "candidate":
                    self.send_json(move_wechat_article_to_candidate(fakeid, article_id), 201)
                else:
                    self.send_json(move_wechat_article_to_script(fakeid, article_id), 201)
                return
            wechat_retro_match = re.fullmatch(r"/api/wechat/accounts/([^/]+)/articles/([^/]+)/retro", parsed.path)
            if wechat_retro_match:
                self.send_json(create_wechat_article_retro_sample(unquote(wechat_retro_match.group(1)), unquote(wechat_retro_match.group(2))), 201)
                return
            if parsed.path == "/api/collect":
                result = asyncio.run(collector_runtime.collect_douyin(body.get("input", ""), body.get("limit", 30)))
                self.send_json(result)
                return
            if parsed.path == "/api/download":
                result = asyncio.run(collector_runtime.download_douyin(body.get("sec_user_id", ""), body.get("aweme_id", "")))
                self.send_json(result)
                return
            if parsed.path == "/api/transcribe":
                result = start_transcribe(str(body.get("sec_user_id") or ""), str(body.get("aweme_id") or ""), body)
                self.send_json(result, 202)
                return
            move_match = re.fullmatch(r"/api/authors/([^/]+)/posts/([^/]+)/(candidate|script)", parsed.path)
            if move_match:
                sec_user_id = unquote(move_match.group(1))
                aweme_id = unquote(move_match.group(2))
                target = move_match.group(3)
                if target == "candidate":
                    self.send_json(move_douyin_post_to_candidate(sec_user_id, aweme_id), 201)
                else:
                    self.send_json(move_douyin_post_to_script(sec_user_id, aweme_id), 201)
                return
            if parsed.path == "/api/cheat/scripts":
                self.send_json(create_cheat_script(body), 201)
                return
            if parsed.path == "/api/cheat/scripts/import-md":
                self.send_json(import_existing_script_markdown(body), 201)
                return
            if parsed.path == "/api/cheat/candidates":
                self.send_json(append_candidate(body), 201)
                return
            if parsed.path == "/api/cheat/candidates/import-md":
                self.send_json(import_candidate_markdown(body), 201)
                return
            if parsed.path == "/api/cheat/candidates/ai-score-batch":
                self.send_json(asyncio.run(ai_score_candidates_batch(body)))
                return
            if parsed.path == "/api/cheat/candidates/compose-script":
                self.send_json(asyncio.run(compose_script_from_candidates(body)), 201)
                return
            candidate_ai_score_match = re.fullmatch(r"/api/cheat/candidates/([^/]+)/ai-score", parsed.path)
            if candidate_ai_score_match:
                self.send_json(asyncio.run(ai_score_candidate(unquote(candidate_ai_score_match.group(1)), body.get("target_form"), llm_selection=body.get("llm"))))
                return
            candidate_score_match = re.fullmatch(r"/api/cheat/candidates/([^/]+)/score", parsed.path)
            if candidate_score_match:
                self.send_json(update_candidate_score(unquote(candidate_score_match.group(1)), body))
                return
            if parsed.path == "/api/cheat/predictions":
                self.send_json(save_prediction(body), 201)
                return
            if parsed.path == "/api/cheat/ai-score":
                self.send_json(asyncio.run(ai_score_script(body)))
                return
            if parsed.path == "/api/cheat/blind-score":
                self.send_json(asyncio.run(blind_score_snapshot(body)))
                return
            if parsed.path == "/api/cheat/score-runs":
                result = save_score_run(body)
                self.send_json(result, 201 if result.get("created") else 200)
                return
            score_override_match = re.fullmatch(r"/api/cheat/score-runs/([^/]+)/overrides", parsed.path)
            if score_override_match:
                self.send_json(append_score_override(unquote(score_override_match.group(1)), body), 201)
                return
            score_void_match = re.fullmatch(r"/api/cheat/score-runs/([^/]+)/void", parsed.path)
            if score_void_match:
                self.send_json(void_score_run(unquote(score_void_match.group(1)), body))
                return
            if parsed.path == "/api/cheat/blind-revision":
                self.send_json(asyncio.run(revise_scored_snapshot(body)))
                return
            if parsed.path == "/api/cheat/ai-revision":
                self.send_json(asyncio.run(ai_revise_script_by_dimensions(body)))
                return
            if parsed.path == "/api/cheat/ai-prediction":
                self.send_json(asyncio.run(ai_prediction_draft(body)))
                return
            if parsed.path == "/api/cheat/production-events":
                self.send_json(register_production_event(body), 201)
                return
            if parsed.path == "/api/cheat/publish-events":
                result = register_publish_event(body)
                self.send_json(result, 201 if result.get("created") else 200)
                return
            if parsed.path == "/api/cheat/performance-snapshots/manual":
                self.send_json(create_manual_performance_snapshot(body), 201)
                return
            if parsed.path == "/api/cheat/performance-snapshots/wechat":
                self.send_json(create_wechat_performance_snapshot(body), 201)
                return
            if parsed.path == "/api/cheat/performance-snapshots/douyin":
                self.send_json(create_douyin_performance_snapshot(body), 201)
                return
            if parsed.path == "/api/cheat/ai-retro":
                self.send_json(asyncio.run(ai_retro_draft(body)))
                return
            if parsed.path == "/api/cheat/formal-retros":
                self.send_json(save_retro(body), 201)
                return
            if parsed.path == "/api/cheat/rubric-evolution/proposals":
                self.send_json(create_bump_proposal(body), 201)
                return
            evolution_proposal_action_match = re.fullmatch(r"/api/cheat/rubric-evolution/proposals/(bp_[a-f0-9]{24})/(revise|rescore|validate|audit|activate|reject)", parsed.path)
            if evolution_proposal_action_match:
                proposal_id, action = evolution_proposal_action_match.groups()
                if action == "revise":
                    self.send_json(revise_bump_proposal(proposal_id, body), 201)
                elif action == "rescore":
                    self.send_json(start_rescore_job(proposal_id, body), 202)
                elif action == "validate":
                    self.send_json(validate_rank_gate(proposal_id, body), 201)
                elif action == "audit":
                    self.send_json(asyncio.run(run_cross_model_audit(proposal_id, body)), 201)
                elif action == "activate":
                    self.send_json(activate_rubric_version(proposal_id, body), 201)
                else:
                    self.send_json(reject_bump_proposal(proposal_id, body))
                return
            evolution_job_action_match = re.fullmatch(r"/api/cheat/rubric-evolution/rescore-jobs/(rj_[a-f0-9]{24})/(cancel|resume)", parsed.path)
            if evolution_job_action_match:
                job_id, action = evolution_job_action_match.groups()
                self.send_json(cancel_rescore_job(job_id) if action == "cancel" else resume_rescore_job(job_id), 202)
                return
            formal_prediction_void_match = re.fullmatch(r"/api/cheat/formal-predictions/(pr_[a-f0-9]{24})/void", parsed.path)
            if formal_prediction_void_match:
                self.send_json(void_formal_prediction(formal_prediction_void_match.group(1), body))
                return
            rubric_bump_match = re.fullmatch(r"/api/cheat/profiles/([^/]+)/rubric-bump", parsed.path)
            if rubric_bump_match:
                self.send_json(rubric_bump_profile(unquote(rubric_bump_match.group(1)), body))
                return
            if parsed.path == "/api/cheat/llm-config":
                self.send_json(update_llm_config(body))
                return
            if parsed.path == "/api/cheat/retro":
                self.send_json(append_retro(body), 201)
                return
            if parsed.path == "/api/cookie-webhook":
                if body.get("service") != "douyin":
                    raise ValueError("仅支持 service=douyin。")
                if body.get("test"):
                    self.send_json({
                        "ok": True,
                        "message": "Webhook 测试成功。测试请求不会写入 Cookie 配置。",
                        "test": True,
                        "received_at": now_iso(),
                    })
                    return
                state = update_douyin_cookie(body.get("cookie", ""), "extension_webhook")
                self.send_json({
                    "ok": True,
                    "message": "已收到浏览器扩展同步的抖音 Cookie。",
                    "sync_state": state,
                })
                return
            if parsed.path == "/api/update-cookie":
                state = update_douyin_cookie(body.get("cookie", ""), "manual_paste")
                self.send_json({
                    "ok": True,
                    "message": "已手动更新抖音 Cookie。",
                    "sync_state": state,
                })
                return
            if parsed.path == "/api/open-extension-setup":
                self.send_json(open_extension_setup(str(body.get("mode") or "quick")))
                return
            self.send_json({"error": "Not found"}, 404)
        except FileNotFoundError as exc:
            self.send_json({"error": redact_text(exc)}, 404)
        except CheatApiError as exc:
            self.send_json({"ok": False, "error": str(exc), "code": exc.code, "detail": exc.detail}, exc.status)
        except CollectorError as exc:
            self.send_collector_error(exc)
        except ValueError as exc:
            self.send_json({"error": redact_text(exc)}, 400)
        except Exception as exc:
            self.log_unhandled_error(exc)
            self.send_json({"error": "Internal server error."}, 500)

    def do_DELETE(self) -> None:
        try:
            parsed = urlparse(self.path)
            candidate_match = re.fullmatch(r"/api/cheat/candidates/([^/]+)", parsed.path)
            if candidate_match:
                self.send_json(delete_candidate(unquote(candidate_match.group(1))))
                return
            script_match = re.fullmatch(r"/api/cheat/scripts/(.+)", parsed.path)
            if script_match:
                self.send_json(delete_cheat_script(unquote(script_match.group(1))))
                return
            prediction_match = re.fullmatch(r"/api/cheat/predictions/(.+)", parsed.path)
            if prediction_match:
                self.send_json(delete_prediction_record(unquote(prediction_match.group(1))))
                return
            self.send_json({"error": "Not found"}, 404)
        except FileNotFoundError as exc:
            self.send_json({"error": str(exc)}, 404)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
        except Exception as exc:
            traceback.print_exc()
            self.send_json({"error": str(exc)}, 500)

    def serve_media(self, sec_user_id: str, aweme_id: str) -> None:
        author_dir, post = get_post_record(sec_user_id, aweme_id)
        file_path = resolve_video_file(author_dir, post)
        if not file_path:
            self.send_error(404)
            return

        file_size = file_path.stat().st_size
        content_type = mimetypes.guess_type(str(file_path))[0] or "video/mp4"
        start = 0
        end = file_size - 1
        status = 200
        range_header = self.headers.get("Range")
        if range_header:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
            if not match:
                self.send_error(416)
                return
            start_text, end_text = match.groups()
            if start_text:
                start = int(start_text)
                end = int(end_text) if end_text else end
            else:
                suffix_length = int(end_text or 0)
                start = max(file_size - suffix_length, 0)
            if start > end or start >= file_size:
                self.send_error(416)
                return
            status = 206

        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.end_headers()

        with file_path.open("rb") as handle:
            handle.seek(start)
            remaining = length
            while remaining > 0:
                chunk = handle.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def serve_static(self, path: str) -> None:
        static_root = DIST_ROOT if DIST_ROOT.exists() else STATIC_ROOT
        is_app_shell = False
        if path in {"", "/"}:
            file_path = static_root / "index.html"
            is_app_shell = True
        else:
            file_path = (static_root / path.lstrip("/")).resolve()
            if not str(file_path).startswith(str(static_root.resolve())):
                self.send_error(403)
                return
            if not file_path.exists() and static_root == DIST_ROOT:
                file_path = static_root / "index.html"
                is_app_shell = True
        if not file_path.exists() or not file_path.is_file():
            self.send_error(404)
            return
        body = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(str(file_path))[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        if is_app_shell:
            self.send_header("Cache-Control", "no-store, max-age=0")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        print("%s - %s" % (self.address_string(), format % args))


def main() -> None:
    validate_startup()
    server = ThreadingHTTPServer(("127.0.0.1", 8765), Handler)
    print("SmartDohub running at http://127.0.0.1:8765")
    server.serve_forever()


if __name__ == "__main__":
    main()
