from __future__ import annotations

import asyncio
import hashlib
import re
import time
from typing import Annotated

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import __version__
from .config import Settings
from .convert import to_markdown
from .decrypt import decrypt_pdf
from .errors import ApiError
from .logging_setup import audit, setup_logging
from .middleware import FailureLimiter, Gate
from .models import ErrorResponse, ExtractResponse, HealthResponse
from .profiles import PasswordStore, candidates
from .redact import has_residual, redact_with_counts

BANKS = {"cathay", "taishin", "fubon", "sinopac", "ctbc", "esun", "unknown"}
_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_PROFILE_ID = re.compile(r"^pw_[A-Za-z0-9_-]{1,40}$")
_ERR = {"model": ErrorResponse}
_ERRORS = {
    400: _ERR, 401: _ERR, 413: _ERR, 415: _ERR, 422: _ERR, 429: _ERR, 500: _ERR, 503: _ERR, 504: _ERR,
}


def _clip(v: str | None, n: int = 200) -> str | None:
    return v[:n] if v else v


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    setup_logging()
    store = PasswordStore(settings.passwords_dir)
    sem = asyncio.Semaphore(1)  # 2GB RAM：一次只處理一份

    app = FastAPI(
        title="PDF Decode (private)",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,  # 執行期不公開；靜態文件見 docs/openapi.json
    )

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return JSONResponse(exc.body(), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, __: RequestValidationError):
        e = ApiError("bad_request")  # 不回顯輸入值
        return JSONResponse(e.body(), status_code=e.status)

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        audit(event="extract", result="internal_error:" + type(exc).__name__)
        e = ApiError("internal_error")
        return JSONResponse(e.body(), status_code=e.status)

    @app.get("/health", response_model=HealthResponse)
    async def health():
        scan = store.scan()
        return HealthResponse(
            version=__version__,
            enabled_password_profiles=len(scan.usable),
            password_file_anomalies=scan.anomalies,
        )

    def _process(data: bytes, bank, month, preferred, source_id, sha) -> ExtractResponse:
        scan = store.scan()  # 每次重新掃描：新增／停用密碼檔不需重啟
        dec = decrypt_pdf(data, candidates(scan, preferred))
        md, pages, warnings = to_markdown(dec.data, settings.max_pages, settings.max_markdown_chars)
        md, redactions = redact_with_counts(md, [dec.password] if dec.password else [])
        if has_residual(md):  # 二次掃描：fail-closed，不回傳任何內容
            raise ApiError("redaction_failed")
        return ExtractResponse(
            bank=bank,
            statement_month=month,
            source_message_id=source_id,
            file_sha256=sha,
            password_profile_id=dec.profile_id,
            page_count=pages,
            markdown=md,
            redactions=redactions,
            warnings=warnings,
        )

    @app.post(
        "/v1/statements/extract",
        response_model=ExtractResponse,
        responses=_ERRORS,
        summary="解密加密帳單 PDF 並回傳已遮罩的 Markdown",
    )
    async def extract(
        file: Annotated[UploadFile, File(description="加密 PDF")],
        bank: Annotated[str, Form()] = "unknown",
        statement_month: Annotated[str | None, Form(description="YYYY-MM")] = None,
        source_message_id: Annotated[str | None, Form()] = None,
        preferred_password_profile_id: Annotated[
            str | None,
            Form(description="Muse 依過去成功紀錄預測的密碼設定檔 id；先試該組，失敗或不存在仍會試全部已啟用設定檔"),
        ] = None,
    ):
        t0 = time.monotonic()
        sha = None
        bank = bank.lower()
        if bank not in BANKS or (statement_month and not _MONTH.match(statement_month)):
            raise ApiError("bad_request")
        source_message_id = _clip(source_message_id)
        preferred = preferred_password_profile_id if _PROFILE_ID.match(preferred_password_profile_id or "") else None

        data = await file.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise ApiError("file_too_large")
        if b"%PDF-" not in data[:1024]:
            raise ApiError("unsupported_file")
        sha = hashlib.sha256(data).hexdigest()

        result = "ok"
        try:
            try:
                await asyncio.wait_for(sem.acquire(), settings.busy_wait_s)
            except asyncio.TimeoutError:
                raise ApiError("busy")
            task = asyncio.ensure_future(
                asyncio.to_thread(
                    _process, data, bank, statement_month, preferred, source_message_id, sha,
                )
            )
            task.add_done_callback(lambda _t: sem.release())  # 執行緒真正結束才釋放
            try:
                return await asyncio.wait_for(asyncio.shield(task), settings.request_timeout_s)
            except asyncio.TimeoutError:
                raise ApiError("timeout")
        except ApiError as exc:
            result = exc.code
            raise
        finally:
            audit(
                event="extract",
                bank=bank,
                statement_month=statement_month,
                file_sha256=sha,
                result=result,
                duration_ms=int((time.monotonic() - t0) * 1000),
            )
            data = b""

    app.add_middleware(
        Gate,
        api_key=settings.api_key,
        max_body=settings.max_upload_bytes,
        limiter=FailureLimiter(settings.auth_fail_limit, settings.auth_fail_window_s),
    )
    return app
