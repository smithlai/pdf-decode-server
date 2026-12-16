"""設定：全部來自環境變數／檔案，不寫死任何機密。"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

MIN_API_KEY_LEN = 32


class ConfigError(RuntimeError):
    pass


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:  # 不回顯值
        raise ConfigError(f"{name} 必須是整數") from exc


def _read_secret_file(path: str) -> str:
    return Path(path).read_text(encoding="utf-8").strip("\r\n ")


@dataclass(frozen=True)
class Settings:
    api_key: str
    passwords_dir: str = "/run/passwords"
    max_upload_bytes: int = 5 * 1024 * 1024
    max_pages: int = 40
    max_markdown_chars: int = 400_000
    request_timeout_s: int = 60
    busy_wait_s: int = 30
    auth_fail_limit: int = 5
    auth_fail_window_s: int = 60
    version: str = "1.0.0"

    @classmethod
    def from_env(cls) -> "Settings":
        key_file = os.environ.get("API_KEY_FILE", "/run/secrets/api_key")
        key = os.environ.get("API_KEY", "")
        if not key and key_file and Path(key_file).is_file():
            key = _read_secret_file(key_file)
        if len(key) < MIN_API_KEY_LEN:
            raise ConfigError(
                f"API key 缺少或太短（至少 {MIN_API_KEY_LEN} 字元）；"
                "請設定 API_KEY_FILE（建議）或 API_KEY"
            )
        return cls(
            api_key=key,
            passwords_dir=os.environ.get("PASSWORDS_DIR", "/run/passwords"),
            max_upload_bytes=_int("MAX_UPLOAD_BYTES", 5 * 1024 * 1024),
            max_pages=_int("MAX_PAGES", 40),
            max_markdown_chars=_int("MAX_MARKDOWN_CHARS", 400_000),
            request_timeout_s=_int("REQUEST_TIMEOUT_S", 60),
            busy_wait_s=_int("BUSY_WAIT_S", 30),
            auth_fail_limit=_int("AUTH_FAIL_LIMIT", 5),
            auth_fail_window_s=_int("AUTH_FAIL_WINDOW_S", 60),
        )
