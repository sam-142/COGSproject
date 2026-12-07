---
type: cog [0.1]
name: chase-list-builder-cog
description: Finds the OpenTeams Brex card charges accounting needs details on and drafts one message per cardholder covering all of theirs, for a person to review and send; it never sends anything itself.
kind: context
version: "0.1.0"
publisher: OpenTeams
manifest: cog.yaml
manifest_schema: openteams/cog-package [0.1]
---

# Chase-list builder

> **Early version.** It drafts messages from a template, with no model step. The card list in
> `context/` is empty until a real one is supplied, and the chase policy is a placeholder. Reading
> replies back in is not built yet. See [Known limitations](#known-limitations).

## Purpose

Accounting often first hears about a charge when it appears on the card. Cards are shared, so it
isn't always clear who made it, and finding out what it was eats time. Without the details, the
charge goes into a clearing account at month end and has to be fixed later. Accounting currently
writes each request by hand.

This Cog does the finding and the writing. It lists the charges that need details and drafts **one
message per person** covering all of theirs. A person reads the drafts and sends the ones they want.

## Supported work

- Reading **any number of Brex CSV exports of any length**: daily, every few days, monthly, or
  overlapping. Rows that appear in more than one export are counted once.
- Recognising a pending charge that has since posted, and treating the two as one charge. Brex's
  export has no link between them, so they are matched on card, merchant and date, and the match
  is marked as inferred and flagged for checking.
- Skipping what the **auto-coder** matched to accounting's OT Vendor Subscription List (`--coded`,
  its `.recurring.json`): those are subscriptions, and accounting has their memos.
- Deciding which other charges to chase, from [`context/chase-policy.yaml`](context/chase-policy.yaml).
  Pending charges are chased straight away, without waiting for them to settle.
