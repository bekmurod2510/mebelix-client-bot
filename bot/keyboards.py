from typing import Any

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

from bot import texts

#: How many orders get their own button under the chat list (Telegram allows 100 per message)
MAX_ORDER_BUTTONS = 24


def share_contact() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=texts.BTN_SHARE_CONTACT, request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def _app_button(app_url: str | None) -> list[InlineKeyboardButton]:
    """Empty while the public address is not known yet (a web_app button needs HTTPS)."""
    return [InlineKeyboardButton(text=texts.BTN_IN_APP, web_app=WebAppInfo(url=app_url))] if app_url else []


def summary(app_url: str | None) -> InlineKeyboardMarkup:
    """The two choices under "you have N orders"."""
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=texts.BTN_IN_CHAT, callback_data="orders"), *_app_button(app_url)]]
    )


def refresh() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=texts.BTN_REFRESH, callback_data="refresh")]]
    )


def open_app(app_url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[_app_button(app_url)])


def order_buttons(orders: list[dict[str, Any]], app_url: str | None) -> InlineKeyboardMarkup:
    """One button per order (two in a row), then the Mini App button."""
    buttons = [
        InlineKeyboardButton(text=o["number"], callback_data=f"order:{o['id']}") for o in orders[:MAX_ORDER_BUTTONS]
    ]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    if app := _app_button(app_url):
        rows.append(app)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def notification(order_id: int, app_url: str | None) -> InlineKeyboardMarkup:
    """Under a "payment received" / "stage changed" message: open that order."""
    rows = [[InlineKeyboardButton(text=texts.BTN_DETAILS, callback_data=f"order:{order_id}")]]
    if app := _app_button(app_url):
        rows.append(app)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def detail(app_url: str | None) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=texts.BTN_BACK_TO_LIST, callback_data="orders")]]
    if app := _app_button(app_url):
        rows.append(app)
    return InlineKeyboardMarkup(inline_keyboard=rows)
