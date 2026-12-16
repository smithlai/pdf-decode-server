"""記憶體內解密：bytes → 解密後 bytes。不落地。

結果語意（Muse 只需看 password_profile_id 與 error）：
- 成功且 password_profile_id 有值：該組密碼解開
- 成功且 password_profile_id 為 null：PDF 不需要開啟密碼
- 失敗（error 有值）：全部密碼都失敗（wrong_password，包含 NAS 沒有任何可用密碼檔）、
  PDF 損毀（pdf_parse_failed）或其他
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Iterable

import pikepdf

from .errors import ApiError


@dataclass
class Decrypted:
    data: bytes
    profile_id: str | None
    password: str | None


def _resave(pdf: pikepdf.Pdf) -> bytes:
    buf = io.BytesIO()
    pdf.save(buf)  # 不帶 encryption → 輸出為未加密副本（僅在記憶體）
    return buf.getvalue()


def decrypt_pdf(data: bytes, candidates: Iterable[tuple[str, str]]) -> Decrypted:
    # 先以空密碼嘗試：不需要開啟密碼者直接通過
    try:
        with pikepdf.open(io.BytesIO(data)) as pdf:
            return Decrypted(_resave(pdf), None, None)
    except pikepdf.PasswordError:
        pass
    except pikepdf.PdfError as exc:
        raise ApiError("pdf_parse_failed") from exc

    for profile_id, secret in candidates:
        try:
            with pikepdf.open(io.BytesIO(data), password=secret) as pdf:
                return Decrypted(_resave(pdf), profile_id, secret)
        except pikepdf.PasswordError:
            continue
        except pikepdf.PdfError as exc:
            raise ApiError("pdf_parse_failed") from exc
    raise ApiError("wrong_password")
