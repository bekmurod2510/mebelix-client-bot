"""Phone numbers: Telegram sends `998901234567` or `+998901234567`; MES stores `+998901234567`."""

import re


def normalize(raw: str) -> str | None:
    """Return the number in the MES format, or None if it is not an Uzbek mobile number."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 9:
        digits = "998" + digits
    if len(digits) == 12 and digits.startswith("998"):
        return "+" + digits
    return None


def pretty(phone: str) -> str:
    """+998901234567 -> +998 90 123 45 67"""
    m = re.fullmatch(r"\+998(\d{2})(\d{3})(\d{2})(\d{2})", phone)
    return f"+998 {m[1]} {m[2]} {m[3]} {m[4]}" if m else phone


def masked(phone: str) -> str:
    """For logs: +998901234567 -> +99890*****67"""
    return phone[:6] + "*" * max(len(phone) - 8, 0) + phone[-2:] if len(phone) > 8 else "***"
