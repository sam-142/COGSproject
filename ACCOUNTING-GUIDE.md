# Card reconciliation: how to use it

One file, **Card Reconciliation.html**, that opens in your web browser. You give it this month's
Brex statement and the OT Vendor Subscription List. It matches each charge to last month's tab (and
the yearly subscriptions), and gives back:

- **the QuickBooks upload file**: every posted charge in your eight columns (Transaction Date,
  Amount, Merchant, Card Last 4, User, Memo, Department, Receipt File Name), with the memo copied
  from the subscription list where the charge matched;
- **a review report**: every match, with anything to check first (an amount or date that moved);
- **one Slack message per person**, covering every charge of theirs the list didn't match, ready
  to copy and send. It never sends anything itself.

**Nothing leaves your computer.** The page works entirely inside your browser. It doesn't use the
internet at all, and is built so it can't. Everything you give it is gone when you close the tab.

---

## Setup (once)

There's nothing to install. Save **Card Reconciliation.html** somewhere easy to find, such as
**Documents**. Use a current **Chrome, Edge, Safari or Firefox**.

---

## Each month

### Before you start: download the statements from Brex

Download **this month's card statement** from Brex, as a CSV file: the same full export you use now.

And download **the latest OT Vendor Subscription List**: open it in Google Sheets, then **File →
Download → Microsoft Excel (.xlsx)**. Charges are matched to last month's tab and the yearly tab,
and take their memos from it, so download it fresh each month, **after last month's tab is filled
in**.

> **Don't open and save these files in Excel first.** Looking at them is fine, but saving them in
> Excel changes the dates and card numbers, and the charges won't be read correctly. If you
> saved one, download it again from Brex.

### Step 1: Open it

Double-click **Card Reconciliation.html**. It opens in your browser. Wait a few seconds until it
says **Ready.** under the Run button.

### Step 2: Drop in the files

Drag files onto the boxes, or click a box to choose them.

| Box | What goes in it |
|---|---|
| **This month's statement** | this month's Brex CSV, one file. Brex's export runs to the 1st of next month; charges dated that day are left for next month's run (`next-month` in the review), so nothing is coded twice |
| **OT Vendor Subscription List** | the .xlsx you just downloaded from Google Sheets |

### Step 3: Press Run

It takes a few seconds. If something is wrong with a file, the page says what in one line (for
example, a missing column usually means the file was trimmed or re-saved; download it again).

### Step 4: Check the results and download

At the top, the numbers: how many charges need a look, how many subscriptions weren't charged, how
many messages were drafted, how many memos were copied. Below that, which tab it matched against,
**the downloads**, and any warnings. Then the sections, in the order to work through them. Click a
section's heading to open or close it.

1. **Charges to review** (open): charges matched to the list, with their memo copied, whose date
   or amount moved (or that were on another card). Check each one before you upload.
