"""Mijoz Telegram boti uchun FAQAT O'QISH API'si (`/mijoz-bot/*`).

Bot — alohida xizmat (alohida repo). Mijoz Telegramda o'z raqamini ulashadi, bot shu raqam
bo'yicha buyurtmalarni shu yerdan so'raydi. Kirish — xizmat tokeni (`MIJOZ_BOT_API_TOKEN`),
foydalanuvchi emas (MX Kroy naqshi, `modules/ombor/services/kroy_auth.py`): token sozlamadan
o'qiladi, bazaga murojaat yo'q.

* Bu modulda birorta ham yozuv yo'q. Telegram ↔ telefon bog'lanishi BOT bazasida turadi.
* Telefon so'rov TANASIDA (shuning uchun POST), manzilda emas — raqam kirish jurnaliga tushmasin.
* Buyurtma faqat SHU telefonli mijozniki bo'lsa ochiladi; aks holda 404 (403 emas: «bunday
  buyurtma bormi» degan savolga ham javob bermaymiz — `public.py` naqshi).
* 3D havola bu yerda OCHILMAYDI ham, yopilmaydi ham: bot faqat xodim ochgan tokenni
  (`Order.share_token`) o'qiydi. Ochish/yopish — `orders/bazis.py`, MES xodimi qo'lida.
* OpenAPI'ga kirmaydi (`include_in_schema=False`): frontend bu yo'llarni chaqirmaydi, generatsiya
  qilingan klient o'zgarmasin.
"""

import secrets
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, literal_column, or_, select
from sqlalchemy.orm import defer

from app.api.deps import SessionDep
from app.core.config import settings
from app.core.exceptions import NotFoundException
from app.models import ORDER_FAT_COLUMNS, Client, Order, OrderFile, PartRoute, Post, Product
from app.models.enums import ORDER_STATUS_LABELS, FileKind
from app.modules.kassa import service as kassa
from app.schemas.mijoz_bot import (
    BotBosqich,
    BotBuyurtma,
    BotBuyurtmaBatafsil,
    BotKroy,
    BotKroyDetal,
    BotKroyList,
    BotKroyMaterial,
    BotMahsulot,
    BotMijoz,
    BotTelefon,
    BotTolov,
)
from app.schemas.terminal import CutmapModel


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


async def _modelli(db: SessionDep, orders: list[Order]) -> set[int]:
    """Ochiq havolasi bor buyurtmalardan qaysilarida kamida bitta tirik 3D model (Bazis fayli) bor.

    Havola modelsiz ham ochiq qolishi mumkin (modellar keyin o'chirilgan) — bunday token mijozga
    BERILMAYDI: ochiq sahifa «Model hali yuklanmagan» degan bo'sh ekran ko'rsatardi."""
    ids = [o.id for o in orders if o.share_token]
    if not ids:
        return set()
    rows = await db.execute(
        select(OrderFile.order_id)
        .where(
            OrderFile.order_id.in_(ids),
            OrderFile.kind == FileKind.BAZIS,
            OrderFile.is_deleted == False,  # noqa: E712
        )
        .distinct()
    )
    return set(rows.scalars())


async def _mahsulotlar(db: SessionDep, order_ids: list[int]) -> dict[int, list[BotMahsulot]]:
    """Buyurtma → mahsulotlari. Loyiha fayli yuklanmagan buyurtma lug'atga kirmaydi."""
    if not order_ids:
        return {}
    rows = await db.execute(
        select(Product.order_id, Product.name, Product.count)
        .where(Product.order_id.in_(order_ids), Product.is_deleted == False)  # noqa: E712
        .order_by(Product.id)
    )
    out: dict[int, list[BotMahsulot]] = {}
    for order_id, name, count in rows.all():
        out.setdefault(order_id, []).append(BotMahsulot(name=name, count=count))
    return out


def _qator(
    order: Order, kassadan: Decimal, foiz: int | None, modelli: bool, mahsulotlar: list[BotMahsulot]
) -> BotBuyurtma:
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
        share_token=order.share_token if modelli else None,
        mahsulotlar=mahsulotlar,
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
    modelli = await _modelli(db, orders)
    mahsulotlar = await _mahsulotlar(db, ids)
    return BotMijoz(
        topildi=True,
        full_name=mijozlar[0].full_name,
        buyurtmalar=[
            _qator(o, paid.get(o.id, Decimal(0)), foiz.get(o.id), o.id in modelli, mahsulotlar.get(o.id, []))
            for o in orders
        ],
    )


