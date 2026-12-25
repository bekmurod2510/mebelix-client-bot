"""Chat side of the bot.

/start -> share contact -> "you have N orders" -> [see in chat] or [open the Mini App].

`storage`, `mes`, `public` and `contact_info` are handed to every handler by the dispatcher (see `__main__`).
"""

import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, LinkPreviewOptions, Message, ReplyKeyboardRemove

from bot import keyboards, texts, view
from bot import phone as phones
from bot.contact import Contact
from bot.mes import MesClient, MesUnavailable
from bot.public_url import PublicUrl
from bot.storage import Storage

log = logging.getLogger(__name__)

router = Router()
# Customers talk to the bot one to one; in a group it would show a person's orders to everyone.
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.message.chat.type == "private")


async def _summary(
    bot: Bot, chat_id: int, phone: str, mes: MesClient, public: PublicUrl, contact_info: Contact
) -> None:
    """ "You have no orders" or "you have N orders" with the two choices."""
    try:
        data = await mes.orders(phone)
    except MesUnavailable:
        await bot.send_message(chat_id, texts.MES_DOWN, reply_markup=keyboards.refresh())
        return
    totals = view.order_list(data)["totals"]
    if totals["count"] == 0:
        await bot.send_message(chat_id, texts.no_orders(phone, contact_info), reply_markup=keyboards.refresh())
    else:
        text = texts.have_orders(totals["count"], totals["finished"])
        await bot.send_message(chat_id, text, reply_markup=keyboards.summary(public.value, contact_info))


async def _orders_in_chat(
    bot: Bot,
    chat_id: int,
    phone: str,
    mes: MesClient,
    public: PublicUrl,
    contact_info: Contact,
    finished: bool = False,
) -> None:
    """The orders still in progress; with `finished`, the closed section instead. Finished orders
    are never listed unasked: the first list only says how many there are, behind a button."""
    try:
        data = await mes.orders(phone)
    except MesUnavailable:
        await bot.send_message(chat_id, texts.MES_DOWN)
        return
    listing = view.order_list(data)
    if not listing["orders"]:
        await bot.send_message(chat_id, texts.no_orders(phone, contact_info), reply_markup=keyboards.refresh())
        return
    if finished and not listing["totals"]["finished"]:
        await bot.send_message(chat_id, texts.NO_FINISHED)
        return
    for text in view.chat_list(listing, finished):
        await bot.send_message(chat_id, text)
    await bot.send_message(
        chat_id, texts.PICK_ORDER, reply_markup=keyboards.order_buttons(listing, public.value, finished)
    )


@router.message(CommandStart())
async def start(
    message: Message, bot: Bot, storage: Storage, mes: MesClient, public: PublicUrl, contact_info: Contact
) -> None:
    phone = await storage.phone_of(message.from_user.id)
    if phone is None:
        await message.answer(texts.WELCOME, reply_markup=keyboards.share_contact())
        return
    await _summary(bot, message.chat.id, phone, mes, public, contact_info)


@router.message(F.contact)
async def contact(
    message: Message, bot: Bot, storage: Storage, mes: MesClient, public: PublicUrl, contact_info: Contact
) -> None:
    # Telegram fills `contact.user_id` itself. It equals the sender only when they pressed the
    # "share my number" button; a contact card of somebody else (or a typed one) does not match.
    if message.contact.user_id != message.from_user.id:
        await message.answer(texts.NOT_YOUR_CONTACT, reply_markup=keyboards.share_contact())
        return
    phone = phones.normalize(message.contact.phone_number)
    if phone is None:
        await message.answer(texts.NOT_UZ_NUMBER, reply_markup=ReplyKeyboardRemove())
        return
    await storage.link(message.from_user.id, phone, message.from_user.first_name, message.from_user.username)
    log.info("Linked Telegram user %s to %s", message.from_user.id, phones.masked(phone))
    await message.answer(texts.linked(phone), reply_markup=ReplyKeyboardRemove())
    await _summary(bot, message.chat.id, phone, mes, public, contact_info)


@router.message(Command("buyurtmalar"))
async def orders_command(
    message: Message, bot: Bot, storage: Storage, mes: MesClient, public: PublicUrl, contact_info: Contact
) -> None:
    phone = await storage.phone_of(message.from_user.id)
    if phone is None:
        await message.answer(texts.NEED_CONTACT, reply_markup=keyboards.share_contact())
        return
    await _orders_in_chat(bot, message.chat.id, phone, mes, public, contact_info)


