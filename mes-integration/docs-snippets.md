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
|---|---|---|---|
| POST | `/api/v1/mijoz-bot/buyurtmalar` | xizmat tokeni | Tana: `{"phone": "+998901234567"}`. `BotMijoz`: `topildi`, `full_name`, `buyurtmalar[]` (yangisi birinchi) — `number`, `status` + `status_label`, `deadline`, `amount`, `tolangan` (qo'lda avans + kassa), `qolgan`, `tayyorlik_foiz` (marshrut hisoblagichlari bo'yicha 0..100; marshrut yo'q — `null`), `share_token` (ochiq 3D havola tokeni yoki `null` — pastda), `mahsulotlar[]` (`name`, `count` — mijoz buyurtmasini shundan taniydi; loyiha fayli yuklanmagan bo'lsa bo'sh). Telefon `client.phone` YOKI `client.phone_alt` ga teng mijoz(lar) olinadi; topilmasa `topildi=false` va bo'sh ro'yxat (200) |
| POST | `/api/v1/mijoz-bot/buyurtmalar/{order_id}` | xizmat tokeni | Tana o'sha. `BotBuyurtmaBatafsil`: ro'yxat maydonlari + `izoh` (`Order.notes`, bo'sh — `null`), `avans`, `avans_qolgan`, `boshlangunga_qadar` (ish boshlanguncha to'langani — zaklad), sanalar (`production_started_at`, `completed_at`, `delivered_at`, `cancelled_at`), `kroy_bor`, `bosqichlar[]` (post bo'yicha `bajarildi`/`jami`), `tolovlar[]` (kassa orderlari, eskisi birinchi: `sana`, `summa` — manfiy bo'lsa qaytarilgan, `hisob_tur` — `naqd`/`karta`/`bank`, `qolgan` — SHU to'lovdan keyin qolgan qarz). Buyurtma shu telefonli mijozniki bo'lmasa — **404** |
| POST | `/api/v1/mijoz-bot/buyurtmalar/{order_id}/kroy` | xizmat tokeni | Tana o'sha. `BotKroy`: `number`, `materiallar[]` → `listlar[]` (`no`, `uzunlik`, `eni`, `soni` — shu sxema bo'yicha nechta list) → `detallar[]` (`x`, `y`, `w`, `h` mm da, `raqam` — `Part.label_num`, `nom`, `burilgan`, `atxot`). Xarita yo'q bo'lsa 200 va bo'sh `materiallar`; buyurtma shu telefonli mijozniki bo'lmasa — **404** |

Qoidalar:

- **Birorta ham yozuv yo'q.** Uchala endpoint faqat `SELECT` qiladi. Telegram ↔ telefon bog'lanishi bot bazasida (SQLite) turadi, MESda bunday jadval yo'q, migratsiya ham yo'q. `POST` — faqat telefon manzilda emas, TANADA ketishi uchun (kirish jurnaliga tushmasin).
- **Egalik tekshiruvi serverda.** Bot `order_id` ni telefon bilan birga yuboradi; buyurtma shu telefonli mijozniki bo'lmasa 404 (403 emas — «bunday buyurtma bormi» degan savolga ham javob berilmaydi, `public.py` naqshi).
- **Pul — kassa modulining o'z funksiyalaridan** (`kassa.tolangan`, `kassa.buyurtma_tolovlari`, hisob turi — `kassa.KassaHisob`), bot hech narsani qayta hisoblamaydi. Mijoz istalgancha bo'lib to'laydi — har kassa orderi `tolovlar` da alohida qator. Storno juftligi (xato order va uni bekor qilgan teskari order) `tolovlar` ga kirmaydi: yig'indisi nol, mijozni esa chalkashtiradi. `tolovlar[].qolgan` zanjiri `avans_qolgan` dan (summa − qo'lda avans) boshlanadi va oxirgi qiymati buyurtmaning `qolgan` iga teng chiqadi (yashirilgan juftlik yig'indisi nol bo'lgani uchun).
- **Izoh chiqadi (2026-12-23, egasining qarori):** `izoh` — menejer buyurtma formasidagi «Izoh» maydoniga yozgani (`Order.notes`). Shu kungacha u «ichki maydon» deb javobga kiritilmagan edi — mijoz botda ko'rmasdi. **Chiqmaydi:** bekor qilish sababi, texnolog, fayllar, narx tarkibi.
- **3D havola faqat O'QILADI.** `share_token` — `Order.share_token` ning o'zi; bot undan `<MES manzili>/3d/{token}` havolasini yasab mijozga yuboradi (sahifa — `public.py`, kirishsiz ochiladi, mijoz uni boshqalarga uzata oladi). Havolani ochish/yangilash/yopish bu yerda YO'Q — u MES xodimi qo'lida (`orders/bazis.py`). Token ikki holatda `null`: havola ochilmagan, YOKI ochiq, lekin buyurtmada birorta ham tirik 3D model (`FileKind.BAZIS`) yo'q — modelsiz havola «Model hali yuklanmagan» degan bo'sh sahifa ochardi (`_modelli`). Ro'yxatda ham beriladi: bot havola ochilgani yoki yangilanganini (eski havola o'ladi) ro'yxatni so'rab turib biladi.
- **Kesish xaritasi — faqat chizma.** `/kroy` `Order.cutmap` dan (`CutmapModel`) list va kataklarni beradi; tsex holati (qaysi detal kesilgan), teshiklar, kromka belgilari, kesim chiziqlari va atxot yorliqlari javobga kirmaydi. Batafsil javobdan ALOHIDA endpoint: xarita yuzlab KB bo'lishi mumkin, batafsil so'rovda esa faqat `kroy_bor` (`jsonb_path_exists(cutmap, '$.materials[*].sheets[*]')` — ustunning o'zi tortilmaydi; `.project` yuklanmagan buyurtmada ustun JSON `null`, SQL NULL emas, ya'ni `IS NOT NULL` bilan tekshirib bo'lmaydi).
- **OpenAPI'ga kirmaydi** (`include_in_schema=False`): frontend bu yo'llarni chaqirmaydi, generatsiya qilingan klient (`frontend/src/client/**`) o'zgarmaydi.
- Sxemalar: `backend/app/schemas/mijoz_bot.py`. Lokal sinov uchun demo ma'lumot bot reposida: `dev/seed_demo_orders.py`, `dev/demo_payment.py`, `dev/demo_kroy.py`.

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
