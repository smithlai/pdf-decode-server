"""密碼設定檔 = passwords/ 目錄下的檔案（唯讀掛載）。

- 檔名符合 `pw_<英數_->`：即一組密碼，檔名就是不透明的 password_profile_id。
- `pw_xx.off`：明確停用，絕不嘗試。
- 空檔、不可讀、過大、符號連結、非一般檔案、不符命名規則（隱藏檔除外）：不當作密碼，只計入異常數量。
- 每次請求都重新掃描目錄，新增或停用一組密碼不需改程式、不需重建映像（也不需重啟）。
- 對應關係（哪家銀行用哪組）由 Muse 累積，透過 preferred_password_profile_id 提示；NAS 不維護任何對應表。
"""
from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

_ON = re.compile(r"^pw_[A-Za-z0-9_-]{1,40}$")
_OFF = re.compile(r"^pw_[A-Za-z0-9_-]{1,40}\.off$")
MAX_SECRET_BYTES = 256


@dataclass
class Scan:
    usable: list[tuple[str, str]] = field(default_factory=list)  # (id, secret)，依檔名排序
    anomalies: int = 0


class PasswordStore:
    def __init__(self, directory: str):
        self._dir = Path(directory)

    def _read(self, path: Path) -> str | None:
        try:
            st = os.lstat(path)
            if not stat.S_ISREG(st.st_mode) or st.st_size == 0 or st.st_size > MAX_SECRET_BYTES:
                return None
            raw = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return None
        secret = raw[:-1] if raw.endswith("\n") else raw
        secret = secret[:-1] if secret.endswith("\r") else secret
        return secret or None

    def scan(self) -> Scan:
        out = Scan()
        try:
            names = sorted(os.listdir(self._dir))
        except OSError:
            return out
        for name in names:
            if name.startswith("."):
                continue
            if _OFF.match(name):
                continue  # 明確停用
            if not _ON.match(name):
                out.anomalies += 1
                continue
            secret = self._read(self._dir / name)
            if secret is None:
                out.anomalies += 1
                continue
            out.usable.append((name, secret))
        return out


def candidates(scan: Scan, preferred_id: str | None) -> Iterator[tuple[str, str]]:
    """preferred 先試；其餘依檔名順序。每組最多一次；密碼值相同者只在記憶體內去重、只試一次。"""
    ordered = list(scan.usable)
    if preferred_id:
        ordered.sort(key=lambda it: it[0] != preferred_id)  # 穩定排序：preferred 排最前
    tried: set[str] = set()
    for pid, secret in ordered:
        if secret in tried:
            continue
        tried.add(secret)
        yield pid, secret
