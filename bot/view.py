"""Turns MES answers into what a customer sees. Used by both the chat and the Mini App,
so an order looks the same in both places.

MES speaks in its internal terms (status codes, decimal strings, UTC timestamps); here they
become customer wording, whole so'm and Tashkent dates.
"""

import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from bot.contact import Contact

#: Uzbekistan has no daylight saving time, so a fixed offset is exact.
TASHKENT = timezone(timedelta(hours=5))

#: The normal path of an order, in order. `cancelled` is outside it.
STEPS = ["draft", "technical_review", "production", "completed", "delivered"]

#: MES status -> (customer wording, emoji for chat)
STATUS = {
    "draft": ("Qabul qilindi", "📝"),
    "technical_review": ("Loyihalanmoqda", "📐"),
    "production": ("Ishlab chiqarilmoqda", "🛠"),
    "completed": ("Tayyor", "✅"),
    "delivered": ("Topshirildi", "📦"),
    "cancelled": ("Bekor qilingan", "❌"),
}

#: One plain sentence per stage: what is happening now, or what the customer should do
HINT = {
    "draft": "Buyurtmangiz rasmiylashtirilmoqda.",
    "technical_review": "Mutaxassisimiz mebelingizning chizmasini tayyorlayapti.",
    "production": "Mebelingiz sexda yasalmoqda.",
    "completed": "Mebelingiz tayyor. Olib ketish yoki yetkazib berish uchun biz bilan bog'laning.",
    "delivered": "Mebelingiz topshirilgan.",
    "cancelled": "Savolingiz bo'lsa, biz bilan bog'laning.",
}

#: Nothing more will be made or changed on these orders
FINISHED = ("delivered", "cancelled")

#: Workshop posts as MES names them -> what is done there, in words a customer knows.
#: A post that is not listed keeps its MES name.
POST = {
    "arra": "Kesish",
    "kromka": "Chetlarini qoplash",
    "oval kromka": "Egri chetlarini qoplash",
    "prisadka": "Teshik ochish",
    "rover": "Shakl berish",
    "stolyarka": "Duradgorlik ishlari",
    "bo'yoq": "Bo'yash",
    "saralash": "Saralash",
    "qadoqlash": "Qadoqlash",
    "tmo": "Omborga joylash",
}

MONTHS = "yanvar fevral mart aprel may iyun iyul avgust sentabr oktabr noyabr dekabr".split()

#: Which MES timestamp says when an order reached a step (there is none for "technical_review")
STEP_DATE = {
    "draft": "created_at",
    "production": "production_started_at",
    "completed": "completed_at",
    "delivered": "delivered_at",
}

#: Where the money was received (`KassaHisob.tur` in MES) -> customer wording
METHOD = {"naqd": "Naqd", "karta": "Karta", "bank": "Bank o'tkazmasi"}


def _som(value: str | None) -> int | None:
    return None if value is None else int(Decimal(value).to_integral_value())


def _local_date(value: str) -> date:
    if len(value) == 10:
        return date.fromisoformat(value)
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(TASHKENT).date()


def _day(value: str | None) -> str | None:
    """ISO date or UTC timestamp -> dd.mm.yyyy in Tashkent time."""
    if not value:
        return None
    return _local_date(value).strftime("%d.%m.%Y")


def _days_left(deadline: str | None) -> int | None:
    if not deadline:
        return None
    return (date.fromisoformat(deadline) - datetime.now(TASHKENT).date()).days


def _day_words(iso: str | None) -> str | None:
    """2027-01-22 -> 22-yanvar; with the year when it is far enough away to be unclear."""
    if not iso:
        return None
    d = date.fromisoformat(iso)
    words = f"{d.day}-{MONTHS[d.month - 1]}"
    return words if abs((d - datetime.now(TASHKENT).date()).days) < 300 else f"{d.year}-yil {words}"


