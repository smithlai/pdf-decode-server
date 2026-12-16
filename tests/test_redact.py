from app.redact import redact, redact_with_counts


def test_card_masked_keep_last4():
    assert redact("卡號 4111 1111 1111 1111 消費") == "卡號 ****-****-****-1111 消費"
    assert redact("4111111111111111") == "****-****-****-1111"


def test_dates_and_amounts_not_masked():
    s = "20261129 20261213 1,234,567 115/10/18"
    assert redact(s) == s


def test_id_phone_address_email_account_and_counts():
    text = "A123456789 0912-345-678 02-2345-6789 台北市信義區松仁路100號5樓 a.b@example.com 繳款帳號 1234-5678-9012-3456"
    out, c = redact_with_counts(text)
    for raw in ("A123456789", "0912-345-678", "02-2345-6789", "松仁路", "5樓", "a.b@example.com", "1234-5678"):
        assert raw not in out
    assert c == {"national_id": 1, "card_number": 0, "address": 1, "phone": 2, "email": 1, "account": 1, "other": 0}


def test_literal_scrub():
    assert "SECRETPW" not in redact("x SECRETPW y", ["SECRETPW"])


def test_url_removed_counts_other_and_residual_scan():
    from app.redact import has_residual

    out, c = redact_with_counts("看 https://a.example/x?t=1 與 www.b.example/y")
    assert "example" not in out and c["other"] == 2
    assert has_residual("ID A123456789") and has_residual("卡 4111111111111111")
    assert not has_residual("****-****-****-1111 [ID已遮罩] 115/10/18 3,000")


def test_id_needs_valid_checksum_and_can_be_embedded():
    from app.redact import has_residual

    out, c = redact_with_counts("條碼 11501ZG6A123456789K 與 xA123456789y 與 A123456788")
    assert "A123456789" not in out and c["national_id"] == 2
    assert "A123456788" in out  # 檢查碼不合法，不是身分證
    assert not has_residual(out)
    assert has_residual("xA123456789y") and not has_residual("A123456788 115/10/18 NT$1,234 20261129")


def test_strip_cid():
    from app.convert import strip_cid

    assert strip_cid("範例(cid:12)商家 (cid:3)(cid:4) 3,000") == ("範例商家 3,000", 3)
    assert strip_cid("沒有亂碼") == ("沒有亂碼", 0)
