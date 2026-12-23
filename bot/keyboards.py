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


def order_buttons(listing: dict[str, Any], app_url: str | None, finished: bool = False) -> InlineKeyboardMarkup:
    """One button per order of the section shown (two in a row), a button to the other section,
    then the Mini App button. `listing` is what `view.order_list` returns."""
    orders = [o for o in listing["orders"] if o["finished"] == finished]
    buttons = [
        InlineKeyboardButton(text=o["number"], callback_data=f"order:{o['id']}") for o in orders[:MAX_ORDER_BUTTONS]
    ]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    if finished:
        rows.append([InlineKeyboardButton(text=texts.BTN_ACTIVE, callback_data="orders")])
    elif listing["totals"]["finished"]:
        text = texts.btn_finished(listing["totals"]["finished"])
        rows.append([InlineKeyboardButton(text=text, callback_data="orders:done")])
    if app := _app_button(app_url):
        rows.append(app)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _link_button(link3d: str | None) -> list[InlineKeyboardButton]:
    """Opens the public 3D page in the browser. Telegram refuses button addresses that are not
    public (a local `http://localhost...` during testing), so only https gets a button; the
    address is in the message text either way."""
    if link3d and link3d.startswith("https://"):
        return [InlineKeyboardButton(text=texts.BTN_OPEN_3D, url=link3d)]
    return []


def notification(order_id: int, app_url: str | None, link3d: str | None = None) -> InlineKeyboardMarkup:
    """Under a "payment received" / "stage changed" / "3D model ready" message: open that order."""
    rows = [[InlineKeyboardButton(text=texts.BTN_DETAILS, callback_data=f"order:{order_id}")]]
    if link := _link_button(link3d):
        rows.insert(0, link)
    if app := _app_button(app_url):
        rows.append(app)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def detail(app_url: str | None, link3d: str | None = None) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=texts.BTN_BACK_TO_LIST, callback_data="orders")]]
    if link := _link_button(link3d):
        rows.insert(0, link)
    if app := _app_button(app_url):
        rows.append(app)
    return InlineKeyboardMarkup(inline_keyboard=rows)