def _title(products: list[dict[str, Any]] | None) -> str | None:
    """What was ordered, in a few words: "Yotoqxona shkafi, Karavot". None while MES has no products.

    Designers often number the products of an order ("01 shkaf", "02 shkaf"). The numbers mean
    nothing to a customer, so they are dropped and equal names counted: "Shkaf (2 ta)". Only when
    one starts with a zero, so that "3 eshikli shkaf" and "12 kishilik stol" keep theirs.
    """
    products = products or []
    numbered = any(re.match(r"0\d\s", p["name"].strip()) for p in products)
    counts: dict[str, int] = {}
    for p in products:
        name = p["name"].strip()
        if numbered:
            name = re.sub(r"^\d\d\s+", "", name)
        if name:
            name = name[0].upper() + name[1:]
            counts[name] = counts.get(name, 0) + p["count"]
    names = [f"{name} ({n} ta)" if n > 1 else name for name, n in counts.items()]
    if len(names) > 3:
        names = [*names[:2], f"yana {len(names) - 2} xil"]
    return ", ".join(names) or None


def _post(name: str) -> str:
    return POST.get(name.strip().lower().replace("\u2018", "'").replace("\u2019", "'").replace("\u02bb", "'"), name)


def order_brief(o: dict[str, Any]) -> dict[str, Any]:
    status = o["status"]
    active = status in ("draft", "technical_review", "production")
    left = _som(o["qolgan"])
    #: A draft's price is not agreed yet and a cancelled order is not owed for
    owed = (left or 0) if status not in ("draft", "cancelled") else 0
    return {
        "id": o["id"],
        "number": o["number"],
        "title": _title(o.get("mahsulotlar")),
        "status": status,
        "status_text": STATUS.get(status, (o.get("status_label", status), "•"))[0],
        #: Still being made (decides whether the deadline countdown is shown)
        "active": active,
        #: What is happening, in one sentence
        "hint": HINT.get(status, ""),
        #: The price and deadline are agreed (the manager has confirmed the order)
        "confirmed": status != "draft",
        #: Belongs in the closed "Tugallangan" section: nothing more to happen AND nothing to pay.
        #: A delivered order that is not paid off stays in view, or its debt would be hidden.
        "finished": status in FINISHED and owed == 0,
        "created": _day(o["created_at"]),
        "created_words": _day_words(_local_date(o["created_at"]).isoformat()),
        "deadline": _day(o["deadline"]),
        "deadline_iso": o["deadline"],
        "deadline_words": _day_words(o["deadline"]),
        #: Only while the order is still being made; negative means the deadline has passed
        "days_left": _days_left(o["deadline"]) if active else None,
        "amount": _som(o["amount"]),
        "paid": _som(o["tolangan"]) or 0,
        "left": left,
        #: What the customer has to pay for this order; the total is the sum of exactly these
        "owed": owed,
        "progress": o["tayyorlik_foiz"],
        #: Address of the public 3D page, or None (see `MesClient._with_link`)
        "link3d": o.get("link_3d"),
    }


def order_list(data: dict[str, Any]) -> dict[str, Any]:
    # What waits for the customer comes first: ready to collect, or delivered and not paid off.
    # The sort is stable, so within each group the order from MES is kept.
    orders = sorted((order_brief(o) for o in data["buyurtmalar"]), key=lambda o: o["active"] or o["finished"])
    finished = sum(1 for o in orders if o["finished"])
    return {
        "full_name": data.get("full_name"),
        "orders": orders,
        "totals": {
            "count": len(orders),
            "active": len(orders) - finished,
            "finished": finished,
            "left": sum(o["owed"] for o in orders),
        },
    }


def order_detail(o: dict[str, Any]) -> dict[str, Any]:
    out = order_brief(o)
    status = o["status"]
    at = STEPS.index(status) if status in STEPS else -1
    finished = status == STEPS[-1]
    out.update(
        {
            "note": o.get("izoh"),
            "deposit": _som(o["boshlangunga_qadar"]) or 0,
            "advance": _som(o["avans"]) or 0,
            #: What was still owed after the hand-written advance; the payments continue from it
            "advance_left": _som(o.get("avans_qolgan")),
            "started": _day(o["production_started_at"]),
            "completed": _day(o["completed_at"]),
            "delivered": _day(o["delivered_at"]),
            "cancelled": _day(o["cancelled_at"]),
            "steps": [
                {
                    "text": STATUS[key][0],
                    "state": "todo" if at < 0 or i > at else ("current" if i == at and not finished else "done"),
                    #: When the order got here; None for a step not reached or with no timestamp in MES
                    "date": _day(o.get(STEP_DATE[key])) if key in STEP_DATE and 0 <= i <= at else None,
                }
                for i, key in enumerate(STEPS)
            ],
            "products": [{"name": p["name"], "count": p["count"]} for p in o["mahsulotlar"]],
            "stages": [{"name": _post(s["nom"]), "done": s["bajarildi"], "total": s["jami"]} for s in o["bosqichlar"]],
            "payments": [
                {
                    "date": _day(t["sana"]),
                    "amount": _som(t["summa"]),
                    "method": METHOD.get(t.get("hisob_tur") or ""),
                    #: Still owed right after this payment
                    "left": _som(t.get("qolgan")),
                }
                for t in o["tolovlar"]
            ],
            "has_cutmap": bool(o.get("kroy_bor")),
        }
    )
    return out


