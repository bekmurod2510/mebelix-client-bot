# MebeliX client bot

A Telegram bot for the customers of a furniture workshop that runs on MebeliX MES.
A customer shares their phone number once and can then see their orders: what stage each
one is at, how much they have paid (including the deposit paid before work started) and how
much is left. The same data is available two ways: as messages in the chat, and as a
Telegram Mini App with a small dashboard.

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
   - **📱 Ilovada ochish** – opens the Mini App: a list of orders, each one opens its details,
     with a button back to the list.

After that the bot also tells them, unprompted, when a payment is received or an order moves
to another stage (see [Notifications](#notifications)).

All customer-facing text is Uzbek. Commands: `/start`, `/buyurtmalar`, `/ilova`, `/yordam`, `/chiqish`.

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

The bot stores who is linked (`tg_user`: Telegram id, phone, name, time) and, for notifications,
the status and paid amount it last announced per order (`order_seen`). Everything shown to a
customer is read from MES at that moment.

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
| `bot/notifier.py` | Payment and stage-change messages (compares MES with what was last announced) |
| `bot/storage.py` | SQLite: Telegram id ↔ phone, and what each customer was last told |
| `webapp/` | The Mini App page (plain HTML/CSS/JS, no build step) |
| `mes-integration/` | The MES-side endpoint this bot needs, ready to port into MES |
| `dev/` | Local-only helpers: demo orders and demo payments for a local MES |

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

- **a payment is received** – "To'lovingiz qabul qilindi" with the amount, the total paid so far
  and what is left (or "to'liq to'landi");
- **an order moves to another stage** – "buyurtmangiz holati o'zgardi: …";
- **a payment is corrected** – a refund, or a mistaken receipt was reversed in MES.

MES is still only read. Every `NOTIFY_INTERVAL` seconds (default 30) the bot asks MES for each
linked customer's orders and compares the paid amount and status with what it last told that
customer (`bot/notifier.py`, table `order_seen`). Consequences worth knowing:

- A message arrives up to one interval after the cashier saves the payment.
- Several payments on one order inside one interval arrive as a single message with their sum.
- The first look at a newly linked customer is recorded silently, so linking sends no old news.
- If Telegram cannot be reached the change is retried on the next round; a customer who blocked
  the bot is skipped.
- It costs one MES request per linked customer per round. Fine for hundreds of customers; past
  that, MES should publish changes itself (an events feed) rather than be polled.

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
