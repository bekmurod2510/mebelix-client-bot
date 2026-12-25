# MES side of the client bot

> **⚠️ Decisions needed before porting (high priority):
> [what the client bot needs from MES](PROPOSAL-change-events.md).**
> Seven short yes/no questions, no new table and no migration:
>
> - MES tells the bot what changed through its existing outbox table and a scheduled worker job,
>   instead of being asked for every customer's orders every 30 seconds.
> - Five small additions for customers: receipt numbers, "pay X by this date", who to call, product
>   sizes and materials, and a line in the order form saying that the customer reads Izoh.
> - A bug in MES: a payment made just after the reservation deadline leaves production blocked.
>
> It is cheapest to do together with this port, so please answer first. Everything below works
> without it.

The bot needs one thing from MES: a way to ask "which orders does the client with this phone
have, and how are they doing?". This folder holds that change, ready to be ported into the
MES repository. It was developed and run against a local MES checkout.

**It only reads.** No new table, no migration, no write to any existing table. The link
between a Telegram account and a phone number lives in the bot's own database.

**Second round (2026-12-23).** The same two files were extended; nothing new has to be wired
into MES. What changed: the order note (`izoh`) is now returned, each payment carries where it
was received and what was still owed after it, the 3D share token is passed through, and
there is a third endpoint for the cutting map. If the first round is already ported, replace
both files with the copies here and update the doc section from `docs-snippets.md`.

**Third round (2026-12-25).** The same two files again: `mahsulotlar[]` moved from the detail answer
to both answers, because the list has to say what was ordered, not only the order number. Without
it the bot still works and shows the day the order was received instead.

## What to add to MES

Two new files (copies are in this folder, same paths as in MES):

| File | What |
| --- | --- |
| `backend/app/api/routes/mijoz_bot.py` | Router `/mijoz-bot`: service-token check + three read endpoints |
| `backend/app/schemas/mijoz_bot.py` | Request/response schemas |

Three small insertions in existing files:

