---
frame: recurring-subscriptions
version: "0.0.2"
status: draft
---

# Recurring subscriptions on the OpenTeams Brex card

Org context for a model working on this Cog. It describes how recurring charges actually behave
here. It is not a list of instructions, and it is not the lookup data: accounting's own record of
subscriptions is the OT Vendor Subscription List (`subscription-list.xlsx`, from the context
folder).

## What the card looks like

- **Scope:** OpenTeams only, on 10 Brex cards. OSbig, Quansight and other entities are out of
  scope.
- **Volume:** 60–80 transactions a month. About three quarters are recurring software charges.
- **Shared cards:** two cards are shared heavily, mainly by engineering for software
  subscriptions, and new subscriptions get added to them. The name on a card is therefore not
  necessarily the person who set up a subscription on it.
- **Card numbers:** the PDF statement shows the cardholder's name but not the last four digits of
  the card. The online view shows both.
- **Brex's category and its suggested coding** (account, class, department, vendor) are guesses,
  and accounting says they're often wrong. The Cogs don't read them.

## How recurring charges behave

- **Most charge monthly at the same amount,** around the same day of the month.
- **Usage-billed services drift** month to month: cloud hosting, monitoring, messaging. A
  difference of a few percent is normal for them and doesn't mean anything changed.
- **Seat-based services change in steps** when people are added or removed. A second, smaller
  charge mid-month from a vendor already charging is usually a seat addition, not a new
  subscription.
- **One vendor can have several subscriptions.** Two charges from the same vendor in one month at
  different amounts may be two separate accounts, each recurring on its own.
- **Descriptors vary for the same vendor,** and change between pending and posted. Pending charges
  can show a placeholder amount or descriptor until they settle, two to four days later.
- **Annual subscriptions** appear once a year. Accounting lists them on the spreadsheet's yearly
  tab, with the month each one hits.
- **A vendor can sell both:** a subscription and one-off purchases (an add-on, an order). The
  subscription comes on about the same day for about the same amount each month; a purchase
  doesn't.

## How accounting records them

Each month accounting copies the month's subscription charges onto a new tab of the OT Vendor
Subscription List: the date, vendor, amount, card, the account's owner, the department and entity
it serves, and the memo to paste into QuickBooks. So last month's tab is the best guide to this
month's: the same subscriptions, the same memos.

## What isn't a subscription

Travel (flights, hotels, rides, transit), meals, event and marketing spend (booths, printing,
tickets), and marketplace purchases. Accounting says one-off travel and event marketing are the
hardest charges to get information about. They are handled by `chase-list-builder-cog`, not here.

## Documentation

Supporting documentation is the accounting standard. Receipts or invoices arrive for more than
half of recurring charges most months, often forwarded by whoever set up the subscription. Many
long-standing subscriptions never produce one. A missing receipt on a charge with a long history is
normal, and is not a reason to doubt that it's recurring.

## Placeholders, until accounting confirms

- Which recurring charges are direct debits or standing orders.
- Whether a price change above some amount needs approval before it's coded.
