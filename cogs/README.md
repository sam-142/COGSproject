# COG implementation

**This is where the implementations for the cogs Chase-List Builder and Recurring subscription auto-coder live**,

---

Each Cog is a folder with a `COG.md` (what it does, for people), a `cog.yaml` manifest, a `pixi.toml` (its commands), its code in `src/`, its context in `context/` and `frames/`, and its tests and test data in `tests/` and `evaluation/`. These COGS are built by referencing (but not bound by) the cogspec (SPEC.md) written by Trent Oliphant.

---

**Hurdles**

Here are some things I think it is worth keeping in mind during development:

**Pending transactions**

Card transactions appear pending with a provisional amount and a descriptor that often changes on settlement two to four days later. At a 3-day cadence we will see both states constantly. Proposed solution: chase on pending, code on posted. Chasing early is better because people remember what they bought on Tuesday, not three weeks ago, but never propose a QuickBooks coding off an amount that can still change. Most aggregators give you a link from the posted transaction back to its pending ID; if yours doesn't, match on card, merchant and date proximity and mark the link as inferred.

---

**Current Architecture:**

Two independent Cogs, each its own pixi package. There is no shared parsing Cog: the part both need
(reading Brex exports into one transaction shape) is **copied** between them unchanged, and the
chase-list builder's tests fail if the copies differ.

| Cog | Status |
|---|---|
| `recurring-subscription-auto-coder-cog` | runs end to end on Brex's real export layout; matches charges to accounting's OT Vendor Subscription List and writes the QuickBooks upload file and a review report; no model step; 59 tests |
| `chase-list-builder-cog` | runs end to end the same way; drafts one message per person from a template; reading replies not built; no model step; 88 tests |

The web page for the accounting team is **not part of either Cog**: it lives in `app/` at the repo
root and runs both Cogs through their pixi tasks (`code`, then `draft`), so no web code lives in a
Cog. Its single-file version, `dist/Card Reconciliation.html`, runs the same code in the browser.
See `app/README.md`.

Neither Cog ships with real or invented data in its defaults. Real context goes in an override
folder (`--context`) outside the repo; the invented data the tests and demos use lives in
`sample-data/`.

---

**Recurring subscription auto-coder**

```
recurring-subscription-auto-coder-cog/
  COG.md              what the Cog does and doesn't do
  cog.yaml            manifest: interfaces, where context lives
  pixi.toml           environment + tasks (the Cog's commands)
  pyproject.toml      makes src/ installable

  src/cog_transactions/   SHARED - identical in both Cogs
    load.py               Brex CSV -> transactions; keeps 17 of the 70 columns, none of Brex's suggestions
    shape.py              the transaction shape and its rules
    vendors.py            vendor id from Brex's Merchant Name
    combine.py            merging exports, linking pending charges to posted ones

  src/auto_coder/         this Cog only
    cli.py                the `code` command
    core.py               runs the steps in order, builds the run record
    context.py            loads matching.yaml and subscription-list.xlsx; the override folder
    subscription_list.py  reads the OT Vendor Subscription List: last month's tab and the yearly tab
    match.py              matches each charge to a row: vendor, then date, amount, card, cardholder
    coding.py             the memo: copied from the matched row
    report.py             writes the upload file, the review CSV, the JSON, the summary

  context/
    matching.yaml             the tolerances (±10% amount, ±5 days): settings
    transaction.schema.json   SHARED. The transaction shape
    output-schema.json        the full output contract
    output-example.json       a short real output
                              (subscription-list.xlsx: never here; only in an override folder)

  frames/             Markdown org context for a model (nothing reads it yet)
  evaluation/fixtures/   test cases copied from sample-data/, including the invented subscription list
  tests/                 59 tests
```

**How a run flows:**

```
Brex CSV for the month + the OT Vendor Subscription List (.xlsx)
  -> load        parsed: the 17 columns used, exactly as the export says
  -> vendors     inferred.vendor   (Brex's Merchant Name)
  -> match       inferred.match    (last month's tab, found by its dates, and the yearly tab:
                                    the row, the five checks, flags; or why there's none)
  -> coding      inferred.coding   (the row's "Memo to paste in QB"; pending waits)
  -> report      output/<name>.upload.csv            accounting's eight columns: what gets uploaded
                 output/<name>.recurring-review.csv  every charge, its outcome and why
                 output/<name>.recurring.json        everything, for tools and the chase-list builder
```

A charge matches a row when the vendor matches, the **date or the amount** matches (±5 days from
last month's day, or the yearly tab's month; ±10%), and **the card or the cardholder** matches
(department isn't compared: Brex's is often inaccurate). Both date and amount: a clean match. Only one: matched, flagged. Neither: not
a subscription, so the chase-list builder asks about it. Each row matches one charge at most.

**The upload file** (`output/<month file name>.upload.csv`): one row per posted charge, in exactly
these columns:

```
Transaction Date,Amount,Merchant,Card Last 4,User,Memo,Department,Receipt File Name
09/01/2026,252.00,GitHub,4417,Jordan Lee,"GitHub Paid by OT, Serving Engineering OT",Engineering,
```

