# Proposal: MES tells the bot what changed, instead of the bot asking every 30 seconds

| | |
| --- | --- |
| **Priority** | **High: decide this before the bot API is ported into MES and before real customers are linked** |
| **Status** | Proposed 2026-12-25. Not implemented; waiting for a yes or no |
| **Decision needed from** | The MES lead |
| **Recommendation** | Build it together with the first port |
| **Cost to MES** | One small new file, one scheduled job in the worker, one setting, one call at each place listed below. **No new table and no migration** |

## The decision

The bot sends customers a message when an order is confirmed, a payment arrives, an order changes
stage, its price or deadline changes, or a 3D link is opened. Today it finds these out by asking MES for every linked customer's orders every 30
seconds, whether or not anything happened.

The proposal is to turn that around. MES notes "this order changed" in the outbox table it
**already has**, a scheduled job in the MES worker delivers the notes to the bot every 10 seconds,
and the bot keeps one slow full check as a safety net.

## Why now

Polling works today and is fine for a pilot. Nothing in MES is broken. It is high priority
because of timing:

1. **The MES side is not ported yet.** Done now, it is one port and one review. Done later, the
   same area of MES has to be opened, reviewed and deployed a second time.
2. **The load grows with every customer who links, not with what happens.** Each linked customer
   costs MES up to 2,880 requests a day, almost all of them answering "nothing new".
3. **The delay grows too.** Customers are checked one after another, so the more there are, the
   longer a round takes and the later a message can arrive.

## Polling compared with the proposal

| | Polling (now) | Proposal |
| --- | --- | --- |
| Requests to MES per linked customer per day | up to 2,880 | 144 (safety check every 10 minutes), plus one per real change |
| A message arrives after | up to 30 s, plus the length of the round | up to about 10 s |
| Cost while nothing happens | every customer's orders are read again | one indexed query on an empty queue |
| Bot is down when something changes | noticed after restart | noticed after restart |

Measured on a local MES with about 7 orders per customer: one customer's check takes about 12 ms.
Multiplied up, a round is about 1.2 s for 100 customers and 12 s for 1,000. A production database
will give different numbers.

## Design

```
 payment / stage / 3D link changes in MES
   │  same transaction: a row in integ_outbox (manba = "mijoz_bot")
   ▼
 MES worker, scheduled job every 10 s ── POST {"phones": [...]} ──► bot (internal port)
                                                                      │ marks these customers "to check"
 bot, full check every 10 min (safety net) ─────────────────────────► │
                                                                      ▼
                          bot reads those customers' orders from MES, compares with what it
                          last announced, sends the Telegram message (this part exists today)
```

The note is only a wake-up. The bot still reads the real state from MES and compares it with
what it last told the customer, so a repeated, late or out-of-order note cannot produce a wrong
message, and a lost one is caught by the next full check.

### 1. Writing the note (MES)

MES already does this for MX Kroy: `integ_outbox` holds outgoing messages, written in the same
transaction as the business change and sent by the worker job `kroy_outbox_all`. The table has a
`manba` column that says who a message is for, so the bot's notes can use it as it is.

New file, `backend/app/modules/integratsiya/mijoz_bot.py`, exported through the module's
`service.py`. A sketch, not finished code:

```python
async def buyurtma_ozgardi(db: AsyncSession, order_id: int) -> None:
    """Call inside the transaction that makes the change. A rollback removes the note too."""
    if not settings.MIJOZ_BOT_HOOK_URL:
        return
    await db.execute(
        insert(IntegOutbox).values(
            manba="mijoz_bot",
            kalit=f"buyurtma:{order_id}:{uuid4().hex}",  # (manba, kalit) is unique, sent rows included
            method="POST",
            path="/mes/changed",
            body={"order_id": order_id},
            is_deleted=False,
        )
    )
```

Call it wherever something the bot announces can change:

