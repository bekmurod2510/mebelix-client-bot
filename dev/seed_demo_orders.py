"""LOCAL TESTING ONLY: create a demo client with a few orders in a local MES database.

It runs INSIDE the MES api container, because it uses MES's own models and its own
payment function (so the numbers the bot shows come from real kassa rows):

    docker cp dev/seed_demo_orders.py mebelix-mes-system-api-1:/tmp/seed_demo_orders.py
    docker exec -e PYTHONPATH=/app/backend mebelix-mes-system-api-1 python /tmp/seed_demo_orders.py +998901234567

`dev/seed-last-linked.ps1` / `.sh` do the same for the number most recently linked in the bot.

It refuses to run unless MES has ENVIRONMENT=local. It is idempotent: a phone that
already has a client is left untouched.
"""

import asyncio
import re
import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from app.core.config import settings
from app.core.db import local_session
from app.crud.orders import crud_orders
from app.models import Client, Order, Part, PartRoute, Post, Product
from app.models.enums import OrderStatus, PostCode
from app.models.user import User
from app.modules.kassa import service as kassa
from app.services.giblab.models import DEFAULT_PROCESS_CODE
from sqlalchemy import or_, select

#: (post, share of the work already done) for the order that is "in production"
PRODUCTION_PROGRESS = [
    (PostCode.ARRA, 1.0),
    (PostCode.KROMKA, 0.7),
    (PostCode.PRISADKA, 0.3),
    (PostCode.UPAKOVKA, 0.0),
]
DONE_PROGRESS = [(code, 1.0) for code, _ in PRODUCTION_PROGRESS]


async def _order(
    db, client: Client, status: OrderStatus, amount: int, *, opened_days_ago: int, deadline_days: int, **extra
) -> Order:
    order = Order(
        number=await crud_orders.next_number(db),
        client_id=client.id,
        status=status,
        amount=Decimal(amount),
        deadline=date.today() + timedelta(days=deadline_days),
        **extra,
    )
    db.add(order)
    await db.flush()
    # Backdate so the list reads like a real history (the newest order is the least advanced).
    order.created_at = datetime.now(UTC) - timedelta(days=opened_days_ago)
    await db.flush()
    return order


async def _pay(db, order: Order, summa: int, hisob: str, kassir_id: int) -> None:
    """A real kassa receipt (PKO) allocated to the order. Card/bank needs no open cash shift."""
    await kassa.kirim(
        db,
        maqsad="avans",
        tolovlar=[kassa.Tolov(hisob_kod=hisob, summa=Decimal(summa))],
        user_id=kassir_id,
        order_id=order.id,
        izoh="demo",
    )
    # kassa rows are append-only and stamped with "now": pause so later timestamps
    # (e.g. production start) fall strictly after this payment.
    await asyncio.sleep(1.2)


async def _products(db, order: Order, items: list[tuple[str, int]], progress: list[tuple[PostCode, float]]) -> None:
    posts = {p.code: p for p in (await db.execute(select(Post).where(Post.is_deleted == False))).scalars()}  # noqa: E712
    for n, (name, parts) in enumerate(items, start=1):
        product = Product(order_id=order.id, code=f"{n:02d}", name=name, count=1)
        db.add(product)
        await db.flush()
        part = Part(
            order_id=order.id, product_id=product.id, code=f"{n:02d}_001", name=f"{name} detallari", count=parts
        )
        db.add(part)
        await db.flush()
        for seq, (code, share) in enumerate(progress, start=1):
            db.add(
                PartRoute(
                    order_id=order.id,
                    part_id=part.id,
                    post_id=posts[code].id,
                    seq=seq,
                    process_code=DEFAULT_PROCESS_CODE[code],
                    total_required=parts,
                    total_done=round(parts * share),
                )
            )
    await db.flush()


async def main(phone: str) -> None:
    if settings.ENVIRONMENT.value != "local":
        sys.exit("Refusing to seed: MES ENVIRONMENT is not 'local'.")
    if not re.fullmatch(r"\+998\d{9}", phone):
        sys.exit("Phone must look like +998901234567")

    async with local_session() as db:
        existing = (
            (await db.execute(select(Client).where(or_(Client.phone == phone, Client.phone_alt == phone))))
            .scalars()
            .first()
        )
        if existing is not None:
            print(f"Client with this phone already exists (id={existing.id}); nothing changed.")
            return
        kassir = (await db.execute(select(User).order_by(User.id))).scalars().first()
        if kassir is None:
            sys.exit("No user in MES yet (prestart did not run?)")

        client = Client(full_name="Demo Mijoz", phone=phone, address="Toshkent sh.", notes="demo (lokal sinov)")
        db.add(client)
        await db.flush()
        now = lambda: datetime.now(UTC)  # noqa: E731

        # Oldest first, so order numbers grow with time as they do in real life.

        # 1. Delivered and fully paid. `advance_payment` is the deposit written by hand when the
        #    order was opened (the pre-kassa way); it always counts as paid before the start.
        o1 = await _order(
            db, client, OrderStatus.DELIVERED, 18_250_000,
            opened_days_ago=60, deadline_days=-20, advance_payment=Decimal(8_000_000),
        )  # fmt: skip
        await _pay(db, o1, 10_250_000, "bank", kassir.id)
        o1.production_started_at = now() - timedelta(days=45)
        o1.completed_at = now() - timedelta(days=24)
        o1.delivered_at = now() - timedelta(days=20)
        await _products(db, o1, [("Kiyim shkafi", 22), ("Yozuv stoli", 9)], DONE_PROGRESS)

        # 2. Ready for pick-up, part of the money still owed
        o2 = await _order(
            db, client, OrderStatus.COMPLETED, 9_800_000,
            opened_days_ago=30, deadline_days=2, advance_payment=Decimal(4_000_000),
        )  # fmt: skip
        await _pay(db, o2, 3_000_000, "karta", kassir.id)
        o2.production_started_at = now() - timedelta(days=9)
        o2.completed_at = now() - timedelta(days=1)
        await _products(db, o2, [("Televizor tumbasi", 14)], DONE_PROGRESS)

        # 3. In production: deposit before the start, one more payment after it
        o3 = await _order(db, client, OrderStatus.PRODUCTION, 36_400_000, opened_days_ago=20, deadline_days=12)
        await _pay(db, o3, 15_000_000, "bank", kassir.id)
        o3.production_started_at = now()
        await db.flush()
        await asyncio.sleep(1.2)
        await _pay(db, o3, 6_000_000, "karta", kassir.id)
        await _products(
            db, o3, [("Oshxona mebeli", 48), ("Shkaf-kupe", 26), ("Yotoqxona komodi", 12)], PRODUCTION_PROGRESS
        )

        # 4. With the technologist, deposit paid
        o4 = await _order(db, client, OrderStatus.TECHNICAL_REVIEW, 22_000_000, opened_days_ago=6, deadline_days=28)
        await _pay(db, o4, 8_000_000, "karta", kassir.id)

        # 5. Just accepted, nothing paid yet
        await _order(db, client, OrderStatus.DRAFT, 14_500_000, opened_days_ago=2, deadline_days=35)

        await db.commit()
        print(f"Created client id={client.id} with 5 demo orders.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1]))
