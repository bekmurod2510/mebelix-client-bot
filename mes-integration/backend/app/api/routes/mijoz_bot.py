"""Mijoz Telegram boti uchun FAQAT O'QISH API'si (`/mijoz-bot/*`).

Bot — alohida xizmat (alohida repo). Mijoz Telegramda o'z raqamini ulashadi, bot shu raqam
bo'yicha buyurtmalarni shu yerdan so'raydi. Kirish — xizmat tokeni (`MIJOZ_BOT_API_TOKEN`),
foydalanuvchi emas (MX Kroy naqshi, `modules/ombor/services/kroy_auth.py`): token sozlamadan
o'qiladi, bazaga murojaat yo'q.

* Bu modulda birorta ham yozuv yo'q. Telegram ↔ telefon bog'lanishi BOT bazasida turadi.
* Telefon so'rov TANASIDA (shuning uchun POST), manzilda emas — raqam kirish jurnaliga tushmasin.
* Buyurtma faqat SHU telefonli mijozniki bo'lsa ochiladi; aks holda 404 (403 emas: «bunday
  buyurtma bormi» degan savolga ham javob bermaymiz — `public.py` naqshi).
* OpenAPI'ga kirmaydi (`include_in_schema=False`): frontend bu yo'llarni chaqirmaydi, generatsiya
  qilingan klient o'zgarmasin.
"""

import secrets
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import defer

from app.api.deps import SessionDep
from app.core.config import settings
from app.core.exceptions import NotFoundException
from app.models import ORDER_FAT_COLUMNS, Client, Order, PartRoute, Post, Product
from app.models.enums import ORDER_STATUS_LABELS
from app.modules.kassa import service as kassa
from app.schemas.mijoz_bot import (
    BotBosqich,
    BotBuyurtma,
    BotBuyurtmaBatafsil,
    BotMahsulot,
    BotMijoz,
    BotTelefon,
    BotTolov,
)


async def bot_token(request: Request) -> None:
    want = settings.MIJOZ_BOT_API_TOKEN
    if not want:
        raise HTTPException(status_code=503, detail="Mijoz boti API'si sozlanmagan (MIJOZ_BOT_API_TOKEN)")
    got = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not secrets.compare_digest(got.encode(), want.encode()):
        raise HTTPException(status_code=401, detail="Token noto'g'ri")


router = APIRouter(prefix="/mijoz-bot", tags=["mijoz-bot"], dependencies=[Depends(bot_token)], include_in_schema=False)


async def _mijozlar(db: SessionDep, phone: str) -> list[Client]:
    """Shu telefonli mijoz(lar). Bitta raqam ikki kartochkada turgan bo'lishi mumkin — hammasi olinadi."""
    q = (
        select(Client)
        .where(
            Client.is_deleted == False,  # noqa: E712
            or_(Client.phone == phone, Client.phone_alt == phone),
        )
        .order_by(Client.id)
    )
    return list((await db.execute(q)).scalars())


