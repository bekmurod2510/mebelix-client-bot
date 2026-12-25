"""Entry point: `python -m bot`.

One process runs four things side by side:
  * the Telegram bot (long polling - it calls Telegram, so it needs no public address);
  * the Mini App web server;
  * the watcher that keeps Telegram pointed at the Mini App's public HTTPS address;
  * the notifier that tells customers about new payments, stage changes and 3D model links.
"""

import asyncio
import logging

import aiohttp
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand

from bot import config, handlers, texts, web
from bot.mes import MesClient
from bot.notifier import Notifier
from bot.public_url import PublicUrl
from bot.storage import Storage

log = logging.getLogger("bot")


async def _set_commands(bot: Bot) -> None:
    """The command list shown in Telegram's menu. Retried: Telegram may be unreachable at boot."""
    commands = [BotCommand(command=c, description=d) for c, d in texts.COMMANDS]
    delay = 2
    while True:
        try:
            await bot.set_my_commands(commands)
            return
        except Exception as e:
            log.warning("Telegram not reachable yet (%r); retrying in %ss", e, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = config.load()
    storage = Storage(settings.db_path)
    timeout = aiohttp.ClientTimeout(total=10)

    async with aiohttp.ClientSession(timeout=timeout) as http:
        mes = MesClient(settings.mes_api_url, settings.mes_api_token, http, settings.mes_public_url)
        if not settings.mes_public_url:
            log.warning("MES_PUBLIC_URL is not set: 3D model links will not be offered")
        if settings.contact.placeholder:
            log.warning("CONTACT_PHONE or PAY_CARD is still the all-zero sample: customers will see it")
        public = PublicUrl(settings.public_url, settings.tunnel_metrics_url)
        bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))

        dispatcher = Dispatcher()
        dispatcher.include_router(handlers.router)
        # Handed to handlers as keyword arguments of the same name.
        dispatcher["storage"] = storage
        dispatcher["mes"] = mes
        dispatcher["public"] = public
        dispatcher["contact_info"] = settings.contact

        runner = await web.start(web.create_app(settings, storage, mes), settings.web_host, settings.web_port)
        watcher = asyncio.create_task(public.watch(bot, http))
        notifier = asyncio.create_task(
            Notifier(bot, storage, mes, public, settings.notify_interval, settings.contact).run()
        )
        try:
            await _set_commands(bot)
            # Long polling and a webhook cannot both be active; clear one left by an earlier setup.
            await bot.delete_webhook()
            me = await bot.get_me()
            log.info("Bot @%s is running", me.username)
            await dispatcher.start_polling(bot, allowed_updates=dispatcher.resolve_used_update_types())
        finally:
            watcher.cancel()
            notifier.cancel()
            await runner.cleanup()
            await bot.session.close()
            storage.close()


if __name__ == "__main__":
    asyncio.run(main())
