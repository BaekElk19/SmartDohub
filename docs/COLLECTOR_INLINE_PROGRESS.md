---
current_phase: 7
last_completed_phase: 6
last_version: "2.0.0-rc.3"
last_commit: "v2.0.0-rc.3^{commit}"
last_commit_kind: "symbolic release anchor; resolves to the tagged HEAD without a self-referential commit hash"
branch: "refactor/collector-inline-v2"
douyin_upstream_commit: "42784ffc83a72a516bfe952153ad7e2a3998d16c"
douyin_snapshot_sha256: "e6673e3cbdf512c3fea6577c66f36158d13adf2833afa1554ce8aa5dccd2dec6"
wechat_upstream_commit: "c9ac2250ec7b50415c2b17dd40d478fe57bcd545"
wechat_snapshot_sha256: "26a7ec11948b6be360b7f92420d46bd7a20646e5c4eb8cea68b87de4d5198031"
tests_passed:
  - "L0: python -m compileall app.py server tools"
  - "L0: npm run build"
  - "L1/L2: python -m unittest discover -s tests -p test_*.py -v"
  - "L3: tools/contract-smoke-l0.ps1"
  - "L3: tools/contract-smoke-collectors.ps1"
  - "Phase 2 L0: bundled Python compileall and direct TypeScript/Vite build"
  - "Phase 2 L1/L2: 15 deterministic offline tests"
  - "Phase 2 admin-runtime import: offline upstream and registry import"
  - "Phase 2 L3: current-build contract-smoke-l0.ps1"
  - "Phase 2 L3: contract-smoke-collectors.ps1"
  - "Phase 3 L0: compileall, registry/upstream import and npm run build"
  - "Phase 3 L1/L2: 18 deterministic offline tests"
  - "Phase 3 offline API: contract-smoke-collectors.ps1 -WechatInlineCore"
  - "Phase 4 L0: compileall, default-inline registry import and npm run build"
  - "Phase 4 L1/L2: 21 deterministic offline tests including direct login and metrics"
  - "Phase 4 L3: full inline fixture HTTP contract including metrics"
  - "Phase 4 L3: current-build engine status/start/stop/logs and contract-smoke-l0.ps1"
  - "Phase 5 L0: compileall, single-path registry import and npm run build"
  - "Phase 5 L1/L2: 20 deterministic offline tests"
  - "Phase 5 L3: full inline fixture HTTP contract and current-build API smoke"
  - "Phase 5 L4: cold-start/package/license/runtime-reference/sensitive-file checks"
  - "Phase 6 L0-L4: compileall, 20 offline tests, production build, fixture/current-build HTTP smoke, tracked-file package audit and isolated cold start"
  - "Phase 7 rc.2 L0: compileall and production TypeScript/Vite build"
  - "Phase 7 rc.2 L1/L2: 50 deterministic offline tests"
  - "Phase 7 rc.2 L3: current-build contract-smoke-l0.ps1 and fixture contract-smoke-collectors.ps1"
  - "Phase 7 rc.2 L4: tracked-file package audit, full empty-venv dependency install, package bootstrap, 50 package tests, package production build and isolated package HTTP smoke"
  - "Phase 7 rc.2 L5 partial: authenticated status, QR image, search, 64-article pagination, public/owned content boundary, rich media, metrics and invalid-fakeid real-platform checks"
  - "Phase 7 rc.3 L0: compileall and production TypeScript/Vite build"
  - "Phase 7 rc.3 L1/L2: 54 deterministic tests including timeout, multi-appmsg exact match and metrics/content concurrency semantics"
  - "Phase 7 rc.3 L3: current-build contract-smoke-l0.ps1 and fixture contract-smoke-collectors.ps1"
  - "Phase 7 rc.3 L4: tracked-file audit, package bootstrap from an empty venv, 54 package tests, production build, runtime engine/parser/TLS health and isolated package HTTP smoke"
  - "Phase 7 rc.3 L5 partial: inline-login provenance, fresh QR/unscanned rejection, controlled expiry/recovery and owned/public July parity"
tests_skipped:
  - "L5 WeChat: fresh administrator QR scan approval and deliberately triggered real verification/CAPTCHA or upstream 429/5xx/timeout"
  - "L5 Douyin: real Cookie/collection/detail/comments/download acceptance remains unchanged from Phase 6"
open_risks:
  - "Phase 0 local snapshot differs from the observed upstream HEAD; integration branch records the curated overlay"
  - "Real platforms may drift, expire credentials, require CAPTCHA or add verification; the remaining interactive and fault-injection rows stay user-owned"
