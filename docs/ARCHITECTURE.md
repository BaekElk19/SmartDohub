# SmartDohub Architecture (Creator OS)

## Product shape

```text
素材采集（抖音 / 微信 / 导入）
        ↓
共享选题池（选择输出形态 target_form）
        ↓
按输出形态分流的闭环
  - douyin_speech：打分 / 修订 / 预测 / 复盘 / rubric
  - wechat_article：打分 / 修订 / 预测 / 复盘 / rubric
        ↓
全局设置（LLM / Cookie / 渠道引擎）
```

## Runtime layout

| Path | Tracked? | Role |
|---|---|---|
| `app.py` | yes | Main stdlib HTTP server entry |
| `src/` | yes | React + Vite official UI |
| `static/` | yes (legacy) | Older static UI; prefer React build in `dist/` |
| `templates/` | yes | Distributable prompts/rubrics/profiles (Phase 6) |
| `data/` | **no** (except `.gitkeep`) | User runtime: cookies, llm config, prompts overrides, caches |
| `scripts/` | **no** (except `.gitkeep`) | User draft scripts |
| `server/` | yes | Backend modules, registry and tracked Douyin/WeChat inline collectors |
| `third_party/` | yes | Upstream locks and complete license texts |
| `_private_archive/` | no | Local private content (gitignored) |

## Key API (content loop)

| Method | Path | Notes |
|---|---|---|
| POST | `/api/cheat/ai-score` | requires `target_form` |
| POST | `/api/cheat/blind-score` | Phase 1 native blind score; temporary only, requires explicit `target_form`, `content_form`, snapshot and model profile |
| POST | `/api/cheat/blind-revision` | revises a temporary snapshot against user-selected weak dimensions; never saves automatically |
| GET/POST | `/api/cheat/score-runs` | Phase 2 explicit, idempotent score history; never called by preview scoring |
| GET/POST | `/api/cheat/score-runs/:id[/overrides|/void]` | detail, append-only dimension override, or confirmed audit-preserving void |
| GET | `/api/cheat/score-insights` | sample-guarded insights from saved, active score runs only |
| POST | `/api/cheat/ai-prediction` | Phase 3 draft only; requires an unvoided, unbound ScoreRun and blind confirmation |
| GET | `/api/cheat/formal-predictions` | formal Prediction records plus read-only legacy Markdown compatibility |
| POST | `/api/cheat/predictions` | saves a reviewed PredictionVersion; never accepts temporary scores directly |
| POST | `/api/cheat/formal-predictions/:id/void` | append-only void with required reason; no hard delete |
| GET | `/api/cheat/lifecycle` | Phase 4 append-only production, publish, T+N queue, snapshots, retros and isolated observations |
| POST | `/api/cheat/production-events` | Douyin shoot or WeChat publication-copy confirmation; material diff requires a new prediction version |
| POST | `/api/cheat/publish-events` | idempotent publish registration; corrections supersede instead of overwriting |
| POST | `/api/cheat/performance-snapshots/{manual,wechat,douyin}` | strict profile metrics or exact-identity collector snapshot |
| POST | `/api/cheat/ai-retro` | optional AI draft against an immutable prediction and explicit snapshot basis |
| POST | `/api/cheat/formal-retros` | reviewed append-only Retro plus isolated observation candidate |
| POST | `/api/cheat/ai-revision` | requires `target_form` |
| POST | `/api/cheat/retro` | legacy Markdown compatibility endpoint; returns 409 read-only, use `/api/cheat/formal-retros` |
| GET | `/api/cheat/profiles` | dual profiles |
| GET | `/api/authors` | Douyin authors |

## Collector runtime

```text
React UI
  -> SmartDohub stdlib HTTP API (:8765)
  -> server.collectors.registry
  -> DouyinCollector / WechatCollector
  -> tracked curated upstream modules
  -> data/collectors (credentials, raw snapshots, state)
```

There is one runtime implementation per channel. WeChat has no sidecar process,
venv, download step or localhost proxy. Engine start/stop routes are compatibility
status operations for the in-process collector.

## Source of truth docs

- Phase 1 trusted scoring: `docs/PHASE_1_TRUSTED_SCORING.md`
- Phase 2 score history and correction: `docs/PHASE_2_SCORE_HISTORY.md`
- Phase 3 pre-publish prediction: `docs/PHASE_3_PRE_PUBLISH_PREDICTION.md`
- Phase 4 publish, T+N performance and retro: `docs/PHASE_4_PUBLISH_RETRO.md`
- Execution plan: `docs/creator-os-restructure-execution-plan.md`
- Progress: `docs/RESTRUCTURE_PROGRESS.md`
- Historical plan: `docs/workbench-split-plan.md`
- Archived reviews: `docs/archive/`
