# Roadmap

How we get from two empty Cog folders to two working Cogs. Scope is the OpenTeams Brex card only:
10 cards, 60–80 transactions a month, about three quarters of them recurring software charges
(`cogs/questions.md`).

## Where we are

Both Cogs run end to end on **Brex's real export layout**, with no model step. One real export
(89 rows, one month) has been profiled and used; everything is tested on synthetic data in the same
layout.

| | Recurring subscription auto-coder | Chase-list builder |
|---|---|---|
| Runs end to end | yes | yes |
| Reads the real Brex export | yes: 17 of 70 columns, none of Brex's suggestions | yes: same shared reader |
| Main output | the QuickBooks upload file (8 columns, memos from the subscription list), plus a review CSV | one message per person, chase list, chase log |
| `COG.md` + manifest | yes | yes |
| Tests | 59 passing | 88 passing |
| Web page (`app/`, outside both Cogs) | runs this Cog, then the chase-list builder | shows its Slack drafts |
| Context files | the OT Vendor Subscription List (.xlsx) via `--context`; tolerances in `matching.yaml` | **empty default** cards; placeholder policy |
| Evaluation | not built | not built |
| Model step | not built, deliberately last | not built, deliberately last |

## Accounting's review (2026-11-16): what changed

Accounting saw the product and asked for five changes, all made:

