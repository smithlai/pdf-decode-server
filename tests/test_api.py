import os

from app import decrypt as decrypt_mod
from app import main as main_mod

from .conftest import API_KEY, PW_A, PW_B, PW_C, PW_NOT_A_PROFILE, PW_OFF, PW_WRONG
from .synthetic import (ALIPAY_LINE, FAKE_ACCOUNT, FAKE_ADDRESS, FAKE_CARD, FAKE_EMAIL, FAKE_ID, FAKE_PHONE,
                        HOSTILE_SECRETS, MERCHANT, BARCODE_LINES, build_owner_only_pdf, build_encrypted_pdf, build_hostile_pdf, build_many_pages_pdf,
                        build_plain_pdf, build_scanned_pdf, build_table_pdf, encrypt)

URL = "/v1/statements/extract"


def post(client, auth, pdf, **form):
    data = {"bank": "taishin", "statement_month": "2026-11", "source_message_id": "msg-1", **form}
    return client.post(URL, headers=auth, files={"file": ("a.pdf", pdf, "application/pdf")}, data=data)


def spy_passwords(monkeypatch):
    calls = []
    real = decrypt_mod.pikepdf.open

    def spy(f, password=None, **kw):
        if password is not None:
            calls.append(password)
        return real(f, password=password, **kw) if password is not None else real(f, **kw)

    monkeypatch.setattr(decrypt_mod.pikepdf, "open", spy)
    return calls


# ---- 授權（含 /health） ----
def test_health_requires_auth(client, auth):
    for headers in ({}, {"Authorization": "Bearer nope"}):
        r = client.get("/health", headers=headers)
        assert r.status_code == 401 and "version" not in r.text and "enabled" not in r.text
    r = client.get("/health", headers=auth)
    assert r.status_code == 200


def test_health_counts_only(client, auth, env):
    j = client.get("/health", headers=auth).json()
    assert j == {"status": "ok", "version": "1.0.0", "enabled_password_profiles": 4,
                 "password_file_anomalies": env["anomalies"]}
    for s in (PW_A, PW_B, "pw_01", "notes"):
        assert s not in str(j)


def test_missing_and_wrong_key_unauthorized(client):
    pdf = build_encrypted_pdf(PW_A)
    assert post(client, {}, pdf).status_code == 401
    r = post(client, {"Authorization": "Bearer nope"}, pdf)
    assert r.status_code == 401 and r.json()["error"] == "unauthorized"


def test_auth_failures_rate_limited(make_client, auth):
    c = make_client(auth_fail_limit=3)
    for _ in range(3):
        assert c.post(URL, headers={"Authorization": "Bearer x"}).status_code == 401
    assert c.post(URL, headers=auth).status_code == 429


def test_openapi_not_served(client):
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/docs").status_code == 404


# ---- 解密、遮罩、轉換 ----
def test_decrypt_markdown_redacted_and_counts(client, auth):
    r = post(client, auth, build_encrypted_pdf(PW_A))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["error"] is None and j["password_profile_id"] == "pw_01"
    assert len(j["file_sha256"]) == 64 and j["source_message_id"] == "msg-1"
    md = j["markdown"]
    assert MERCHANT in md and ALIPAY_LINE in md and "3,000" in md and "-500" in md
    for raw in (FAKE_ID, FAKE_PHONE, FAKE_ADDRESS, FAKE_CARD, FAKE_EMAIL, FAKE_ACCOUNT, "5樓"):
        assert raw not in md
    assert "****-****-****-1111" in md
    assert j["redactions"] == {"national_id": 1, "card_number": 1, "address": 1, "phone": 1, "email": 1,
                               "account": 1, "other": 0}
    assert PW_A not in r.text


def test_page_markers_and_table_order(client, auth):
    j = post(client, auth, build_table_pdf()).json()
    md = j["markdown"]
    assert md.startswith("<!-- page: 1 -->")
    assert md.index("TOP-HEADING") < md.index("| 消費日") < md.index("BOTTOM-NOTE")
    row = next(ln for ln in md.splitlines() if MERCHANT in ln)
    assert row.startswith("|") and "115/10/18" in row and "3,000" in row
    assert not any(w.startswith("tables_not_detected") for w in j["warnings"])


def test_text_only_pdf_warns_with_page(client, auth):
    j = post(client, auth, build_plain_pdf()).json()
    assert "tables_not_detected:page=1" in j["warnings"]
    assert j["error"] is None and j["password_profile_id"] is None  # error 為 null 且 id 為 null = 不需要密碼


