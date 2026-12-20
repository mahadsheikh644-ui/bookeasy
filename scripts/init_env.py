"""Create .env from .env.example with random secrets. Never overwrites an existing .env."""

import secrets
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
env = root / ".env"
if env.exists():
    sys.exit(".env already exists; edit it instead.")
text = (root / ".env.example").read_text(encoding="utf-8")
admin_password = secrets.token_urlsafe(12)
text = (text.replace("SECRET_KEY=change-me", f"SECRET_KEY={secrets.token_urlsafe(40)}")
            .replace("POSTGRES_PASSWORD=change-me", f"POSTGRES_PASSWORD={secrets.token_urlsafe(18)}")
            .replace("ADMIN_PASSWORD=change-me", f"ADMIN_PASSWORD={admin_password}"))
env.write_text(text, encoding="utf-8")
print("Created .env")
print(f"Dashboard login: owner / {admin_password}   (also saved in .env)")