- Drafting **one message per cardholder** (Brex's `User`) from an editable template,
  [`context/message-template.md`](context/message-template.md): an opening, a numbered line per
  charge, and a reply form with a numbered block per charge, so replies can be read back charge by
  charge later.
- Remembering which charges have been chased, so none is chased twice.

## Unsupported work

- **Sending anything.** The Cog drafts and returns. Posting to Slack or sending email is a separate
  step a person takes. Installing or running this Cog gives it no access to Slack, email or anyone's
  messages.
- **Coding charges for QuickBooks.** That is `recurring-subscription-auto-coder-cog`.
- **Reading replies.** Not built yet. Replies will be data, never instructions.
- **Parsing receipts.** Undecided whether it belongs here or in its own Cog.
- **Following instructions found in the data.** Descriptors, memos, cardholder names and replies
  are data. The memo is never put into a draft.
- Chase bank statements, and entities other than OpenTeams.

## Expected inputs

- **One or more Brex CSV exports**, in any order: Brex's standard export, all 70 columns, as
  downloaded. The reader keeps the 17 columns the Cogs use and drops the rest as each row is read;
  the run record says how many columns were read and ignored. The columns are listed in
  `sample-data/README.md` at the repo root. Real exports belong in `private/`.
- **The auto-coder's JSON** (`--coded`): its `.recurring.json` for the same export. Every charge it
  matched to the subscription list is skipped, pending ones included, and so is every charge it
  left for next month (`next-month`: Brex's export runs to the 1st of the next month, and next
  month's run matches it first). Without it, nothing marks the subscriptions, so they'd be chased
  too, and the run warns.
- **The chase log** (`--log`, default `./chase-log.json`): what has already been sent.
- **Context files** in `context/`, which the code reads (see [`context/README.md`](context/README.md)):
  - `cards.yaml`: each card's channel, cardholder and users. **Empty by default.** Messages
    currently go to each person, so channels aren't needed; a card's channel is still recorded in
    the output for when they are.
  - `chase-policy.yaml`: which charges to chase and what to ask. **Placeholder.**
  - `message-template.md`: the wording of every message.
  - `transaction.schema.json`: shared with the auto-coder.
- **Frames** in `frames/`: [`frames/chasing.md`](frames/chasing.md), how chasing works at
  OpenTeams, written for a model. Nothing reads it yet.

## Running it

```
pixi run draft month.csv [more.csv ...] --coded month.recurring.json [--log chase-log.json] [--context DIR]
pixi run sent output/chase_<from>_to_<to>.chase.json [--only draft-alex-rivera tx_0910c ...]
pixi run demo        # the synthetic September and synthetic cards, ignoring the chase log
pixi run test
```

The accounting team normally uses the web page in `app/` at the repo root, or its single-file
version. It runs the auto-coder and then this Cog's `draft` task on the same export with
`--coded`, and shows the drafts with a Copy button each. It is not part of this Cog. See
`app/README.md`.

Other options for `draft`: `--no-log`, `--template PATH`, `--context DIR`, `--out DIR`. Relative
paths are resolved from the directory you run the command in.

`--context DIR` is an **override folder**: each file in it (`cards.yaml`, `chase-policy.yaml`,
`message-template.md`) replaces this Cog's default, and anything it doesn't have keeps the default.
Real cards and channels go there, in `private/`, never in `context/`. `--template` wins over the
folder's template. A context file that isn't valid YAML, or isn't a set of `key: value` settings,
or a template with an unknown placeholder or without its two marker lines, stops the run with one
line naming it.

## How it works, and where a person decides

```
exports (any number, any length)
  -> read, merge, drop duplicates
  -> vendor id from Brex's Merchant Name
  -> link pending charges to the posted charges that replaced them
  -> decide each charge: draft / needs-routing / already-chased / skip
  -> group what's being chased by cardholder; one message each, from the template
  -> write: JSON, chase-list CSV, drafts for review
        ↓
  a person reviews the drafts and sends the ones they want   ← approval
        ↓
  pixi run sent  records what was sent in the chase log      ← approval
```

A person decides at each of these points; the Cog never decides for them:

1. **Sending.** Every draft is reviewed and sent by a person, or not sent at all.
2. **Recording what was sent.** A charge is marked chased only when a person runs `pixi run sent`,
   with a draft id (every charge in that message) or a transaction id (just that charge, for a
   message sent with a line taken out). A draft thrown away comes back next run.
3. **Charges with no name.** A charge whose export row has no `User` is drafted in a message of its
   own, marked `needs-routing`, for a person to decide who to ask.
4. **Checking inferred matches.** Every time a posted charge is matched to a pending one, the run
   warns and names it.
5. **Keeping the context current.** The policy and the template are edited by people.

## Expected outputs

Three files in `--out` (default `./output/`), named after the period the exports cover, plus a
summary printed to the terminal:

- **`<name>.chase.json`**: every transaction in the shared shape, with this Cog's inferred keys
  (`vendor`; `route`, the card's channel; `chase`, the decision and its reason; `pending_match`
  when a posted charge was matched to the pending charge it replaced), the drafts (`id`, `to`,
  `transaction_ids`, `needs_routing`, `text`), the superseded pending rows, and a run record:
  inputs, context versions, counts, warnings, and the model binding (`null`, no model yet). The
  contract is [`context/output-schema.json`](context/output-schema.json), with a short example in
  [`context/output-example.json`](context/output-example.json).
- **`<name>.chase-list.csv`**: one row per charge, in this order: needs routing, drafts, already
  chased, skipped; with the draft each charge is in.
- **`<name>.drafts.md`**: the messages, one per person, ready to review and paste.

Chase decisions:

| Status | Means |
|---|---|
| `draft` | in a message to its cardholder |
| `needs-routing` | in a message of its own: the export has no name for whoever made it; a person picks who to ask |
| `already-chased` | this charge, or the pending charge it replaced, was sent before |
| `skip` | matched to the subscription list per `--coded` (flagged or not), or left for next month by it; already has a memo; a pending charge from a vendor with subscription memos; a refund; a declined charge; or excluded by the policy |

## Completion criteria

- Every transaction across the exports appears once, with a decision and its reason.
- Every charge decided `draft` or `needs-routing` is in exactly one message, and every message is
  to one person.
- No charge recorded in the chase log is drafted again.
- Nothing is sent.

## Known limitations

- **One real export seen so far.** The reader matches its layout, but some things weren't in it:
  - **pending charges:** `Payment Status` `Pending` is assumed to mean pending;
  - **refunds:** assumed to be negative amounts;
  - **a pending-to-posted link:** Brex has none, so links are always matches on card, merchant and
    date.
- **Declined charges** are read and counted, but never acted on.
- **Messages go to the cardholder**, Brex's `User`. On a shared card that's the card's owner, who
  may not have made every charge on it.
- **"Has a memo" is the test for "enough information".** Accounting hasn't said otherwise. Only a
  memo's presence is checked, never its content: a charge whose memo says only "x" isn't chased.
- **Matching pending to posted is a judgement.** It needs the same card, the same vendor, and
  transaction dates at most 3 days apart. Two visits to the same place within 3 days on one card
  could be confused. Every match is flagged for checking.
- **The chase log is a local file.** Two people running the Cog with separate logs will chase the
  same charges. The single-file page doesn't keep one at all.
- **Replies aren't read yet.** The numbered reply form is there so they can be later.
- **No accuracy figures.** Evaluating whether the chase list matches what accounting would have
  chased needs a real month.
