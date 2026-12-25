"""Client for the MES read-only bot API (`/api/v1/mijoz-bot/*`).

The phone goes in the request body, not the URL, so it does not end up in access logs.
MES returns an order only when it belongs to a client with that phone; anything else is 404.
"""

import logging
from typing import Any

import aiohttp

log = logging.getLogger(__name__)


class MesUnavailable(Exception):
    """MES did not answer, or answered with something that is not a normal result."""


class MesDown(MesUnavailable):
    """The same, for a reason that would hit every customer: no connection, a proxy error, a
    wrong token. A plain `MesUnavailable` may be about this one customer's data only."""


#: Answers that are about the service, not about the customer who was asked for
_DOWN_STATUSES = frozenset({401, 403, 429, 502, 503, 504})


class MesClient:
    def __init__(self, base_url: str, token: str, http: aiohttp.ClientSession, public_url: str = "") -> None:
        self._base = f"{base_url}/api/v1/mijoz-bot"
        self._headers = {"Authorization": f"Bearer {token}"}
        self._http = http
        self._public = public_url

    async def _post(self, path: str, phone: str) -> dict[str, Any] | None:
        try:
            async with self._http.post(self._base + path, json={"phone": phone}, headers=self._headers) as resp:
                if resp.status == 404:
                    return None
                if resp.status != 200:
                    log.error("MES %s -> HTTP %s: %s", path, resp.status, (await resp.text())[:200])
                    raise (MesDown if resp.status in _DOWN_STATUSES else MesUnavailable)(f"HTTP {resp.status}")
                return await resp.json()
        except (TimeoutError, aiohttp.ClientError) as e:
            log.error("MES %s unreachable: %r", path, e)
            raise MesDown(str(e)) from e

    def _with_link(self, order: dict[str, Any]) -> dict[str, Any]:
        """Adds `link_3d`: the address of MES's public 3D page for this order, or None.

        MES gives only the token, and only when staff opened the link and the order has a
        model. The page itself is MES's own (`/3d/<token>`): it needs no login, so whoever
        the customer forwards the link to can open it too.
        """
        token = order.get("share_token")
        order["link_3d"] = f"{self._public}/3d/{token}" if token and self._public else None
        return order

    async def orders(self, phone: str) -> dict[str, Any]:
        """`{"topildi": bool, "full_name": str | None, "buyurtmalar": [...]}`"""
        data = await self._post("/buyurtmalar", phone)
        if data is None:
            raise MesDown("order list returned 404 - is the MES bot API deployed?")
        for order in data["buyurtmalar"]:
            self._with_link(order)
        return data

    async def order(self, phone: str, order_id: int) -> dict[str, Any] | None:
        """One order with payments and stages, or None if this phone does not own it."""
        data = await self._post(f"/buyurtmalar/{order_id}", phone)
        return None if data is None else self._with_link(data)

    async def cutmap(self, phone: str, order_id: int) -> dict[str, Any] | None:
        """The order's cutting map (`materiallar` is empty while there is none), or None if
        this phone does not own the order."""
        return await self._post(f"/buyurtmalar/{order_id}/kroy", phone)
