# COGSproject

Two Cogs that take the routine work out of OpenTeams' Brex card reconciliation. Both are pixi
packages, built to Trent Oliphant's CogSpec v0.1 (`cogs/SPEC.md`).

| Cog | What it does today |
|---|---|
| **Recurring subscription auto-coder** (`cogs/recurring-subscription-auto-coder-cog/`) | Matches a month's Brex charges to accounting's OT Vendor Subscription List (last month's tab and the yearly tab), copies each match's memo, flags matches whose amount or date moved, and writes **the QuickBooks upload file** in accounting's eight columns, plus a report of what to check. |
| **Chase-list builder** (`cogs/chase-list-builder-cog/`) | Finds the charges accounting needs details on (what the subscription list didn't match) and drafts **one message per person** covering all of theirs, for a person to review and send. It never sends anything |

Both read **Brex's standard CSV export** (all 70 columns, as downloaded) and keep only the 17 columns
they use; Brex's own suggested category and coding are never read. Neither uses a model yet: every step is deterministic, and the model is deliberately
left until last.

## Where things are

| Path | What |
|---|---|
| `cogs/` | the two Cogs, the spec, and accounting's answers so far (`questions.md`). `cogs/README.md` describes how each Cog is built |
| `sample-data/` | synthetic test data in Brex's real layout, one folder per test case, plus the invented context the tests use |
| `app/` | the web page for the accounting team, over both Cogs. Contains no Cog code: it runs each Cog through its pixi tasks |
| `tools/` | scripts you run yourself on real data: `profile_export.py` (shape-only summary of an export), `profile_subscription_list.py` (shape-only summary of the OT Vendor Subscription List, `.xlsx` or `.csv`), `compare_subscription_list.py` (the auto-coder's results for a month against that month's tab of the list, counts only) and `build_single_file.py`, which builds the one-file page |
| `private/` | **real exports and real context files.** Gitignored, and blocked from Claude |
| `dist/Card Reconciliation.html` | **the whole thing as one file** that runs in the browser: no install, no internet. Built by `python3 tools/build_single_file.py`. Committed, with no context in it; `--context private/context` builds a copy with the real context into `private/` instead |
| `ACCOUNTING-GUIDE.md` | step-by-step instructions for the accounting team: setup on a Mac or Windows, and each month |
| `ROADMAP.md` | what's done and what's left |
| `CLAUDE.md` | rules and conventions for working in this repo |

## For the accounting team: the app

A small web page runs both Cogs in one go. It runs on your own computer only and loads nothing from
the internet, so statements never leave the machine. It lives in `app/`, outside both Cogs.

Step-by-step instructions for non-technical users, Mac and Windows, are in **`ACCOUNTING-GUIDE.md`**.

1. **Double-click `Start Card Reconciliation.command`** (Mac) or **`Start Card Reconciliation.bat`**
   (Windows) in this folder. A window opens, and the page
   opens in your browser. The first start can take a minute or two while it sets itself up.
   It uses `private/context` (the subscription list, settings, cards) and the chase log in `private/`
   when they're there.
2. Drop **this month's Brex statement** in the first box, and **the latest OT Vendor
   Subscription List** (from Google Sheets: File → Download → Microsoft Excel) in the second:
   charges are matched to it and get its memos. The spreadsheet is the only file the page takes
   besides the statement: the other context files (cards, tolerances, the chase policy and the
   message wording) come from `private/context`.
3. Press **Run**.
4. Download **the QuickBooks upload file** and **the review report** (every charge, its outcome, why, and each column that didn't match with both values; then
   last month's subscriptions with no charge this month, flagged; also shown at the
   bottom of the page). Below
   them is **one Slack message per person**, covering every charge of theirs the list didn't
   match, each with a Copy button. Nothing is sent.
5. **Close the window** (or press Ctrl+C in it) when you're done. Everything you uploaded, and every
   result, is deleted when it stops; save the downloads first.

**One-time setup:** the computer needs [pixi](https://pixi.sh) installed; the launcher says so if it
isn't. The first start downloads each environment (a few minutes); after that it needs no internet.
The first double-click may be blocked: on a Mac, **System Settings → Privacy & Security → Open
Anyway**; on Windows, **More info → Run anyway**. The environments are locked for Apple-silicon and
Intel Macs, Windows and Linux.

The same page from a terminal, with options: `pixi run --manifest-path app/pixi.toml ui
--context private/context --log private/chase-log.json`.

More in `app/README.md`.

## Running on real data (command line)

Real exports, real context files and the outputs all stay in `private/`. From the repo root:

```bash
# auto-coder: the month, matched against private/context/subscription-list.xlsx
pixi run --manifest-path cogs/recurring-subscription-auto-coder-cog/pixi.toml \
  code private/brex-2026-09.csv --context private/context --out private/output

# chase-list builder: the same export; what the auto-coder matched isn't chased
pixi run --manifest-path cogs/chase-list-builder-cog/pixi.toml \
  draft private/brex-2026-09.csv --coded private/output/brex-2026-09.recurring.json \
  --context private/context --log private/chase-log.json --out private/output
```

`--context` is a folder of real context files: `subscription-list.xlsx` (the latest download of
the OT Vendor Subscription List), and any settings that replace the Cogs' defaults one file at a
time (`matching.yaml`, `cards.yaml`, `chase-policy.yaml`, `message-template.md`).

**Real data never passes through Claude.** Claude runs in Anthropic's cloud, and accounting's rule
is that statements don't go to the public cloud. Run the Cogs and tools yourself, read the outputs
yourself, and describe problems in general terms. See `CLAUDE.md`.

## Original brief

**Recurring subscription auto-coder:** identify monthly recurring transactions, and structure them
for QuickBooks. *Done: charges are matched to accounting's own subscription list, and the upload
file carries each match's memo.*

**Chase-list builder:** parse the transactions, identify missing information, draft an outreach
message, then parse the responses and add the answers to the transaction. *Done up to drafting;
reading replies back in is next.*

**Receipt parsing** (physical and digital receipts) is not started, and whether it belongs in the
chase-list builder or its own Cog is still open.

Status, and everything left to do, is in `ROADMAP.md`.
