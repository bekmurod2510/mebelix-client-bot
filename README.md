# MebeliX client bot

A Telegram bot for the customers of a furniture workshop that runs on MebeliX MES.
A customer shares their phone number once and can then see their orders: what stage each
one is at, how much they have paid (including the deposit paid before work started) and how
much is left, the note the manager wrote on the order, the cutting map, and a link to the
3D model. The same data is available two ways: as messages in the chat, and as a Telegram
Mini App.

The bot is a separate service. It never touches the MES database: it reads orders through a
small read-only API on the MES side (see [`mes-integration/`](mes-integration/README.md)).

```
 customer's Telegram
   │  chat (long polling: the bot calls Telegram, nothing is exposed for this)
   │  Mini App (HTTPS) ──► Cloudflare tunnel ──► client-bot :8080
   ▼
 ┌──────────────────────────────┐      POST /api/v1/mijoz-bot/…       ┌─────────┐
 │ client-bot (this repo)       │ ──── Authorization: Bearer <token> ─►│   MES   │
 │  aiogram bot + Mini App page │ ◄─── orders, payments, stages ───────│ (read)  │
 │  SQLite: Telegram id ↔ phone │                                      └─────────┘
 └──────────────────────────────┘
```

## What the customer sees

1. `/start` → the bot asks them to share their contact (one button).
2. The bot accepts only the sender's **own** number (Telegram marks whose contact it is),
   saves "this Telegram account ↔ this phone" in its own database, and asks MES for the
   orders of the client with that phone.
3. Either **"Sizda hozircha buyurtmalar yo'q"**, or **"Sizda N ta buyurtma bor"** with two buttons:
   - **📋 Chatda ko'rish** – the orders are sent as a message; each order has a button for its details.
   - **📱 Ilovada ochish** – opens the Mini App.