Memo is the matched row's "Memo to paste in QB" (a memo already on the charge is kept; blank if
unmatched). Department is Brex's column 20. Receipt File Name is blank for now. It contains
statement data, so it belongs in `private/`.

**The review CSV** (`output/<month file name>.recurring-review.csv`): **every charge**, its outcome
and the reason, for checking and debugging. Columns: `outcome`, `reason`, `memo` (what the upload file gets), `merchant`, `amount`,
`transaction_date`, `posted_date`, `status`, `card_last4`, `user`, `department`, then the list's row
it matched (or, if it didn't match, the same vendor's closest row): `list_row` (tab and row),
`list_amount`, `list_date`, `change_percent`, `days_off`, and `date_matches`, `amount_matches`,
`card_matches`, `cardholder_matches`, `department_matches` (yes or no), and `transaction_id`.

| Outcome | Means |
|---|---|
| `matched-flagged` | matched, but only the date or only the amount fits (memo copied, `reason` says what moved) |
| `possible-duplicate` | it fits a row that was already matched to another charge |
| `on-list-no-row-fits` | the vendor is on the list, but no row fits: neither date nor amount (likely a one-off purchase), or nobody in common |
| `matched-pending` | matched, but pending: memo once it posts |
| `not-on-list` | the vendor isn't on the list |
| `no-merchant-name` | no Merchant Name on the export |
| `no-list` | no subscription list was supplied |
| `refund`, `declined` | not matched |
| `matched` | date and amount both fit (memo copied) |

**Running it** (from `cogs/recurring-subscription-auto-coder-cog/`):

```
pixi run demo                                   # synthetic September, invented subscription list
pixi run code sept.csv --context <folder>       # the folder holds subscription-list.xlsx
pixi run test
```

For real data, see the root `README.md`: everything stays in `private/`.

---

**Chase-list builder**

```
chase-list-builder-cog/
  COG.md              what the Cog does and doesn't do, and where a person approves
  cog.yaml            manifest: interfaces (draft, sent, demo), where context lives
  pixi.toml           environment + tasks

  src/cog_transactions/   SHARED - identical to the auto-coder's copy
  src/chase_list/
    cli.py                commands: draft, sent
    core.py               runs the steps in order, builds the run record
    context.py            loads and checks cards, policy, and the three-part template
    select.py             decides whether to chase each charge; records its card's channel
    draft.py              one message per person, numbered per charge, defusing Slack mentions
    log.py                the chase log: what a person has actually sent
    report.py             writes JSON, chase-list CSV, drafts for review

  context/
    cards.yaml                card -> channel, cardholder, users: empty by default
    chase-policy.yaml         what's chased, what each message asks (placeholder settings)
    message-template.md       opening / each charge / closing; editable, see context/README.md
    transaction.schema.json   SHARED
    output-schema.json, output-example.json

  frames/chasing.md       how chasing works at OpenTeams, for a model (nothing reads it yet)
  evaluation/fixtures/    test cases copied from sample-data/, plus the invented cards
  tests/                  88 tests, including checks that the shared copies match
```

**How a run flows, and where a person approves:**

The input is the same Brex export the auto-coder read, with the auto-coder's JSON (`--coded`):
what it matched to the subscription list isn't chased.

```
exports (any number, any length, may overlap) + the auto-coder's .recurring.json
  -> read, merge, drop duplicates
  -> vendor id from Brex's Merchant Name
  -> link pending charges to the posted charges that replaced them
  -> decide: draft / needs-routing / already-chased / skip
            (skip: matched by the auto-coder, has a memo, a refund, declined, already sent;
             needs-routing: no name on the export)
  -> one message per cardholder, from the template   (context/message-template.md)
  -> output/chase_<from>_to_<to>.chase.json, .chase-list.csv, .drafts.md
       |
  a person reviews the drafts and sends the ones they want        <- approval
       |
  pixi run sent <the .chase.json>  records them in the chase log  <- approval
```

The Cog never sends anything. A charge counts as chased only after `pixi run sent` (a draft id
records every charge in that message; a transaction id records one), so a draft nobody sent comes
back next run, and one that was sent never does, even when its pending charge reappears as posted
with a different amount.

**Running it** (from `cogs/chase-list-builder-cog/`):

```
pixi run draft <month>.csv [more.csv ...] --coded <month>.recurring.json [--context <folder>]
pixi run sent output/chase_<from>_to_<to>.chase.json
pixi run demo                    # synthetic data and synthetic cards
pixi run test
```

---

**What's shared, and how**

Copied unchanged between the two Cogs:

- `src/cog_transactions/`: `load.py` (reading and trimming Brex exports), `shape.py`, `vendors.py`,
  and `combine.py` (merging exports, linking pending charges to posted ones)
- `context/transaction.schema.json`
- `evaluation/fixtures/injection/`

Change them in one Cog, then copy them to the other. The chase-list builder's tests fail if any
shared file differs from the auto-coder's copy.

---

**Not built yet**

- Chase-list builder: reading replies back into the transactions
- Receipt File Name in the upload file (blank until accounting says where it comes from)
- Accuracy on real data: `tools/compare_subscription_list.py` measures it
- Model steps (none planned while matching against the spreadsheet does the job)

See `ROADMAP.md` for the full list.
