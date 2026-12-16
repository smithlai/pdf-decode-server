"""解密後 PDF → Markdown（只取文字層：頁面順序、文字行、表格）。

只輸出頁面上「可見的文字」：不讀 metadata、註解、嵌入檔案、超連結 URL、圖片。
"""
from __future__ import annotations

import io
import re

import pdfplumber

from .errors import ApiError


_CID = re.compile(r"\(cid:\d+\)")


def strip_cid(text: str) -> tuple[str, int]:
    """移除字型缺少 ToUnicode 對照時 pdfminer 輸出的 (cid:N) 殘留，回傳 (清理後文字, 移除個數)。"""
    text, n = _CID.subn("", text)
    return re.sub(r"[ \t]{2,}", " ", text) if n else text, n


def _cell(v) -> str:
    s = strip_cid("" if v is None else str(v))[0]
    return re.sub(r"\s+", " ", s).replace("|", "\\|").replace("<!--", "&lt;!--").strip()


def _table_md(rows: list[list]) -> str:
    rows = [[_cell(c) for c in r] for r in rows if r and any(c not in (None, "") for c in r)]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
    lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(lines)


def _clean_text(text: str | None) -> str:
    if not text:
        return ""
    text = text.replace("<!--", "&lt;!--")  # 避免內容偽造頁碼標記
    out: list[str] = []
    for ln in (ln.rstrip() for ln in text.splitlines()):
        if ln or (out and out[-1]):
            out.append(ln)
    return "\n".join(out).strip()


def _text_between(page, y0: float, y1: float, cid: list[int]) -> str:
    x0, top, x1, bottom = page.bbox
    y0, y1 = max(y0, top), min(y1, bottom)
    if y1 - y0 < 1:
        return ""
    text, n = strip_cid(page.crop((x0, y0, x1, y1)).extract_text() or "")
    cid[0] += n
    return _clean_text(text)


def _page_blocks(page, cid: list[int]) -> tuple[list[str], int]:
    """文字與表格依垂直位置交錯，保留閱讀順序。"""
    tables = sorted(page.find_tables(), key=lambda t: t.bbox[1])
    blocks: list[str] = []
    cursor = page.bbox[1]
    for t in tables:
        if t.bbox[1] > cursor:
            txt = _text_between(page, cursor, t.bbox[1], cid)
            if txt:
                blocks.append(txt)
        md = _table_md(t.extract())
        if md:
            blocks.append(md)
        cursor = max(cursor, t.bbox[3])
    tail = _text_between(page, cursor, page.bbox[3], cid)
    if tail:
        blocks.append(tail)
    return blocks, len(tables)


def to_markdown(pdf_bytes: bytes, max_pages: int, max_chars: int) -> tuple[str, int, list[str]]:
    warnings: list[str] = []
    parts: list[str] = []
    try:
        pdf = pdfplumber.open(io.BytesIO(pdf_bytes))
    except Exception as exc:
        raise ApiError("pdf_parse_failed") from exc
    try:
        total = len(pdf.pages)
        if total > max_pages:
            raise ApiError("content_too_large")  # 超限：結構化錯誤，不截斷
        for idx, page in enumerate(pdf.pages, start=1):
            try:
                cid = [0]
                blocks, n_tables = _page_blocks(page, cid)
                if cid[0]:
                    warnings.append(f"unmapped_glyphs_removed:page={idx}:count={cid[0]}")
                if blocks:
                    parts.append("\n\n".join([f"<!-- page: {idx} -->"] + blocks))
                    if n_tables == 0:
                        warnings.append(f"tables_not_detected:page={idx}")  # 已保留原始文字行
                else:
                    warnings.append(f"page_empty:page={idx}")
            except ApiError:
                raise
            except Exception:
                warnings.append(f"page_failed:page={idx}")
            finally:
                page.flush_cache()
    finally:
        pdf.close()

    if not parts:
        # 沒有任何文字層（可能是掃描影像）：不假裝成功；本服務不做 OCR
        raise ApiError("markdown_conversion_failed")
    md = "\n\n".join(parts).strip()
    if len(md) > max_chars:
        raise ApiError("content_too_large")
    return md, total, warnings