def cutmap(data: dict[str, Any]) -> dict[str, Any]:
    """The cutting map as the Mini App draws it: sheets per material, parts as rectangles in mm."""

    def mm(value: float) -> float:
        return round(value, 1)

    return {
        "number": data["number"],
        "materials": [
            {
                "name": m["nom"],
                "sheets": [
                    {
                        "no": s["no"],
                        "length": mm(s["uzunlik"]),
                        "width": mm(s["eni"]),
                        #: How many identical sheets are cut to this drawing
                        "count": s["soni"],
                        "parts": [
                            {
                                "x": mm(c["x"]),
                                "y": mm(c["y"]),
                                "w": mm(c["w"]),
                                "h": mm(c["h"]),
                                "num": c["raqam"],
                                "name": c["nom"],
                                "rot": c["burilgan"],
                                "waste": c["atxot"],
                            }
                            for c in s["detallar"]
                        ],
                    }
                    for s in m["listlar"]
                ],
            }
            for m in data["materiallar"]
        ],
    }


# ───────────────────────── chat rendering (Telegram HTML) ─────────────────────────


def money(value: int | None) -> str:
    return "—" if value is None else f"{value:,}".replace(",", " ") + " so'm"


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _status_line(o: dict[str, Any]) -> str:
    line = o["status_text"]
    if o["status"] == "production" and o["progress"] is not None:
        line += f" · {o['progress']}%"
    return line


def _deadline_line(o: dict[str, Any]) -> str | None:
    if not o["deadline"]:
        return None
    line = f"Muddat: {o['deadline']}"
    if o["days_left"] is not None:
        if o["days_left"] < 0:
            line += " (muddat o'tgan)"
        elif o["days_left"] == 0:
            line += " (bugun)"
        else:
            line += f" ({o['days_left']} kun qoldi)"
    return line


def _money_rows(o: dict[str, Any]) -> list[str]:
    """Price, paid, left. "Qoldi" is shown exactly when it counts towards the total."""
    if o["amount"] is None:
        rows = ["Narxi: hali belgilanmagan"]
    elif not o["confirmed"]:
        rows = [f"Narxi: {money(o['amount'])} (hali tasdiqlanmagan)"]
    else:
        rows = [f"Jami: {money(o['amount'])}"]
    if o["paid"] or o["confirmed"]:
        rows.append(f"To'langan: {money(o['paid'])}")
    return rows


def _left_row(o: dict[str, Any], bold: bool = False) -> list[str]:
    if o["owed"]:
        return ["Qoldi: " + (f"<b>{money(o['owed'])}</b>" if bold else money(o["owed"]))]
    paid_off = o["confirmed"] and o["status"] != "cancelled" and o["left"] == 0
    return ["To'liq to'langan ✅"] if paid_off else []


def chat_list(listing: dict[str, Any], finished: bool = False) -> list[str]:
    """One section of the order list as one or more messages (Telegram caps a message at 4096
    characters): the orders still in progress, or with `finished` the closed ones."""
    blocks = []
    for o in listing["orders"]:
        if o["finished"] != finished:
            continue
        emoji = STATUS.get(o["status"], ("", "•"))[1]
        rows = [f"{emoji} <b>{_esc(o['number'])}</b> · {_status_line(o)}"]
        if (d := _deadline_line(o)) and o["active"]:
            rows.append(d)
        rows += _money_rows(o) + _left_row(o)
        blocks.append("\n".join(rows))

    totals = listing["totals"]
    if finished:
        head = f"<b>Tugallangan buyurtmalar: {totals['finished']} ta</b>"
    else:
        head = f"<b>Faol buyurtmalar: {totals['active']} ta</b>" if blocks else "<b>Faol buyurtmalaringiz yo'q.</b>"
        if totals["left"] > 0:
            head += f"\nUmumiy qoldiq: <b>{money(totals['left'])}</b>"
    messages, current = [], head
    for block in blocks:
        if len(current) + len(block) + 2 > 3800:
            messages.append(current)
            current = block
        else:
            current += "\n\n" + block
    messages.append(current)
    return messages


