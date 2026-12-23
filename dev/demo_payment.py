"""LOCAL TESTING ONLY: take a payment for an order in a local MES, as the cashier screen would.

It runs INSIDE the MES api container and calls MES's own payment function, so a real kassa
receipt is written. Use it to see the bot's "payment received" message without clicking
through the Kassa page:

    docker cp dev/demo_payment.py mebelix-mes-system-api-1:/tmp/demo_payment.py
    docker exec -e PYTHONPATH=/app/backend mebelix-mes-system-api-1 python /tmp/demo_payment.py B-2026-014 5000000

It refuses to run unless MES has ENVIRONMENT=local. Card is used, so no cash shift is needed.
"""

import asyncio
import sys
from decimal import Decimal

from app.core.config import settings
from app.core.db import local_session
from app.models import Order
from app.models.user import User
from app.modules.kassa import service as kassa
from sqlalchemy import select


async def main(number: str, summa: Decimal) -> None:
    if settings.ENVIRONMENT.value != "local":
        sys.exit("Refusing to run: MES ENVIRONMENT is not 'local'.")
    async with local_session() as db:
        order = (
            await db.execute(select(Order).where(Order.number == number, Order.is_deleted == False))  # noqa: E712
        ).scalar_one_or_none()
        if order is None:
            sys.exit(f"No order {number}")
        kassir = (await db.execute(select(User).order_by(User.id))).scalars().first()
        try:
            result = await kassa.kirim(
                db,
                # "avans" before production starts, "tolov" after: the same two choices as on the Kassa page
                maqsad="avans" if order.production_started_at is None else "tolov",
                tolovlar=[kassa.Tolov(hisob_kod="karta", summa=summa)],
                user_id=kassir.id if kassir else None,
                order_id=order.id,
                izoh="demo",
            )
        except kassa.KassaXato as e:
            sys.exit("MES refused the payment: " + "; ".join(e.xatolar))
        await db.commit()
        print(result.xabar)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1], Decimal(sys.argv[2])))
