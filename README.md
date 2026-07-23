# SmartDohub — Creator OS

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
| `server/` | yes | Backend modules (stdlib HTTP) |
| `vendor/` | yes | Third-party integrations (see `NOTICE.md`) |

## Architecture

See `docs/ARCHITECTURE.md` and the restructure plan `docs/creator-os-restructure-execution-plan.md`.

## Contract smoke (L0)

With the server running:

```powershell
.\tools\contract-smoke-l0.ps1
```

## Cookie extension

In Settings → Cookie sync, open the dedicated Edge window with the local sniffer extension, log into Douyin, then check cookie status.

Extension path:

```text
vendor/Douyin_TikTok_Download_API-main/chrome-cookie-sniffer
```
