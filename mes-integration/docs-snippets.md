# Text added to the MES docs

These are the passages added to the hand-maintained MES docs for this change (Uzbek, as the docs are).

## docs/03-backend-api.md

In the router listing, after the `public_router` line:

```python
router.include_router(mijoz_bot_router)  # xizmat tokeni (MIJOZ_BOT_API_TOKEN) — mijoz Telegram boti, faqat o'qish
```

New section (placed before the `audit.py` section):

### `backend/app/api/routes/mijoz_bot.py` — Mijoz Telegram boti API'si (xizmat tokeni, faqat o'qish)

**Maqsadi:** Mijoz Telegram boti — alohida xizmat (alohida repo, `mebelix-client-bot`). Mijoz Telegramda o'z raqamini ulashadi, bot shu raqam bo'yicha buyurtmalar holati, to'lovlari, kesish xaritasi va 3D havolasini shu yerdan so'raydi. Kirish foydalanuvchi nomidan emas — **xizmat tokeni** bilan (`Authorization: Bearer <MIJOZ_BOT_API_TOKEN>`, MX Kroy naqshi): token sozlamadan o'qiladi va `secrets.compare_digest` bilan solishtiriladi, bazaga murojaat yo'q. Token bo'sh bo'lsa butun modul **503**, noto'g'ri bo'lsa **401**. Shu sababli router `_protected` dan TASHQARIDA ulanadi (`api/router.py`).

| Metod | Path | Rol | Izoh |
|

---

## docs/07-infra-devops.md

New row in the environment variable table:

| Variable | Default | Meaning |
|---|---|---|
| `MIJOZ_BOT_API_TOKEN` | `""` (bo'sh) | Mijoz Telegram boti (alohida xizmat, `mebelix-client-bot` reposi) → MES xizmat tokeni: `/api/v1/mijoz-bot/*`, faqat o'qish (`docs/03` dagi `mijoz_bot.py` bo'limi). Bot `.env` ida `MES_API_TOKEN` shu qiymat. Bo'sh — API o'chiq (503). Yasash: `openssl rand -hex 32` |

---

## docs/13-bazis-3d.md

New paragraph at the end of §5 «Havola himoyasi» (after the `public.py` sentence):

**Mijoz Telegram boti havolani O'ZI yuboradi** (2026-12-23). Bot (`mebelix-client-bot`,
alohida xizmat) `share_token` ni o'zining faqat-o'qish API'sidan oladi
(`api/routes/mijoz_bot.py`, `docs/03`) va `<MES manzili>/3d/{token}` havolasini
buyurtma egasiga chatda va ilovada beradi; mijoz uni oilasiga yoki ustaga uzatadi.
Bot havolani OCHMAYDI ham, yopmaydi ham — bu yerdagi qoidalar o'zgarmadi: token
xodim ochgandagina va buyurtmada kamida bitta model bo'lgandagina botga chiqadi.
Havola YANGILANSA bot yangisini mijozga qayta yuboradi (eskisi o'lgani uchun),
YOPILSA hech narsa yubormaydi.
