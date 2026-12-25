# Proposal: what the client bot needs from MES

| | |
| --- | --- |
| **Priority** | **High: decide this before the bot API is ported into MES and before real customers are linked** |
| **Status** | Proposed 2026-12-25. Not implemented; waiting for a yes or no on each line below |
| **Decision needed from** | The MES lead. Lines 4 and 6 also need the workshop owner |
| **Cost to MES** | **No new table and no migration** for anything recommended here |

## Decisions needed

| # | What | Change in MES | Recommendation |
| --- | --- | --- | --- |
| 1 | [MES tells the bot what changed](#part-1-mes-tells-the-bot-what-changed), instead of the bot asking every 30 seconds | One small file, one scheduled job, one setting, one call at each place listed | Yes, with the first port |
| 2 | [Receipt number on each payment](#21-receipt-number-on-each-payment) | One field; the value is already loaded | Yes, with the first port |
| 3 | ["Pay X by this date"](#22-pay-x-by-this-date) | One function in `ombor`, one field | Yes, with the first port |
| 4 | [Who to call](#23-who-to-call) | One field | Manager's name: yes. Phone: no |
| 5 | [Product sizes and materials](#24-product-sizes-materials-and-pictures) | Two fields; the size is saved when a 3D model is uploaded | Yes, can come later |
| 6 | ["The customer sees this" next to Izoh](#25-the-customer-sees-this-next-to-izoh) | One line of text in the order form | Yes, **before** real customers are linked |
| 7 | [Bug: a payment made just after the deadline is ignored](#part-3-a-bug-in-mes-found-on-the-way) | A few lines in one function | Fix, with or without the bot |

Every line can be accepted or refused by itself.

## Part 1. MES tells the bot what changed

### What changes

The bot sends customers a message when an order is confirmed, a payment arrives, an order changes
stage, its price or deadline changes, or a 3D link is opened. Today it finds these out by asking
MES for every linked customer's orders every 30 seconds, whether or not anything happened.

The proposal is to turn that around. MES notes "this order changed" in the outbox table it
**already has**, a scheduled job in the MES worker delivers the notes to the bot every 10 seconds,
and the bot keeps one slow full check as a safety net.

### Why now

Polling works today and is fine for a pilot. It is high priority because of timing:

1. **The MES side is not ported yet.** Done now, it is one port and one review. Done later, the
   same area of MES has to be opened, reviewed and deployed a second time.
2. **The load grows with every customer who links, not with what happens.** Each linked customer
   costs MES up to 2,880 requests a day, almost all of them answering "nothing new".
3. **The delay grows too.** Customers are checked one after another, so the more there are, the
   longer a round takes and the later a message can arrive.

### Polling compared with the proposal

| | Polling (now) | Proposal |
| --- | --- | --- |
| Requests to MES per linked customer per day | up to 2,880 | 144 (safety check every 10 minutes), plus one per real change |
| A message arrives after | up to 30 s, plus the length of the round | up to about 10 s |
| Cost while nothing happens | every customer's orders are read again | one indexed query on an empty queue |
| Bot is down when something changes | noticed after restart | noticed after restart |

Measured on a local MES with about 7 orders per customer: one customer's check takes about 12 ms.
Multiplied up, a round is about 1.2 s for 100 customers and 12 s for 1,000. A production database
will give different numbers.

### Design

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

#### 1. Writing the note (MES)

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

#### 2. Delivering the notes: the scheduled job (MES worker)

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

#### 3. Settings

| Where | Setting | Meaning |
| --- | --- | --- |
| MES | `MIJOZ_BOT_HOOK_URL` | The bot's internal address, for example `http://client-bot:8081`. Empty = no notes are written, and everything works as today |
| Bot | `NOTIFY_INTERVAL` | Exists already. Goes from `30` to `600`: the same loop becomes the safety check |

The worker must be able to reach the bot, which it can when both are on the same docker network.
If they ever run on different hosts, the bot can fetch the unsent notes from MES with one request
for all customers; the rest of the design stays the same.

#### 4. The bot side (this repo)

- `POST /mes/changed` on a **separate port** that the tunnel does not publish. It checks the
  token, remembers the phones, answers 200 at once, and sends the Telegram messages afterwards.
- One loop does both jobs: it wakes on a note or every `NOTIFY_INTERVAL` seconds. It must stay
  one loop, because two checks running at the same time send every message twice (tested, below).
- A failed answer for one customer skips that customer only, as the current loop already does.
- A restart loses nothing: the bot already does a full check when it starts.

### What was checked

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

### Done when

- A card payment in Kassa reaches the customer's Telegram within about 10 seconds, once.
- With the bot stopped, a payment is saved in MES as usual, and its message arrives after the bot starts.
- A payment that is rolled back sends nothing.
- With `MIJOZ_BOT_HOOK_URL` empty, MES writes no notes and the bot works as it does today.

### If the answer to Part 1 is no

Polling stays, and the bot needs nothing more from MES. Please still record the decision here.
From a few hundred linked customers on, the smallest useful step is one MES endpoint that takes
all linked phones at once, so that a round is one request instead of one per customer.

## Part 2. Five additions for customers

These came out of walking through the bot as a customer. Everything that could be fixed in the bot
has been; these five need MES. All new fields are additions to the existing `/mijoz-bot/*`
answers, so the current bot keeps working if MES ships them first.

### 2.1 Receipt number on each payment

**Now:** the customer sees a date and an amount. In a dispute there is nothing to match against
the cash desk.

**Change:** add `raqam: str` to `BotTolov`, filled from `BuyurtmaTolov.no` (`PKO-2026-0001`), which
the endpoint already loads.

One receipt can be split over several orders, so the same number may appear on two of a
customer's orders. That is correct. The hand-written advance has no receipt and no number.

### 2.2 "Pay X by this date"

**Now:** MES does not start production until enough is paid (50% by default) and holds the material
for a limited time (3 days by default). The customer is told neither.

**Change:** add `tolov_talabi: {summa, muddat} | null` to the list and the detail answers. The rule
belongs in `ombor`, next to the check it explains, exported through `service.py`:

```python
async def tolov_talabi(db: AsyncSession, order: Order) -> tuple[Decimal, datetime | None] | None:
    """What the customer must pay for production to start, and until when. None = nothing to ask."""
    if order.status != OrderStatus.TECHNICAL_REVIEW or order.amount is None:
        return None
    rez = await _tirik(db, order.id)
    if rez is None or await production_block_reason(db, order) is None:
        return None
    paid, required = await paid_and_required(db, order)
    if paid >= required:
        return None
    return required - paid, rez.muddat if rez.holat == FAOL and rez.muddat > _now() else None
```

Going through `production_block_reason` matters: it already knows the exceptions (director's
permission, regular customer within the credit limit, check switched off), and none of those
customers should be asked for money.

`muddat` is `null` once the deadline has passed. The bot then asks for the payment without a date.

With Part 1, a note is also needed where the reservation changes: `.project` upload, manual
recalculation, director's permission, and the expiry job.

**Question for the lead:** the clock starts when the `.project` file is uploaded, not when the price
is set. With 3 days, a price entered on the third day leaves the customer hours to pay, and one
entered later leaves no date at all. Should setting the price for the first time restart it? It is
fairer to the customer, and keeps the material reserved for longer.

### 2.3 Who to call

**Now:** the bot shows one phone number for the whole workshop, from its own settings.

**Change:** add `menejer: str | null` to the detail answer: the name of the user who created the
order (`created_by_id`), only if that user is an active manager with a name. Otherwise `null`, and
the bot shows the workshop contact as it does today.

**Not the phone.** The only number MES has is the one on the staff member's account. It was
given for work inside MES, not for customers. If managers should be called directly, a separate
"phone for customers" field on the user is the right way. That one does need a migration.

An order has no "responsible manager", only a creator. If orders are handed over between managers,
the name will be wrong; in that case leave this line out.

### 2.4 Product sizes, materials and pictures

**Now:** the customer sees only a name such as "01 shkaf", and cannot check that it is what they
ordered.

**Change:** two fields on `mahsulotlar[]`, both empty when unknown:

| Field | Where it comes from |
| --- | --- |
| `olcham`: width, height, depth in mm | The 3D model. MES already works it out, but only in the browser (`gabarit` in `components/Bazis/model.ts`). Do the same on upload and keep it in the file's `meta`. Models uploaded earlier need one recalculation |
| `materiallar`: list of names | The product's parts, grouped by `material_name`. Leave out thin sheets such as the 3 mm back panel, which mean nothing to a customer |

The size rule must skip walls, floors, tiles and the invisible `zamena` layer, as `gabarit` does;
otherwise a kitchen is measured by its wall. The rule would then exist twice, in TypeScript and in
Python, and both have to be changed together.

**Pictures need nothing from MES.** While the 3D link is open, its public page already serves a
picture of each product, and the bot can pass it on. With the link closed there is no picture,
which is right: staff have not shown the design yet.

The questionnaire (`Order.survey`) also has sizes, colours and materials, but it is optional and
was empty on all 30 local orders. If it is filled in regularly in production, it is worth adding
later.

### 2.5 "The customer sees this" next to Izoh

**Now:** the bot shows the order's Izoh to the customer (owner's decision, 2026-12-23). The order
form does not say so, and the same text also goes to the cutting program as its note. A manager
can easily write something there that is meant only for the workshop.

**Change:** one `FormDescription` under the field in `components/Orders/orderForm.tsx`, which covers
both the new and the edit form. Suggested text: *"Bu izohni mijoz ham botda ko'radi."*

**Before the first real customer is linked,** somebody should read the notes on existing orders:
they become visible the moment that customer signs in.

If managers need private notes too, the alternative is a second field for customers. That needs a
migration, and the bot would switch to it.

## Part 3. A bug in MES, found on the way

**A payment made just after the deadline is ignored.** Expired reservations are marked by a job that
runs every 5 minutes. If the customer pays the full required amount after the deadline but before
that job runs, `check_payment` does nothing: the reservation is no longer valid, and not yet
marked expired. The job then marks it expired, and production stays blocked although the money is
there, until someone recalculates the reservation or the director gives permission.

A payment before the deadline works, and so does one after the job has run.

**Fix:** in `check_payment`, treat "past the deadline" the same as "marked expired":

```python
if rez.holat == FAOL and _now() <= rez.muddat:
    ...                                          # as now
    return YECHILDI
new = await reserve_for_order(db, order)         # expired, whether or not the job has marked it
return new.holat if new is not None else None
```

It matters more once 2.2 exists, because customers will then be paying against that deadline.

## What was checked for Parts 2 and 3

Run on 2026-12-25 against a local MES with demo data. Everything that changes data was rolled back.

| Check | Result |
| --- | --- |
| Receipt number in the data the endpoint already loads | Present on all 41 payments, 25 orders |
| `tolov_talabi` as written above: priced and under 50% paid | Amount and date |
| Same, deadline passed (before and after the job) | Amount, no date |
| Same: no price yet, paid in time, director's permission, regular customer within the limit | `null` in all four |
| Cost of `tolov_talabi` | about 2 ms per order with the technologist, average of 6 |
| Does setting the price move the deadline? | No |
| Manager lookup through `created_by_id` | Works with a creator set by hand. The demo orders have none, so it was not seen on real ones |
| Size: `gabarit` compared with a Python version, one demo model | Same: 2205 × 1811 × 1500 mm. No wall or tile in that model, so that rule was not exercised |
| Materials grouped per product, 4 products | about 10 ms for the order |
| Product picture through an open 3D link | 200, PNG, 23 KB |
| Today's bot given answers with the new fields added | Shows exactly the same as before, 16 of 16 answers |
| Late payment before the job runs: now / with the fix | Blocked / not blocked |
| Payment in time, and after the job: now / with the fix | Not blocked / not blocked |

**Not built or tested:** the new fields in the API, the size saved on upload, the form text, and
the bot screens that will show all this.

## Parts 2 and 3 are done when

- Each payment in the bot shows the number that Kassa shows for it.
- An order waiting for its advance shows the amount and the date; after the payment both disappear.
- A regular customer within the credit limit is never asked for an advance.
- A payment one minute after the deadline unblocks production.
- The order form says that the customer sees Izoh.