| What changes | Function |
| --- | --- |
| Payment | `kassa`: `kirim`, `chiqim` (only a refund for an order), `storno` |
| Price, deadline, hand-written advance | `update_order`, when `amount`, `deadline` or `advance_payment` changes |
| New order, stage | `confirm_order`, `start_order_production`, `deliver_order`, `cancel_order` |
| Stage, from scans | `record_scan_at` (the order becomes completed), `revoke_scan` (it goes back to production) |
| 3D link | `open_order_share`; `upload_order_bazis` (a link that was opened before the first model starts working) |

A place that is forgotten, or added to MES later, is not lost: the safety check finds it.

### 2. Delivering the notes: the scheduled job (MES worker)

A second sender next to the MX Kroy one, registered the same way:

```python
cron(mijoz_bot_outbox_all, second=set(range(0, 60, 10))),
```

Each run:

1. Take the unsent rows with `manba = "mijoz_bot"`. If there are none, stop.
2. Look up `phone` and `phone_alt` of the clients of those orders. They are read at this moment,
   so no phone number is stored in the outbox.
3. Send **one** request for all of them: `POST <MIJOZ_BOT_HOOK_URL>/mes/changed`, body
   `{"phones": [...]}`, header `Authorization: Bearer <MIJOZ_BOT_API_TOKEN>`, timeout 5 s.
4. On 2xx mark the rows sent. Otherwise count the attempt and retry later.

It has to be separate from the existing sender, because that one handles only `manba = "kroy"`,
does nothing when MX Kroy is off, and waits up to 6 hours between retries. For the bot, a retry
after 1 minute and then every 5 minutes is enough.

Nothing in MES deletes sent outbox rows today. The bot adds a few rows per order, so a monthly
clean-up is worthwhile but not urgent.

### 3. Settings

| Where | Setting | Meaning |
| --- | --- | --- |
| MES | `MIJOZ_BOT_HOOK_URL` | The bot's internal address, for example `http://client-bot:8081`. Empty = no notes are written, and everything works as today |
| Bot | `NOTIFY_INTERVAL` | Exists already. Goes from `30` to `600`: the same loop becomes the safety check |

The worker must be able to reach the bot, which it can when both are on the same docker network.
If they ever run on different hosts, the bot can fetch the unsent notes from MES with one request
for all customers; the rest of the design stays the same.

### 4. The bot side (this repo)

- `POST /mes/changed` on a **separate port** that the tunnel does not publish. It checks the
  token, remembers the phones, answers 200 at once, and sends the Telegram messages afterwards.
- One loop does both jobs: it wakes on a note or every `NOTIFY_INTERVAL` seconds. It must stay
  one loop, because two checks running at the same time send every message twice (tested, below).
- A failed answer for one customer skips that customer only, as the current loop already does.
- A restart loses nothing: the bot already does a full check when it starts.

## What was checked

Run on 2026-12-25 against a local MES. The database test was rolled back.

| Check | Result |
| --- | --- |
| Notes written next to a real `kassa.kirim` payment, then a rollback | Payment and notes both gone |
| Unsent `mijoz_bot` rows as seen by the MX Kroy sender's query | 0: the two do not mix |
| Two notes for the same order | Resolve to one order and its client's phone |
| Can the existing index `ix_integ_outbox_navbat` serve the query? | Yes (checked with sequential scans off, since the table is empty) |
| Looking at an empty queue | about 0.6 ms |
| The worker library accepts a 10-second schedule | Yes |
| Bot: two checks at the same time, one new payment each for 3 customers | Every message sent twice |

**Not built or tested:** the sender, the bot's receiving endpoint, and the calls inside the MES
functions listed above.

## Done when

- A card payment in Kassa reaches the customer's Telegram within about 10 seconds, once.
- With the bot stopped, a payment is saved in MES as usual, and its message arrives after the bot starts.
- A payment that is rolled back sends nothing.
- With `MIJOZ_BOT_HOOK_URL` empty, MES writes no notes and the bot works as it does today.

## If the answer is no

Polling stays, and the bot needs nothing more from MES. Please still record the decision here.
From a few hundred linked customers on, the smallest useful step is one MES endpoint that takes
all linked phones at once, so that a round is one request instead of one per customer.
