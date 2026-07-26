# Douyin upstream provenance

- Project: `Douyin_TikTok_Download_API`
- URL: https://github.com/Evil0ctal/Douyin_TikTok_Download_API
- License: Apache-2.0
- Phase 0 snapshot: `vendor/Douyin_TikTok_Download_API-main/`
- Snapshot SHA256: `e6673e3cbdf512c3fea6577c66f36158d13adf2833afa1554ce8aa5dccd2dec6`
- Snapshot files: 89
- Upstream base: `42784ffc83a72a516bfe952153ad7e2a3998d16c`
- Integration branch: `integration/douyin-upstream`
- Integration commit: `a36d76002afdb5aa4832e4145a1f087208cba3c6`
- Target subtree prefix: `server/collectors/douyin/upstream/`
- Imported: `2026-07-26T00:45:00+08:00`

The integration branch starts at the observed upstream HEAD and overlays the Phase
0 local snapshot for the retained runtime files. The original snapshot did not
match that HEAD; its independent tree hash remains recorded above.

## Snapshot exclusions

`.git`, environments, caches, generated output, logs, databases, bytecode,
credentials, session/state files, `.env`, and `config.yaml` are excluded.

## Local patches

- Added package boundaries and changed absolute `crawlers.*` imports to relative imports.
- Replaced the credential-bearing YAML with an empty runtime template.
- Made all model imports offline and optional QR/browser helper dependencies lazy.
- Made upstream Cookie update memory-only and removed credential logging.
- Added proxy client construction compatible with both `httpx` 0.27 and 0.28.

SmartDohub facade, normalization, credential persistence, and compatibility code
remain outside `upstream/`.

## Update flow

```powershell
git fetch upstream-douyin main
git switch integration/douyin-upstream
git merge upstream-douyin/main
git switch refactor/collector-inline-v2
git subtree pull --prefix=server/collectors/douyin/upstream integration/douyin-upstream --squash
```
