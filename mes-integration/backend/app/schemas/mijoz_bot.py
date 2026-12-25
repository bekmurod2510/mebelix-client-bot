"""Mijoz Telegram boti API'si sxemalari (`api/routes/mijoz_bot.py`).

Javoblarda faqat mijozga ko'rsatsa bo'ladigan maydonlar bor: bekor qilish sababi, texnolog,
fayllar va narx tarkibi bu yerga KIRMAYDI. Buyurtma izohi (`Order.notes`) 2026-12-23 dan
chiqadi — egasining qarori: menejer yozgan izohni mijoz ham ko'rsin.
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


class BotMahsulot(BaseModel):
    name: str
    count: int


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
    #: Ochiq 3D havola tokeni (`Order.share_token`): sahifa manzili `<MES manzili>/3d/{token}`
    #: (`api/routes/public.py`, kirishsiz ochiladi). Havolani MES xodimi ochmagan bo'lsa YOKI
    #: buyurtmada birorta ham 3D model bo'lmasa — `None`: modelsiz havola bo'sh sahifa ochardi.
    #: Ro'yxatda ham bor — bot havola ochilgani/yangilanganini shu yerdan bilib, mijozga yuboradi
    share_token: str | None
    #: Nima buyurtma qilingan (`.project` dagi mahsulotlar) — mijoz buyurtmasini raqamidan emas, shundan
    #: taniydi. Loyiha fayli hali yuklanmagan bo'lsa bo'sh
    mahsulotlar: list[BotMahsulot]


class BotMijoz(BaseModel):
    #: Shu telefonli mijoz bormi. `False` bo'lsa `buyurtmalar` bo'sh
    topildi: bool
    full_name: str | None
    buyurtmalar: list[BotBuyurtma]


class BotBosqich(BaseModel):
    """Bitta post bo'yicha bajarilish (skan hisoblagichlari yig'indisi)."""

    nom: str
    bajarildi: int
    jami: int


class BotTolov(BaseModel):
    """Kassa orderining shu buyurtmaga tushgan qismi. Manfiy — mijozga qaytarilgan."""

    sana: datetime
    summa: Decimal
    #: Pul qayerga tushgan: `naqd` | `karta` | `bank` (`KassaHisob.tur`)
    hisob_tur: str
    #: SHU to'lovdan keyin qolgan qarz (avans va oldingi to'lovlar ayirilgan); summa bo'sh — `None`
    qolgan: Decimal | None


class BotBuyurtmaBatafsil(BotBuyurtma):
    #: Menejer buyurtmaga yozgan izoh (`Order.notes`); bo'sh bo'lsa `None`
    izoh: str | None
    #: Buyurtma ochilganda qo'lda yozilgan avans (kassa ishga tushguncha bo'lgan davr)
    avans: Decimal
    #: Qo'lda yozilgan avansdan keyin qolgan qarz — `tolovlar[].qolgan` zanjirining boshi
    avans_qolgan: Decimal | None
    #: Ish boshlanguncha to'langan (zaklad). Ish boshlanmagan bo'lsa — hozirgacha to'langani
    boshlangunga_qadar: Decimal
    production_started_at: datetime | None
    completed_at: datetime | None
    delivered_at: datetime | None
    cancelled_at: datetime | None
    #: Kesish xaritasi bormi (kamida bitta list) — bor bo'lsa `/buyurtmalar/{id}/kroy` dan olinadi
    kroy_bor: bool
    bosqichlar: list[BotBosqich]
    tolovlar: list[BotTolov]


class BotKroyDetal(BaseModel):
    """Listdagi bitta katak: detal yoki ro'yxatga olingan atxot. O'lchamlar mm da, list burchagidan."""

    x: float
    y: float
    w: float
    h: float
    #: Detal raqami (`Part.label_num`, chekdagi bilan bir xil); atxotda `None`
    raqam: int | None
    nom: str
    #: Detal listda 90° burilgan holda joylashgan
    burilgan: bool
    atxot: bool


class BotKroyList(BaseModel):
    """Bitta kesish sxemasi."""

    no: int
    uzunlik: float
    eni: float
    #: Shu sxema bo'yicha nechta bir xil list kesiladi
    soni: int
    detallar: list[BotKroyDetal]


class BotKroyMaterial(BaseModel):
    nom: str
    listlar: list[BotKroyList]


class BotKroy(BaseModel):
    """Kesish xaritasi — FAQAT chizma: tsex holati (qaysi detal kesilgan), teshiklar, kromka,
    atxot yorliqlari va kesim chiziqlari bu yerga kirmaydi. Xarita yo'q bo'lsa `materiallar` bo'sh."""

    number: str
    materiallar: list[BotKroyMaterial]