def _payment_line(label: str, amount: int, left: int | None) -> str:
    line = f"{label} — {money(amount)}" if amount >= 0 else f"{label} — qaytarildi: {money(-amount)}"
    if left is not None:
        line += f" (qoldi: {money(left)})" if left > 0 else " (to'liq to'landi)"
    return line


def chat_detail(o: dict[str, Any]) -> str:
    emoji = STATUS.get(o["status"], ("", "•"))[1]
    rows = [f"{emoji} <b>{_esc(o['number'])}</b>", f"Holati: <b>{_status_line(o)}</b>"]
    if o["created"]:
        rows.append(f"Qabul qilingan: {o['created']}")
    if (d := _deadline_line(o)) and o["status"] != "cancelled":
        rows.append(d)
    for label, key in (
        ("Ish boshlangan", "started"),
        ("Tayyor bo'lgan", "completed"),
        ("Topshirilgan", "delivered"),
        ("Bekor qilingan", "cancelled"),
    ):
        if o[key]:
            rows.append(f"{label}: {o[key]}")
    if o["note"]:
        rows += ["", f"<b>Izoh:</b> {_esc(o['note'][:700])}"]

    rows += ["", "<b>To'lov</b>", *_money_rows(o)]
    if 0 < o["deposit"] < o["paid"]:
        rows.append(f"  shundan ish boshlanguncha (zaklad): {money(o['deposit'])}")
    rows += _left_row(o, bold=True)

    history = []
    if o["advance"] > 0:
        history.append(_payment_line("Boshlang'ich to'lov", o["advance"], o["advance_left"]))
    for p in o["payments"]:
        label = p["date"] + (f" · {p['method']}" if p["method"] else "")
        history.append(_payment_line(label, p["amount"], p["left"]))
    if history:
        rows += ["", "<b>To'lovlar tarixi</b>", *history]

    if o["stages"]:
        rows += ["", "<b>Ishlab chiqarish</b>"]
        rows += [f"{_esc(s['name'])} — {s['done'] * 100 // s['total']}%" for s in o["stages"] if s["total"]]

    if o["products"]:
        rows += ["", "<b>Mahsulotlar</b>"]
        rows += [f"• {_esc(p['name'])}" + (f" × {p['count']}" if p["count"] > 1 else "") for p in o["products"][:30]]

    if o["has_cutmap"]:
        rows += ["", "📐 Kesish xaritasi (kroy) ilovada ko'rinadi."]
    if o["link3d"]:
        rows += ["", *_link_lines(o)]
    return "\n".join(rows)[:4000]


def _link_lines(o: dict[str, Any]) -> list[str]:
    """The 3D link as plain text, so it can be copied and survives forwarding the message."""
    return [
        f"🧊 <b>3D model:</b> {_esc(o['link3d'])}",
        "Havola ochiq — kimga yuborsangiz, u ham ko'ra oladi.",
    ]


# ───────────────────────── notifications ─────────────────────────


def _balance_lines(o: dict[str, Any]) -> list[str]:
    return [f"Jami to'langan: {money(o['paid'])}", *_left_row(o)]


def chat_payment(o: dict[str, Any], received: int) -> str:
    """`o` is an order as `order_brief` gives it; `received` is how much the paid amount grew."""
    rows = [
        "✅ <b>To'lovingiz qabul qilindi</b>",
        "",
        f"Buyurtma: <b>{_esc(o['number'])}</b>",
        f"To'landi: <b>{money(received)}</b>",
        *_balance_lines(o),
    ]
    return "\n".join(rows)


def chat_payment_corrected(o: dict[str, Any], less: int) -> str:
    """The paid amount went DOWN: a refund, or a mistaken receipt was reversed. An earlier
    "payment received" message may now be wrong, so the customer is told the current figures."""
    rows = [
        "ℹ️ <b>To'lov ma'lumoti tuzatildi</b>",
        "",
        f"Buyurtma: <b>{_esc(o['number'])}</b>",
        f"Hisobdan chiqarildi: <b>{money(less)}</b>",
        *_balance_lines(o),
    ]
    return "\n".join(rows)


