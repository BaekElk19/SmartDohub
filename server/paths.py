"""Repo and runtime path constants."""
from __future__ import annotations

from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent  # SmartDohub repo root
ROOT = APP_ROOT
DATA_ROOT = APP_ROOT / "data"
STATIC_ROOT = APP_ROOT / "static"
DIST_ROOT = APP_ROOT / "dist"
COOKIE_SYNC_STATE = DATA_ROOT / "cookie_sync_state.json"
LLM_CONFIG_PATH = DATA_ROOT / "llm_config.json"
SCRIPT_SCORE_CACHE_PATH = DATA_ROOT / "script_score_cache.json"
RUBRICS_DIR = DATA_ROOT / "rubrics"
PROMPTS_DIR = DATA_ROOT / "prompts"
DERIVATIONS_DIR = DATA_ROOT / "derivations"
WECHAT_CONFIG_PATH = DATA_ROOT / "wechat_config.json"
COOKIE_EXTENSION_PATH = APP_ROOT / "tools" / "douyin-cookie-sniffer"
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
