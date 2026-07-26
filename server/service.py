#!/usr/bin/env python
from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import mimetypes
import os
import shutil
import re
import socket
import subprocess
import sys
import threading
import time
import traceback
import uuid
import zipfile
from copy import deepcopy
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import httpx

import adapters as smart_adapters
from provider_router import Provider, ProviderRouter

from server.paths import *  # noqa: F403
from server.errors import CheatApiError, DimensionMismatchError, api_error
from server.collectors import runtime as collector_runtime
from server.profiles import (  # noqa: F401
    PROFILE_ALIASES,
    CONTENT_PROFILES,
    canonical_target_form,
    get_profile,
    profile_dimensions,
    profile_dimension_labels,
    profile_state,
    profile_rubric_version,
    public_profiles,
    load_profile_prompt,
    profile_rubric_text,
    profile_benchmark_text,
    validate_prediction_probabilities,
    coerce_profile_scores,
    composite_from_profile_scores,
    profile_score_string,
)


TRANSCRIBE_JOBS: dict[str, dict[str, Any]] = {}
TRANSCRIBE_LOCK = threading.Lock()
DERIVATION_LOCK = threading.Lock()
PROVIDER_ROUTER: ProviderRouter | None = None



def _load_parts() -> None:
    """Load domain parts into this module's globals (single shared namespace)."""
    import runpy
    from pathlib import Path

    parts_dir = Path(__file__).resolve().parent / "parts"
    g = globals()
    for part in sorted(parts_dir.glob("*.py")):
        data = runpy.run_path(str(part), init_globals=dict(g))
        for key, value in data.items():
            if key.startswith("__"):
                continue
            g[key] = value


_load_parts()
