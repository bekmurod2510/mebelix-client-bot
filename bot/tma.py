"""Telegram Mini App launch data (`initData`) check.

Telegram signs the launch parameters with a key derived from the bot token, so a valid
signature proves the request comes from the Telegram account named in it.
https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
"""

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl


def telegram_user_id(init_data: str, bot_token: str, max_age: int) -> int | None:
    """Return the Telegram user id if `init_data` is authentic and fresh, else None."""
    try:
        fields = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=True))
    except ValueError:
        return None
    their_hash = fields.pop("hash", "")
    if not their_hash:
        return None
    check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    our_hash = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(our_hash, their_hash):
        return None
    try:
        if time.time() - int(fields["auth_date"]) > max_age:
            return None
        return int(json.loads(fields["user"])["id"])
    except (KeyError, ValueError, TypeError):
        return None
