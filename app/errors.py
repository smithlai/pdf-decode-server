"""結構化錯誤：回應只有一個固定的代碼字串（例如 "wrong_password"），不含任何動態內容，
因此不可能夾帶密碼、PDF 內容或個資。HTTP 狀態碼由代碼決定。"""
from __future__ import annotations

from dataclasses import dataclass

_STATUS = {
    "unauthorized": 401,
    "rate_limited": 429,
    "file_too_large": 413,
    "content_too_large": 413,
    "unsupported_file": 415,
    "bad_request": 400,
    "wrong_password": 422,
    "pdf_parse_failed": 422,
    "markdown_conversion_failed": 422,
    "redaction_failed": 422,
    "busy": 503,
    "timeout": 504,
    "internal_error": 500,
}
CODES = tuple(_STATUS)


@dataclass
class ApiError(Exception):
    code: str

    @property
    def status(self) -> int:
        return _STATUS[self.code]

    def body(self) -> dict:
        return {"error": self.code}
