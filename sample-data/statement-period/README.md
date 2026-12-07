# statement-period

**Used by:** both Cogs.

Brex's export runs from the 1st of the month to the 1st of the next month, while the OT Vendor
Subscription List's tabs run from the 1st to the last day. So a month's export also holds the
charges of next month's 1st, which next month's export holds again.

`export.csv` is `baseline/`'s September with two charges dated October 1 added:

| Row | Charge | Expected |
|---|---|---|
| `tx_1001a` | GitHub 252.00, the October renewal of `tx_0901a` | `next-month`: not matched (it would take September's row), not in the upload file, not chased |
| `tx_1001b` | Render 85.00 on October 1 | `next-month`: the same |

Everything else is exactly as in `baseline/`: September is coded as before.
