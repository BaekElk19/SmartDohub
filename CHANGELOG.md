# Changelog

## 2.0.0-rc.1 - 2026-07-26

- Replaced the Douyin vendor runtime and WeChat localhost sidecar with tracked,
  in-process collectors under `server/collectors/`.
- Preserved existing public API paths while moving Cookie, credential and raw
  snapshot ownership to gitignored `data/collectors/` storage.
- Added direct WeChat login, search, article/content and fixture-account-090f1fa678fc metrics
  flows plus inline Douyin collection, detail and download normalization.
- Removed the legacy mode switch, root vendor runtime, sidecar download/venv/
  Uvicorn/process/port lifecycle and redundant dependencies.
- Made release packaging Git-tracked-file-only and verified licenses, secret
  exclusion, isolated cold start and deterministic L0-L4 coverage.

Real-platform L5 acceptance remains required before the formal `2.0.0` release.