def contact_line(contact: Contact) -> str:
    """The number as text: Telegram makes it tappable, so one tap offers to call."""
    return f"📞 Biz bilan bog'lanish: {_esc(contact.phone_text)}" if contact.phone else ""


def chat_status_changed(o: dict[str, Any], contact: Contact) -> str:
    """The new stage. When it leaves the customer with something to do or to ask (ready,
    delivered, cancelled), it also says what they owe and how to reach the workshop."""
    emoji = STATUS.get(o["status"], ("", "•"))[1]
    rows = [f"{emoji} <b>{_esc(o['number'])}</b> buyurtmangiz holati o'zgardi: <b>{o['status_text']}</b>"]
    if o["status"] == "completed":
        rows += ["", o["hint"]]
    if o["status"] in ("completed", "delivered") and o["left"] is not None:
        rows += ["", *_left_row(o, bold=True)]
    if o["status"] == "cancelled" and o["paid"] > 0:
        rows += ["", f"Siz to'lagan summa: <b>{money(o['paid'])}</b>", "Bu pul bo'yicha biz bilan bog'laning."]
    if o["status"] in ("completed", "delivered", "cancelled") and (line := contact_line(contact)):
        rows += ["", line]
    return "\n".join(rows)


def chat_new_order(o: dict[str, Any]) -> str:
    """The manager confirmed an order. MES lets that happen before there is a price."""
    price = money(o["amount"]) if o["amount"] is not None else "keyinroq belgilanadi"
    rows = [f"🆕 <b>Buyurtmangiz qabul qilindi: {_esc(o['number'])}</b>", "", f"Narxi: <b>{price}</b>"]
    if o["deadline"]:
        rows.append(f"Muddat: <b>{o['deadline']}</b>")
    return "\n".join(rows)


def chat_price_changed(o: dict[str, Any], before: int | None) -> str:
    number = _esc(o["number"])
    if before is None:
        rows = [f"💰 <b>{number}</b> buyurtmangizning narxi belgilandi: <b>{money(o['amount'])}</b>"]
    else:
        rows = [f"💰 <b>{number}</b> buyurtmangizning narxi o'zgardi", "", f"Oldin: {money(before)}"]
        rows.append(f"Endi: <b>{money(o['amount'])}</b>")
    return "\n".join(rows + _left_row(o))


def chat_deadline_changed(o: dict[str, Any], before: str | None) -> str:
    """`before` is an ISO date, or None when there was no deadline yet."""
    number = _esc(o["number"])
    if before is None:
        return f"📅 <b>{number}</b> buyurtmangizning muddati belgilandi: <b>{o['deadline']}</b>"
    head = f"📅 <b>{number}</b> buyurtmangizning muddati o'zgardi"
    return "\n".join([head, "", f"Oldin: {_day(before)}", f"Endi: <b>{o['deadline']}</b>"])


def chat_contact(contact: Contact) -> str:
    rows = ["<b>Biz bilan bog'lanish</b>", ""]
    if contact.phone:
        rows.append(f"📞 {_esc(contact.phone_text)}")
    if contact.telegram:
        rows.append(f"✈️ @{_esc(contact.telegram)}")
    if contact.address:
        rows.append(f"📍 {_esc(contact.address)}")
    if contact.hours:
        rows.append(f"🕘 {_esc(contact.hours)}")
    return "\n".join(rows)


def chat_pay(contact: Contact) -> str:
    rows = ["<b>Qanday to'lash mumkin</b>"]
    if contact.card:
        # <code>: one tap copies the number
        rows += ["", "💳 Karta orqali:", f"<code>{_esc(contact.card)}</code>"]
        if contact.card_holder:
            rows.append(_esc(contact.card_holder))
    if contact.address:
        rows += ["", "🏠 Sexga kelib:", _esc(contact.address)]
        if contact.hours:
            rows.append(_esc(contact.hours))
    rows += ["", "To'lovingiz qabul qilingach, shu yerga xabar keladi."]
    return "\n".join(rows)


def chat_link_3d(o: dict[str, Any]) -> str:
    """The 3D link was opened for this order, or replaced by a new one (the old one is dead then)."""
    return "\n".join([f"<b>{_esc(o['number'])}</b> buyurtmangizning 3D modeli tayyor.", "", *_link_lines(o)])
