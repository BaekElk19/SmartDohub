"""Repo and runtime path constants."""
from __future__ import annotations

from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent  # SmartDohub repo root
ROOT = APP_ROOT
DATA_ROOT = APP_ROOT / "data"
STATIC_ROOT = APP_ROOT / "static"
DIST_ROOT = APP_ROOT / "dist"
VENDOR_ROOT = APP_ROOT / "vendor"
VENDORED_API = VENDOR_ROOT / "Douyin_TikTok_Download_API-main"
DOUYIN_COOKIE_CONFIG = VENDORED_API / "crawlers" / "douyin" / "web" / "config.yaml"
COOKIE_SYNC_STATE = DATA_ROOT / "cookie_sync_state.json"
LLM_CONFIG_PATH = DATA_ROOT / "llm_config.json"
SCRIPT_SCORE_CACHE_PATH = DATA_ROOT / "script_score_cache.json"
RUBRICS_DIR = DATA_ROOT / "rubrics"
PROMPTS_DIR = DATA_ROOT / "prompts"
DERIVATIONS_DIR = DATA_ROOT / "derivations"
WECHAT_CONFIG_PATH = DATA_ROOT / "wechat_config.json"
WECHAT_SIDECAR_REPO = "https://github.com/tmwgsicp/wechat-download-api.git"
WECHAT_SIDECAR_ARCHIVES = [
    "https://github.com/tmwgsicp/wechat-download-api/archive/refs/heads/master.zip",
    "https://github.com/tmwgsicp/wechat-download-api/archive/refs/heads/main.zip",
]
WECHAT_SIDECAR_ROOT = DATA_ROOT / "wechat_sidecar"
WECHAT_SIDECAR_SOURCE = WECHAT_SIDECAR_ROOT / "wechat-download-api"
WECHAT_SIDECAR_VENV = WECHAT_SIDECAR_ROOT / ".venv"
WECHAT_SIDECAR_STATE_PATH = WECHAT_SIDECAR_ROOT / "state.json"
WECHAT_SIDECAR_LOG_PATH = WECHAT_SIDECAR_ROOT / "engine.log"
WECHAT_SIDECAR_INSTALL_STAMP = WECHAT_SIDECAR_ROOT / "requirements.stamp"
COOKIE_EXTENSION_PATH = VENDORED_API / "chrome-cookie-sniffer"
EDGE_COOKIE_PROFILE = DATA_ROOT / "edge-cookie-profile"
TRANSCRIBE_ADAPTER = APP_ROOT / "tools" / "transcribe" / "whisper" / "run.py"
CHEAT_STATE_PATH = DATA_ROOT / ".cheat-state.json"
RUBRIC_PATH = DATA_ROOT / "rubric_notes.md"
STATUS_PATH = DATA_ROOT / "STATUS.md"
WORKFLOW_PATH = DATA_ROOT / "WORKFLOW.md"
BENCHMARK_PATH = DATA_ROOT / "benchmark.md"
CANDIDATES_PATH = DATA_ROOT / "candidates.md"
SCRIPTS_DIR = ROOT / "scripts"
PREDICTIONS_DIR = DATA_ROOT / "predictions"
