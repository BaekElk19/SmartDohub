<p align="center">
  <img src="docs/assets/readme/smartdohub-hero.png" alt="SmartDohub - Local-first Creator OS" width="100%" />
</p>

<p align="center">
  <a href="README.md">简体中文</a> · <strong>English</strong>
</p>

<p align="center">
  <a href="https://github.com/BaekElk19/SmartDohub/releases"><img src="https://img.shields.io/github/v/release/BaekElk19/SmartDohub?include_prereleases&sort=semver&label=release" alt="GitHub release" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/BaekElk19/SmartDohub" alt="AGPL-3.0 license" /></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/React-18-149ECA?logo=react&logoColor=white" alt="React 18" />
  <img src="https://img.shields.io/badge/platform-Windows-0078D4?logo=windows11&logoColor=white" alt="Windows" />
  <img src="https://img.shields.io/badge/status-2.0%20RC-EA580C" alt="2.0 release candidate" />
</p>

# A local-first Creator OS that turns scattered research into an evidence-backed publishing loop

SmartDohub is a **local-first Creator OS** for individual creators and content teams. It brings Douyin and WeChat Official Account research into one shared topic pool, then guides each idea through the right content loop: scoring, revision, pre-publish prediction, publishing, and retrospective review.

It is not merely another collector. SmartDohub preserves the reasoning behind each decision: scoring is separated from prediction, formal predictions cannot be rewritten by later performance data, and retrospectives never contaminate the original blind judgment.

## Why SmartDohub

| One topic pool | Two creation loops | Traceable decisions | Your data, locally |
|---|---|---|---|
| Research from Douyin, WeChat, and manual imports is reviewed and routed in one place. | Spoken-video scripts and WeChat articles use separate rubrics and workspaces. | Temporary scores, saved ScoreRuns, prediction versions, and retro evidence have explicit boundaries. | Drafts, configuration, credentials, and runtime data stay on your machine, with no SmartDohub cloud backend. |

```mermaid
flowchart LR
    A[Douyin / WeChat / Import] --> B[Shared Topic Pool]
    B --> C{Choose Output Form}
    C --> D[Douyin Speech Loop]
    C --> E[WeChat Article Loop]
    D --> F[Trusted Scoring]
    E --> F
    F --> G[Revision and Formal Prediction]
    G --> H[Publish and Performance Snapshots]
    H --> I[Retro and Rubric Evolution]
```

## Product Tour

### Two-channel collection

Manage Douyin creators, WeChat Official Accounts, and article content inside one workflow. Both collectors run in the SmartDohub process, with no separate sidecar service.

![Douyin and WeChat collection workspace](docs/assets/readme/collection-workspace.png)

### One shared topic pool

Compare material from different sources in one decision surface, then evaluate it independently as a Douyin speech or a WeChat article.

![Shared topic pool](docs/assets/readme/topic-pool.png)

### An evidence chain from score to retro

Save a trusted ScoreRun before drafting a formal prediction. After publishing, performance snapshots and retrospectives append evidence without overwriting the original commitment.

![Scoring, prediction, and retro loop](docs/assets/readme/closed-loop.png)

## Key Capabilities

- **Two-channel collection**: collect Douyin posts, WeChat articles, account metadata, and article bodies into local storage.
- **Shared topic decisions**: compare material across sources before choosing the target content form.
- **Trusted blind scoring**: score only the current draft snapshot and a clean rubric, without post-publish evidence.
- **Score history**: explicitly save ScoreRuns while preserving both AI output and user corrections.
- **Formal predictions**: bind predictions to valid ScoreRuns and freeze reviewed versions as immutable commitments.
- **Publish and retro**: keep production, publish, performance, and retrospective records append-only and auditable.
- **Rubric evolution**: require blind rescoring, rank gates, independent-model audit, and user confirmation.
- **WeChat formatting**: convert Markdown into stable rich text for the WeChat editor.

## Quick Start

### Requirements

- Windows 10 or Windows 11
- PowerShell 5.1+
- Python 3.10+
- Node.js 18+ and npm

### Install and run

```powershell
git clone https://github.com/BaekElk19/SmartDohub.git
cd SmartDohub
.\bootstrap.ps1
.\run.ps1
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765). Configure a model under **AI and System Settings**, then complete the relevant platform login only when you need collection features.

`bootstrap.ps1` creates the Python virtual environment, installs dependencies, initializes missing templates, and builds the React UI. For later sessions, run only `run.ps1`.

## Local-first does not mean fully offline

SmartDohub has no hosted application backend. Runtime state lives in the gitignored `data/` and `scripts/` directories. Cookies, platform credentials, LLM keys, and personal drafts are excluded from release packages.

The following operations still contact external services:

- collecting public or authorized content from Douyin and WeChat;
- calling the LLM provider configured by the user;
- downloading media or model files.

Follow platform terms, copyright requirements, and applicable law. Never commit real credentials to Git.

## Project Status

The current version is **2.0.0-rc.4**. Credential-free L0-L4 gates have passed: compilation, deterministic offline tests, production frontend build, fixture HTTP contracts, package audit, and isolated cold start.

Before the formal `2.0.0` release, account owners must complete L5 checks covering WeChat login and article/metrics flows, Douyin Cookie and collection flows, plus expired credentials, CAPTCHA, and platform verification recovery. See the [L5 acceptance notes](docs/WECHAT_INLINE_L5_ACCEPTANCE.md).

## Architecture and Deep Dives

- [Creator OS architecture](docs/ARCHITECTURE.md)
- [Trusted blind scoring](docs/PHASE_1_TRUSTED_SCORING.md)
- [Score history](docs/PHASE_2_SCORE_HISTORY.md)
- [Formal pre-publish prediction](docs/PHASE_3_PRE_PUBLISH_PREDICTION.md)
- [Publish and retro](docs/PHASE_4_PUBLISH_RETRO.md)
- [Rubric evolution](docs/PHASE_5_RUBRIC_EVOLUTION.md)
- [Changelog](CHANGELOG.md)

## Contributing and License

Bug reports, product feedback, and small, focused pull requests are welcome. Read the [contributing guide](CONTRIBUTING.md) before starting.

SmartDohub is released under [GNU AGPL-3.0](LICENSE). Curated upstream code used by the inline collectors is documented in [NOTICE.md](NOTICE.md) and `third_party/`, including exact source locks and license texts.