- [x] **Match charges to the OT Vendor Subscription List** instead of working out recurrence:
  last month's tab and the yearly tab; same vendor, then date (±5 days), amount (±10%), card,
  cardholder, department. Date or amount plus one of the others is a match; only one of date and
  amount is a flagged match. The history logic, the known-recurring list and the memo template
  are gone (Phase 2's recurrence items below describe what was replaced).
- [x] **The memo is last month's "Memo to paste in QB"**, copied, not rebuilt.
- [x] **The upload file is their eight columns**: Transaction Date, Amount, Merchant, Card Last 4,
  User, Memo, Department, Receipt File Name (blank for now).
- [x] **No `vendors.yaml`**, and **Brex's suggested category and coding aren't read** (22 → 17
  columns), in both Cogs.
- [x] **One chase message per person**, covering all their charges.
- [ ] **Measure it on a real month:** `tools/compare_subscription_list.py` on October (September's
  tab as last month).
- [ ] **Receipt File Name:** where it comes from, when accounting knows.

## Next up, in order

1. **Get the open answers from accounting** (Phase 0), and **show them the web page** on a real
   month (Phase 3).
2. **Chase-list builder: read replies back in** (Phase 4).
3. **Evaluation scripts** for both Cogs, against synthetic answer keys.
4. **Write the real-data runbook** (Phase 5).
5. **Commit** regularly; a lot of work is uncommitted.

---

## Phase 0: Groundwork

- [x] `.gitignore` for real statements, exports, outputs, the chase log, and a `private/` folder.
- [x] `private/` blocked from Claude (`.claude/settings.json`), and the rule written into `CLAUDE.md`.
- [x] Decided: every Cog is a pixi package, and pixi tasks are its interfaces.
- [x] Decided: target pixi only for now; Collab (Apollo) deferred.
- [x] A real Brex CSV export received, profiled with `tools/profile_export.py`, and used.
- [x] How accounting uploads: the Brex export itself, with a memo on each subscription charge.
- [ ] **Still to ask accounting:**
  - **more months** of exports (3–6; 12 catches annual subscriptions);
  - whether Brex can export **pending** charges (the one export had none);
  - whether **`User`** is the person who spent, or the card's owner, on shared cards;
  - the **direct-debit list**, and subscriptions that renew annually;
  - for the chase-list builder: the **cards, their users and channels**; what counts as **enough
    information** for a charge; the **reply format** they'd want;
  - optionally: whether a hosted model that only ever sees merchant names would be acceptable.
- [ ] **Pick a license** for both Cogs and add it to their `COG.md` frontmatter.

---

## Phase 1: Transaction shape and reading exports

Shared by both Cogs, by copying, not by depending on one another.

- [x] The transaction shape: `parsed` (only what the export says) and `inferred` (everything worked
  out, each value naming its source). A field can't be in both: the schema rejects it and
  `shape.infer()` refuses to write it.
- [x] `context/transaction.schema.json`, plus each Cog's output schema and output example.
- [x] Reading Brex's CSV export (`cog_transactions/load.py`), trimmed to the 22 columns used. A bad
  row is listed with its reason and the run carries on; a missing required column stops it.
- [x] Merging exports of any length and linking pending charges to posted ones
  (`cog_transactions/combine.py`). A match not given by the export is marked as inferred and
  flagged.
- [x] Strict mode with no model, and a `binding` field on every result (`null` until a model step
  exists).
- [x] Test cases in `sample-data/`, one folder per case, including injection, copied into each Cog.
  Tests fail if a copy drifts.

**Exit check:** the reader handles the real export (done: header matches, dates and amounts read).
Per-field read accuracy on real data is still to be reported (rates only, never rows).

---

## Phase 2: Recurring subscription auto-coder

- [x] `COG.md` and manifest (`cog.yaml`).
- [x] Lookup data in `context/` (YAML); org context for a model in `frames/` (Markdown).
- [x] Recurring charges spotted with no model: compared with earlier months, labelled `recurring`,
  `likely-recurring`, `amount-changed`, `new` or `one-off`, with every reason it counts as a
  subscription recorded.
- [x] Usage-billed vs fixed-price vendors: usage amounts may vary (a change over ±10% is flagged);
  fixed-price changes go to a person. Merchants not on the vendor list found through Brex's
  Merchant Name and Category.
- [x] A nine-column QuickBooks file was built, then **removed**: accounting uploads the Brex
  export itself, so only the memo matters. Coding rules, the chart of accounts and the unused
  model code went with it.
- [x] Review CSV for accounting, full JSON output, expected-but-missing list.
- [x] **The upload file**: the Brex CSV with the subscription memo (accounting's OT Vendor
  Subscription List formula) filled on each subscription row, ready to upload as they do today.
- [x] **A local web page** (`app/`, outside both Cogs): drop in the statement and earlier months,
  press Run, download the updated statement and the report, and see the Slack drafts. Local only,
  deletes everything when stopped.
- [x] **Double-click launcher** (`Start Card Reconciliation.command`, Mac and Linux).
- [x] **Context files uploaded on the page**, like the statements, laid over the launch context folder.
- [x] **Windows and Intel Macs:** `Start Card Reconciliation.bat`, and `osx-64` and `win-64` locked
  in each `pixi.toml`. The app runs the Cogs in UTF-8, stops on Windows' close-window signal, and
  deletes leftovers from an interrupted run at the next start. **Not yet tried on a real Windows or
  Intel Mac.**
- [x] **`ACCOUNTING-GUIDE.md`**: setup and monthly steps for non-technical users.
- [x] The spreadsheet's column J: it's Category and/or Event. The memo is now the sheet's own
  formula, `{merchant_name} Paid by OT, Serving {department} {entity} {category}`.
- [x] **The OT Vendor Subscription List as context** (`subscription-list.xlsx`, or the page's own
  box): its Lookup List and last month's tab decide what's a subscription and fill the memo's
  department, entity and category. On September's numbers, that should take coverage from 81%
  to about 99%. **Still to measure on real data:** rerun `tools/compare_subscription_list.py`.

**Before real data:**

- [x] **The three known gaps fixed**, and their tests are ordinary tests now:
  - a cancelled subscription is no longer expected forever;
  - a possible duplicate (same vendor, same amount, within 3 days) is flagged;
  - history from the month being coded or later is ignored, with a warning.
- [x] **Consecutive months:** established means charged in each of the two months before; gaps
  give `likely-recurring` with the months named.
- [x] **No invented data in the defaults.** Context files are empty; the invented ones are test data.
- [x] Real context via an override folder (`--context`). (`tools/vendors_to_yaml.py`, for a real
  vendor list, was removed with the vendor list on 2026-11-16.)
- [x] **Comparison with accounting's own record**: `tools/compare_subscription_list.py` checks a
  month's results against that month's tab of the OT Vendor Subscription List (counts only).
- [ ] **Evaluation script** (`pixi run eval`), built against a synthetic answer key. It reports:
  - memo accuracy against the memos accounting actually wrote;
  - the share of memos flagged for review;
  - coverage: of the charges accounting treated as subscriptions, how many the Cog found.

  Any rules must be built from different months than the ones evaluated.

**Exit check, blocked on real data:** on a held-out real month, per-field accuracy is written down
in `evaluation/README.md`, and Known limitations in `COG.md` reflects it.

---

## Phase 3: Check in with accounting

They asked for proposals they can say yes or no to, so nobody spends time on things they don't need.
This can happen now, with synthetic output, and again with real output.

- [ ] Show the web page (`app/`) on a real month: the updated statement, the review report and the
  Slack drafts.
- [ ] Show a few chase drafts from `pixi run demo`.
- [ ] Ask them to confirm which fields matter most, Slack or email, and whether one message per
  charge is right or too many.

**Exit check:** accounting has said what's valuable. Adjust both Cogs before going further.

---

## Phase 4: Chase-list builder

Built ahead of Phase 3, on synthetic data.

- [x] `COG.md` and manifest. It drafts and never sends; a person approves every message.
- [x] Shared code copied from the auto-coder, with a test that the copies stay identical.
- [x] Any number of exports of any length; overlapping rows counted once; pending charges linked
  to the posted charges that replaced them.
- [x] Decides per charge: `draft`, `needs-routing`, `already-chased` or `skip`. Chases on pending.
- [x] Routes to one channel per card (`context/cards.yaml`).
- [x] One message per charge, from an editable template; Slack mentions in export text are defused.
- [x] Chase log: a charge counts as chased only after a person runs `pixi run sent`.
- [x] Runs on the auto-coder's updated statement: only charges **without a memo** get a Slack
  draft; pending subscription charges and subscriptions flagged for accounting's review are skipped.
- [x] Optional input of the auto-coder's JSON (`--coded`), to skip every charge it treats as a
  subscription.

**Before real data:**

- [ ] **Read replies back in.** The drafts already end with a fill-in form (`ref:`, `purpose:`,
  `department:`, `receipt:`), so replies in that format can be read with no model.
  - Decide where answers go in the transaction shape. Suggested: a third object, `provided`, with
    who said it and when. This changes the shared shape, so both Cogs get it. Record the decision
    in `CLAUDE.md`.
  - A `pixi run replies` command that matches each reply to its charge by `ref`.
  - A reply injection fixture: replies are the most likely place for one.
  - Replies that ignore the form are left for a person, and later for the model.
- [ ] **Evaluation script**, against a synthetic answer key: did it chase what accounting would
  have, and route it to the right place?
- [ ] **Decide where the chase log lives** if more than one person runs the Cog. Today it's a local
  file, so two people would chase the same charges.

**Exit check, blocked on real data:** on a real month, the chase list matches what accounting would
have chased, sent to the right channels.

---

## Phase 5: Real data arrives

Same steps for both Cogs. Write them up as a checklist (`REAL-DATA.md`) before the data arrives, so
day one is quick.

- [x] Real files go in `private/`, which is gitignored. Never in `sample-data/` or a Cog's fixtures.
- [x] Match the real export: the reader reads Brex's 70-column layout, keeps 22 columns, reads
  `MM/DD/YYYY` dates and plain amounts, and maps `Payment Status`. Copied to both Cogs.
- [x] Rebuild the synthetic test cases in the real layout, with a test that dropped columns never
  reach an output.
- [x] An override folder for real context files (`--context`), and a converter for a vendor list.
- [ ] Real context files, in `private/context/`:
  - the vendor list (with `billing: fixed` for fixed-price subscriptions);
  - known recurring from the direct-debit list;
  - cards, users and channels.
- [ ] Fill in the "Placeholders, until accounting confirms" sections of the frames.
- [ ] Run both evaluations on held-out months. Record rates, never rows. These are the exit checks
  for Phases 1, 2 and 4.

---

## Phase 6: Model step (deliberately last)

- [ ] **Decide where the model runs.** Options:
  - a laptop;
  - a shared server on OpenTeams' network;
  - OpenTeams' own cloud account;
  - an approved hosted API.

  Accounting's sign-off is needed for anything that isn't on OpenTeams' machines. Still open: what
  Jev is, and whether it fits here.
- [ ] **Auto-coder:** possibly suggest CLASS and DEPARTMENT for blank fields, or a vendor for an
  unrecognised merchant, always marked as a suggestion.
- [ ] **Chase-list builder:** read free-text replies; possibly word drafts more naturally.
- [ ] Send the model only what it needs (merchant names, not cardholders, card numbers or amounts),
  using the output *example*, not the schema.
- [ ] Record the binding on every result; add `model-endpoint/openai-compatible` to each manifest's
  `requires`, and `check` to its interfaces.
- [ ] The injection fixtures are the first thing the model step must pass. Compare strict and model
  runs to measure what the model actually adds.

---

## Not in scope for now

Each of these was raised; none of them is being built yet.

- Receipt parsing, including scanning receipts on a phone while travelling and submitting a travel
  report at the end. Whether it goes in the chase-list builder or its own Cog is still open.
- Actually sending messages to Slack or email.
- Importing into QuickBooks: a person uploads the updated statement. The upload itself isn't
  automated.
- Chase bank statements: they arrive cut off, which accounting has set aside as a separate
  discussion.
- OSbig, Quansight and other entities.
