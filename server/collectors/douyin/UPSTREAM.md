# Douyin upstream provenance

- Project: `Douyin_TikTok_Download_API`
- URL: https://github.com/Evil0ctal/Douyin_TikTok_Download_API
- License: Apache-2.0
- Current snapshot: `vendor/Douyin_TikTok_Download_API-main/`
- Snapshot SHA256: `e6673e3cbdf512c3fea6577c66f36158d13adf2833afa1554ce8aa5dccd2dec6`
- Snapshot files: 89
- Confirmed upstream commit: `null`
- Observed remote HEAD: `42784ffc83a72a516bfe952153ad7e2a3998d16c`
- Integration branch: `integration/douyin-upstream` (created when the required source is imported)
- Target subtree prefix: `server/collectors/douyin/upstream/`

The runtime snapshot has no Git metadata and its deterministic source-tree hash does
not match the observed remote HEAD. The commit is therefore intentionally recorded
as `null`. Future synchronization must compare the pinned integration branch and
update `third_party/upstream-lock.json` explicitly.

## Snapshot exclusions

`.git`, environments, caches, generated output, logs, databases, bytecode,
credentials, session/state files, `.env`, and `config.yaml` are excluded.

## Local patches

None in Phase 0. SmartDohub facade and normalizer code will live outside
`upstream/`. Any later modification inside `upstream/` must be listed here with its
reason and SmartDohub commit.
