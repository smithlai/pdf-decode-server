import logging
import os
import tempfile

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

API_KEY = "test-api-key-" + "k" * 40
PW_A = "Zq9-synthetic-AAAA"      # pw_01（台新）
PW_B = "Zq9-synthetic-BBBB"      # pw_02（台新，第二組規則）
PW_C = "Zq9-synthetic-CCCC"      # pw_03（國泰）
PW_OFF = "Zq9-synthetic-OFF"     # pw_04.off（停用）
PW_NOT_A_PROFILE = "Zq9-synthetic-IGNORED"   # 檔名不符規則，不得當作密碼
PW_WRONG = "Zq9-synthetic-WRONG"

FILES = {
    "pw_01": PW_A, "pw_02": PW_B, "pw_03": PW_C,
    "pw_04.off": PW_OFF,
    "pw_05": PW_A,                      # 與 pw_01 同值
    "pw_06": "",                        # 空檔 → 異常
    "notes.txt": PW_NOT_A_PROFILE,      # 不符命名規則 → 異常
}


@pytest.fixture
def env(tmp_path, monkeypatch):
    """隔離的暫存目錄與 passwords 目錄；tempfile 指向 tmp 以驗證清理。"""
    work = tmp_path / "tmp"
    work.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(work))
    pwd = tmp_path / "passwords"
    pwd.mkdir()
    for name, pw in FILES.items():
        (pwd / name).write_text(pw + ("\n" if pw else ""))
    anomalies = 2
    try:  # 符號連結：不得當作密碼（Windows 可能無權限建立）
        os.symlink(pwd / "pw_01", pwd / "pw_07")
        anomalies += 1
    except (OSError, NotImplementedError):
        pass
    return {"work": work, "pwd": pwd, "anomalies": anomalies}


@pytest.fixture
def make_client(env):
    def _make(**overrides):
        return TestClient(create_app(Settings(api_key=API_KEY, passwords_dir=str(env["pwd"]), **overrides)))

    return _make


@pytest.fixture
def client(make_client):
    return make_client()


@pytest.fixture
def auth():
    return {"Authorization": f"Bearer {API_KEY}"}


@pytest.fixture
def audit_lines():
    """收集稽核 log 輸出。"""
    records: list[str] = []

    class H(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    h = H()
    lg = logging.getLogger("pdfdecode.audit")
    lg.addHandler(h)
    yield records
    lg.removeHandler(h)
