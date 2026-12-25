"""Settings, read once from the environment (see `.env.example`)."""

import os
import sys
from dataclasses import dataclass, field

from bot.contact import Contact, from_env


@dataclass(frozen=True)
class Settings:
    #: Telegram bot token from @BotFather
    bot_token: str
    #: MES base URL as seen from this container, without a trailing slash
    mes_api_url: str
    #: Service token; the same value as `MIJOZ_BOT_API_TOKEN` in the MES `.env`
    mes_api_token: str
    #: Address of the MES web app as a customer's browser reaches it, without a trailing slash.
    #: Used only to build 3D model links (`<this>/3d/<token>`). Empty: no 3D links are offered.
    mes_public_url: str
    #: SQLite file that keeps Telegram user ↔ phone links
    db_path: str
    web_host: str
    web_port: int
    #: Fixed public HTTPS address of the Mini App (named tunnel or a real domain).
    #: Empty: the address is discovered from the quick tunnel and may change.
    public_url: str
    #: cloudflared metrics address, used only to discover the quick tunnel hostname
    tunnel_metrics_url: str
    #: How long a Mini App launch stays valid, seconds
    init_data_ttl: int
    #: How often MES is checked for changes to tell customers about, seconds. 0 turns notifications off.
    notify_interval: int
    #: How customers reach the workshop and pay
    contact: Contact = field(default_factory=Contact)


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit(f"Missing required setting: {name} (see .env.example)")
    return value


def load() -> Settings:
    return Settings(
        bot_token=_required("BOT_TOKEN"),
        mes_api_url=_required("MES_API_URL").rstrip("/"),
        mes_api_token=_required("MES_API_TOKEN"),
        mes_public_url=os.environ.get("MES_PUBLIC_URL", "").strip().rstrip("/"),
        db_path=os.environ.get("DB_PATH", "/data/bot.sqlite3"),
        web_host=os.environ.get("WEB_HOST", "0.0.0.0"),
        web_port=int(os.environ.get("WEB_PORT", "8080")),
        public_url=os.environ.get("PUBLIC_URL", "").strip().rstrip("/"),
        tunnel_metrics_url=os.environ.get("TUNNEL_METRICS_URL", "").strip().rstrip("/"),
        init_data_ttl=int(os.environ.get("INIT_DATA_TTL", "86400")),
        notify_interval=int(os.environ.get("NOTIFY_INTERVAL", "30")),
        contact=from_env(),
    )