After that the bot also tells them, unprompted, about new orders, payments, stages, deadline and
price changes, and the 3D model link (see [Notifications](#notifications)).

**What is owed.** The total ("To'lashingiz kerak" in the app, "Umumiy qoldiq" in chat) is exactly
the sum of the orders in view. An order the manager has not confirmed yet is not counted, because
its price is not agreed, and neither is a cancelled one. A delivered order that is not paid off
stays among the active ones until it is.

**Active and finished orders.** Orders that are cancelled, or delivered and paid off, are finished:
nothing more will happen to them. They are kept out of the way: in the app behind a card
"Tugallangan", in chat behind a button "🗂 Tugallangan buyurtmalar (N)". A finished order still
opens in full: when it was received, every payment with its date, and the stages it went through.
Orders that wait for the customer (ready to collect, or delivered with money still owed) are
listed first.

**The Mini App is made for people who have never used one.** An order is always introduced by its
number and what was ordered, and that is the biggest text there is; its status is a small label
under it, never the title. A page has at most one main button. No text is under 16px (except
inside the scaled cutting-map drawing) and nothing to tap is under 48px. There is no refresh
button: coming back to the app loads fresh figures.

| Page | What is on it |
| --- | --- |
| Buyurtmalaringiz | The total owed, then one card per order: its number, what was ordered, a small label with its stage, its deadline |
| An order | Its number and what was ordered, where it is now, what is owed with a button "Qanday to'lash mumkin", then one row for each of the five pages below, and the manager's note |
| Qanday to'lash mumkin | The card number with a copy button, and the address for paying in person |
| Bog'lanish | The phone number, buttons to call, copy it or write on Telegram, the address and hours |
| – To'lovlar | Every payment, oldest first: amount, date, how it was paid (Naqd / Karta / Bank o'tkazmasi), and what was still owed right after it. A customer can pay in as many parts as they like; each one is a row |
| – Bosqichlar | The order's path with the date each step was reached, and while it is being made, the workshop's own steps |
| – Mahsulotlar | The products in the order |
| – 3D model | Buttons to open, share and copy the link to the order's 3D model. Shown only when there is a link (below) |
| – Kesish xaritasi | The cutting map (kroy): one sheet at a time, drawn to scale; tapping a part shows its name and size. Shown only when the order has a map |

**What can be tapped** has to be obvious without a "see more" label on every card:

- A card that opens something is raised: border, lighter than the page, a solid ledge and a shadow.
  It sinks when pressed, and the whole card is the button. Nielsen Norman Group describes a border,
  a contrasting background and a slight shadow as the sign that a whole card is clickable
  ([Cards](https://www.nngroup.com/articles/cards-component/)).
- A card that only informs is flat. Things that cannot be clicked should not look as if they could
  ([Beyond Blue Links](https://www.nngroup.com/articles/clickable-elements/)).
- A filled round arrow at the end of the card, as for rows that open a page on iPhones
  ([Apple](https://developer.apple.com/design/human-interface-guidelines/lists-and-tables)). It is
  never the only sign: Beyond Blue Links finds arrows alone too subtle for some people.

This matters more here than in most apps: people aged 65–77 were slower or less accurate at telling
what is clickable in flat designs ([Urbano et al., 2020](https://doi.org/10.1080/0144929X.2020.1814867)).

**Colours are those of MES** (`frontend/src/index.css` there), not of the customer's Telegram theme,
and each status has the colour of its MES badge. MES has no dark mode; with a dark Telegram the page
uses the colours of the MES sidebar. The values are copied by hand in `webapp/static/style.css`.

**What was ordered** is the list of products in MES ("Yotoqxona shkafi, Karavot"). Designers' numbering
is dropped and equal names are counted, so "01 shkaf" … "04 shkaf" becomes "Shkaf (4 ta)". Until the
`.project` file is uploaded MES has no products, and the card says when the order was received instead.

The card is adapted from the clickable card of the [NHS design system](https://service-manual.nhs.uk/design-system/components/card)
(MIT) and the icons are [Lucide](https://lucide.dev) (ISC); both notices are in `webapp/static/licenses.txt`.

**Workshop steps in plain words.** MES names its posts in workshop terms. `POST` in `bot/view.py`
translates them, for example Arra → "Kesish", Kromka → "Chetlarini qoplash", TMO → "Omborga joylash".
A post that is not in the list keeps its MES name.

**Contact and payment details** are settings, because MES does not hold them: `CONTACT_PHONE`,
`CONTACT_TELEGRAM`, `PAY_CARD`, `PAY_CARD_HOLDER`, `WORKSHOP_ADDRESS`, `WORKSHOP_HOURS`. What is
empty is not shown.

> **⚠️ `.env.example` contains samples, not real details** (an all-zero phone and card). Replace
> them before real customers use the bot. It logs a warning at start while they are in place.

**3D model link.** MES already has a public 3D page for an order, `<MES address>/3d/<token>`,
that needs no login. Staff open that link in MES ("Havolani ochish") once a model is
uploaded. The bot does not copy the viewer: it passes the link on, in the chat (as text, so
it can be forwarded) and on the app's 3D page. Whoever the customer sends it to can open it
too. For this the bot must know where MES is reachable from the internet: `MES_PUBLIC_URL`.

All customer-facing text is Uzbek. Commands: `/start`, `/buyurtmalar`, `/ilova`, `/tolov`, `/aloqa`, `/yordam`, `/chiqish`.

## Run it locally

You need Docker, a bot token from @BotFather, and MES running with the bot API enabled
(`mes-integration/README.md`).

```bash
cp .env.example .env        # fill in BOT_TOKEN and MES_API_TOKEN
docker compose up -d --build
docker compose logs -f client-bot
```

The log shows `Bot @… is running` and, a few seconds later, `Mini App address: https://….trycloudflare.com`.
Open the bot in Telegram and press `/start`.

To try it with data, create demo orders in the **local** MES for the number you just shared
(the script refuses to run unless MES has `ENVIRONMENT=local`):

```bash
./dev/seed-last-linked.sh          # Windows PowerShell: .\dev\seed-last-linked.ps1
```

Then press **🔄 Qayta tekshirish** in the chat.

To give one of those orders a cutting map, load a `.project` file into it the way the
technologist's upload does (the order must be with the technologist, e.g. the demo order in
"Loyihalanmoqda"):

```bash
docker cp dev/demo_kroy.py mebelix-mes-system-api-1:/tmp/demo_kroy.py
docker exec -e PYTHONPATH=/app/backend mebelix-mes-system-api-1 python /tmp/demo_kroy.py B-2026-014
```

It uses a sample file that ships with MES. That sample is not optimised in GibLab, so it has
no map of its own and the script lays the parts out itself; pass the path of a real optimised
`.project` (inside the container) as a second argument to see a real map.

For the 3D link, set `MES_PUBLIC_URL` in `.env` (locally `http://localhost:3000`), upload a
Bazis `.b3d` model for the order in MES and press "Havolani ochish" there.

## The HTTPS address (Cloudflare tunnel)

Telegram opens a Mini App only over HTTPS. The `client-bot-tunnel` service gives the Mini App
a public HTTPS address without opening any port on the machine. Only the Mini App is
published; MES is not.

**Quick tunnel (default).** No Cloudflare account needed. The tunnel stays up for as long as the
container runs (`restart: unless-stopped`, so it also comes back after a reboot once Docker
starts) and reconnects by itself after network drops. Its address is random and **changes
whenever the tunnel container restarts**. The bot handles that: it reads the current address
from cloudflared every 10 seconds and re-points the bot's menu button at it
(`bot/public_url.py`). Buttons under messages sent before the change keep the old address,
so after a restart the customer presses `/start` or the menu button to get a working one.
A brand-new address can take up to a minute before it resolves everywhere.
Quick tunnels are meant for testing and come with no uptime guarantee.

**Named tunnel (stable address).** For anything long-lived, use a named tunnel on a domain in
your Cloudflare account, or serve the app behind your own reverse proxy. Put `TUNNEL_TOKEN`
and `PUBLIC_URL` in `.env` and start with:

```bash
docker compose -f docker-compose.yml -f docker-compose.named-tunnel.yml up -d
```

## How a request is trusted

- **Bot → MES:** a service token in the `Authorization` header (`MES_API_TOKEN`, equal to
  `MIJOZ_BOT_API_TOKEN` on the MES side). The phone travels in the request body, not the URL.
- **Customer → bot (chat):** the phone is taken only from a contact whose `user_id` equals the
  sender, i.e. the "share my number" button. A forwarded or typed contact is refused.
- **Customer → Mini App:** every API call carries Telegram's signed launch data. The server
  checks the signature with the bot token (`bot/tma.py`), which yields a Telegram user id that
  cannot be forged; the phone linked to that id decides whose orders come back. The page never
  sends a phone number or a client id.
- **Whose order:** MES itself checks that the order belongs to a client with that phone and
  answers 404 otherwise, so the bot cannot be tricked into showing someone else's order.

- **The 3D link is not protected, by design.** It is a capability link: no login, no expiry,
  anyone who has it can open it, and the customer is told so. It shows geometry only (no
  name, phone, price or production state). Staff can close or replace it in MES at any time;
  the bot never opens one.

The bot stores who is linked (`tg_user`: Telegram id, phone, name, time) and, for notifications,
the status, paid amount, 3D link, deadline and price it last announced per order (`order_seen`). Everything
shown to a customer is read from MES at that moment.

## Layout

| Path | What |
| --- | --- |
| `bot/__main__.py` | Starts the bot (long polling), the web server and the address watcher |
| `bot/handlers.py` | Chat flow: `/start`, contact, buttons, commands |
| `bot/view.py` | MES answer → customer wording, used by chat and Mini App alike |
| `bot/texts.py` | Every chat text, in Uzbek |
| `bot/mes.py` | Client for the MES bot API |
| `bot/web.py`, `bot/tma.py` | Mini App server and launch-data check |
| `bot/public_url.py` | Finds the tunnel address and keeps Telegram pointed at it |
| `bot/contact.py` | How to reach the workshop and pay, read from the settings |
| `bot/notifier.py` | The messages sent unprompted (compares MES with what was last announced) |
| `bot/storage.py` | SQLite: Telegram id ↔ phone, and what each customer was last told |
| `webapp/` | The Mini App page (plain HTML/CSS/JS, no build step) |
| `mes-integration/` | The MES-side endpoint this bot needs, ready to port into MES |
| `dev/` | Local-only helpers: demo orders, demo payments and a demo cutting map for a local MES |

## Running next to MES on a server

The compose file is written to sit beside MES on the same host:

- Attach `client-bot` to the MES docker network and set `MES_API_URL=http://api:8000`
  (instead of `host.docker.internal`). Service names here are deliberately unique
  (`client-bot`, `client-bot-tunnel`) so they cannot shadow MES's own `api` / `frontend`.
- Use a named tunnel, or route a path/host in the existing reverse proxy to `client-bot:8080`.
  The page uses relative URLs, so it also works under a path prefix.
- Memory, measured idle: about 170 MB for `client-bot` (importing aiogram alone accounts for
  ~125 MB of it) and about 17 MB for the tunnel.

## Notifications

The bot messages a customer by itself when:

- **an order is confirmed by the manager** – "Buyurtmangiz qabul qilindi" with its price and
  deadline. A draft is still being filled in, so nothing is said about it before that;
- **a payment is received** – "To'lovingiz qabul qilindi" with the amount, the total paid so far
  and what is left (or "To'liq to'langan");
- **an order moves to another stage** – "buyurtmangiz holati o'zgardi: …". For "Tayyor" it also
  says how to get the furniture and what is still owed, for "Topshirildi" what is still owed, and
  for "Bekor qilingan" how much the customer had paid; all three give the phone number;
- **the deadline or the price changes** – the old value and the new one;
- **a payment is corrected** – a refund, or a mistaken receipt was reversed in MES;
- **the 3D model link is opened** – "buyurtmangizning 3D modeli tayyor" with the link. It is sent
  again if staff replace the link, because the old address stops working. Closing the link
  sends nothing, and a cancelled order's link is not sent.

MES is still only read. Every `NOTIFY_INTERVAL` seconds (default 30) the bot asks MES for each
linked customer's orders and compares the paid amount, status, 3D link, deadline and price with
what it last told that customer (`bot/notifier.py`, table `order_seen`). Consequences worth knowing:

- A message arrives up to one interval after the cashier saves the payment.
- Several payments on one order inside one interval arrive as a single message with their sum.
- The first look at a newly linked customer is recorded silently, so linking sends no old news.
  The same holds after an upgrade that starts tracking something new: the value found then is
  recorded, and only later changes are announced.
- If Telegram cannot be reached the change is retried on the next round; a customer who blocked
  the bot is skipped.
- If MES fails for one customer only, that customer is skipped until the next round and the others
  are still told. If MES itself is unreachable, the whole round waits for the next one.
- It costs one MES request per linked customer per round, whether or not anything changed.

> **⚠️ Proposed replacement (high priority, decision needed):** polling is the first version, not
> the long-term one. [`mes-integration/PROPOSAL-change-events.md`](mes-integration/PROPOSAL-change-events.md)
> describes how MES can tell the bot what changed through a scheduled worker job, with a slow full
> check as a safety net. The same document lists five small additions for customers that need MES,
> such as receipt numbers and "pay X by this date". Decide on them before the MES side is ported.

To see one locally, take a payment for an order of a linked customer: in MES open **Kassa**,
pick the order, choose *Avans*, enter the amount and pay by card (cash needs an open shift).
Or from the command line, using MES's own payment function:

```bash
docker cp dev/demo_payment.py mebelix-mes-system-api-1:/tmp/demo_payment.py
docker exec -e PYTHONPATH=/app/backend mebelix-mes-system-api-1 python /tmp/demo_payment.py B-2026-014 5000000
```

## Checks

```bash
uvx ruff check . && uvx ruff format --check .
```

There is no test suite; behaviour was verified by running one-off scripts against a local MES
(see the list in `mes-integration/README.md`).