blocked_reason: ""
next_action: "User completes the remaining interactive/hazardous WeChat and unchanged Douyin L5 rows before 2.0.0"
---

# Collector Inline Migration Progress

## Execution log

### Phase 0 started

The initial UI overlap was resolved by validating and committing the UI changes on
`feat/ui-workflow-baseline` as `67ba3fa265a2e09abe084d89300ded96b51be818`.
The migration branch starts from that commit. Unrelated untracked product and design
documents remain outside the migration commit whitelist.

Phase 0 may now record provenance, licenses, sanitized fixtures, and baseline test
results. No collector runtime path changes are permitted in this phase.

Provenance freeze:

- Douyin snapshot: `e6673e3cbdf512c3fea6577c66f36158d13adf2833afa1554ce8aa5dccd2dec6`
- WeChat snapshot: `26a7ec11948b6be360b7f92420d46bd7a20646e5c4eb8cea68b87de4d5198031`
- `upstream-douyin/main`: `42784ffc83a72a516bfe952153ad7e2a3998d16c`
- `upstream-wechat/main`: `c9ac2250ec7b50415c2b17dd40d478fe57bcd545`
- Neither local snapshot matches the observed remote HEAD; both baseline commits remain `null`.

## Recorded baseline

- Repository: `D:/codex/HappyCoding/ExpressionLab/SmartDohub`
- Branch: `refactor/collector-inline-v2`
- Execution baseline: `67ba3fa265a2e09abe084d89300ded96b51be818`
- Product version: `1.1.0`
- Gate result: passed
- Tests: Python compileall, frontend build, and existing HTTP contract smoke passed

### Phase 0 complete

- Version: `1.1.0`
- Root license: AGPL-3.0-only
- Provenance: `third_party/upstream-lock.json` plus channel `UPSTREAM.md` files
- Fixtures: fictional, deterministic collector API samples under `tests/fixtures/collectors/`
- Runtime path changes: none
- Baseline tests: L0 compile/build and existing L3 smoke passed

### Phase 1 complete

- Version: `1.2.0`
- Shared API: typed collector models, capability discovery, structured unsupported errors
- Runtime behavior: public APIs remain on legacy functions; registry defaults to `legacy`
- Storage: raw payload snapshots use path confinement, per-path locks, temporary files and atomic replace
- Deterministic verification: both channel adapters pass the same contract suite
- HTTP verification: fixture-only server covers engine status, search, collection, content and metrics without reading credentials

### Phase 2 complete

- Version: `1.3.0`
- Integration branch: `integration/douyin-upstream` at `a36d76002afdb5aa4832e4145a1f087208cba3c6`
- Subtree: curated crawler, signing, models and transport code imported under `server/collectors/douyin/upstream/`
- Runtime: Douyin defaults to inline with explicit `SMARTDOHUB_COLLECTOR_MODE=legacy` fallback; WeChat remains legacy
- Credential migration: old YAML is read-only and copied atomically to `data/collectors/douyin/config.json`
- Passed: administrator-runtime offline import, compileall, frontend build, 15 offline contract/parity/storage tests, current-build API smoke and fixture collector HTTP smoke
- Runtime verification: the previous recorded service PID `1256` was replaced by current build PID `41708` on `127.0.0.1:8765`
- Import boundary: inline mode does not import the root `crawlers` vendor namespace and no model class performs network I/O at import

### Phase 3 complete

- Version: `1.4.0`
- Integration branch: `integration/wechat-upstream` at `fb7257813b92651c74396cd3f7b0bf262913d180`
- Subtree: curated authentication helpers, HTTP transport, article fetch/parser and framework-neutral endpoint core under `server/collectors/wechat/upstream/`
- Runtime: explicit WeChat inline mode is available; the channel default remains legacy until Phase 4
- Credentials: read-only legacy migration to atomic `data/collectors/wechat/credentials.json`; public state excludes token and Cookie values
- Auth boundary: framework-neutral `LoginSession`, `CookieJar`, `WechatCredentials` and `WechatClient`
- Passed: compileall/import, frontend build, 18 offline tests and inline-core fixture HTTP contract
- Deferred by design: login route cutover and metrics remain Phase 4; sidecar is still the default fallback

### Phase 4 complete