@router.message(Command("ilova"))
async def app_command(message: Message, storage: Storage, public: PublicUrl) -> None:
    if await storage.phone_of(message.from_user.id) is None:
        await message.answer(texts.NEED_CONTACT, reply_markup=keyboards.share_contact())
    elif public.value is None:
        await message.answer(texts.APP_NOT_READY)
    else:
        await message.answer(texts.OPEN_APP, reply_markup=keyboards.open_app(public.value))


def _contact_text(info: Contact) -> str:
    return view.chat_contact(info) if info.any else texts.NO_CONTACT


def _pay_text(info: Contact) -> str:
    return view.chat_pay(info) if info.can_pay else _contact_text(info)


@router.message(Command("aloqa"))
async def contact_command(message: Message, contact_info: Contact) -> None:
    await message.answer(_contact_text(contact_info))


@router.message(Command("tolov"))
async def pay_command(message: Message, contact_info: Contact) -> None:
    await message.answer(_pay_text(contact_info))


@router.callback_query(F.data == "contact")
async def contact_pressed(callback: CallbackQuery, bot: Bot, contact_info: Contact) -> None:
    await callback.answer()
    await bot.send_message(callback.from_user.id, _contact_text(contact_info))


@router.callback_query(F.data == "pay")
async def pay_pressed(callback: CallbackQuery, bot: Bot, contact_info: Contact) -> None:
    await callback.answer()
    await bot.send_message(callback.from_user.id, _pay_text(contact_info))


@router.message(Command("yordam", "help"))
async def help_command(message: Message) -> None:
    await message.answer(texts.HELP)


@router.message(Command("chiqish"))
async def unlink_command(message: Message, storage: Storage) -> None:
    had = await storage.unlink(message.from_user.id)
    await message.answer(texts.UNLINKED if had else texts.WAS_NOT_LINKED, reply_markup=ReplyKeyboardRemove())


@router.message()
async def anything_else(message: Message, storage: Storage, contact_info: Contact) -> None:
    if await storage.phone_of(message.from_user.id) is None:
        await message.answer(texts.NEED_CONTACT, reply_markup=keyboards.share_contact())
    else:
        await message.answer(texts.unknown(contact_info), reply_markup=keyboards.help_buttons(contact_info))


async def _phone_for(callback: CallbackQuery, bot: Bot, storage: Storage) -> str | None:
    phone = await storage.phone_of(callback.from_user.id)
    if phone is None:
        await bot.send_message(callback.from_user.id, texts.NEED_CONTACT, reply_markup=keyboards.share_contact())
    return phone


@router.callback_query(F.data == "refresh")
async def refresh_pressed(
    callback: CallbackQuery, bot: Bot, storage: Storage, mes: MesClient, public: PublicUrl, contact_info: Contact
) -> None:
    await callback.answer()
    if phone := await _phone_for(callback, bot, storage):
        await _summary(bot, callback.from_user.id, phone, mes, public, contact_info)


@router.callback_query(F.data == "orders")
async def orders_pressed(
    callback: CallbackQuery, bot: Bot, storage: Storage, mes: MesClient, public: PublicUrl, contact_info: Contact
) -> None:
    await callback.answer()
    if phone := await _phone_for(callback, bot, storage):
        await _orders_in_chat(bot, callback.from_user.id, phone, mes, public, contact_info)


@router.callback_query(F.data == "orders:done")
async def finished_pressed(
    callback: CallbackQuery, bot: Bot, storage: Storage, mes: MesClient, public: PublicUrl, contact_info: Contact
) -> None:
    await callback.answer()
    if phone := await _phone_for(callback, bot, storage):
        await _orders_in_chat(bot, callback.from_user.id, phone, mes, public, contact_info, finished=True)


@router.callback_query(F.data.regexp(r"^order:(\d+)$").as_("match"))
async def order_pressed(
    callback: CallbackQuery,
    match,
    bot: Bot,
    storage: Storage,
    mes: MesClient,
    public: PublicUrl,
    contact_info: Contact,
) -> None:
    await callback.answer()
    phone = await _phone_for(callback, bot, storage)
    if phone is None:
        return
    try:
        order = await mes.order(phone, int(match.group(1)))
    except MesUnavailable:
        await bot.send_message(callback.from_user.id, texts.MES_DOWN)
        return
    if order is None:
        await bot.send_message(callback.from_user.id, texts.ORDER_NOT_FOUND)
        return
    detail = view.order_detail(order)
    await bot.send_message(
        callback.from_user.id,
        view.chat_detail(detail),
        reply_markup=keyboards.detail(public.value, contact_info, detail["link3d"], detail["owed"] > 0),
        # The message may hold the 3D link; a preview card of that page would bury the order under it.
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )
