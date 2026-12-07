"""Create an API key: `python -m mailflow.keygen alice reviewer`."""

import json
import secrets
import sys

from .core.security import ROLE_PERMISSIONS, hash_key

if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[2] not in ROLE_PERMISSIONS:
        sys.exit(f"usage: python -m mailflow.keygen NAME {{{','.join(ROLE_PERMISSIONS)}}}")
    key = secrets.token_urlsafe(32)
    print("API key (shown once):", key)
    entry = {hash_key(key): {"name": sys.argv[1], "role": sys.argv[2]}}
    print("MAILFLOW_API_KEYS entry:", json.dumps(entry))
