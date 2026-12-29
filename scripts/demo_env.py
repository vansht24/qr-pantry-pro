"""Generate demo secrets privately. Never overwrite a developer's existing file."""

import os
import secrets
from pathlib import Path

template = Path(".env.example").read_text()
with os.fdopen(os.open(".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
    for line in template.splitlines():
        if line.startswith("DEMO_") and line.endswith("="):
            line += secrets.token_hex(12 if line == "DEMO_PASSWORD=" else 32)
        print(line, file=f)
print("Created .env with private local settings. Use DEMO_PASSWORD for the demo login.")
