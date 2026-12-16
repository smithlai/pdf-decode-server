"""產生合成加密帳單 PDF（全部是假資料，供測試與 README 的 curl 範例使用）。"""
from __future__ import annotations

import io

import pikepdf
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

FAKE_ID = "A123456789"  # 合成字號（非真實）
FAKE_CARD = "4111 1111 1111 1111"  # 公開測試卡號（Luhn 合法）
FAKE_PHONE = "0912-345-678"
FAKE_ADDRESS = "台北市信義區松仁路100號5樓"
FAKE_EMAIL = "test.user@example.com"
FAKE_ACCOUNT = "1234567890123456"
MERCHANT = "範例商家測試店"
ALIPAY_LINE = "支付寶 淘寶網購物"

LINES = [
    "合成銀行信用卡電子帳單",
    f"持卡人身分證字號 {FAKE_ID}",
    f"信用卡號 {FAKE_CARD}",
    f"聯絡電話 {FAKE_PHONE}",
    f"帳單地址 {FAKE_ADDRESS}",
    f"電子郵件 {FAKE_EMAIL}",
    f"繳款帳號 {FAKE_ACCOUNT}",
    "結帳日 115/11/29  繳款截止日 115/12/13",
    "本期應繳總額 400  最低應繳 400",
    "消費日 入帳日 消費明細 金額",
    f"115/10/18 115/10/20 {MERCHANT} 3,000",
    f"115/10/22 115/10/24 {ALIPAY_LINE} 1,280",
    "115/10/25 115/10/26 退款沖正 -500",
]


_FONT_CANDIDATES = [
    ("C:/Windows/Fonts/kaiu.ttf", None),
    ("C:/Windows/Fonts/msjh.ttc", 0),
    ("C:/Windows/Fonts/mingliu.ttc", 0),
    ("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc", 0),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 0),
]


def _register_font() -> str:
    """嵌入 TrueType 字型（含 ToUnicode），與多數銀行 PDF 相同。"""
    import os

    for path, idx in _FONT_CANDIDATES:
        if os.path.exists(path):
            pdfmetrics.registerFont(
                TTFont("CJK", path, subfontIndex=idx) if idx is not None else TTFont("CJK", path)
            )
            return "CJK"
    raise RuntimeError("找不到可嵌入的中文字型，請在 _FONT_CANDIDATES 加入本機字型路徑")


def build_plain_pdf(lines: list[str] | None = None) -> bytes:
    font = _register_font()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont(font, 11)
    y = 800
    for ln in lines or LINES:
        c.drawString(50, y, ln)
        y -= 20
    c.showPage()
    c.save()
    return buf.getvalue()


TABLE_ROWS = [
    ["消費日", "入帳日", "消費明細", "金額"],
    ["115/10/18", "115/10/20", MERCHANT, "3,000"],
    ["115/10/22", "115/10/24", ALIPAY_LINE, "1,280"],
]


def build_table_pdf() -> bytes:
    """標題文字 → 有框線表格 → 結尾文字，用來驗證閱讀順序與欄列關係。"""
    font = _register_font()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont(font, 12)
    c.drawString(50, 800, "TOP-HEADING 消費明細")
    xs = [50, 130, 210, 400, 480]
    ys = [770 - 25 * i for i in range(len(TABLE_ROWS) + 1)]
    c.grid(xs, ys)
    for r, row in enumerate(TABLE_ROWS):
        for col, val in enumerate(row):
            c.drawString(xs[col] + 4, ys[r] - 17, val)
    c.drawString(50, ys[-1] - 40, "BOTTOM-NOTE 本期應繳總額 400")
    c.showPage()
    c.save()
    return buf.getvalue()


HOSTILE_SECRETS = ["SECRET-META-TITLE", "SECRET-META-AUTHOR", "link.example", "SECRET-LINK", "SECRET-NOTE",
                   "visible.example", "SECRETTOKEN", "data:image", "!["]


def build_hostile_pdf() -> bytes:
    """帶 metadata、超連結註解、文字註解、圖片、可見 URL 的 PDF，用來驗證它們不會進入 Markdown。"""
    import pikepdf
    from PIL import Image
    from reportlab.lib.utils import ImageReader

    font = _register_font()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle("SECRET-META-TITLE")
    c.setAuthor("SECRET-META-AUTHOR")
    c.setFont(font, 12)
    c.drawString(50, 800, "交易明細 範例商家測試店 3,000")
    c.drawString(50, 770, "點此查看帳單")
    c.linkURL("https://link.example/SECRET-LINK", (50, 765, 150, 785))
    c.drawString(50, 740, "請至 https://visible.example/pay?token=SECRETTOKEN 繳費")
    c.drawImage(ImageReader(Image.new("RGB", (60, 60), "red")), 50, 600, 60, 60)
    c.showPage()
    c.save()
    out = io.BytesIO()
    with pikepdf.open(io.BytesIO(buf.getvalue())) as pdf:
        annot = pdf.make_indirect(pikepdf.Dictionary(
            Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Text, Rect=[300, 700, 320, 720],
            Contents=pikepdf.String("SECRET-NOTE")))
        pdf.pages[0].Annots = pikepdf.Array(list(pdf.pages[0].get("/Annots", [])) + [annot])
        pdf.save(out)
    return out.getvalue()


BARCODE_LINES = [
    "繳款條碼 11501ZG6A123456789K",   # 合法身分證字號黏在條碼字串裡 → 要遮罩
    "超商條碼 1150131ZG6 A123456788",   # A123456788 檢查碼不合法 → 不是身分證，不動
]


def build_owner_only_pdf() -> bytes:
    """沒有開啟密碼，只有權限限制（user 密碼為空）。"""
    out = io.BytesIO()
    with pikepdf.open(io.BytesIO(build_plain_pdf())) as p:
        p.save(out, encryption=pikepdf.Encryption(user="", owner="owner-only-secret", R=6))
    return out.getvalue()


def build_many_pages_pdf(n: int) -> bytes:
    font = _register_font()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont(font, 12)
    for i in range(n):
        c.drawString(50, 800, f"第{i + 1}頁 範例")
        c.showPage()
    c.save()
    return buf.getvalue()


def build_scanned_pdf() -> bytes:
    """只有影像、沒有文字層（模擬掃描檔）。"""
    from PIL import Image
    from reportlab.lib.utils import ImageReader

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawImage(ImageReader(Image.new("RGB", (200, 100), "white")), 50, 600, 200, 100)
    c.showPage()
    c.save()
    return buf.getvalue()


def encrypt(pdf: bytes, password: str) -> bytes:
    out = io.BytesIO()
    with pikepdf.open(io.BytesIO(pdf)) as p:
        p.save(out, encryption=pikepdf.Encryption(user=password, owner=password + "-owner", R=6))
    return out.getvalue()


def build_encrypted_pdf(password: str, lines: list[str] | None = None) -> bytes:
    return encrypt(build_plain_pdf(lines), password)


if __name__ == "__main__":  # python -m tests.synthetic <password> <output.pdf>
    import sys

    pw, dest = sys.argv[1], sys.argv[2]
    with open(dest, "wb") as f:
        f.write(build_encrypted_pdf(pw))
    print(f"已產生合成加密 PDF：{dest}")
