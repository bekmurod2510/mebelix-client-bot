"""Tells customers when something changes: a payment arrives, an order moves to a new stage,
or its 3D model link is opened.

MES is only read. Every `interval` seconds the bot asks MES for each linked customer's orders
(the same call the chat uses) and compares the paid amount, the status and the 3D link with
what that customer was last told, which is kept in the bot's own database (`order_seen`).

* The first look at a customer is recorded silently: linking an account announces nothing old.
* A message is marked as told only after Telegram accepted it. If sending fails, the same
  change is found again on the next round and retried, so nothing is lost and nothing repeats.
* Several payments between two rounds arrive as one message with their sum.
* A failure about one customer skips that customer until the next round; the others are still
  told. Only when MES itself is unreachable does the round stop.
* The 3D link is sent when staff open it in MES and again when they replace it (the old
  address stops working then). Closing it sends nothing. A cancelled order's link is not sent.

This polls one MES call per linked customer per round. That is fine for hundreds of customers;
beyond that MES should publish changes itself (an events feed) instead of being asked.
"""

import asyncio
import logging
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import LinkPreviewOptions

from bot import keyboards, view
from bot.mes import MesClient, MesDown, MesUnavailable
from bot.public_url import PublicUrl
from bot.storage import Storage

log = logging.getLogger(__name__)


class Notifier:
    def __init__(self, bot: Bot, storage: Storage, mes: MesClient, public: PublicUrl, interval: int) -> None:
        self._bot = bot
        self._storage = storage
        self._mes = mes
        self._public = public
        self._interval = interval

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
                await self._storage.save_seen(tg_id, o["id"], o["status"], o["paid"], o["link3d"] or "")
            await self._storage.mark_baselined(tg_id)
            return

        seen = await self._storage.seen(tg_id)
        for o in orders:
            # An order created after the baseline starts from "nothing paid, no status yet, no
            # link": its first payment and its link are news, its first status is not.
            old_status, old_paid, old_link = seen.get(o["id"], (None, 0, ""))
            link = o["link3d"] or ""
            parts = []
            if o["paid"] > old_paid:
                parts.append(view.chat_payment(o, o["paid"] - old_paid))
            elif o["paid"] < old_paid:
                parts.append(view.chat_payment_corrected(o))
            if old_status is not None and o["status"] != old_status:
                parts.append(view.chat_status_changed(o))
            # `old_link is None`: a row written before links were tracked - recorded, not announced.
            link_is_news = bool(link) and old_link is not None and link != old_link and o["status"] != "cancelled"
            if link_is_news:
                parts.append(view.chat_link_3d(o))

            if not parts:
                if o["id"] not in seen or link != old_link:
                    await self._storage.save_seen(tg_id, o["id"], o["status"], o["paid"], link)
                continue
            if await self._send(tg_id, "\n\n".join(parts), o["id"], link if link_is_news else None):
                await self._storage.save_seen(tg_id, o["id"], o["status"], o["paid"], link)

    async def _send(self, tg_id: int, text: str, order_id: int, link3d: str | None) -> bool:
        """True when the change needs no further attempts (delivered, or can never be)."""
        try:
            await self._bot.send_message(
                tg_id,
                text,
                reply_markup=keyboards.notification(order_id, self._public.value, link3d),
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
