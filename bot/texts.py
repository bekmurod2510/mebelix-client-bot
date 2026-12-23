"""Everything the customer reads in chat, in one place. Uzbek, Latin script."""

from bot import phone as phones

BTN_SHARE_CONTACT = "📱 Raqamni ulashish"
BTN_IN_CHAT = "📋 Chatda ko'rish"
BTN_IN_APP = "📱 Ilovada ochish"
BTN_REFRESH = "🔄 Qayta tekshirish"
BTN_BACK_TO_LIST = "⬅️ Buyurtmalar ro'yxati"
BTN_DETAILS = "📄 Batafsil"
BTN_ACTIVE = "⬅️ Faol buyurtmalar"
BTN_OPEN_3D = "🧊 3D modelni ochish"
MENU_BUTTON = "Buyurtmalar"

COMMANDS = [
    ("start", "Boshlash"),
    ("buyurtmalar", "Buyurtmalarim (chatda)"),
    ("ilova", "Ilovada ochish"),
    ("yordam", "Yordam"),
    ("chiqish", "Raqamni botdan uzish"),
]

WELCOME = (
    "Assalomu alaykum! 👋\n\n"
    "Bu bot orqali buyurtmalaringiz qaysi bosqichda ekanini, qancha to'laganingizni "
    "va qancha qolganini ko'rishingiz mumkin.\n\n"
    "Davom etish uchun pastdagi tugma orqali telefon raqamingizni ulashing."
)
NEED_CONTACT = "Avval telefon raqamingizni ulashing — pastdagi tugmani bosing."
NOT_YOUR_CONTACT = "Iltimos, o'zingizning raqamingizni pastdagi tugma orqali ulashing."
NOT_UZ_NUMBER = "Kechirasiz, hozircha faqat O'zbekiston raqamlari (+998) bilan ishlaymiz."
MES_DOWN = "Kechirasiz, tizim bilan bog'lanib bo'lmadi. Birozdan so'ng qayta urinib ko'ring."
ORDER_NOT_FOUND = "Buyurtma topilmadi."
APP_NOT_READY = "Ilova hozircha ochilmayapti. Birozdan so'ng qayta urinib ko'ring."
OPEN_APP = "Buyurtmalaringizni ilovada ko'rish uchun tugmani bosing 👇"
PICK_ORDER = "Batafsil ko'rish uchun buyurtmani tanlang 👇"
NO_FINISHED = "Tugallangan buyurtmalaringiz hozircha yo'q."
UNLINKED = "Raqamingiz botdan uzildi. Qayta ulash uchun /start buyrug'ini yuboring."
WAS_NOT_LINKED = "Raqamingiz botga ulanmagan. Boshlash uchun /start buyrug'ini yuboring."
UNKNOWN = "Tushunmadim. Buyruqlar ro'yxati uchun /yordam ni yuboring."
HELP = (
    "<b>Buyruqlar</b>\n"
    "/start — boshlash, buyurtmalar sonini ko'rish\n"
    "/buyurtmalar — buyurtmalar ro'yxati shu chatda\n"
    "/ilova — buyurtmalarni ilovada ochish\n"
    "/chiqish — telefon raqamini botdan uzish\n\n"
    "Buyurtmalar telefon raqamingiz bo'yicha topiladi. Raqam buyurtma berishda "
    "menejerga aytilgan raqam bilan bir xil bo'lishi kerak.\n\n"
    "To'lovingiz qabul qilinganda, buyurtmangiz holati o'zgarganda yoki uning 3D modeli tayyor "
    "bo'lganda bot sizga o'zi xabar yuboradi."
)


def linked(phone: str) -> str:
    return f"Rahmat! Raqamingiz tasdiqlandi: {phones.pretty(phone)} ✅"


def no_orders(phone: str) -> str:
    return (
        "Sizda hozircha buyurtmalar yo'q.\n\n"
        f"Qidirilgan raqam: {phones.pretty(phone)}. Agar buyurtma bergan bo'lsangiz, u boshqa "
        "raqamga rasmiylashtirilgan bo'lishi mumkin — menejerimizga murojaat qiling."
    )


def have_orders(count: int, finished: int) -> str:
    split = f" ({count - finished} tasi faol, {finished} tasi tugallangan)" if finished else ""
    return f"Sizda <b>{count} ta</b> buyurtma bor{split}.\n\nUlarni qayerda ko'rmoqchisiz?"


def btn_finished(count: int) -> str:
    return f"🗂 Tugallangan buyurtmalar ({count})"
