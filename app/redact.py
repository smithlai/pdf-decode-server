"""遮罩：身分證字號（格式＋檢查碼）、卡號（保留末四碼）、帳號、地址、電話、email、URL。

回傳各類遮罩次數，不回傳原值。
"""
from __future__ import annotations

import re
from typing import Iterable

CATEGORIES = ("national_id", "card_number", "address", "phone", "email", "account", "other")

_URL = re.compile(r"(?:https?://|www\.)[^\s<>\"')\]]+", re.IGNORECASE)
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
_ACCOUNT = re.compile(r"((?:帳號|帳戶號碼|帳戶)[\s:：]*)(?:\d[ -]?){7,18}\d")
# 中華民國身分證／居留證：英文字母 + 1/2（國民）或 8/9（新式居留證）+ 8 碼數字，並通過檢查碼。
# 不要求前後是字元邊界：黏在條碼等字串裡的真實身分證字號同樣會被遮罩。
_ID = re.compile(r"[A-Z][1289]\d{8}")
_CARD = re.compile(r"(?<![\d*])\d(?:[ -]?\d){12,18}(?![\d*])")
_MOBILE = re.compile(r"(?<!\d)09\d{2}[- ]?\d{3}[- ]?\d{3}(?!\d)")
_LANDLINE = re.compile(r"(?<!\d)\(?0[2-8]\)?[- ]\d{3,4}[- ]?\d{4}(?!\d)")
_ADDRESS = re.compile(
    r"[一-鿿]{2,3}[縣市][^\n]{0,15}?[鄉鎮市區][^\n]{0,20}?(?:路|街|大道|段)[^\n]{0,20}?\d+\s*號"
    r"(?:之\d+)?(?:\s*\d+\s*[樓Ff])?(?:之\d+)?(?:\s*[A-Za-z]?\d*\s*室)?"
)

_LETTER = dict(zip("ABCDEFGHJKLMNPQRSTUVXYWZIO",
                   [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35]))


def _valid_id(s: str) -> bool:
    n = _LETTER[s[0]]
    total = n // 10 + (n % 10) * 9 + sum(int(d) * w for d, w in zip(s[1:9], range(8, 0, -1))) + int(s[9])
    return total % 10 == 0


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _is_card(raw: str) -> bool:
    digits = re.sub(r"\D", "", raw)
    grouped = re.fullmatch(r"\d{4}([ -])\d{4}\1\d{4}\1\d{3,4}", raw) is not None
    return 13 <= len(digits) <= 19 and (_luhn(digits) or grouped)


def redact_with_counts(text: str, literals: Iterable[str] = ()) -> tuple[str, dict[str, int]]:
    counts = dict.fromkeys(CATEGORIES, 0)

    def apply(rx: re.Pattern, repl, key: str, s: str) -> str:
        s, n = rx.subn(repl, s)
        counts[key] += n
        return s

    def mask_id(m: re.Match) -> str:
        if _valid_id(m.group(0)):
            counts["national_id"] += 1
            return "[ID已遮罩]"
        return m.group(0)

    def mask_card(m: re.Match) -> str:
        raw = m.group(0)
        if _is_card(raw):
            counts["card_number"] += 1
            return "****-****-****-" + re.sub(r"\D", "", raw)[-4:]
        return raw

    text = apply(_URL, "[連結已移除]", "other", text)
    text = apply(_EMAIL, "[email已遮罩]", "email", text)
    text = apply(_ACCOUNT, lambda m: m.group(1) + "[帳號已遮罩]", "account", text)
    text = _ID.sub(mask_id, text)
    text = _CARD.sub(mask_card, text)
    text = apply(_MOBILE, "[電話已遮罩]", "phone", text)
    text = apply(_LANDLINE, "[電話已遮罩]", "phone", text)
    text = apply(_ADDRESS, "[地址已遮罩]", "address", text)
    for lit in literals:  # 最後防線：密碼本身若出現在文字中
        if lit:
            text = text.replace(lit, "[已遮罩]")
    return text, counts


def redact(text: str, literals: Iterable[str] = ()) -> str:
    return redact_with_counts(text, literals)[0]


def has_residual(text: str) -> bool:
    """遮罩後二次掃描：仍有合法身分證字號或完整卡號就視為遮罩失敗（呼叫端須 fail-closed）。"""
    if any(_valid_id(m.group(0)) for m in _ID.finditer(text)):
        return True
    return any(_is_card(m.group(0)) for m in _CARD.finditer(text))
