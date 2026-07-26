#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (C) 2026 tmwgsicp
# Licensed under the GNU Affero General Public License v3.0
# See LICENSE file in the project root for full license text.
# SPDX-License-Identifier: AGPL-3.0-only
"""Framework-neutral credential and login helpers adapted from upstream auth_manager."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from typing import Any, Iterable, Mapping
from urllib.parse import parse_qs, urlparse


@dataclass(slots=True)
class CredentialRecord:
    token: str = field(default="", repr=False)
    cookie: str = field(default="", repr=False)
    fakeid: str = ""
    nickname: str = ""
    expire_time: int = 0

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any] | None) -> "CredentialRecord":
        payload = payload or {}
        try:
            expire_time = int(payload.get("expire_time") or payload.get("expireTime") or 0)
        except (TypeError, ValueError):
            expire_time = 0
        return cls(
            token=str(payload.get("token") or ""),
            cookie=str(payload.get("cookie") or ""),
            fakeid=str(payload.get("fakeid") or ""),
            nickname=str(payload.get("nickname") or ""),
            expire_time=expire_time,
        )

    @property
    def configured(self) -> bool:
        return bool(self.token and self.cookie)

    def is_expired(self, now_ms: int | None = None) -> bool:
        current = int(time.time() * 1000) if now_ms is None else int(now_ms)
        return bool(self.expire_time and current > self.expire_time)


def parse_cookie_header(value: str) -> dict[str, str]:
    parsed = SimpleCookie()
    try:
        parsed.load(str(value or ""))
    except Exception:
        return {}
    return {key: morsel.value for key, morsel in parsed.items()}


def merge_cookie_headers(existing: str, set_cookie_values: Iterable[str]) -> str:
    cookies = parse_cookie_header(existing)
    for raw in set_cookie_values:
        parsed = SimpleCookie()
        try:
            parsed.load(str(raw or ""))
        except Exception:
            continue
        for key, morsel in parsed.items():
            cookies[key] = morsel.value
    return "; ".join(f"{key}={value}" for key, value in cookies.items())


def extract_login_token(redirect_url: str) -> str:
    parsed = urlparse(str(redirect_url or ""), scheme="https")
    return str(parse_qs(parsed.query).get("token", [""])[0])
