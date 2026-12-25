from typing import Any

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

from bot import texts
from bot.contact import Contact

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


def _contact_row(contact: Contact) -> list[list[InlineKeyboardButton]]:
    return [[InlineKeyboardButton(text=texts.BTN_CONTACT, callback_data="contact")]] if contact.any else []


def summary(app_url: str | None, contact: Contact) -> InlineKeyboardMarkup:
    """The two choices under "you have N orders", and how to reach the workshop."""
    choices = [InlineKeyboardButton(text=texts.BTN_IN_CHAT, callback_data="orders"), *_app_button(app_url)]
    return InlineKeyboardMarkup(inline_keyboard=[choices, *_contact_row(contact)])


def help_buttons(contact: Contact) -> InlineKeyboardMarkup:
    """Under "I cannot answer questions": the orders, and the people who can answer."""
    orders = [InlineKeyboardButton(text=texts.BTN_IN_CHAT, callback_data="orders")]
    return InlineKeyboardMarkup(inline_keyboard=[orders, *_contact_row(contact)])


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


def notification(
    order_id: int, app_url: str | None, link3d: str | None = None, pay: bool = False
) -> InlineKeyboardMarkup:
    """Under a "payment received" / "stage changed" / "3D model ready" message: open that order."""
    rows = [[InlineKeyboardButton(text=texts.BTN_DETAILS, callback_data=f"order:{order_id}")]]
    if pay:
        rows.insert(0, [InlineKeyboardButton(text=texts.BTN_PAY, callback_data="pay")])
    if link := _link_button(link3d):
        rows.insert(0, link)
    if app := _app_button(app_url):
        rows.append(app)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def detail(
    app_url: str | None, contact: Contact, link3d: str | None = None, owes: bool = False
) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=texts.BTN_BACK_TO_LIST, callback_data="orders")], *_contact_row(contact)]
    if owes and contact.can_pay:
        rows.insert(0, [InlineKeyboardButton(text=texts.BTN_PAY, callback_data="pay")])
    if link := _link_button(link3d):
        rows.insert(0, link)
    if app := _app_button(app_url):
        rows.append(app)
    return InlineKeyboardMarkup(inline_keyboard=rows)
