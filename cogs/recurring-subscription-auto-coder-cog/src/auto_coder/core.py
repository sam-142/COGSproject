"""Run the steps in order. No interface code here, so any interface can call it."""
import hashlib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from auto_coder import coding, context, match
from cog_transactions import SHAPE_VERSION, load, vendors

VERSION = "0.1.0"


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(input_path, context_dir=None):
    """`context_dir` is an override folder: the subscription list, and any
    settings that replace this Cog's defaults."""
    ctx = context.load(context_dir)
    transactions, unparsed, columns = load.load_csv(input_path)

    # The month being coded: the one most of the charges are in. Brex's export
    # runs to the 1st of the next month, so charges dated after this month are
    # next month's: its run codes them.
    month = (Counter(f"{tx['parsed']['transaction_date']:%Y-%m}" for tx in transactions).most_common(1)[0][0]
             if transactions else None)
    # The spreadsheet as it applies to this month: last month's tab and the yearly tab.
    reference = None
    if ctx["subscription_list"] is not None and month:
        reference = ctx["subscription_list"].for_month(month)

    no_merchant = vendors.identify(transactions)
    missing = match.match(transactions, reference, ctx["settings"], month)
    coding.propose(transactions)

    statuses = Counter(tx["inferred"]["coding"]["status"] for tx in transactions)
    matches = Counter(tx["inferred"]["match"]["status"] for tx in transactions)
    kinds = Counter(tx["inferred"]["match"]["kind"] for tx in transactions if "kind" in tx["inferred"]["match"])
    ready = [tx["inferred"]["coding"] for tx in transactions if tx["inferred"]["coding"]["status"] == "ready"]
    flagged = sum(1 for c in ready if c["review"])

    warnings = []
    if reference is None:
        warnings.append("no subscription list (subscription-list.xlsx): nothing is matched, so no memos are "
                        "written and every charge is left for the chase-list builder")
    elif reference.tab is None:
        found = ", ".join(f"'{t['tab']}' ({t['month']})" for t in reference.month_tabs) or "none"
        warnings.append(f"the subscription list has no month tab from the 3 months before this one, so only "
                        f"its yearly tab is matched against. Month tabs found, by the month most of their "
                        f"charges are in: {found}")
    elif reference.months_back > 1:
        warnings.append(f"the subscription list has no tab for last month; matched against '{reference.tab}' "
                        f"({reference.month}), the most recent earlier tab")
    if reference is not None and reference.dated_later:
        n = reference.dated_later
        warnings.append(f"{n} row{'s' if n > 1 else ''} on the '{reference.tab}' tab {'are' if n > 1 else 'is'} "
                        f"dated {month} or later, so {'they are' if n > 1 else 'it is'} left out: "
                        f"{'they belong' if n > 1 else 'it belongs'} to this month's tab, or the date is mistyped")

    return {
        "run": {
            "cog": "recurring-subscription-auto-coder-cog",
            "version": VERSION,
            "transaction_shape": SHAPE_VERSION,
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            # There is no model step. If one is added, its binding goes here.
            "mode": "strict",
            "binding": None,
            "inputs": {"month": {"file": Path(input_path).name, "sha256": _sha256(input_path)}},
            # The month coded; charges dated after it are left for next month's run.
            "month": month,
            # How much of the export was read: names and counts, never values.
            "columns": [columns],
            "context": ctx["versions"],
            "settings": ctx["settings"],
            # What was matched against: counts and the tab name, never rows.
            "subscription_list": reference.summary() if reference is not None else None,
            "counts": {
                "transactions": len(transactions),
                "unparsed_rows": len(unparsed),
                "no_merchant_name": len(no_merchant),
                "match": dict(sorted(matches.items())),
                "matched_on": dict(sorted(kinds.items())),
                "coding": dict(sorted(statuses.items())),
                "memos_flagged": flagged,
                "expected_but_missing": len(missing),
            },
            # Share of memos written with a flag for a person to check.
            "abstention_rate": round(flagged / len(ready), 3) if ready else None,
            "warnings": warnings,
        },
        "transactions": transactions,
        "expected_but_missing": missing,
        "no_merchant_name": no_merchant,
        "unparsed": unparsed,
    }
