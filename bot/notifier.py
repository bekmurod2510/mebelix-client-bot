"""Tells customers when something changes: a new order is confirmed, a payment arrives, an order
moves to a new stage, its deadline or price changes, or its 3D model link is opened.

MES is only read. Every `interval` seconds the bot asks MES for each linked customer's orders
(the same call the chat uses) and compares them with what that customer was last told, which is
kept in the bot's own database (`order_seen`).

* The first look at a customer is recorded silently: linking an account announces nothing old.
* A message is marked as told only after Telegram accepted it. If sending fails, the same
  change is found again on the next round and retried, so nothing is lost and nothing repeats.
* Several payments between two rounds arrive as one message with their sum.
* A failure about one customer skips that customer until the next round; the others are still
  told. Only when MES itself is unreachable does the round stop.
* The 3D link is sent when staff open it in MES and again when they replace it (the old
  address stops working then). Closing it sends nothing. A cancelled order's link is not sent.
* A draft is still being filled in by the manager, so its price and deadline are not news. The
  order is announced once, when it is confirmed, with the price and deadline it then has.

This polls one MES call per linked customer per round. That is fine for hundreds of customers;
beyond that MES should publish changes itself (an events feed) instead of being asked.
"""

import asyncio
import logging
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InlineKeyboardMarkup, LinkPreviewOptions

from bot import keyboards, view
from bot.contact import Contact
from bot.mes import MesClient, MesDown, MesUnavailable
from bot.public_url import PublicUrl
from bot.storage import Seen, Storage

log = logging.getLogger(__name__)

#: An order first met in one of these stages is new to the customer. (First met as delivered or
#: cancelled, it is an old order entered late: recorded, not announced.)
_JUST_CONFIRMED = ("technical_review", "production")


class Notifier:
    def __init__(
        self, bot: Bot, storage: Storage, mes: MesClient, public: PublicUrl, interval: int, contact: Contact
    ) -> None:
        self._bot = bot
        self._storage = storage
        self._mes = mes
        self._public = public
        self._interval = interval
        self._contact = contact

    async def run(self) -> None:
        """Runs for the life of the process."""
        if self._interval <= 0:
            log.info("Notifications are off (NOTIFY_INTERVAL=0)")
            return
        log.info("Notifications are on: MES is checked every %ss", self._interval)
        while True:
            try:
                await self.check_all()
            except Exception:
                log.exception("Notification round failed; will try again")
            await asyncio.sleep(self._interval)

    async def check_all(self) -> None:
        """One round over every linked customer."""
        for tg_id, phone in await self._storage.links():
            try:
                data = await self._mes.orders(phone)
                await self._check_customer(tg_id, view.order_list(data)["orders"])
            except MesDown:
                return  # nothing to compare against for anyone: try the whole round later
            except MesUnavailable as e:
                log.warning("Telegram user %s skipped this round: MES failed for them (%s)", tg_id, e)
            except Exception:
                log.exception("Telegram user %s skipped this round", tg_id)

    async def _check_customer(self, tg_id: int, orders: list[dict[str, Any]]) -> None:
        if not await self._storage.is_baselined(tg_id):
            for o in orders:
                await self._storage.save_seen(tg_id, o["id"], _now(o))
            await self._storage.mark_baselined(tg_id)
            return

        seen = await self._storage.seen(tg_id)
        for o in orders:
            was, now = seen.get(o["id"]), _now(o)
            if was == now:
                continue
            parts, link = self._news(o, was, now)
            # Offer "how to pay" when the news is that the order is agreed, ready or delivered
            stage_news = was is None or was.status != now.status
            pay = stage_news and o["owed"] > 0 and now.status != "production" and self._contact.can_pay
            keyboard = keyboards.notification(o["id"], self._public.value, link, pay)
            if not parts or await self._send(tg_id, "\n\n".join(parts), keyboard):
                await self._storage.save_seen(tg_id, o["id"], now)

    def _news(self, o: dict[str, Any], was: Seen | None, now: Seen) -> tuple[list[str], str | None]:
        """What to say about one order, and the 3D link when that is part of the news.

        An order met for the first time starts from "nothing paid, no link", so its first payment
        and link are news. None in a remembered field (a row older than that field) is never news."""
        parts: list[str] = []
        if was is None and now.status in view.FINISHED:
            return parts, None
        announced = was is not None and was.status != "draft"
        if not announced and now.status in _JUST_CONFIRMED:
            parts.append(view.chat_new_order(o))
        elif (was is not None and now.status != was.status) or (was is None and now.status == "completed"):
            parts.append(view.chat_status_changed(o, self._contact))

        paid_before = was.paid if was else 0
        if now.paid > paid_before:
            parts.append(view.chat_payment(o, now.paid - paid_before))
        elif now.paid < paid_before:
            parts.append(view.chat_payment_corrected(o, paid_before - now.paid))

        if was is not None and announced and now.status not in view.FINISHED:
            if now.amount and was.amount is not None and now.amount != was.amount:
                parts.append(view.chat_price_changed(o, int(was.amount) if was.amount else None))
            if now.deadline and was.deadline is not None and now.deadline != was.deadline:
                parts.append(view.chat_deadline_changed(o, was.deadline or None))

        link_before = was.link if was else ""
        link = now.link if link_before is not None and now.link != link_before and now.status != "cancelled" else None
        if link:
            parts.append(view.chat_link_3d(o))
        return parts, link or None

    async def _send(self, tg_id: int, text: str, keyboard: InlineKeyboardMarkup) -> bool:
        """True when the change needs no further attempts (delivered, or can never be)."""
        try:
            await self._bot.send_message(
                tg_id,
                text,
                reply_markup=keyboard,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
            return True
        except (TelegramForbiddenError, TelegramBadRequest) as e:
            # The customer blocked the bot or the chat is gone: retrying would never succeed.
            log.info("Cannot notify Telegram user %s (%s); skipping", tg_id, e.message)
            return True
        except TelegramRetryAfter as e:
            log.warning("Telegram asked to slow down for %ss", e.retry_after)
            await asyncio.sleep(e.retry_after)
            return False
        except (TelegramAPIError, TimeoutError, OSError) as e:
            log.warning("Notification to %s not sent yet (%r); will retry", tg_id, e)
            return False


def _now(o: dict[str, Any]) -> Seen:
    """An order as `view.order_brief` gives it -> what is remembered about it."""
    return Seen(
        o["status"],
        o["paid"],
        o["link3d"] or "",
        o["deadline_iso"] or "",
        "" if o["amount"] is None else str(o["amount"]),
    )
