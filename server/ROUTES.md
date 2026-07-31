# HTTP routes (from Handler)

All collector routes are served by the SmartDohub process. The WeChat engine
start/stop/status/logs routes are compatibility surfaces for the in-process
collector and never manage a child process or secondary port.

- `/api/wechat/config`
- `/api/wechat/engine/status`
- `/api/wechat/engine/logs`
- `/api/wechat/status`
- `/api/wechat/login/qrcode`
- `/api/wechat/login/scan`
- `/api/wechat/search`
- `/api/wechat/accounts`
- `/api/wechat/accounts/([^/]+)/articles/([^/]+)`
- `/api/wechat/accounts/([^/]+)`
- `/api/authors`
- `/api/cheat/dashboard`
- `/api/cheat/profiles`
- `/api/cheat/profiles/([^/]+)/rubric`
- `/api/cheat/scripts`
- `/api/cheat/scripts/(.+)`
- `/api/cheat/score-runs`
- `/api/cheat/score-runs/([^/]+)`
- `/api/cheat/score-insights`
- `/api/cheat/predictions`
- `/api/cheat/formal-predictions`
- `/api/cheat/formal-predictions/(pr_[a-f0-9]{24})`
- `/api/cheat/formal-predictions/(pr_[a-f0-9]{24})/void`
- `/api/cheat/lifecycle`
- `/api/cheat/llm-config`
- `/api/cookie-status`
- `/api/authors/([^/]+)/posts/([^/]+)`
- `/api/wechat/config`
- `/api/wechat/engine/start`
- `/api/wechat/engine/stop`
- `/api/wechat/login/session/([^/]+)`
- `/api/wechat/login/bizlogin`
- `/api/wechat/accounts/collect`
- `/api/wechat/articles/import-url`
- `/api/wechat/accounts/([^/]+)/metrics/refresh`
- `/api/wechat/accounts/([^/]+)/articles/([^/]+)/fetch`
- `/api/wechat/accounts/([^/]+)/articles/([^/]+)/(candidate|script)`
- `/api/wechat/accounts/([^/]+)/articles/([^/]+)/retro`
- `/api/collect`
- `/api/download`
- `/api/transcribe`
- `/api/authors/([^/]+)/posts/([^/]+)/(candidate|script)`
- `/api/cheat/scripts`
- `/api/cheat/scripts/import-md`
- `/api/cheat/candidates`
- `/api/cheat/candidates/import-md`
- `/api/cheat/candidates/ai-score-batch`
- `/api/cheat/candidates/compose-script`
- `/api/cheat/candidates/([^/]+)/ai-score`
- `/api/cheat/candidates/([^/]+)/score`
- `/api/cheat/predictions`
- `/api/cheat/ai-score`
- `/api/cheat/blind-score`
- `/api/cheat/score-runs`
- `/api/cheat/score-runs/([^/]+)/overrides`
- `/api/cheat/score-runs/([^/]+)/void`
- `/api/cheat/blind-revision`
- `/api/cheat/ai-revision`
- `/api/cheat/ai-prediction`
- `/api/cheat/production-events`
- `/api/cheat/publish-events`
- `/api/cheat/performance-snapshots/manual`
- `/api/cheat/performance-snapshots/wechat`
- `/api/cheat/performance-snapshots/douyin`
- `/api/cheat/ai-retro`
- `/api/cheat/formal-retros`
- `/api/cheat/profiles/([^/]+)/rubric-bump`
- `/api/cheat/llm-config`
- `/api/cheat/retro`
- `/api/cookie-webhook`
- `/api/update-cookie`
- `/api/open-extension-setup`
- `/api/cheat/candidates/([^/]+)`
- `/api/cheat/scripts/(.+)`
- `/api/cheat/predictions/(.+)`
- `bytes=(\d*)-(\d*)`
# Rubric evolution (Phase 5)

- `GET /api/cheat/rubric-evolution?target_form=<profile>`
- `GET /api/cheat/rubric-evolution/proposals/<proposal_id>`
- `GET /api/cheat/rubric-evolution/rescore-jobs/<job_id>`
- `POST /api/cheat/rubric-evolution/proposals`
- `POST /api/cheat/rubric-evolution/proposals/<proposal_id>/{revise|rescore|validate|audit|activate|reject}`
- `POST /api/cheat/rubric-evolution/rescore-jobs/<job_id>/{cancel|resume}`

The legacy `POST /api/cheat/profiles/<profile>/rubric-bump` route is retained only as a blocked migration surface and returns `RUBRIC_BUMP_GATE_REQUIRED`.
