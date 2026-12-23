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


class MesClient:
    def __init__(self, base_url: str, token: str, http: aiohttp.ClientSession) -> None:
        self._base = f"{base_url}/api/v1/mijoz-bot"
        self._headers = {"Authorization": f"Bearer {token}"}
        self._http = http

    async def _post(self, path: str, phone: str) -> dict[str, Any] | None:
        try:
            async with self._http.post(self._base + path, json={"phone": phone}, headers=self._headers) as resp:
                if resp.status == 404:
                    return None
                if resp.status != 200:
                    log.error("MES %s -> HTTP %s: %s", path, resp.status, (await resp.text())[:200])
                    raise MesUnavailable(f"HTTP {resp.status}")
                return await resp.json()
        except (TimeoutError, aiohttp.ClientError) as e:
            log.error("MES %s unreachable: %r", path, e)
            raise MesUnavailable(str(e)) from e

    async def orders(self, phone: str) -> dict[str, Any]:
        """`{"topildi": bool, "full_name": str | None, "buyurtmalar": [...]}`"""
        data = await self._post("/buyurtmalar", phone)
        if data is None:
            raise MesUnavailable("order list returned 404 - is the MES bot API deployed?")
        return data

    async def order(self, phone: str, order_id: int) -> dict[str, Any] | None:
        """One order with payments and stages, or None if this phone does not own it."""
        return await self._post(f"/buyurtmalar/{order_id}", phone)
