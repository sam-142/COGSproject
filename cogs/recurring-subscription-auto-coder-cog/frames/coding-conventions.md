---
frame: coding-conventions
version: "0.0.4"
status: draft
---

# How OpenTeams gets card charges into QuickBooks

Org context for a model working on this Cog. The memos come from accounting's OT Vendor
Subscription List; this explains what they are and how accounting uses them.

## The upload

Accounting uploads a file of the month's posted card charges to QuickBooks with eight columns:
Transaction Date, Amount, Merchant, Card Last 4, User, Memo, Department and Receipt File Name. The
memo is what accounting adds; the rest comes from Brex.

## The subscription memo

Every subscription charge gets the memo from the OT Vendor Subscription List: the "Memo to paste
in QB" on last month's row for the same subscription (or on the yearly tab). The spreadsheet builds
it with a formula:

```
<Vendor> Paid by OT, Serving <Department Serving> <Entity Serving> <Category and/or Event>
```

The Vendor is Brex's Merchant Name. Department Serving, Entity Serving and Category are
accounting's own; Brex's Department is a different thing and usually disagrees. The Cog copies the
memo as written rather than rebuilding it.

A memo already on a charge is never replaced: someone wrote it on purpose.

## Month end

The card is reconciled every month. A charge without enough information goes into a **clearing
account** so the month can close, and has to be fixed later. Charges that aren't subscriptions are
chased with their cardholders by the chase-list builder, not here.

## When a memo needs a second look

The memo is still copied; these are flagged for a person to check:

- **The amount moved** by more than 10% from last month's row: a price rise, added seats, a
  downgrade, or a usage-billed service having a big month.
- **The date moved** by more than 5 days, or a yearly subscription came in another month.
- **Another card** than last month's.

A charge from a listed vendor that fits no row (a one-off purchase, or a second charge for one
subscription) gets no memo and is asked about. A pending charge gets no memo until it posts: the
amount can still change.
