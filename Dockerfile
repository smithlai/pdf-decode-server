FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /srv
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app

# compose 會以 NAS 檔案擁有者的 uid:gid 覆寫；此處為獨立執行時的預設
RUN useradd --system --uid 10001 --no-create-home appuser
USER 10001:10001

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD ["python", "-m", "app.healthcheck"]

CMD ["uvicorn", "--factory", "app.main:create_app", "--host", "0.0.0.0", "--port", "8080", \
     "--workers", "1", "--no-access-log", "--timeout-keep-alive", "5"]