- Version: `1.5.0`
- Default: both channels resolve to inline collectors; `SMARTDOHUB_COLLECTOR_MODE=legacy` remains the explicit temporary fallback
- Login: session initialization, QR image, scan polling, bizlogin Cookie merge and credential persistence call WeChat directly in the SmartDohub process
- Metrics: the existing fixture-account-090f1fa678fc `appmsganalysis`, `datacube` and detail-page pipeline is invoked through `WechatCollector.refresh_metrics`
- Compatibility: existing public API paths and account/article product storage remain stable; handler-side shims expire in Phase 5
- Engine semantics: start/stop/status/logs describe the in-process collector and never download, create a venv, spawn a process or bind port 5000
- Runtime proof: current build PID `34496` serves inline mode on port 8765; port 5000 has no listener and legacy sidecar state stayed byte-identical
- Passed: compileall/import, frontend build, 21 offline tests, full inline fixture HTTP contract and current-build L3 smoke
- Deferred: real QR login, real Cookie and online collection remain L5 user acceptance

### Phase 5 complete

- Version: `1.6.0`
- Runtime: one inline implementation per channel; legacy adapters and `SMARTDOHUB_COLLECTOR_MODE` were removed
- Douyin: root vendor runtime and `sys.path` injection were removed; the Cookie extension moved to `tools/douyin-cookie-sniffer/`
- WeChat: download/archive extraction, venv, Uvicorn, port, process and localhost proxy code were removed
- Data: legacy credentials were copied atomically to `data/collectors/` with old source hashes unchanged; `data/wechat_sidecar/MIGRATED_TO.md` records the retained archive
- Dependencies/docs: FastAPI/Uvicorn sidecar dependencies and obsolete packaging exclusions were removed; README, architecture, routes and notices describe the single-process runtime
- Compatibility fix: inline Douyin normalization now preserves `metrics.playback_url` formerly added only by the legacy adapter
- Passed: compile/build, 20 offline tests, full fixture HTTP contract, current-build L3 and L4 package/cold-start/static scans
- Deferred: real QR login, real Cookie and online platform collection remain L5 user acceptance

### Phase 6 complete

- Version: `2.0.0-rc.1`
- Release gate: the sole runtime path is inline; no partial phase or legacy runtime reference remains
- Passed L0-L4: Python compile/import, 20 deterministic offline tests, production frontend build, fixture and current-build HTTP contract smoke, tracked-file package build, license/path/sensitive-content audit and isolated package cold start
- Data boundary: existing user `data/` stayed outside Git and the package; migrated collector credentials and the retained WeChat sidecar archive were not deleted or rewritten
- Delivery: `.tmp/SmartDohub-package.zip` is the credential-free local artifact; local annotated tag `v2.0.0-rc.1` marks the release candidate
- L5 checklist: real WeChat QR/bizlogin, account search, article list/content, fixture-account-090f1fa678fc metrics; real Douyin Cookie, collection, detail/comments and download URL; expired credential/CAPTCHA/verification recovery
- Deferred: L5 requires user-controlled real platform accounts and is the Phase 7 gate for formal `2.0.0`

### Phase 7 repair candidate complete through L0-L4

- Version: `2.0.0-rc.3`
- WeChat contract: explicit `public` and `owned_authenticated` content modes,
  exact credential/account binding, stable availability and retry states, TLS-on
  transport, secret redaction and actual dependency health.
- Reliability: bounded retry/backoff/timeout, per-credential verification pause,
  server-owned login sessions, cursor-safe 100+ resolution, atomic account
  snapshots and idempotent legacy credential migration.
- Content: standard rich text, pure image, type 7/8/10 and `mpvoice` preserve
  HTML, text, image/audio order and long/short-link identity through API, JSON,
  Markdown and the sandboxed reading UI.
- Jobs: persisted history and batch-content jobs support progress, cancellation,
  verification pause and resume without duplicate articles.
- Product: the UI exposes in-process health, login check, relogin and redacted
  diagnostics; the no-op start/stop controls are gone.
- L5 real-platform evidence: existing authentication and QR image, exact account
  search, 4 pages/64 unique articles, public July content, owned May old content,
  owned/public July parity, public privacy boundary, ordered image/audio fields,
  62 matched metric rows and controlled expired-credential 401/recovery.
- Login evidence: the current valid credential records `inline-login` provenance;
  a fresh server-side session and QR image pass, while an unscanned bizlogin is
  rejected without changing the valid credential.
- L5-found fix: an unknown fakeid could be ignored by upstream and return the
  owned list. Collection now requires owned-credential equality or a persisted
  exact `searchbiz` identity; real repro now returns `WECHAT_INVALID_ACCOUNT`
  before storage. See `docs/WECHAT_INLINE_L5_ACCEPTANCE.md`.
- Release boundary: remaining interactive/fault-injection L5 rows are not claimed;
  formal `2.0.0` is still prohibited.

## Resume condition

Resume from `current_phase` and `last_completed_phase` in the front matter. Preserve
unrelated untracked documents and stage only the current phase whitelist.
