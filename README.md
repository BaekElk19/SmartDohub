# SmartDohub — Creator OS

Release candidate: `2.0.0-rc.4`. Both Douyin and WeChat collectors now run
inline in the SmartDohub process; the former vendor/sidecar runtime paths are no
longer part of the product runtime.

Local **Creator OS** for multi-channel content research and dual closed loops:

```text
Collect (Douyin / WeChat / import)
        ↓
Shared topic pool (choose target_form)
        ↓
Closed loops
  - douyin_speech: score / revise / predict / retro / rubric
  - wechat_article: score / revise / predict / retro / rubric
        ↓
Settings (LLM / Cookie / engines)
```

## Quick start

```powershell
cd SmartDohub
.\bootstrap.ps1
.\run.ps1
```

Open http://127.0.0.1:8765

- `bootstrap.ps1` creates venv, installs deps, copies **templates → data** (copy-if-missing), builds the React UI
- `run.ps1` starts the stdlib HTTP server (`app.py` → `server.service`)

## Data layout

| Path | Tracked | Role |
|---|---|---|
| `templates/` | yes | Default prompts/rubrics |
| `data/` | no (except `.gitkeep`) | Runtime user state, overrides, caches, cookies |
| `scripts/` | no (except `.gitkeep`) | User draft scripts |
| `src/` | yes | Official React UI |
| `static/` | yes (legacy) | Fallback static UI only |
| `server/` | yes | Backend modules and both tracked inline collectors |
| `third_party/` | yes | License texts and machine-readable upstream locks |

## Architecture

See `docs/ARCHITECTURE.md` and the restructure plan `docs/creator-os-restructure-execution-plan.md`.

## Phase 1 trusted scoring

The content loop now opens on a temporary, native blind-scoring workspace. It scores
only the current draft snapshot and clean rubric; it does not use performance history
or make a traffic claim. Read `docs/PHASE_1_TRUSTED_SCORING.md` for the exact input
boundary, strict output contract, and the separation from prediction and review.

## Phase 2 score history

Blind scores remain temporary until the user explicitly saves one. Saved score runs
can be filtered, compared and corrected dimension by dimension without overwriting
the AI result. Personal insights are sample-gated and never feed back into the blind
model request. See `docs/PHASE_2_SCORE_HISTORY.md` for the storage model and boundary.

## Phase 3 formal pre-publish prediction

The prediction tab now requires an explicitly saved ScoreRun and a second blind
confirmation before AI can draft a prediction. The user reviews the complete
bucket probability anatomy and then saves an immutable JSON `PredictionVersion`;
bound score runs freeze their overrides, hard delete is disabled, and redo/void
paths preserve the original audit trail. Existing Markdown predictions remain a
  read-only compatibility layer. See `docs/PHASE_3_PRE_PUBLISH_PREDICTION.md`.

## Phase 4 publish and retro

The closed loop now carries a formal prediction through production, publish,
performance snapshots, and isolated retro observations. Corrections are
append-only, platform-specific performance sources are explicit, and retro
evidence cannot rewrite the original blind prediction. See
`docs/PHASE_4_PUBLISH_RETRO.md`.

## Phase 5 rubric evolution

Rubric changes are user-confirmed proposals, not automatic weight tuning. A
candidate must pass a full blind rescore, fixed rank gates, an independent
cross-model audit, and an atomic activation transaction. See
`docs/PHASE_5_RUBRIC_EVOLUTION.md`.

## Contract smoke (L0)

With the server running:

```powershell
.\tools\contract-smoke-l0.ps1
```

## Cookie extension

In Settings → Cookie sync, open the dedicated Edge window with the local sniffer extension, log into Douyin, then check cookie status.

Extension path:

```text
tools/douyin-cookie-sniffer
```

## Inline collectors

Douyin and WeChat collection both run inside the SmartDohub Python process through
`server/collectors/`. Installation does not download collector source, create a
WeChat sidecar venv, start Uvicorn, or bind a second local port. Credentials and
raw snapshots remain under gitignored `data/collectors/`.

## Release candidate acceptance

The repository and package pass the credential-free L0-L4 gates: compile,
offline tests, production build, fixture HTTP contracts, current-build API
smoke, package audit and isolated cold start. The WeChat `rc.3` collector adds
explicit public/owned-authenticated fetch modes, structured recovery states,
resumable history/content jobs, atomic account snapshots, and ordered rich
media. Before promoting this release candidate to `2.0.0`, complete every
user-owned L5 check with real platform accounts:

- WeChat QR scan and `bizlogin`, account search, article list/content fetch and
  fixture-account-090f1fa678fc metrics refresh
- Douyin Cookie capture, content collection, detail/comments retrieval and
  download URL behavior
- Expired credentials, CAPTCHA and platform verification/error recovery

Do not place real credentials in Git or in a release package.
See `docs/WECHAT_INLINE_L5_ACCEPTANCE.md` for the redacted acceptance record.