def test_metadata_links_annotations_images_urls_excluded(client, auth):
    j = post(client, auth, encrypt(build_hostile_pdf(), PW_A)).json()
    assert j["error"] is None, j
    md = j["markdown"]
    assert "點此查看帳單" in md and MERCHANT in md  # 連結文字保留
    for s in HOSTILE_SECRETS:
        assert s not in md
    assert j["redactions"]["other"] >= 1  # 可見 URL 已移除


def test_scanned_pdf_is_conversion_failure(client, auth):
    r = post(client, auth, build_scanned_pdf())
    assert r.status_code == 422 and r.json()["error"] == "markdown_conversion_failed"


def test_page_and_markdown_limits_return_structured_error(make_client, auth):
    r = post(make_client(max_pages=3), auth, build_many_pages_pdf(5))
    assert r.status_code == 413 and r.json()["error"] == "content_too_large"
    r = post(make_client(max_markdown_chars=50), auth, build_plain_pdf())
    assert r.status_code == 413 and r.json()["error"] == "content_too_large"


def test_redaction_second_pass_fails_closed(client, auth, monkeypatch):
    monkeypatch.setattr(main_mod, "redact_with_counts", lambda text, literals=(): (text, {}))  # 模擬遮罩漏掉
    r = post(client, auth, build_encrypted_pdf(PW_A))
    assert r.status_code == 422 and r.json()["error"] == "redaction_failed"
    assert "markdown" not in r.text and FAKE_ID not in r.text and "4111" not in r.text


def test_wrong_password(client, auth):
    r = post(client, auth, build_encrypted_pdf(PW_WRONG))
    assert r.status_code == 422 and r.json()["error"] == "wrong_password"
    for s in (PW_WRONG, PW_A, PW_B, PW_C):
        assert s not in r.text
    assert r.json() == {"error": "wrong_password"}  # 只有代碼，不含 id／label／次數


def test_file_too_large(make_client, auth):
    c = make_client(max_upload_bytes=1000)
    r = post(c, auth, build_encrypted_pdf(PW_A) + b"0" * 200_000)
    assert r.status_code == 413 and r.json()["error"] == "file_too_large"


def test_unsupported_and_broken(client, auth):
    assert post(client, auth, b"not a pdf at all").json()["error"] == "unsupported_file"
    assert post(client, auth, b"%PDF-1.7\n" + b"garbage" * 50).json()["error"] == "pdf_parse_failed"


def test_bad_bank_rejected(client, auth):
    assert post(client, auth, build_plain_pdf(), bank="notabank").status_code == 400


def test_no_password_needed_and_owner_only(client, auth):
    a = post(client, auth, build_plain_pdf()).json()
    b = post(client, auth, build_owner_only_pdf()).json()
    assert a["error"] is None and a["password_profile_id"] is None
    assert b["error"] is None and b["password_profile_id"] is None and MERCHANT in b["markdown"]  # 只有權限限制 = 不需要密碼


def test_no_password_files_is_wrong_password(make_client, auth, env, tmp_path):
    empty = tmp_path / "empty_passwords"
    empty.mkdir()
    from app.config import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient

    c = TestClient(create_app(Settings(api_key=API_KEY, passwords_dir=str(empty))))
    r = post(c, auth, build_encrypted_pdf(PW_A))
    assert r.status_code == 422 and r.json()["error"] == "wrong_password"
    assert post(c, auth, build_plain_pdf()).json()["error"] is None  # 不需要密碼的 PDF 不受影響


def test_broken_pdf_is_parse_failed_not_wrong_password(client, auth):
    assert post(client, auth, b"%PDF-1.7\n" + b"garbage" * 50).json()["error"] == "pdf_parse_failed"


def test_id_embedded_in_barcode_masked_but_non_id_untouched(client, auth):
    j = post(client, auth, build_plain_pdf(["結帳日 115/11/29"] + BARCODE_LINES + ["本期應繳總額 400"])).json()
    assert j["error"] is None, j
    md = j["markdown"]
    assert "A123456789" not in md and "11501ZG6" in md and j["redactions"]["national_id"] == 1
    assert "A123456788" in md and "1150131ZG6" in md  # 檢查碼不合法 → 不是身分證，不誤傷
    assert "115/11/29" in md and "400" in md


# ---- 多密碼（密碼檔掃描＋preferred） ----
def test_second_profile_correct_without_preferred(client, auth):
    assert post(client, auth, build_encrypted_pdf(PW_B)).json()["password_profile_id"] == "pw_02"


def test_two_pdfs_same_bank_each_own_profile(client, auth):
    a = post(client, auth, build_encrypted_pdf(PW_A)).json()
    b = post(client, auth, build_encrypted_pdf(PW_B)).json()
    assert (a["password_profile_id"], b["password_profile_id"]) == ("pw_01", "pw_02")


