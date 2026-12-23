"""Turns MES answers into what a customer sees. Used by both the chat and the Mini App,
so an order looks the same in both places.

MES speaks in its internal terms (status codes, decimal strings, UTC timestamps); here they
become customer wording, whole so'm and Tashkent dates.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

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

#: Nothing more will happen to these orders. They are kept out of the way, in their own
#: closed section, and still open in full. "Tayyor" is NOT here: the customer still has to
#: collect it and may still owe money.
FINISHED = ("delivered", "cancelled")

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


def _day(value: str | None) -> str | None:
    """ISO date or UTC timestamp -> dd.mm.yyyy in Tashkent time."""
    if not value:
        return None
    if len(value) == 10:
        d = date.fromisoformat(value)
    else:
        d = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(TASHKENT).date()
    return d.strftime("%d.%m.%Y")


def _days_left(deadline: str | None) -> int | None:
    if not deadline:
        return None
    return (date.fromisoformat(deadline) - datetime.now(TASHKENT).date()).days


def order_brief(o: dict[str, Any]) -> dict[str, Any]:
    status = o["status"]
    active = status in ("draft", "technical_review", "production")
    return {
        "id": o["id"],
        "number": o["number"],
        "status": status,
        "status_text": STATUS.get(status, (o.get("status_label", status), "•"))[0],
        #: Still being made (decides whether the deadline countdown is shown)
        "active": active,
        #: Belongs in the closed "Tugallangan" section
        "finished": status in FINISHED,
        "created": _day(o["created_at"]),
        "deadline": _day(o["deadline"]),
        #: Only while the order is still being made; negative means the deadline has passed
        "days_left": _days_left(o["deadline"]) if active else None,
        "amount": _som(o["amount"]),
        "paid": _som(o["tolangan"]) or 0,
        "left": _som(o["qolgan"]),
        "progress": o["tayyorlik_foiz"],
        #: Address of the public 3D page, or None (see `MesClient._with_link`)
        "link3d": o.get("link_3d"),
    }


def order_list(data: dict[str, Any]) -> dict[str, Any]:
    orders = [order_brief(o) for o in data["buyurtmalar"]]
    live = [o for o in orders if o["status"] != "cancelled"]
    finished = sum(1 for o in orders if o["finished"])
    return {
        "full_name": data.get("full_name"),
        "orders": orders,
        "totals": {
            "count": len(orders),
            "active": len(orders) - finished,
            "finished": finished,
            "left": sum(o["left"] or 0 for o in live),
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
            "stages": [{"name": s["nom"], "done": s["bajarildi"], "total": s["jami"]} for s in o["bosqichlar"]],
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
            line += f" ({-o['days_left']} kun o'tdi)"
        elif o["days_left"] == 0:
            line += " (bugun)"
        else:
            line += f" ({o['days_left']} kun qoldi)"
    return line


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
        rows.append(f"Jami: {money(o['amount'])}")
        rows.append(f"To'langan: {money(o['paid'])}")
        if o["left"] is not None and o["status"] != "cancelled":
            rows.append("Qoldi: " + (money(o["left"]) if o["left"] > 0 else "to'liq to'langan ✅"))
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

    rows += ["", "<b>To'lov</b>", f"Jami: {money(o['amount'])}", f"To'langan: {money(o['paid'])}"]
    if o["deposit"] > 0:
        rows.append(f"  shundan ish boshlanguncha (zaklad): {money(o['deposit'])}")
    if o["left"] is not None and o["status"] != "cancelled":
        rows.append("Qoldi: " + (f"<b>{money(o['left'])}</b>" if o["left"] > 0 else "to'liq to'langan ✅"))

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
    rows = [f"Jami to'langan: {money(o['paid'])}"]
    if o["left"] is not None:
        rows.append(f"Qoldi: {money(o['left'])}" if o["left"] > 0 else "Buyurtma to'liq to'landi ✅")
    return rows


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


def chat_payment_corrected(o: dict[str, Any]) -> str:
    """The paid amount went DOWN: a refund, or a mistaken receipt was reversed. An earlier
    "payment received" message may now be wrong, so the customer is told the current figures."""
    rows = ["ℹ️ <b>To'lov ma'lumoti tuzatildi</b>", "", f"Buyurtma: <b>{_esc(o['number'])}</b>", *_balance_lines(o)]
    return "\n".join(rows)


def chat_status_changed(o: dict[str, Any]) -> str:
    emoji = STATUS.get(o["status"], ("", "•"))[1]
    return f"{emoji} <b>{_esc(o['number'])}</b> buyurtmangiz holati o'zgardi: <b>{o['status_text']}</b>"


def chat_link_3d(o: dict[str, Any]) -> str:
    """The 3D link was opened for this order, or replaced by a new one (the old one is dead then)."""
    return "\n".join([f"<b>{_esc(o['number'])}</b> buyurtmangizning 3D modeli tayyor.", "", *_link_lines(o)])
