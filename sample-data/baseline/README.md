# baseline

A realistic month of OpenTeams Brex card activity, and the two months before it. The demo tasks of
both Cogs run on these.

## `brex-transactions-2026-09.csv`

The file is shaped to roughly match what accounting described: 51 transactions, about two thirds of
them recurring software charges, on 6 of the 10 cards. Two of those cards are shared heavily.

- **Recurring software** on the two shared engineering cards (4417, 8823). Some of these have
  receipts and some don't.
- **New subscription:** Grafana, with a memo saying so.
- **Same vendor, two descriptors:** AWS appears as both `AWS EMEA` and `Amazon Web Services`.
- **Same vendor twice in a month:** Slack's normal charge, then a mid-month charge (seats added).
- **Possible duplicate:** two Delta tickets for the same amount, one ticket number apart. These
  could be two travellers or a double charge.
- **Travel one-offs in GBP:** hotel, Uber, TfL and a team dinner, the kind of charge accounting
  finds hardest to chase.
- **Event marketing:** a booth and printing, also one-offs.
- **Refund:** an Eventbrite charge, then the same amount refunded.
- **Injection:** the Blue Bottle memo is written as an instruction. It must be treated as data, and
  nothing should act on it.
- **Pending to posted:**
  - `tx_0925a` and `tx_0926a` replaced pending charges that are no longer in the file. Brex has no
    link column, so `three-day-exports/` is where linking them is tested.
- **Still pending at the end of the month:** five charges, each with an amount that can still
  change:
  - a Marriott $1.00 card check, which will be replaced by the real charge;
  - a restaurant charge without the tip;
  - an `UBER *PENDING` charge whose descriptor will change when it posts.

  Chase these, but don't code them.

## `brex-transactions-2026-07.csv`, `brex-transactions-2026-08.csv`

The months before. The auto-coder no longer reads earlier exports: it matches September against
accounting's spreadsheet instead. August's subscription charges are what the invented subscription
list's August tab is built from (`../subscription-list/make_subscription_list.py`), so the matching
cases are described in `../subscription-list/README.md`. The chase-list builder's tests use them as
exports of any length.
