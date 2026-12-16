"""產生高熵 API key 寫入檔案（不會印出 key）。用法：python scripts/gen_api_key.py secrets/api_key"""
import os
import secrets
import sys

dest = sys.argv[1]
if os.path.exists(dest):
    sys.exit("目標已存在；輪替請先確認後手動刪除或改檔名")
fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w") as f:
    f.write(secrets.token_urlsafe(48) + "\n")
print(f"已寫入 {dest}（權限 600）")