@router.post("/buyurtmalar/{order_id}")
async def buyurtma(db: SessionDep, order_id: int, body: BotTelefon) -> BotBuyurtmaBatafsil:
    """Bitta buyurtma: izoh, summa va to'lovlar, mahsulotlar, postlar bo'yicha bajarilish."""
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
    qator = _qator(
        order,
        paid.get(order.id, Decimal(0)),
        foiz.get(order.id),
        order.id in await _modelli(db, [order]),
        (await _mahsulotlar(db, [order.id])).get(order.id, []),
    )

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

    # Har to'lovdan KEYIN qolgan qarz — mijoz qarzi qanday kamayib borganini ko'radi. Yashirilgan
    # storno juftligi yig'indisi nol, shuning uchun oxirgi qiymat ro'yxatdagi `qolgan` ga teng chiqadi.
    hisoblar = await db.execute(select(kassa.KassaHisob.kod, kassa.KassaHisob.tur))
    hisob_tur: dict[str, str] = {row.kod: row.tur for row in hisoblar}
    qoldi = None if order.amount is None else order.amount - avans
    avans_qolgan = None if qoldi is None else max(qoldi, Decimal(0))
    tarix: list[BotTolov] = []
    for t in tolovlar:
        if qoldi is not None:
            qoldi -= t.summa
        tarix.append(
            BotTolov(
                sana=t.sana,
                summa=t.summa,
                hisob_tur=hisob_tur.get(t.hisob, ""),
                qolgan=None if qoldi is None else max(qoldi, Decimal(0)),
            )
        )

    # Xarita ustunining o'zi tortilmaydi (yuzlab KB) — faqat «kamida bitta list bormi». Yuklanmagan
    # buyurtmada ustun JSON `null` (SQL NULL emas), shuning uchun `IS NOT NULL` bilan tekshirib bo'lmaydi.
    kroy_bor = bool(
        (
            await db.execute(
                select(func.jsonb_path_exists(Order.cutmap, literal_column("'$.materials[*].sheets[*]'"))).where(
                    Order.id == order.id
                )
            )
        ).scalar()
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
        izoh=(order.notes or "").strip() or None,
        avans=avans,
        avans_qolgan=avans_qolgan,
        boshlangunga_qadar=boshlangunga_qadar,
        production_started_at=order.production_started_at,
        completed_at=order.completed_at,
        delivered_at=order.delivered_at,
        cancelled_at=order.cancelled_at,
        kroy_bor=kroy_bor,
        bosqichlar=[BotBosqich(nom=n, bajarildi=int(d), jami=int(r)) for n, d, r in bosqichlar.all() if r],
        tolovlar=tarix,
    )


@router.post("/buyurtmalar/{order_id}/kroy")
async def kroy(db: SessionDep, order_id: int, body: BotTelefon) -> BotKroy:
    """Buyurtmaning kesish xaritasi — faqat chizma (list, detallar joyi, raqami va o'lchami).

    Batafsil javobdan ALOHIDA: xarita yuzlab KB bo'lishi mumkin, mijoz esa uni har safar ochmaydi.
    Xarita hali yo'q bo'lsa 200 va bo'sh `materiallar` — 404 faqat «buyurtma sizniki emas» uchun."""
    mijozlar = await _mijozlar(db, body.phone)
    row = (
        (
            await db.execute(
                select(Order.number, Order.cutmap).where(
                    Order.id == order_id,
                    Order.client_id.in_([m.id for m in mijozlar]),
                    Order.is_deleted == False,  # noqa: E712
                )
            )
        ).first()
        if mijozlar
        else None
    )
    if row is None:
        raise NotFoundException("Buyurtma topilmadi")
    number, cutmap = row
    model = CutmapModel.model_validate(cutmap) if cutmap else None
    return BotKroy(
        number=number,
        materiallar=[
            BotKroyMaterial(
                nom=m.name,
                listlar=[
                    BotKroyList(
                        no=s.no,
                        uzunlik=s.L,
                        eni=s.W,
                        soni=s.mult,
                        detallar=[
                            BotKroyDetal(
                                x=c.x,
                                y=c.y,
                                w=c.w,
                                h=c.h,
                                raqam=None if c.waste else c.num,
                                nom=c.name,
                                burilgan=c.rot,
                                atxot=c.waste,
                            )
                            for c in s.parts
                        ],
                    )
                    for s in m.sheets
                ],
            )
            for m in (model.materials if model else [])
            if m.sheets
        ],
    )
