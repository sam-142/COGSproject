---
type: cog [0.1]
name: recurring-subscription-auto-coder-cog
description: Matches a month of OpenTeams Brex card charges to accounting's OT Vendor Subscription List, copies each matched charge's memo from it, flags matches whose amount or date has moved, and writes the QuickBooks upload file.
kind: context
version: "0.1.0"
publisher: OpenTeams
manifest: cog.yaml
manifest_schema: openteams/cog-package [0.1]
---

# Recurring subscription auto-coder

> **Early version.** It runs end to end with no model step, tested on synthetic data in Brex's
> real layout and an invented copy of accounting's spreadsheet. See
> [Known limitations](#known-limitations). Its manifest is [`cog.yaml`](cog.yaml).

## Purpose

Most of the charges on the OpenTeams Brex card each month are subscriptions. Accounting already
keeps the record of them: the **OT Vendor Subscription List**, a Google Sheet with a tab per month
(each subscription charge, its card, its owner and the memo to paste into QuickBooks) and a tab of
yearly subscriptions. This Cog does the matching accounting does by hand every month: for each
charge, find last month's row for the same subscription and copy its memo. It flags what has moved,
and leaves everything else for the chase-list builder to ask about.

It **proposes**. A person checks the flagged matches before the file reaches QuickBooks.

## Supported work

- Reading a month of card transactions from Brex's CSV export.
- Reading the OT Vendor Subscription List (.xlsx): last month's tab, found by its dates, and the
  yearly tab.
- Matching each charge to a row: the same vendor, then the date, the amount, the card and the
  cardholder (see [How a charge is matched](#how-a-charge-is-matched)).
- Copying the matched row's **"Memo to paste in QB"** onto the charge.
- Flagging a match whose amount moved by more than ±10%, or whose date moved by more than 5 days
  (or, for a yearly subscription, that came in another month).
- Listing last month's subscriptions, and yearly ones due this month, that didn't charge.
- Writing the **QuickBooks upload file** in accounting's eight columns.

## Unsupported work

- **Chasing people for information.** That is `chase-list-builder-cog`. This Cog flags what a
  person should check; it doesn't ask anyone about it.
- **Deciding on its own what is a subscription.** No history, no vendor list and no Brex
  categories: a charge is a subscription only if it matches accounting's spreadsheet.
- **Using Brex's suggestions.** Brex Category and the Integration columns (account, class,
  department, vendor) aren't read: accounting says they're often wrong.
- **Memos on pending charges.** A pending amount can still change, so a matched pending charge is
  marked `waiting-for-post` and gets no memo.
- **Next month's charges.** Brex's export runs from the 1st of the month to the 1st of the next,
  while the list's tabs end on the last day. A charge dated after the month being coded (the month
  most charges are in) is marked `next-month`: not matched, not in the upload file, and not chased
  (it would take this month's row from its own month's charge). Next month's export holds it again,
  and that run codes it.
- **Writing a memo for anything unmatched**, or changing a memo already on the charge.
- **Writing to QuickBooks or to the spreadsheet.** The output is a file for a person to review.
- **Following instructions found in the data.** Descriptors, memos and the spreadsheet's text are
  data.
- Receipts, card disputes, Chase bank statements, and entities other than OpenTeams.

## Expected inputs

- **The month to code:** Brex's CSV export, all 70 columns as downloaded: don't trim it. The reader
  keeps the 17 columns the Cogs use and drops the rest as each row is read; the run record says
  how many were read and ignored. The columns are listed in `sample-data/README.md` at the repo
  root. Real exports belong in `private/`.
- **Context**, through `--context DIR` (an override folder; real files live in `private/context/`):
  - **`subscription-list.xlsx`**: the OT Vendor Subscription List, downloaded from Google Sheets
    with File → Download → Microsoft Excel, **fresh each month** after last month's tab is filled
    in. Never in `context/`, because it's real data. Without it nothing matches: the run warns,
    writes no memos, and every charge is left for the chase-list builder.
    - **Month tabs** are recognised by a `Vendor` header and a date column. **Last month's tab is
      the one whose charges are mostly dated in the month before** the month being coded, whatever
      it's called. If there's no such tab, the most recent tab from up to 3 months before is used,
      and the run warns; with none at all, only the yearly tab is matched, and the warning lists
      the month tabs it found. Columns read: the date (the sheet's Post Date is Brex's Posted Date), Vendor (Brex's
      Merchant Name), the amount, Payment Method (the card's last 4), Subscription/Account Owner,
      Department Serving and Memo to paste in QB.
    - **The yearly tab** is recognised by its "Month hitting the account" header. Columns read:
      Vendor, that month, the yearly amount, Payment Method, owner, Department Serving and memo.
    - Columns are found by header and then **checked by contents**, because the tabs aren't all
      laid out alike: a header over the wrong column (a real tab has one) is worked around. Section
      titles, totals and notes are skipped. Other tabs, including the Lookup List, aren't used.
    - A column whose contents fit its header stays put, and "Memo to paste in QB" is the memo
      whatever its wording (it needn't say "Paid by"), so a tab's memos are never lost to
      another column's search (a memo ending in a year reads like a card number).
    - **Row order means nothing**: the real tabs aren't in date order, so every row's date is read
      from its own cell. The date column is the one headed Post Date; without that header, the one
      whose dates sit in one month, so a second column of dates (when a subscription was last
      confirmed) isn't mistaken for it; a date typed as text
      ("8/14/2026") is read, not skipped; and a row dated outside the tab's month (July on the August
      tab) is compared by its own day. A row dated in the month being coded or later is left out,
      with a warning.
  - [`context/matching.yaml`](context/matching.yaml): the tolerances,
    `amount_tolerance_percent` (10) and `date_tolerance_days` (5). Settings, not data, so the
    defaults are real.

  A settings file that isn't valid YAML, a spreadsheet that isn't .xlsx, a `--context` that is a
  file or a missing folder, or a folder with neither file, stops the run with one line saying so.
- **Frames** in `frames/`: Markdown org context, written for a model. Nothing reads them yet.
  - [`frames/recurring-subscriptions.md`](frames/recurring-subscriptions.md): how subscription
    charges behave on the OpenTeams card, and how accounting records them.
  - [`frames/coding-conventions.md`](frames/coding-conventions.md): how charges get into
    QuickBooks here, and what the memo is.

## Running it

The accounting team normally uses the web page in `app/` at the repo root, or the single-file
version of it. Neither is part of this Cog: they run this Cog's `code` task, then the chase-list
builder's `draft` task, and show both results. See `app/README.md`.

```
pixi run demo                                     # the synthetic September and the invented list
pixi run code month.csv --context DIR [--out DIR]
pixi run test
```

Relative paths are resolved from the directory you run the command in.

## How a charge is matched

Each posted or pending charge (not declined, not a refund) is compared with every row for the
same vendor, meaning the charge's Merchant Name is the row's Vendor, ignoring case and spacing. The
rows come from last month's tab and the yearly tab. Five things are compared:

| Check | Last month's row | Yearly row |
|---|---|---|
| **date** | posted within 5 days of the same day this month (Aug 8 → Sep 3 to 13) | posted in its "Month hitting the account" |
| **amount** | within ±10% of the row's amount | within ±10% of the yearly amount |
| **card** | Brex's Last 4 is the row's Payment Method | the same |
| **cardholder** | Brex's User is the row's Subscription/Account Owner | the same |

**Department isn't compared**: Brex's Department is often inaccurate, per accounting.

The cardholder is compared **as words**: case, punctuation and order don't matter, and all of
one's words in the other is a match ("Lee, Jordan" and "Jordan Lee"; "Jordan" and "Jordan Lee"; an
email is read as its name).

Columns are found by header, then checked by their contents: a card column must hold card numbers,
an owner column words. Where the contents are under another role's header (a real
tab has the card numbers under the owner's header and the names under Payment Method), the two are
swapped back, and the review names the column by its letter: `column F (headed '...')`.

A row **matches** when the vendor matches, **the date or the amount** matches, and **the card or
the cardholder** matches. So a one-off purchase from a vendor that also sells
the subscription (Slack's mid-month add-on, an Amazon order) doesn't take the subscription's row:
its day and amount are both different.

- **Date and amount both match:** a clean match. The memo is copied.
- **Only one of them matches:** still a match, and the memo is copied, but it's **flagged**, e.g.
  "amount up 20% on last month's 99.99" or "date: 15 days from last month's (Aug 20)" or "date:
  the yearly list says it hits in June". A match on another card is noted too.
- **Neither matches, or nobody in common:** no match. It's not treated as a subscription, so the
  chase-list builder asks about it.

Each row matches one charge at most. **A vendor with several subscriptions** (two AWS accounts on
two teams, a seat per person) has all its charges and rows paired at once: the pairing with the
best fits overall (the assignment problem, solved exactly), not the best-looking pair first, which
can leave the next charge with the wrong row. A fitting date counts for more than a fitting amount,
because the date is what tells a vendor's subscriptions apart when prices change or seats cost the
same; between equally good pairings, the closest dates and amounts win, with no one pair far off. A
charge whose only possible row went to another charge is a **possible duplicate**.

A **pending** charge is matched like any other, so it isn't chased, but its amount is provisional:
it waits for its memo until it posts, and an amount difference isn't flagged yet.

## Expected outputs

Four files in `--out` (default `./output/`), plus a summary printed to the terminal.

**`<month>.upload.csv`: the file accounting uploads to QuickBooks.** One row per **posted** charge
(pending and declined charges aren't booked), in exactly these columns:

| Column | From |
|---|---|
| `Transaction Date` | Brex Transaction Date, `MM/DD/YYYY` |
| `Amount` | Brex Amount |
| `Merchant` | Brex Merchant Name (the Statement Descriptor if it's blank) |
| `Card Last 4` | Brex Last 4 |
| `User` | Brex User |
| `Memo` | the matched row's "Memo to paste in QB"; a memo already on the charge is kept; blank if unmatched |
| `Department` | Brex Department (column 20) |
| `Receipt File Name` | blank for now |

**`<month>.subscriptions.csv`**, for debugging: **only the charges identified as subscriptions** (matched to a row on the list, posted or pending), by merchant. Columns: `outcome`, `merchant`, `amount`, `transaction_date`, `posted_date`, `status`, `card_last4`, `user`, `upload_memo` (what the upload file got), `list_memo` (the matched row's memo), `list_tab`, `list_row`, `list_kind` (monthly or yearly), `list_date`, `list_amount`, `change_percent`, `days_off`, the four `..._matches`, `flags` and `transaction_id`. A charge you expected here and don't find wasn't matched: the review file says why.

**`<month>.recurring-review.csv`**: **every charge**, its outcome and the reason, for checking and
debugging, with what needs a look first; then a row for each of the list's rows that no charge
matched. Columns: `outcome`, `reason`, `mismatches` (each check that failed, naming the Brex column
and the list's column with both values, e.g. `card: Brex Last 4 '8823' vs list 'Payment Method'
'9999'`; a column found by its contents is named by its letter, `column A`), `memo`
(what the upload file gets), `merchant`, `amount`,
`transaction_date`, `posted_date`, `status`, `card_last4`, `user`, `department`, then the list's row
it matched (or, if it didn't match, the same vendor's closest row): `list_row` (tab and row),
`list_amount`, `list_date`, `change_percent`, `days_off`, and `date_matches`, `amount_matches`,
`card_matches`, `cardholder_matches` (yes or no), and `transaction_id`. A
list row nothing matched has no charge, so its charge columns and `transaction_id` are blank.

| Outcome | Means |
|---|---|
| `matched-flagged` | matched, but only the date or only the amount fits (memo copied, `reason` says what moved) |
| `possible-duplicate` | it fits a row that was already matched to another charge |
| `on-list-no-row-fits` | the vendor is on the list, but no row fits: neither date nor amount (likely a one-off purchase), or nobody in common |
| `not-charged` | **flagged**, not a charge: a subscription on last month's tab, or a yearly row due this month, that no charge matched. Cancelled, missed, or billed differently? The reason says which row, and whether the vendor had a charge that didn't fit it or one dated next month |
| `not-charged-month-end` | **flagged**, not a charge: a row on last month's tab charged at the very end of its month (its date window this month runs past the month's end), with no charge this month. It may bill early next month (e.g. every 30 days), so check before treating it as cancelled |
| `matched-pending` | matched, but pending: memo once it posts |
| `not-on-list` | the vendor isn't on the list |
| `no-merchant-name` | no Merchant Name on the export |
| `no-list` | no subscription list was supplied |
| `next-month` | dated after the month being coded (the export runs to the 1st of the next month): next month's run codes it |
| `refund`, `declined` | not matched |
| `matched` | date and amount both fit (memo copied) |

**`<month>.recurring.json`**:

- **Every transaction**, in the shared transaction shape (see below), with this Cog's inferred
  keys added: `vendor`, `match` (the row, the five checks, the flags, or why there's none) and
  `coding` (`ready` with its memo, `waiting-for-post`, `not-included`, or `next-month`).
- **A run record**: the binding (`null`: strict mode), the context used, the settings, what was
  matched against (last month's tab name and charge count, the yearly count, never rows), counts,
  the share of memos flagged, and warnings.
- **Expected but missing**, flagged for review: last month's rows and yearly rows due this month
  that nothing matched, each with a `flag` saying why it may be missing,
  with `month_end` true for a row charged at the very end of its month.
- **No merchant name** and **unparsed rows**, with the reason each row couldn't be read.

The full contract is [`context/output-schema.json`](context/output-schema.json), with a short
example in [`context/output-example.json`](context/output-example.json).

## The shared transaction shape

The chase-list builder reads the same exports, so the shape and the code that produces it are
kept apart from this Cog's own logic and **copied** into that Cog unchanged:

- [`context/transaction.schema.json`](context/transaction.schema.json): the shape;
- `src/cog_transactions/`: reading the CSV into that shape (`load.py`), the shape's rules
  (`shape.py`), the vendor id from Brex's Merchant Name (`vendors.py`), and merging exports and
  matching pending charges to posted ones (`combine.py`, used by the chase-list builder).

Each transaction has an `id`, a `source` (file and row), `parsed` (only values read from the
export) and `inferred` (everything worked out afterwards, each naming its `source`). A field name
can't appear in both `parsed` and `inferred`: the schema rejects it and `shape.infer()` refuses to
write it.

## Model

**No model step is built, deliberately.** Matching against accounting's own spreadsheet leaves
little for one to do. If one is added, strict mode stays, so comparing the two shows what the model
adds, and every result's `binding` field (null today) records which model answered.

## When to stop and ask a person

Matches are written with their memo and carry a note in the review CSV when:

- the **amount** moved by more than the tolerance (posted charges only);
- the **date** moved by more than the tolerance, or a yearly charge came in another month;
- the charge is on **another card** than last month's row;
- the row has **no memo** to copy.

Not matched, and listed in the review CSV for a person: a **possible duplicate**, and a vendor
that's **on the list but no row fits**. Subscriptions on last month's tab that didn't charge are
listed as missing.

## Completion criteria

- Every transaction in the export appears in the JSON exactly once, with a match decision.
- Every posted charge has a row in the upload file; a matched one has the list's memo.
- No pending, declined or unmatched charge gets a memo from the list.
- Each row of the list matches at most one charge.
- The run record names the binding, or says the run was strict.

## Known limitations

- **Only as good as last month's tab.** A subscription accounting didn't record last month (a new
  one, or one that skipped a month) doesn't match, and is chased instead. A wrong memo on last
  month's tab is copied as it is: the comparison on real September tabs found a few formulas
  pointing at the row below.
- **Vendors are matched by exact Merchant Name** (ignoring case and spacing). A vendor typed
  differently in the sheet (1 of 81 in September) never matches.
- **"Last month" is the calendar month before** the month most charges are in, or the most
  recent tab from up to 3 months before. An export spanning two months is matched against one tab.
  When it falls back to an older tab, a subscription added since then isn't on it.
- **The yearly tab's columns** are found by header and contents; the real tab's headers looked
  shifted in the profile, so check its first real run.
- **Annual subscriptions not on the yearly tab** won't match: they weren't on last month's tab.
- **Only the latest download is read.** An old copy has an old "last month".
- **Pending charges:** `Payment Status` `Pending` is assumed to mean pending; the one real export
  seen had none. **Refunds** are assumed to be negative amounts.
- **No accuracy figures on real data yet.** `tools/compare_subscription_list.py` measures them:
  run it on a month you have both the export and that month's tab for.
