---
current_phase: 8
last_completed_phase: 7
last_version: "0.9.0"
last_commit: ""
skipped_smokes: ["L1 LLM business smoke (optional)", "full cold worktree git clean"]
open_risks: ["Douyin collect UI still large inside App.tsx", "CONTENT_PROFILES still code-defined (templates/profiles is stub)"]
next_action: "Phase 8 release gate: package desensitize + L0 + version decision"
api_contract_note: ""
---

# SmartDohub Creator OS Restructure Progress

## Completed phases

| Phase | Version | Notes |
|---|---|---|
| 0 | 0.2.0 | git base, ignore, private sweep |
| 1 | 0.3.0 | ownership archive, ARCHITECTURE, package.ps1 |
| 2-7 | 0.5.0→0.9.0 | server modular parts, frontend features/pages, templates, NOTICE, README |

## Backend layout

- `app.py` thin entry
- `server/paths.py`, `errors.py`, `profiles.py`
- `server/parts/01_core..05_handler` domain parts (shared namespace via runpy)
- `server/domains/*` facades for new imports
- Runtime user paths under `data/`

## Frontend layout

- `src/features/{content,wechat,settings}`
- `src/pages/*` Creator OS surfaces
- Official UI: React `src/` → `dist/`; `static/` legacy
