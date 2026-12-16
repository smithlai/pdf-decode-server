"""容器 HEALTHCHECK：/health 需要驗證，因此以同一把 key 呼叫（key 不經 process argument）。"""
import os
import sys
import urllib.request

key = os.environ.get("API_KEY", "")
path = os.environ.get("API_KEY_FILE", "/run/secrets/api_key")
if not key and os.path.isfile(path):
    key = open(path, encoding="utf-8").read().strip()
req = urllib.request.Request("http://127.0.0.1:8080/health", headers={"Authorization": f"Bearer {key}"})
try:
    sys.exit(0 if urllib.request.urlopen(req, timeout=3).status == 200 else 1)
except Exception:
    sys.exit(1)
