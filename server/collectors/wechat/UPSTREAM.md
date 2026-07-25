# WeChat upstream provenance

- Project: `wechat-download-api`
- URL: https://github.com/tmwgsicp/wechat-download-api
- License: AGPL-3.0-only
- Current runtime snapshot: `data/wechat_sidecar/wechat-download-api/`
- Snapshot SHA256: `26a7ec11948b6be360b7f92420d46bd7a20646e5c4eb8cea68b87de4d5198031`
- Snapshot files: 56
- Confirmed upstream commit: `null`
- Observed remote HEAD: `c9ac2250ec7b50415c2b17dd40d478fe57bcd545`
- Integration branch: `integration/wechat-upstream` (created when the required source is imported)
- Target subtree prefix: `server/collectors/wechat/upstream/`

The runtime copy has no Git metadata and its deterministic source-tree hash does not
match the observed remote HEAD. A download date or archive branch name is not a
commit identity, so the baseline remains `null`.

## Snapshot exclusions

`.git`, environments, caches, generated output, logs, databases, bytecode,
credentials, session/state files, `.env`, and the upstream `data/` directory are
excluded.

## Local patches

None in Phase 0. Framework-independent SmartDohub facade, authentication, storage,
and normalizer code will live outside `upstream/`. Any later modification inside
`upstream/` must be listed here with its reason and SmartDohub commit.
