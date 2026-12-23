"""The Mini App's public HTTPS address, and keeping Telegram pointed at it.

Telegram opens a Mini App only over HTTPS. Two ways to get an address:

* `PUBLIC_URL` is set (a named Cloudflare tunnel or a real domain): it never changes.
* Otherwise a Cloudflare quick tunnel is used. It needs no account, but gets a new random
  `*.trycloudflare.com` hostname every time cloudflared restarts. cloudflared reports the
  current hostname on its metrics port, so this module polls it and, whenever the hostname
  changes, updates the bot's menu button. Buttons under messages sent earlier still carry
  the old address; the customer presses /start or the menu button to get a fresh one.
"""

import asyncio
import logging

import aiohttp
from aiogram import Bot
from aiogram.types import MenuButtonWebApp, WebAppInfo

from bot import texts

log = logging.getLogger(__name__)

POLL_SECONDS = 10


class PublicUrl:
    def __init__(self, fixed: str, metrics_url: str) -> None:
        self._fixed = fixed
        self._metrics = metrics_url
        #: Current address, or None while no tunnel is up yet
        self.value: str | None = fixed or None
        self._announced: str | None = None

    async def _quick_tunnel_url(self, http: aiohttp.ClientSession) -> str | None:
        """The quick tunnel's address once cloudflared has a live connection, else None."""
        try:
            async with http.get(f"{self._metrics}/quicktunnel") as resp:
                host = (await resp.json(content_type=None)).get("hostname", "")
            if not host:
                return None
            async with http.get(f"{self._metrics}/ready") as resp:
                if resp.status != 200:
                    return None
            return f"https://{host}"
        except (TimeoutError, aiohttp.ClientError, ValueError):
            return None

    async def _announce(self, bot: Bot) -> None:
        """Point the bot's menu button (next to the message field) at the current address."""
        if self.value is None or self.value == self._announced:
            return
        try:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(text=texts.MENU_BUTTON, web_app=WebAppInfo(url=self.value))
            )
        except Exception as e:  # network or Telegram hiccup: try again on the next round
            log.warning("Could not update the menu button yet: %r", e)
            return
        self._announced = self.value
        log.info("Mini App address: %s", self.value)

    async def watch(self, bot: Bot, http: aiohttp.ClientSession) -> None:
        """Runs for the life of the process."""
        if not self._fixed and not self._metrics:
            log.warning("Neither PUBLIC_URL nor TUNNEL_METRICS_URL is set: the Mini App button is disabled")
            return
        while True:
            if not self._fixed:
                url = await self._quick_tunnel_url(http)
                if url and url != self.value:
                    self.value = url
            await self._announce(bot)
            if self._fixed and self._announced:
                return
            await asyncio.sleep(POLL_SECONDS)
