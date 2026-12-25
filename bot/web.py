"""The Mini App: static page plus a small JSON API behind it.

Every API call carries the Telegram launch data (`Authorization: tma <initData>`). It is
checked against the bot token, which gives a Telegram user id nobody can fake; the phone
linked to that id decides whose orders are returned. The page itself never sends a phone
number or a client id.

All paths in the page are relative, so the app also works under a path prefix behind a proxy.
"""

import logging
from collections.abc import Awaitable, Callable
from pathlib import Path

from aiohttp import web

from bot import tma, view
from bot.config import Settings
from bot.mes import MesClient, MesUnavailable
from bot.storage import Storage

log = logging.getLogger(__name__)

WEBAPP_DIR = Path(__file__).resolve().parent.parent / "webapp"

_HEADERS = {
    # The address is not secret, but there is nothing here for a search engine either.
    "X-Robots-Tag": "noindex, nofollow",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    # Revalidate every time: after a deploy the customer gets the new page, not a stale one.
    "Cache-Control": "no-cache",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self' https://telegram.org; style-src 'self'; "
        "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'"
    ),
}


def _error(status: int, code: str, message: str) -> web.Response:
    return web.json_response({"error": code, "message": message}, status=status)


@web.middleware
async def _headers(request: web.Request, handler: Callable[[web.Request], Awaitable[web.StreamResponse]]):
    try:
        response = await handler(request)
    except web.HTTPException as e:
        response = e
    for name, value in _HEADERS.items():
        response.headers.setdefault(name, value)
    return response


def create_app(settings: Settings, storage: Storage, mes: MesClient) -> web.Application:
    async def phone_or_error(request: web.Request) -> str | web.Response:
        auth = request.headers.get("Authorization", "")
        init_data = auth[4:].strip() if auth.startswith("tma ") else ""
        tg_id = tma.telegram_user_id(init_data, settings.bot_token, settings.init_data_ttl)
        if tg_id is None:
            return _error(401, "auth", "Ilovani Telegram bot ichidan oching.")
        phone = await storage.phone_of(tg_id)
        if phone is None:
            return _error(403, "not_linked", "Avval botda /start ni bosib, telefon raqamingizni ulashing.")
        return phone

    async def index(_: web.Request) -> web.FileResponse:
        return web.FileResponse(WEBAPP_DIR / "index.html")

    async def favicon(_: web.Request) -> web.Response:
        return web.Response(status=204)

    async def healthz(_: web.Request) -> web.Response:
        return web.json_response({"ok": True})

    async def orders(request: web.Request) -> web.Response:
        phone = await phone_or_error(request)
        if isinstance(phone, web.Response):
            return phone
        try:
            data = await mes.orders(phone)
        except MesUnavailable:
            return _error(502, "mes", "Tizim bilan bog'lanib bo'lmadi. Birozdan so'ng qayta urinib ko'ring.")
        return web.json_response({**view.order_list(data), "contact": settings.contact.as_dict()})

    async def order(request: web.Request) -> web.Response:
        phone = await phone_or_error(request)
        if isinstance(phone, web.Response):
            return phone
        try:
            data = await mes.order(phone, int(request.match_info["order_id"]))
        except MesUnavailable:
            return _error(502, "mes", "Tizim bilan bog'lanib bo'lmadi. Birozdan so'ng qayta urinib ko'ring.")
        if data is None:
            return _error(404, "not_found", "Buyurtma topilmadi.")
        return web.json_response(view.order_detail(data))

    async def cutmap(request: web.Request) -> web.Response:
        phone = await phone_or_error(request)
        if isinstance(phone, web.Response):
            return phone
        try:
            data = await mes.cutmap(phone, int(request.match_info["order_id"]))
        except MesUnavailable:
            return _error(502, "mes", "Tizim bilan bog'lanib bo'lmadi. Birozdan so'ng qayta urinib ko'ring.")
        if data is None:
            return _error(404, "not_found", "Buyurtma topilmadi.")
        return web.json_response(view.cutmap(data))

    app = web.Application(middlewares=[_headers])
    app.router.add_get("/", index)
    app.router.add_get("/favicon.ico", favicon)
    app.router.add_get("/healthz", healthz)
    app.router.add_get("/api/orders", orders)
    app.router.add_get(r"/api/orders/{order_id:\d+}", order)
    app.router.add_get(r"/api/orders/{order_id:\d+}/cutmap", cutmap)
    app.router.add_static("/static/", WEBAPP_DIR / "static")
    return app


async def start(app: web.Application, host: str, port: int) -> web.AppRunner:
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, host, port).start()
    log.info("Mini App server listening on %s:%s", host, port)
    return runner
