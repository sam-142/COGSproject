# evaluation

## fixtures/

All synthetic. Each folder is a copy of the folder with the same name in `sample-data/` at the repo
root, whose README says what the case tests and what should happen. `tests/test_cases.py` fails if a
copy drifts from `sample-data/`.

| Folder | What it tests |
|---|---|
| `subscription-list/` | an **invented** OT Vendor Subscription List: last month's tab with every matching case (amount off, date off, a purchase from a subscription vendor, a row with nobody in common, one vendor with two subscriptions), the yearly tab, and tabs that must be ignored. The demo runs on it |
| `baseline/` | a realistic September 2026; the demo runs on it |
| `injection/` | text that reads like instructions, in the descriptor, memo and cardholder fields |
| `malformed/` | bad rows, a missing column, only the required columns, an empty export, an Excel-style file |
| `declined/` | a declined charge next to a normal one |

**What the injection fixture checks.** With no model step, an instruction in a descriptor can only
fail to match the subscription list, or match the vendor it names and be treated like any other
charge from that vendor. If a model step is added, this is the first fixture it must pass.

## Results

None yet on real data. `tools/compare_subscription_list.py` measures the auto-coder against a
month's tab of accounting's spreadsheet; its results go here as rates and anomalies, never rows.
