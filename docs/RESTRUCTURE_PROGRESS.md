---
current_phase: 8
last_completed_phase: 8
last_version: "1.0.1"
last_commit: ""
skipped_smokes: ["L1 LLM end-to-end score (optional)", "full git worktree clean -xdf cold clone"]
open_risks: ["CONTENT_PROFILES remains code-defined in server/profiles.py; templates/profiles is contract stub"]
next_action: "optional: export CONTENT_PROFILES to templates/profiles JSON"
api_contract_note: ""
---

# SmartDohub Creator OS Restructure Progress

## Status: Phase 0–8 complete; post-1.0 residual cleanup

| Item | Status |
|---|---|
| App.tsx god shell | **done** — shell ~155 lines; Douyin collect in `src/features/douyin/DouyinPanel.tsx` |
| CONTENT_PROFILES | open — still code-defined (product works; templates stub only) |

## Layout (frontend)

- `src/App.tsx` — top nav shell only
- `src/pages/*` — Creator OS surfaces
- `src/features/douyin/DouyinPanel.tsx` — Douyin collect workspace
- `src/features/content|wechat|settings` — other domains