2. **Subscriptions not charged this month** (open): last month's subscriptions (and yearly ones
   due now) with no charge this month: cancelled, missed, or billed differently? Each shows the
   date it was charged last month (a yearly one, the month it's due) and says why, e.g. that it
   was charged at the very end of last month and may bill early next month (some subscriptions
   bill every 30 days, not on the same date), or that the vendor did charge but the charge didn't
   fit.
3. **Slack messages** (click to open): one per person, covering every charge of theirs that
   didn't match the list. Each has a **Copy** button: copy it, paste it into Slack yourself, and
   edit it first if you like. Nothing is sent for you.
4. **All transactions** (click to open): every charge, what happened to it and why, the same as
   the review report.
5. **Download the QuickBooks upload file** (at the top, once you've checked the above). One row per posted charge, in your eight columns. The
   Memo is copied from last month's row for the same subscription (or the yearly tab); a memo
   already on the Brex charge is kept; charges that didn't match have no memo yet. Receipt File
   Name is blank for now. This is the file to upload to QuickBooks.
6. **Download the review report** (also at the top) if you want it in Excel. It has every charge, the ones to check
   first:
   - `outcome` says what happened: `matched`, `matched-flagged` (only the date or only the amount
     fit), `on-list-no-row-fits` (the vendor's on the list, but this charge doesn't fit any row),
     `not-on-list`, and so on;
   - `mismatches` names each column that didn't match and gives both values, e.g. "card: Brex
     Last 4 '8823' vs list 'Payment Method' '9999'". People are compared as words, so "Jordan"
     matches "Jordan Lee". Department isn't compared, because Brex's is often inaccurate;
   - `reason` says why, e.g. "amount up 20% on last month's 99.99" or "on the list, but neither
     its date nor its amount matches: likely a one-off purchase";
   - `list_row` is the row on the spreadsheet it matched (or came closest to), and the
     `..._matches` columns say which of date, amount, card and cardholder fit it.
   When a charge you expected to match didn't, those columns say why.
   After the charges come last month's rows that **nothing this month matched**: `not-charged`,
   or `not-charged-month-end`.
7. **Subscriptions identified** (under **Other files**), for checking the matching: only the
   charges matched to the list, each with the row it matched and that row's memo next to the memo
   the upload file got. A subscription you expected and don't find there wasn't matched; the review
   report says why.

The downloads go to your **Downloads** folder. They contain statement data, so file them where you
keep statements now.

### Step 5: Close the tab

Everything you gave it, and every result, disappears when you close the tab. **Save your downloads
first.**

---

## What this test version doesn't do yet

Please tell us when something looks wrong. That's what this test is for.

- **It's only as good as last month's tab.** A subscription that isn't on it (new this month, or
  it skipped a month) doesn't match, so it's in someone's Slack message instead. A memo that's
  wrong on last month's tab is copied as it is.
- **A vendor spelled differently in the spreadsheet from Brex's merchant name never matches.**
- **The spreadsheet's rows can be in any order.** Each row's date is read from its own date
  cell, and a date typed as text works too. A row on last month's tab dated this month is left
  out, with a warning: move it to this month's tab, or fix its date.
- **How a charge is matched:** the same vendor, then roughly the same date (within 5 days) or
  roughly the same amount (within 10%), and the same card or the same person. Department isn't
  used: Brex's is often inaccurate. When a vendor has several subscriptions on the list, its
  charges are paired with its rows by date first: the charge on the 5th gets the row from the 5th,
  even if a price change moved its amount nearer another row's.
  Tell us when a match looks wrong, or a subscription didn't match.
- **Without the spreadsheet nothing matches**, so every charge would be in a Slack message.
- **Slack messages go to the cardholder** named on the Brex charge. On a shared card, that may
  not be who made the purchase.
- **It doesn't remember which charges were already chased**, so a charge still without a memo is
  drafted again next time.
- **Pending charges get no memo** until they post, because the amount can still change.

---

## If something goes wrong

| What you see | What to do |
|---|---|
| "This page couldn't start" | Use an up-to-date Chrome, Edge, Safari or Firefox, and open the file from your computer, not from inside an email or chat preview |
| It never says **Ready.** | Give it up to a minute on an older computer. If it still doesn't, close the tab and open the file again |
| An error about a missing column or a date | The CSV was trimmed or re-saved in Excel. Download it again from Brex |
| "isn't an .xlsx file" for the subscription list | Download it again from Google Sheets with File → Download → Microsoft Excel (.xlsx) |
| Anything else | Take a screenshot of the page, **with no statement data visible**, and send it to Sam |

---

*For Sam: the file is built by `python3 tools/build_single_file.py` into `dist/` (committed, no
context). `--context private/context` builds a copy with the real context files in, written to
`private/Card Reconciliation.html`: it contains the vendor list, so share it only with accounting. The folder version with `Start Card Reconciliation.command` / `.bat` still works too.*
