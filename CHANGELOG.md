# Changelog

## 2.0.5 - 2026-08-01

- Made `package.json` the single source for the application version and added a consistency check for `package-lock.json`.
- Displayed the current application version in the SmartDohub sidebar brand area.
- Synchronized current release documentation and issue reporting examples to `2.0.5`.
- Kept real-platform L5 acceptance as a required validation step for account owners.

## 2.0.0-rc.4 - 2026-07-31

- Added trusted blind scoring, explicit score history and immutable pre-publish predictions.
- Added formal publish, performance snapshot and retro workflows for Douyin and WeChat.
- Added gated rubric evolution with full blind rescore, fixed rank validation,
  independent cross-model audit and atomic activation.
- Reworked the WeChat collection workspace to match the Douyin workflow:
  two-column collection/library entry, foldable diagnostics, full-width account
  list, article list and article detail views.
- Kept runtime user data, credentials and browser profiles outside the public
  source package.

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
