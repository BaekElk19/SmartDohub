# SmartDohub — Creator OS

Release candidate: `2.0.0-rc.3`. Both Douyin and WeChat collectors now run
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
