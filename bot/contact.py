"""How a customer reaches the workshop and pays: shown in the chat, in messages and in the app.

MES does not hold these details, so they are settings (see `.env.example`). Each one is
optional; what is not set is simply not shown.
"""

import os
import re
from dataclasses import asdict, dataclass

from bot import phone as phones


@dataclass(frozen=True)
class Contact:
    phone: str = ""
    #: Telegram username, without the @
    telegram: str = ""
    card: str = ""
    card_holder: str = ""
    address: str = ""
    hours: str = ""

    @property
    def any(self) -> bool:
        return bool(self.phone or self.telegram or self.address)

    @property
    def can_pay(self) -> bool:
        """Is there anything to say about how to pay? (By card, or in person at the address.)"""
        return bool(self.card or self.address)

    @property
    def placeholder(self) -> bool:
        """The all-zero sample values from `.env.example` are still in place."""
        return any(re.fullmatch(r"(998)?0{6,}", re.sub(r"\D", "", v)) for v in (self.phone, self.card) if v)

    def as_dict(self) -> dict[str, str | bool]:
        """For the Mini App."""
        return {**asdict(self), "phone_text": self.phone_text, "can_pay": self.can_pay}

    @property
    def phone_text(self) -> str:
        return phones.pretty(self.phone)


def from_env() -> Contact:
    def get(name: str) -> str:
        return os.environ.get(name, "").strip()

    raw = get("CONTACT_PHONE")
    digits = re.sub(r"\D", "", get("PAY_CARD"))
    return Contact(
        phone=phones.normalize(raw) or raw,
        telegram=get("CONTACT_TELEGRAM").removeprefix("https://t.me/").removeprefix("@"),
        card=" ".join(digits[i : i + 4] for i in range(0, len(digits), 4)),
        card_holder=get("PAY_CARD_HOLDER"),
        address=get("WORKSHOP_ADDRESS"),
        hours=get("WORKSHOP_HOURS"),
    )
