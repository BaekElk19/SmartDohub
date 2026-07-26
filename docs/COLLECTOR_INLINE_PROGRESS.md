---
current_phase: 4
last_completed_phase: 3
last_version: "1.4.0"
last_commit: "d36c0a22dfe48f4009b68fe1c21e792124c812a7"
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
tests_skipped: []
open_risks:
  - "Phase 0 local snapshot differs from the observed upstream HEAD; integration branch records the curated overlay"
blocked_reason: ""
next_action: "Phase 4 cut WeChat public APIs over to the inline collector"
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

## Resume condition

Resume from `current_phase` and `last_completed_phase` in the front matter. Preserve
unrelated untracked documents and stage only the current phase whitelist.
