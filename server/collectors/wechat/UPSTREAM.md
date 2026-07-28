# WeChat upstream provenance

- Project: `wechat-download-api`
- URL: https://github.com/tmwgsicp/wechat-download-api
- License: AGPL-3.0-only
- Phase 0 runtime snapshot: `data/wechat_sidecar/wechat-download-api/`
- Snapshot SHA256: `26a7ec11948b6be360b7f92420d46bd7a20646e5c4eb8cea68b87de4d5198031`
- Snapshot files: 56
- Upstream base: `c9ac2250ec7b50415c2b17dd40d478fe57bcd545`
- Integration branch: `integration/wechat-upstream`
- Integration commit: `fb7257813b92651c74396cd3f7b0bf262913d180`
- Target subtree prefix: `server/collectors/wechat/upstream/`
- Imported: `2026-07-26T18:30:46+08:00`

The original runtime copy has no Git metadata and its deterministic source-tree
hash does not match the observed remote HEAD. The tracked integration branch
therefore starts from the confirmed remote commit above while retaining the
independent Phase 0 snapshot hash for provenance.

## Snapshot exclusions

`.git`, environments, caches, generated output, logs, databases, bytecode,
credentials, session/state files, `.env`, and the upstream `data/` directory are
excluded.

## Curated scope

The subtree retains the upstream license, HTTP transport, article fetch/parser,
credential parsing helpers and direct search/article-list algorithms. The
FastAPI application shell, independent static UI, RSS, export, MCP and deployment
features are not part of SmartDohub's collection runtime.

## Local patches

- Collector local patch version: `smartdohub-wechat-inline-2`.
- Added stable Python package boundaries and package-relative imports.
- Replaced the `.env`-writing singleton auth manager with framework-neutral,
  side-effect-free credential and Cookie helpers.
- Extracted search, article-list and content-fetch algorithms from FastAPI routes
  into `core/client.py`.
- Added an explicit `public` / `owned_authenticated` content contract; privileged
  requests require an exact account/fakeid match and public imports never receive
  administrator credentials.
- Enabled TLS verification by default with an explicit CA-bundle override and
  centralized URL, structure, exception, log and raw-snapshot redaction.
- Added stable response states, bounded retry/backoff/timeout policy, per-account
  verification pauses and server-owned login-session lifecycle.
- Added cursor-safe 100+ article resolution, resumable history/content jobs,
  atomic per-account snapshots and rich HTML/image/audio identity preservation.
- Fixed package-relative content-processor imports and declared the runtime HTTP
  and HTML-parser dependencies required by isolated installs.

SmartDohub credential persistence, login sessions, normalization, storage and API
compatibility remain outside `upstream/`.

## Update flow

```powershell
git fetch upstream-wechat main
git switch integration/wechat-upstream
git merge upstream-wechat/main
git switch refactor/collector-inline-v2
git subtree pull --prefix=server/collectors/wechat/upstream . integration/wechat-upstream --squash
```
