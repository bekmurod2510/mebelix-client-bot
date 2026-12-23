# Text added to the MES docs

These are the passages added to the hand-maintained MES docs for this change (Uzbek, as the docs are).

## docs/03-backend-api.md

In the router listing, after the `public_router` line:

```python
router.include_router(mijoz_bot_router)  # xizmat tokeni (MIJOZ_BOT_API_TOKEN) — mijoz Telegram boti, faqat o'qish
```

New section (placed before the `audit.py` section):

### `backend/app/api/routes/mijoz_bot.py` — Mijoz Telegram boti API'si (xizmat tokeni, faqat o'qish)

**Maqsadi:** Mijoz Telegram boti — alohida xizmat (alohida repo, `mebelix-client-bot`). Mijoz Telegramda o'z raqamini ulashadi, bot shu raqam bo'yicha buyurtmalar holati va to'lovlarini shu yerdan so'raydi. Kirish foydalanuvchi nomidan emas — **xizmat tokeni** bilan (`Authorization: Bearer <MIJOZ_BOT_API_TOKEN>`, MX Kroy naqshi): token sozlamadan o'qiladi va `secrets.compare_digest` bilan solishtiriladi, bazaga murojaat yo'q. Token bo'sh bo'lsa butun modul **503**, noto'g'ri bo'lsa **401**. Shu sababli router `_protected` dan TASHQARIDA ulanadi (`api/router.py`).

| Metod | Path | Rol | Izoh |
|---|---|---|---|
| POST | `/api/v1/mijoz-bot/buyurtmalar` | xizmat tokeni | Tana: `{"phone": "+998901234567"}`. `BotMijoz`: `topildi`, `full_name`, `buyurtmalar[]` (yangisi birinchi) — `number`, `status` + `status_label`, `deadline`, `amount`, `tolangan` (qo'lda avans + kassa), `qolgan`, `tayyorlik_foiz` (marshrut hisoblagichlari bo'yicha 0..100; marshrut yo'q — `null`). Telefon `client.phone` YOKI `client.phone_alt` ga teng mijoz(lar) olinadi; topilmasa `topildi=false` va bo'sh ro'yxat (200) |
| POST | `/api/v1/mijoz-bot/buyurtmalar/{order_id}` | xizmat tokeni | Tana o'sha. `BotBuyurtmaBatafsil`: ro'yxat maydonlari + `avans`, `boshlangunga_qadar` (ish boshlanguncha to'langani — zaklad), sanalar (`production_started_at`, `completed_at`, `delivered_at`, `cancelled_at`), `mahsulotlar[]`, `bosqichlar[]` (post bo'yicha `bajarildi`/`jami`), `tolovlar[]` (kassa orderlari; manfiy — qaytarilgan). Buyurtma shu telefonli mijozniki bo'lmasa — **404** |

Qoidalar:

- **Birorta ham yozuv yo'q.** Ikkala endpoint faqat `SELECT` qiladi. Telegram ↔ telefon bog'lanishi bot bazasida (SQLite) turadi, MESda bunday jadval yo'q, migratsiya ham yo'q. `POST` — faqat telefon manzilda emas, TANADA ketishi uchun (kirish jurnaliga tushmasin).
- **Egalik tekshiruvi serverda.** Bot `order_id` ni telefon bilan birga yuboradi; buyurtma shu telefonli mijozniki bo'lmasa 404 (403 emas — «bunday buyurtma bormi» degan savolga ham javob berilmaydi, `public.py` naqshi).
- **Pul — kassa modulining o'z funksiyalaridan** (`kassa.tolangan`, `kassa.buyurtma_tolovlari`), bot hech narsani qayta hisoblamaydi. Storno juftligi (xato order va uni bekor qilgan teskari order) `tolovlar` ga kirmaydi: yig'indisi nol, mijozni esa chalkashtiradi.
- **Ichki maydonlar chiqmaydi:** izoh (`notes`), bekor qilish sababi, texnolog, fayllar, narx tarkibi.
- **OpenAPI'ga kirmaydi** (`include_in_schema=False`): frontend bu yo'llarni chaqirmaydi, generatsiya qilingan klient (`frontend/src/client/**`) o'zgarmaydi.
- Sxemalar: `backend/app/schemas/mijoz_bot.py`. Lokal sinov uchun demo ma'lumot bot reposida: `dev/seed_demo_orders.py`.

---

## docs/07-infra-devops.md

New row in the environment variable table:

| Variable | Default | Meaning |
|---|---|---|
| `MIJOZ_BOT_API_TOKEN` | `""` (bo'sh) | Mijoz Telegram boti (alohida xizmat, `mebelix-client-bot` reposi) → MES xizmat tokeni: `/api/v1/mijoz-bot/*`, faqat o'qish (`docs/03` dagi `mijoz_bot.py` bo'limi). Bot `.env` ida `MES_API_TOKEN` shu qiymat. Bo'sh — API o'chiq (503). Yasash: `openssl rand -hex 32` |