1. `backend/app/core/config.py`, in `Settings` (next to the MX Kroy settings):

   ```python
       # === Mijoz Telegram boti (alohida xizmat, alohida repo) ===
       #: Bot → MES xizmat tokeni (`/api/v1/mijoz-bot/*`, faqat o'qish). Bot `.env` ida `MES_API_TOKEN`
       #: shu qiymat. Bo'sh — API o'chiq (503)
       MIJOZ_BOT_API_TOKEN: str | None = None
   ```

2. `backend/app/api/router.py`: import the router and include it **without** `_protected`
   (it authenticates with the service token, not a user):

   ```python
   from app.api.routes.mijoz_bot import router as mijoz_bot_router
   ...
   # Mijoz Telegram boti (alohida xizmat): xizmat tokeni (`MIJOZ_BOT_API_TOKEN`), faqat o'qish — _protected YO'Q
   v1_router.include_router(mijoz_bot_router)
   ```

3. `.env.example` (and the real `.env` on each environment):

   ```bash
   # Mijoz Telegram boti (alohida xizmat, alohida repo): bot → MES xizmat tokeni,
   # `/api/v1/mijoz-bot/*` (faqat o'qish). Bot `.env` ida `MES_API_TOKEN` shu qiymat.
   # Bo'sh — API o'chiq (503). Yasash: openssl rand -hex 32
   MIJOZ_BOT_API_TOKEN=""
   ```

Docs to update in MES (`docs/` is maintained by hand): a section for `mijoz_bot.py` in
`docs/03-backend-api.md`, a `MIJOZ_BOT_API_TOKEN` row in the env table of
`docs/07-infra-devops.md`, and a paragraph in `docs/13-bazis-3d.md` saying the bot hands the
3D link to the customer. The text used locally is in [`docs-snippets.md`](docs-snippets.md).

## The API

All calls: `Authorization: Bearer <MIJOZ_BOT_API_TOKEN>`, body `{"phone": "+998901234567"}`.
They are `POST` only so that the phone is in the body and stays out of access logs.

| Call | Answer |
| --- | --- |
| `POST /api/v1/mijoz-bot/buyurtmalar` | `topildi`, `full_name`, `buyurtmalar[]` (newest first): `id`, `number`, `status`, `status_label`, `created_at`, `deadline`, `amount`, `tolangan`, `qolgan`, `tayyorlik_foiz`, `share_token`, `mahsulotlar[]` (`name`, `count`) |
| `POST /api/v1/mijoz-bot/buyurtmalar/{order_id}` | The same fields plus `izoh` (the order note), `avans`, `avans_qolgan`, `boshlangunga_qadar` (paid before production started), status dates, `kroy_bor`, `bosqichlar[]` (done/total per post), `tolovlar[]` (`sana`, `summa`, `hisob_tur`, `qolgan`) |
| `POST /api/v1/mijoz-bot/buyurtmalar/{order_id}/kroy` | The cutting map as a drawing: `number`, `materiallar[]` → `listlar[]` (`no`, `uzunlik`, `eni`, `soni`) → `detallar[]` (`x`, `y`, `w`, `h` in mm, `raqam`, `nom`, `burilgan`, `atxot`). Empty `materiallar` while there is no map |

Design points:

- **Auth** copies the MX Kroy service-token pattern: the token is compared with a setting
  (`secrets.compare_digest`), no database access. Unset token → the whole router answers 503.
- **Ownership is checked in MES.** An order is returned only if it belongs to a client whose
  `phone` or `phone_alt` equals the given phone; otherwise 404 (not 403, so the API does not
  confirm that an order id exists).
- **Money comes from the kassa module's own functions** (`kassa.tolangan`,
  `kassa.buyurtma_tolovlari`), imported through `app.modules.kassa.service` as the module
  boundary rule requires. Nothing is recomputed on the bot side.
- **A storno pair is hidden** from `tolovlar` (the mistaken receipt and the receipt that
  reverses it). They sum to zero, and showing both would only confuse a customer.
- **Payments are listed one by one**, however many there are: a customer may pay an order in
  any number of parts (MES itself only refuses to take more than is still owed).
  `tolovlar[].qolgan` is what was owed right after that payment; the chain starts at
  `avans_qolgan` (amount minus the hand-written advance) and its last value equals the order's
  `qolgan`. `hisob_tur` is the kind of account the receipt went to: `naqd`, `karta` or `bank`.
- **The order note is exposed** (`izoh` = `Order.notes`, the "Izoh" field of the order form), by
  the owner's decision of 2026-12-23. Still not exposed: cancel reason, technologist, files,
  price breakdown.
- **The 3D link is only read.** `share_token` is `Order.share_token`, which staff open, replace
  and close in MES; the bot builds `<MES address>/3d/<token>` from it and never creates one.
  The token is withheld (`null`) while the order has no live 3D model, because the public
  page would be empty. It is in the list answer too, so the bot notices a new or replaced link
  while polling.
- **The cutting map is a separate call**, because it can be hundreds of kilobytes and is opened
  rarely; the detail answer only says whether there is one (`kroy_bor`, computed in SQL without
  loading the column). It carries the drawing only: no shop-floor state, holes, edge banding,
  cut lines or offcut labels.
- **Not in OpenAPI** (`include_in_schema=False`): the frontend never calls it, so the generated
  client does not change and `make frontend-gen` is not needed.

## What was run to check it

Against a local MES (`docker-compose.local.yml`) with demo data from `dev/seed_demo_orders.py`:

| Check | Result |
| --- | --- |
| Token unset | 503 |
| Wrong token / no `Authorization` header | 401 |
| Malformed phone | 422 with the existing Uzbek phone message |
| Phone with no client | 200, `topildi: false`, empty list |
| Phone with a client | 5 orders; paid/left match the kassa rows written by `kassa.kirim` |
| Detail of an order in production | deposit before start 15 000 000 of 21 000 000 paid; stages per post; products |
| Order with a hand-written advance (`advance_payment`) | counted in `tolangan` and in `boshlangunga_qadar` |
| Another phone asks for that order id / unknown id | 404 |
| Mistaken payment, then `kassa.storno` | totals and `tolovlar` return exactly to the state before the mistake |
| Order with a note typed in the MES order form | `izoh` returns it; an empty note is `null` |
| Running balance, every order of a demo client | last `tolovlar[].qolgan` (or `avans_qolgan` when nothing was paid through kassa) equals `qolgan` |
| 3D token: not opened / opened with no model / opened with a model / model deleted | `null` / `null` / the token / `null`, in both the list and the detail (run in a transaction that was rolled back) |
| Cutting map: order without one / with one / someone else's order | 200 with empty `materiallar`, `kroy_bor: false` / 3 materials, 43 sheets, `kroy_bor: true` / 404 |
| `/openapi.json` | no `mijoz-bot` paths |
| `ruff check --no-fix`, `ruff format --check`, `mypy app`, `scripts/check_module_boundaries.py` | all pass |

## Notes for production

- In `TENANCY_MODE=multi` the tenant comes from the request host; the bot would have to call
  MES by the tenant's hostname. Only single mode was exercised.
- The path is under `/api/v1/…`, so the current reverse-proxy rules send it to the office API
  role. If the bot runs on the MES docker network it can call `http://api:8000` directly, and
  the path can then be closed to the public internet at the proxy.
- Notifications (payment received, stage changed, 3D link opened or replaced) work today without
  anything more from MES: the bot polls the list endpoint above and compares the result with what
  it last announced. The long-term replacement is Part 1 of
  [`PROPOSAL-change-events.md`](PROPOSAL-change-events.md) and **needs a decision before the
  port**. That version does write in MES, but only to the outbox table it already has.
