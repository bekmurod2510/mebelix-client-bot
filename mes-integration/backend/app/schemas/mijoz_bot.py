"""Mijoz Telegram boti API'si sxemalari (`api/routes/mijoz_bot.py`).

Javoblarda faqat mijozga ko'rsatsa bo'ladigan maydonlar bor: ichki izoh, bekor qilish sababi,
texnolog, fayllar va narx tarkibi bu yerga KIRMAYDI.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field

from app.models.enums import OrderStatus
from app.schemas.users import validate_phone


def _phone_required(v: str) -> str:
    validate_phone(v)
    return v


class BotTelefon(BaseModel):
    """So'rov tanasi. Telefon manzilda emas, tanada — kirish jurnaliga tushmasin."""

    phone: Annotated[str, AfterValidator(_phone_required), Field(examples=["+998901234567"])]


class BotBuyurtma(BaseModel):
    """Ro'yxat qatori."""

    id: int
    number: str
    status: OrderStatus
    #: `ORDER_STATUS_LABELS` dagi ichki nom; mijozga ko'rinadigan matnni bot o'zi tanlaydi
    status_label: str
    created_at: datetime
    deadline: date | None
    #: Buyurtma summasi. `None` — hali narxlanmagan
    amount: Decimal | None
    #: Jami to'langan: qo'lda yozilgan avans + kassa orderlari (qaytarish va storno ayirilgan)
    tolangan: Decimal
    #: Qolgan qarz; summa bo'sh bo'lsa `None`
    qolgan: Decimal | None
    #: Marshrut bo'yicha bajarilgan ulush, 0..100. Marshrut hali yo'q bo'lsa `None`
    tayyorlik_foiz: int | None


class BotMijoz(BaseModel):
    #: Shu telefonli mijoz bormi. `False` bo'lsa `buyurtmalar` bo'sh
    topildi: bool
    full_name: str | None
    buyurtmalar: list[BotBuyurtma]


class BotMahsulot(BaseModel):
    name: str
    count: int


class BotBosqich(BaseModel):
    """Bitta post bo'yicha bajarilish (skan hisoblagichlari yig'indisi)."""

    nom: str
    bajarildi: int
    jami: int


class BotTolov(BaseModel):
    """Kassa orderining shu buyurtmaga tushgan qismi. Manfiy — mijozga qaytarilgan."""

    sana: datetime
    summa: Decimal


class BotBuyurtmaBatafsil(BotBuyurtma):
    #: Buyurtma ochilganda qo'lda yozilgan avans (kassa ishga tushguncha bo'lgan davr)
    avans: Decimal
    #: Ish boshlanguncha to'langan (zaklad). Ish boshlanmagan bo'lsa — hozirgacha to'langani
    boshlangunga_qadar: Decimal
    production_started_at: datetime | None
    completed_at: datetime | None
    delivered_at: datetime | None
    cancelled_at: datetime | None
    mahsulotlar: list[BotMahsulot]
    bosqichlar: list[BotBosqich]
    tolovlar: list[BotTolov]
