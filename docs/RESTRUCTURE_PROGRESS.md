---
current_phase: 8
last_completed_phase: 8
last_version: "1.0.0"
last_commit: "2aac7e4"
skipped_smokes: ["L1 LLM end-to-end score (optional)", "full git worktree clean -xdf cold clone"]
open_risks: ["Douyin collect UI still large in App.tsx (pages extracted for other surfaces)", "CONTENT_PROFILES remains code-defined; templates/profiles is contract stub"]
next_action: "user review; optional push to remote when ready"
api_contract_note: ""
---

# SmartDohub Creator OS Restructure Progress

## Status: Phase 0–8 complete → 1.0.0

| Phase | Version | Evidence |
|---|---|---|
| 0 | 0.2.0 | git init, ignore, private sweep |
| 1 | 0.3.0 | archive reviews, ARCHITECTURE, package.ps1 |
| 2–7 | 0.9.0 | modular server, features/pages, templates, NOTICE, README |
| 8 | 1.0.0 | L0 smoke, package desensitize, build, template cold copy |

## Gate checklist

- [x] no sensitive paths in `git ls-files`
- [x] `data/*` gitignored
- [x] templates → data copy-if-missing (bootstrap + cold sim)
- [x] backend starts; `npm run build` OK
- [x] L0 contract smoke (`tools/contract-smoke-l0.ps1`)
- [x] vendor NOTICE
- [x] package.ps1 desensitize
- [x] README = Creator OS

## Layout

- Entry: `app.py` → `server.service` (parts 01–05)
- UI: `src/features/*` + `src/pages/*`
- Templates: `templates/prompts`, `templates/rubrics`
- Runtime: `data/` (ignored)

