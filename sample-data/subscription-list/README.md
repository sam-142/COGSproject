# subscription-list

An **invented** OT Vendor Subscription List, `subscription-list.xlsx`, in the layout of accounting's
real Google Sheet (as profiled by `tools/profile_subscription_list.py`): the charge date under
"Post Date", memo formulas, a tab whose Payment Method and owner headers are swapped, an older tab with a
section title and a totals row, a tab with no header, and a yearly tab. It goes with `baseline/`'s
September. Built by `make_subscription_list.py`, which gives the same bytes every run: change the
script, never the .xlsx.

| Tab | What it holds | When coding September |
|---|---|---|
| `Sept 26` | September's charges, all coded to Finance, with the names under Payment Method and the card numbers under the owner's header | never used: it's the month being coded. (Coding October it's last month, and its cards and owners are found by contents, each swapped back to its column) |
| `Lookup List` | one row per vendor | not read |
| `Aug 26` | August's subscription charges as accounting recorded them, with the cases below. Not in date order (by vendor, as on the real list), with a second date column (N, Last confirmation, spread over the past year) and GitHub's date typed as text | **last month**: matched against; the charge dates are read from Post Date (column A), not from Last confirmation |
| `Annual Subs` | four yearly subscriptions, with "Month hitting the account" | matched against |
| `Notes` | no header row | skipped |
| `Aug 25` | a year earlier, older layout | never used: wrong year |

Expected, coding the baseline September with this list:

| Case | Charge | Expected |
|---|---|---|
| clean match: date, amount, card, cardholder all match | GitHub, Datadog, Figma and 24 others | matched, memo copied from August's row |
| one vendor, two subscriptions on two teams | AWS 1843.27 and 412.90 | each matches its own August row (1702.55 Engineering, 405.13 Research): same date, so by amount |
| amount off, date right | Canva 119.99 (August: 99.99) | matched, flagged "amount up 20%" |
| date off, amount right | Notion on Sep 5 (August: Aug 20) | matched, flagged "15 days from last month's" |
| a purchase from a subscription vendor | Slack 142.50 on Sep 24 | not matched (neither date nor amount): chased |
| right date and amount, nobody in common | Miro (August's row: another card and person) | not matched: chased; August's row listed as missing |
| not on the list | Render, Grafana | not matched; Grafana keeps its own Brex memo |
| yearly, in its month | Vistaprint (SEP) | matched to the yearly tab, memo copied |
| yearly, amount right, month wrong | ExhibitGroup (list says JUN) | matched, flagged "the yearly list says it hits in June" |
| on last month's tab, not charged | Loom, Zapier | listed as missing (`not-charged`) |
| on last month's tab at the very end of the month, not charged | Typeform (Aug 29) | flagged `not-charged-month-end`: it may bill early next month |
| yearly, due this month, not charged | Adobe Stock (month written as 9) | listed as missing |
| yearly, due another month | JetBrains (March) | ignored |
| the pending AWS hold | 1500.00 on Sep 28 | not matched (the AWS rows are taken, and it fits neither): chased |
