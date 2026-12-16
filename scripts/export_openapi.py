import json
import sys

from app.config import Settings
from app.main import create_app

app = create_app(Settings(api_key="x" * 32, passwords_dir="none"))
with open(sys.argv[1] if len(sys.argv) > 1 else "docs/openapi.json", "w", encoding="utf-8") as f:
    json.dump(app.openapi(), f, ensure_ascii=False, indent=2)
