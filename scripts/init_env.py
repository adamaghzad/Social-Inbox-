"""Generate development secrets locally. Never prints them or overwrites existing .env."""
import base64
import argparse
from pathlib import Path
import secrets

root = Path(__file__).resolve().parents[1]
target = root / ".env"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--add-missing", action="store_true", help="Add new generated secret keys without changing existing values")
arguments = parser.parse_args()
if target.exists() and not arguments.add_missing:
    raise SystemExit(".env already exists; it was left unchanged")
values = {"DOCUMENT_SERVICE_TOKEN": secrets.token_urlsafe(48), "SPAM_SERVICE_TOKEN": secrets.token_urlsafe(48), "RISK_SERVICE_TOKEN": secrets.token_urlsafe(48), "SECRET_KEY": secrets.token_urlsafe(48), "POSTGRES_PASSWORD": secrets.token_hex(24),
          "POSTGRES_MIGRATION_PASSWORD": secrets.token_hex(24), "POSTGRES_RUNTIME_PASSWORD": secrets.token_hex(24),
          "MINIO_ROOT_PASSWORD": secrets.token_urlsafe(32), "MINIO_KMS_SECRET_KEY": "inbox-key:" + base64.b64encode(secrets.token_bytes(32)).decode()}
content = target.read_text(encoding="utf8") if target.exists() else (root / ".env.example").read_text(encoding="utf8")
existing = {line.split("=", 1)[0]: line.split("=", 1)[1] for line in content.splitlines() if "=" in line}
values = {key: value for key, value in values.items() if not existing.get(key)}
for key in values.keys() - existing.keys():
    content += "\n" + key + "="
content = "\n".join((line.split("=", 1)[0] + "=" + values[line.split("=", 1)[0]])
                    if "=" in line and line.split("=", 1)[0] in values else line
                    for line in content.splitlines()) + "\n"
target.write_text(content, encoding="utf8")
print("Generated missing local secrets; existing values were preserved. Keep a secure backup.")
