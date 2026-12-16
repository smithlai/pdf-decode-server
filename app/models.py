from __future__ import annotations

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str
    enabled_password_profiles: int
    password_file_anomalies: int


class ExtractResponse(BaseModel):
    error: None = Field(None, description="成功時固定為 null")
    bank: str
    statement_month: str | None = None
    source_message_id: str | None = None
    file_sha256: str = Field(description="原始上傳檔的 SHA-256，Muse 用來去重")
    password_profile_id: str | None = Field(
        None, description="實際成功的密碼設定檔 id；null 且 error 為 null 代表此 PDF 不需要開啟密碼"
    )
    page_count: int
    markdown: str = Field(description="已遮罩的 Markdown（保留頁面順序與表格）")
    redactions: dict[str, int] = Field(description="各類遮罩次數（不含原值）")
    warnings: list[str] = []


class ErrorResponse(BaseModel):
    error: str = Field(
        description="錯誤代碼：unauthorized, rate_limited, file_too_large, content_too_large, unsupported_file, "
        "bad_request, wrong_password, pdf_parse_failed, markdown_conversion_failed, redaction_failed, "
        "busy, timeout, internal_error"
    )