async def _tayyorlik(db: SessionDep, order_ids: list[int]) -> dict[int, int]:
    """Buyurtma → bajarilgan ulush (0..100). Marshruti yo'q buyurtma lug'atga kirmaydi."""
    if not order_ids:
        return {}
    rows = await db.execute(
        select(PartRoute.order_id, func.sum(PartRoute.total_done), func.sum(PartRoute.total_required))
        .where(
            PartRoute.order_id.in_(order_ids),
            PartRoute.is_enabled == True,  # noqa: E712
            PartRoute.is_deleted == False,  # noqa: E712
        )
        .group_by(PartRoute.order_id)
    )
    return {oid: min(100, int(done * 100 // req)) for oid, done, req in rows.all() if req}


def _qator(order: Order, kassadan: Decimal, foiz: int | None) -> BotBuyurtma:
    tolangan = (order.advance_payment or Decimal(0)) + kassadan
    return BotBuyurtma(
        id=order.id,
        number=order.number,
        status=order.status,
        status_label=ORDER_STATUS_LABELS[order.status],
        created_at=order.created_at,
        deadline=order.deadline,
        amount=order.amount,
        tolangan=tolangan,
        qolgan=None if order.amount is None else max(order.amount - tolangan, Decimal(0)),
        tayyorlik_foiz=foiz,
    )


@router.post("/buyurtmalar")
async def buyurtmalar(db: SessionDep, body: BotTelefon) -> BotMijoz:
    """Telefon bo'yicha mijoz va uning buyurtmalari (yangisi birinchi)."""
    mijozlar = await _mijozlar(db, body.phone)
    if not mijozlar:
        return BotMijoz(topildi=False, full_name=None, buyurtmalar=[])
    orders = list(
        (
            await db.execute(
                select(Order)
                .options(*(defer(c) for c in ORDER_FAT_COLUMNS))
                .where(
                    Order.client_id.in_([m.id for m in mijozlar]),
                    Order.is_deleted == False,  # noqa: E712
                )
                .order_by(Order.created_at.desc(), Order.id.desc())
            )
        ).scalars()
    )
    ids = [o.id for o in orders]
    paid = await kassa.tolangan(db, ids)
    foiz = await _tayyorlik(db, ids)
    return BotMijoz(
        topildi=True,
        full_name=mijozlar[0].full_name,
        buyurtmalar=[_qator(o, paid.get(o.id, Decimal(0)), foiz.get(o.id)) for o in orders],
    )


@router.post("/buyurtmalar/{order_id}")
async def buyurtma(db: SessionDep, order_id: int, body: BotTelefon) -> BotBuyurtmaBatafsil:
    """Bitta buyurtma: summa va to'lovlar, mahsulotlar, postlar bo'yicha bajarilish."""
    mijozlar = await _mijozlar(db, body.phone)
    order = (
        (
            await db.execute(
                select(Order)
                .options(*(defer(c) for c in ORDER_FAT_COLUMNS))
                .where(
                    Order.id == order_id,
                    Order.client_id.in_([m.id for m in mijozlar]),
                    Order.is_deleted == False,  # noqa: E712
                )
            )
        ).scalar_one_or_none()
        if mijozlar
        else None
    )
    if order is None:
        raise NotFoundException("Buyurtma topilmadi")

    paid = await kassa.tolangan(db, [order.id])
    foiz = await _tayyorlik(db, [order.id])
    qator = _qator(order, paid.get(order.id, Decimal(0)), foiz.get(order.id))

    # Storno juftligi (xato order + uni bekor qilgan teskari order) mijozga ko'rsatilmaydi:
    # yig'indisi nol, lekin ro'yxatda «to'ladingiz / qaytarildi» bo'lib chalkashtiradi.
    qatorlar = await kassa.buyurtma_tolovlari(db, order.id)
    storno_ids = [t.kassa_order_id for t in qatorlar if t.storno]
    bekor: set[int] = set()
    if storno_ids:
        rows = await db.execute(select(kassa.KassaOrder.storno_of_id).where(kassa.KassaOrder.id.in_(storno_ids)))
        bekor = {i for i in rows.scalars() if i is not None}
    tolovlar = [t for t in qatorlar if not t.storno and t.kassa_order_id not in bekor]

    avans = order.advance_payment or Decimal(0)
    boshlandi = order.production_started_at
    if boshlandi is None:
        boshlangunga_qadar = qator.tolangan
    else:
        boshlangunga_qadar = avans + sum((t.summa for t in tolovlar if t.sana < boshlandi), Decimal(0))

    mahsulotlar = await db.execute(
        select(Product.name, Product.count)
        .where(Product.order_id == order.id, Product.is_deleted == False)  # noqa: E712
        .order_by(Product.id)
    )
    bosqichlar = await db.execute(
        select(Post.name, func.sum(PartRoute.total_done), func.sum(PartRoute.total_required))
        .join(Post, Post.id == PartRoute.post_id)
        .where(
            PartRoute.order_id == order.id,
            PartRoute.is_enabled == True,  # noqa: E712
            PartRoute.is_deleted == False,  # noqa: E712
        )
        .group_by(Post.id, Post.name, Post.order_index)
        .order_by(Post.order_index)
    )
    return BotBuyurtmaBatafsil(
        **qator.model_dump(),
        avans=avans,
        boshlangunga_qadar=boshlangunga_qadar,
        production_started_at=order.production_started_at,
        completed_at=order.completed_at,
        delivered_at=order.delivered_at,
        cancelled_at=order.cancelled_at,
        mahsulotlar=[BotMahsulot(name=n, count=c) for n, c in mahsulotlar.all()],
        bosqichlar=[BotBosqich(nom=n, bajarildi=int(d), jami=int(r)) for n, d, r in bosqichlar.all() if r],
        tolovlar=[BotTolov(sana=t.sana, summa=t.summa) for t in tolovlar],
    )
