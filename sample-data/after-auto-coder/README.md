# after-auto-coder

**Used by:** chase-list builder. `baseline/`'s September with a subscription memo ("… Paid by OT,
Serving … OT") already on 31 subscription rows, as if someone had filled them in Brex. It tests the
chase-list builder's memo rules: a charge with a memo isn't chased, and a pending charge from a
vendor whose other rows carry the subscription memo waits for its memo. (The chase-list builder
normally learns what's a subscription from the auto-coder's JSON, `--coded`.)

| Rows | Expected |
|---|---|
| 31 subscriptions, now with a memo, plus 3 rows with a memo a cardholder typed | skipped: already has a memo |
| `px_0928a`, the pending AWS charge | skipped: a pending charge from a subscription vendor, which gets its memo once posted |
| the Eventbrite refund | skipped |
| the other 15 rows: flights, hotel, Ubers, events, printing, marketplace, including pending one-offs | **drafted** |

It was made from an earlier version of the auto-coder, which wrote memos into the Brex export. The
auto-coder now writes an eight-column upload file instead, so this file is kept as it is: edit it by
hand if the case needs to change.
