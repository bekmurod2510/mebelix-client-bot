# MES side of the client bot

The bot needs one thing from MES: a way to ask "which orders does the client with this phone
have, and how are they doing?". This folder holds that change, ready to be ported into the
MES repository. It was developed and run against a local MES checkout.

**It only reads.** No new table, no migration, no write to any existing table. The link
between a Telegram account and a phone number lives in the bot's own database.

## What to add to MES

Two new files (copies are in this folder, same paths as in MES):

| File | What |
| --- | --- |
| `backend/app/api/routes/mijoz_bot.py` | Router `/mijoz-bot`: service-token check + two read endpoints |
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
`docs/03-backend-api.md` and a `MIJOZ_BOT_API_TOKEN` row in the env table of
`docs/07-infra-devops.md`. The text used locally is in [`docs-snippets.md`](docs-snippets.md).

## The API

Both calls: `Authorization: Bearer <MIJOZ_BOT_API_TOKEN>`, body `{"phone": "+998901234567"}`.
They are `POST` only so that the phone is in the body and stays out of access logs.

| Call | Answer |
| --- | --- |
| `POST /api/v1/mijoz-bot/buyurtmalar` | `topildi`, `full_name`, `buyurtmalar[]` (newest first): `id`, `number`, `status`, `status_label`, `created_at`, `deadline`, `amount`, `tolangan`, `qolgan`, `tayyorlik_foiz` |
| `POST /api/v1/mijoz-bot/buyurtmalar/{order_id}` | The same fields plus `avans`, `boshlangunga_qadar` (paid before production started), status dates, `mahsulotlar[]`, `bosqichlar[]` (done/total per post), `tolovlar[]` |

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
- **Internal fields are not exposed:** notes, cancel reason, technologist, files, price breakdown.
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
| `/openapi.json` | no `mijoz-bot` paths |
| `ruff check --no-fix`, `ruff format --check`, `mypy app`, `scripts/check_module_boundaries.py` | all pass |

## Notes for production

- In `TENANCY_MODE=multi` the tenant comes from the request host; the bot would have to call
  MES by the tenant's hostname. Only single mode was exercised.
- The path is under `/api/v1/…`, so the current reverse-proxy rules send it to the office API
  role. If the bot runs on the MES docker network it can call `http://api:8000` directly, and
  the path can then be closed to the public internet at the proxy.
- Notifications (payment received, stage changed) need **nothing more** from MES: the bot polls
  the list endpoint above and compares the result with what it last announced. If the number of
  linked customers grows into the thousands, replace polling with an events feed: MES records an
  event where payments and status changes are committed, and the bot fetches and acknowledges
  them. That version does write in MES (to a new events table only).
