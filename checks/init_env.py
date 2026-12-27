"""Create local Compose secrets once. Never print or replace a secret."""

import secrets
from pathlib import Path

from cryptography.fernet import Fernet

settings = Path(".env.example").read_text(encoding="utf8")
for name, value in {
    "DJANGO_SECRET_KEY": secrets.token_urlsafe(64),
    "VAULT_KEY": Fernet.generate_key().decode(),
    "PGPASSWORD": secrets.token_urlsafe(32),
}.items():
    settings = settings.replace(name + "=\n", name + "=" + value + "\n")
with Path(".env").open("x", encoding="utf8") as output:
    Path(".env").chmod(0o600)
    output.write(settings)
