"""稽核 log：只允許白名單欄位，其餘一律丟棄。"""
from __future__ import annotations

import json
import logging
import sys
import time

AUDIT_LOGGER = "pdfdecode.audit"
_ALLOWED = {"event", "bank", "statement_month", "file_sha256", "result", "duration_ms", "attempts"}


def setup_logging() -> None:
    root = logging.getLogger()
    root.setLevel(logging.WARNING)
    audit = logging.getLogger(AUDIT_LOGGER)
    audit.setLevel(logging.INFO)
    audit.propagate = False
    if not audit.handlers:
        h = logging.StreamHandler(sys.stdout)
        h.setFormatter(logging.Formatter("%(message)s"))
        audit.addHandler(h)


def audit(**fields) -> None:
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    rec.update({k: v for k, v in fields.items() if k in _ALLOWED})
    logging.getLogger(AUDIT_LOGGER).info(json.dumps(rec, ensure_ascii=False))