def test_preferred_is_tried_first(client, auth, monkeypatch):
    calls = spy_passwords(monkeypatch)
    j = post(client, auth, build_encrypted_pdf(PW_C), preferred_password_profile_id="pw_03").json()
    assert j["password_profile_id"] == "pw_03" and calls == [PW_C]


def test_wrong_preferred_falls_back(client, auth):
    j = post(client, auth, build_encrypted_pdf(PW_B), preferred_password_profile_id="pw_01").json()
    assert j["error"] is None and j["password_profile_id"] == "pw_02"  # 回傳實際成功的 id，Muse 據此更新對應


def test_nonexistent_or_garbage_preferred_falls_back(client, auth):
    for pref in ("pw_99", "../../etc/passwd", "x" * 500):
        j = post(client, auth, build_encrypted_pdf(PW_C), preferred_password_profile_id=pref).json()
        assert j["error"] is None and j["password_profile_id"] == "pw_03"


def test_disabled_preferred_not_tried(client, auth, monkeypatch):
    calls = spy_passwords(monkeypatch)
    r = post(client, auth, build_encrypted_pdf(PW_OFF), preferred_password_profile_id="pw_04")
    assert r.json()["error"] == "wrong_password"
    assert PW_OFF not in calls


def test_unknown_bank_tries_all_enabled(client, auth, monkeypatch):
    calls = spy_passwords(monkeypatch)
    r = post(client, auth, build_encrypted_pdf(PW_WRONG), bank="unknown")
    assert r.json()["error"] == "wrong_password"
    assert set(calls) == {PW_A, PW_B, PW_C}


def test_duplicate_password_tried_once(client, auth, monkeypatch):
    calls = spy_passwords(monkeypatch)
    post(client, auth, build_encrypted_pdf(PW_WRONG))
    assert calls.count(PW_A) == 1 and len(calls) == len(set(calls))


def test_non_profile_files_never_used_as_password(client, auth):
    r = post(client, auth, build_encrypted_pdf(PW_NOT_A_PROFILE))  # notes.txt 內容不是密碼
    assert r.json()["error"] == "wrong_password"


def test_no_attempt_cap_below_enabled_count(make_client, auth, env):
    for i in range(1, 13):
        (env["pwd"] / f"pw_x{i:02d}").write_text(f"pw-number-{i}")
    j = post(make_client(), auth, build_encrypted_pdf("pw-number-12")).json()
    assert j["error"] is None and j["password_profile_id"] == "pw_x12"


def test_response_has_id_only(client, auth):
    r = post(client, auth, build_encrypted_pdf(PW_A))
    assert "label" not in r.text and PW_A not in r.text and r.json()["password_profile_id"] == "pw_01"


def test_new_secret_file_works_without_restart_or_profiles_json(client, auth, env):
    pdf = encrypt(build_plain_pdf(), "brand-new-pw")
    assert post(client, auth, pdf).json()["error"] == "wrong_password"
    (env["pwd"] / "pw_09").write_text("brand-new-pw\n")
    assert post(client, auth, pdf).json()["password_profile_id"] == "pw_09"
    os.rename(env["pwd"] / "pw_09", env["pwd"] / "pw_09.off")  # 停用：改檔名即可
    assert post(client, auth, pdf).json()["error"] == "wrong_password"


# ---- 清理與 log ----
def test_temp_dir_clean(client, auth, env):
    post(client, auth, build_encrypted_pdf(PW_A))
    post(client, auth, build_encrypted_pdf(PW_WRONG))
    post(client, auth, build_scanned_pdf())
    assert [f for _, _, fs in os.walk(env["work"]) for f in fs] == []


def test_log_has_no_sensitive_data(client, auth, audit_lines, capfd):
    post(client, auth, build_encrypted_pdf(PW_A), preferred_password_profile_id="pw_02")
    post(client, auth, build_encrypted_pdf(PW_WRONG))
    client.post(URL, headers={"Authorization": "Bearer bad"})
    out = "\n".join(audit_lines) + capfd.readouterr().out
    assert audit_lines
    for secret in (PW_A, PW_B, PW_C, PW_WRONG, API_KEY, FAKE_ID, FAKE_CARD, "4111", FAKE_PHONE, FAKE_EMAIL,
                   FAKE_ACCOUNT, MERCHANT, ALIPAY_LINE, "3,000", "pw_01", "pw_02"):
        assert secret not in out
    assert "file_sha256" in out and "wrong_password" in out
