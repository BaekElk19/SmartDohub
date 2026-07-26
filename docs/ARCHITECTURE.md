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
| POST | `/api/cheat/ai-revision` | requires `target_form` |
| POST | `/api/cheat/ai-prediction` | requires `target_form` |
| POST | `/api/cheat/retro` | requires `target_form` |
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

- Execution plan: `docs/creator-os-restructure-execution-plan.md`
- Progress: `docs/RESTRUCTURE_PROGRESS.md`
- Historical plan: `docs/workbench-split-plan.md`
- Archived reviews: `docs/archive/`
