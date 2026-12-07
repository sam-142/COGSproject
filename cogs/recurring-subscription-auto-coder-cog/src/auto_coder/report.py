"""Write results: the upload file for QuickBooks, a review CSV with every
charge's outcome, the reason for it and exactly what didn't match, plus the
list's rows nothing matched; the full JSON; and a terminal summary."""
import csv
import json
from pathlib import Path

from cog_transactions.shape import to_json

# The file accounting uploads to QuickBooks: exactly these columns, in this
# order. One row per posted charge; the Memo is blank where nothing matched
# (the chase-list builder asks about those). Receipt File Name is blank for now.
UPLOAD_COLUMNS = ["Transaction Date", "Amount", "Merchant", "Card Last 4", "User", "Memo",
                  "Department", "Receipt File Name"]

def _upload_rows(result):
    rows = []
    for tx in result["transactions"]:
        p, cod = tx["parsed"], tx["inferred"]["coding"]
        # Pending charges post later; next month's are in next month's upload.
        if p["status"] != "posted" or cod["status"] == "next-month":
            continue
        rows.append({
            "Transaction Date": f"{p['transaction_date']:%m/%d/%Y}",
            "Amount": f"{p['amount']:.2f}",
            "Merchant": p["merchant_name"] or p["merchant_descriptor"],
            "Card Last 4": p["card_last4"] or "",
            "User": p["cardholder"] or "",
            "Memo": cod.get("memo") or (p["memo"] or "").strip(),
            "Department": p["spender_department"] or "",
            "Receipt File Name": "",
        })
    return rows


# Every charge's outcome, in the order a person should look at them.
OUTCOMES = {
    "matched-flagged": "matched, but the date or the amount moved (memo copied)",
    "possible-duplicate": "its row on the list was already matched to another charge",
    "on-list-no-row-fits": "the vendor is on the list, but no row fits",
    "not-charged": "FLAG: a subscription from last month (or a yearly one due now) with no charge this "
                   "month: cancelled, missed, or billed differently?",
    "not-charged-month-end": "FLAG: a subscription charged at the very end of last month, with no charge "
                             "this month: it may bill early next month",
    "matched-pending": "matched, but pending: memo once it posts",
    "not-on-list": "the vendor isn't on the list",
    "no-merchant-name": "no Merchant Name on the export",
    "no-list": "no subscription list was supplied",
    "next-month": "dated the 1st of next month (the export runs to it): next month's run codes it",
    "refund": "a refund",
    "declined": "a declined charge",
    "matched": "matched on date and amount (memo copied)",
}
CHECKS = ("date", "amount", "card", "cardholder")

REVIEW_COLUMNS = [
    # Each failed check: the Brex column and the list's column, with both values.
    "outcome", "reason", "mismatches", "memo", "merchant", "amount", "transaction_date", "posted_date", "status",
    "card_last4", "user", "department",
    # The row it matched, or for an unmatched charge the same vendor's closest row.
    "list_row", "list_amount", "list_date", "change_percent", "days_off",
    *(f"{c}_matches" for c in CHECKS),
    "transaction_id",
]
# For debugging: only the charges identified as subscriptions (matched to a row
# on the list, pending or posted), with that row and its memo beside what the
# upload file got, so a blank or wrong memo can be traced to its row.
SUBSCRIPTION_COLUMNS = [
    "outcome", "merchant", "amount", "transaction_date", "posted_date", "status", "card_last4", "user",
    "upload_memo", "list_memo", "list_tab", "list_row", "list_kind", "list_date", "list_amount",
    "change_percent", "days_off", *(f"{c}_matches" for c in CHECKS), "flags", "transaction_id",
]
MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _outcome(tx):
    m = tx["inferred"]["match"]
    if m["status"] != "unmatched" and tx["parsed"]["status"] == "pending":
        return "matched-pending"
    return m["outcome"]


def _reason(tx, outcome):
    m, cod = tx["inferred"]["match"], tx["inferred"]["coding"]
    if m["status"] == "unmatched":
        return m["reason"]
    where = "last month's row" if m["kind"] == "monthly" else "the yearly tab's row"
    if outcome == "matched-pending":
        return f"matches {where}; pending, so no memo until it posts"
    if cod.get("source") == "export":
        note = f"matches {where}; the memo already on the charge is kept"
        return note + (f"; {cod['review']}" if cod.get("review") else "")
    return cod.get("review") or f"date and amount match {where}"


def _missing_row(m):
    """A list row nothing matched: no charge, so the charge's columns are blank."""
    return {**{c: "" for c in REVIEW_COLUMNS},
            "outcome": "not-charged-month-end" if m["month_end"] else "not-charged",
            "reason": m["flag"],
            "merchant": m["vendor"],
            "list_row": f"{m['tab']}, row {m['row']}",
            "list_amount": f"{m['amount']:.2f}" if m["amount"] is not None else "",
            "list_date": m["date"] or (MONTHS[m["month"]] if m.get("month") else "")}


def _review_rows(result):
    rows = []
    for tx in result["transactions"]:
        p, m, cod = tx["parsed"], tx["inferred"]["match"], tx["inferred"]["coding"]
        outcome = _outcome(tx)
        # The row it matched, or the closest row for one that didn't.
        near = m if "tab" in m else m.get("closest") or {}
        ref, checks = near.get("reference") or {}, near.get("checks") or {}
        rows.append({
            "outcome": outcome,
            "reason": _reason(tx, outcome),
            "mismatches": "; ".join(near.get("mismatches") or []),
            # Exactly what the upload file's Memo gets (blank for pending, declined and
            # next month's, which aren't in it).
            "memo": ((cod.get("memo") or (p["memo"] or "").strip())
                     if p["status"] == "posted" and cod["status"] != "next-month" else ""),
            "merchant": p["merchant_name"] or p["merchant_descriptor"],
            "amount": f"{p['amount']:.2f}",
            "transaction_date": p["transaction_date"].isoformat(),
            "posted_date": p["posted_date"].isoformat() if p["posted_date"] else "",
            "status": p["status"],
            "card_last4": p["card_last4"] or "",
            "user": p["cardholder"] or "",
            "department": p["spender_department"] or "",
            "list_row": f"{near['tab']}, row {near['row']}" if near.get("tab") else "",
            "list_amount": f"{ref['amount']:.2f}" if ref.get("amount") is not None else "",
            "list_date": ref.get("date") or (MONTHS[ref["month"]] if ref.get("month") else ""),
            "change_percent": f"{near['change_percent']:+g}" if near.get("change_percent") is not None else "",
            "days_off": "" if near.get("days_off") is None else str(near["days_off"]),
            **{f"{c}_matches": ("yes" if checks[c] else "no") if c in checks else "" for c in CHECKS},
            "transaction_id": tx["id"],
        })
    rows += [_missing_row(m) for m in result["expected_but_missing"]]
    order = list(OUTCOMES)
    rows.sort(key=lambda r: (order.index(r["outcome"]), r["merchant"].lower(), r["transaction_date"]))
    return rows


def _subscription_rows(result):
    rows = []
    for tx in result["transactions"]:
        p, m, cod = tx["parsed"], tx["inferred"]["match"], tx["inferred"]["coding"]
        if m["status"] == "unmatched":
            continue
        ref = m["reference"]
        in_upload = p["status"] == "posted" and cod["status"] != "next-month"
        rows.append({
            "outcome": _outcome(tx),
            "merchant": p["merchant_name"] or p["merchant_descriptor"],
            "amount": f"{p['amount']:.2f}",
            "transaction_date": p["transaction_date"].isoformat(),
            "posted_date": p["posted_date"].isoformat() if p["posted_date"] else "",
            "status": p["status"],
            "card_last4": p["card_last4"] or "",
            "user": p["cardholder"] or "",
            # What the upload file's Memo got (pending charges aren't in it), and
            # the matched row's memo on the list.
            "upload_memo": (cod.get("memo") or (p["memo"] or "").strip()) if in_upload else "(not in the upload: pending)",
            "list_memo": m["memo"],
            "list_tab": m["tab"],
            "list_row": m["row"],
            "list_kind": m["kind"],
            "list_date": ref.get("date") or (MONTHS[ref["month"]] if ref.get("month") else ""),
            "list_amount": f"{ref['amount']:.2f}" if ref.get("amount") is not None else "",
            "change_percent": f"{m['change_percent']:+g}" if m.get("change_percent") is not None else "",
            "days_off": "" if m.get("days_off") is None else str(m["days_off"]),
            **{f"{c}_matches": "yes" if m["checks"][c] else "no" for c in CHECKS},
            "flags": "; ".join(m.get("flags") or []),
            "transaction_id": tx["id"],
        })
    rows.sort(key=lambda r: (r["merchant"].lower(), r["transaction_date"]))
    return rows


def write(result, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(result["run"]["inputs"]["month"]["file"]).stem
    upload_path = out_dir / f"{stem}.upload.csv"
    review_path = out_dir / f"{stem}.recurring-review.csv"
    json_path = out_dir / f"{stem}.recurring.json"
    subs_path = out_dir / f"{stem}.subscriptions.csv"
    for path, columns, rows in ((upload_path, UPLOAD_COLUMNS, _upload_rows(result)),
                                (review_path, REVIEW_COLUMNS, _review_rows(result)),
                                (subs_path, SUBSCRIPTION_COLUMNS, _subscription_rows(result))):
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=columns)
            w.writeheader()
            w.writerows(rows)
    json_path.write_text(json.dumps(result, indent=2, default=to_json) + "\n", encoding="utf-8")
    return upload_path, review_path, json_path, subs_path


def summary(result):
    run, lines = result["run"], []
    rows = _review_rows(result)
    # Charge by charge for what needs a look; the rest as counts.
    if result["expected_but_missing"]:
        lines.append(f"\nFLAGGED: subscriptions from last month with no charge this month "
                     f"({len(result['expected_but_missing'])})")
        for m in result["expected_but_missing"]:
            amount = f"{m['amount']:.2f}" if m["amount"] is not None else "-"
            lines.append(f"  {m['vendor'][:28]:<28} {amount:>9}  {m['kind']}, {m['tab']} row {m['row']}")
            lines.append(f"  {'':<28} {m['flag']}")
    for outcome in ("matched-flagged", "possible-duplicate", "on-list-no-row-fits", "matched-pending"):
        group = [r for r in rows if r["outcome"] == outcome]
        if not group:
            continue
        lines.append(f"\n{outcome} ({len(group)}): {OUTCOMES[outcome]}")
        for r in group:
            lines.append(f"  {r['merchant'][:28]:<28} {r['amount']:>9}  {r['transaction_date']}  card {r['card_last4']}")
            lines.append(f"  {'':<28} {r['reason']}")
            for mm in filter(None, r["mismatches"].split("; ")):
                lines.append(f"  {'':<28}   {mm}")
    counts = {o: sum(r["outcome"] == o for r in rows) for o in OUTCOMES}
    lines.append("\noutcomes: " + ", ".join(f"{o} {n}" for o, n in counts.items() if n))
    c = run["counts"]
    sl = run.get("subscription_list")
    lines.append("")
    if sl:
        lines.append("subscription list: "
                     + (f"month tab '{sl['last_month_tab']}' ({sl['last_month']}, {sl['last_month_charges']} charges"
                        + (")" if sl["months_back"] == 1 else f", {sl['months_back']} months back)")
                        if sl["last_month_tab"] else "no month tab from the 3 months before")
                     + f"; {sl['yearly_subscriptions']} yearly, {sl['yearly_due_this_month']} due this month")
    lines.append(f"{c['transactions']} transactions, {c['unparsed_rows']} unparsed rows")
    lines.append("matched: " + ", ".join(f"{k} {v}" for k, v in c["match"].items()))
    lines.append("memo status: " + ", ".join(f"{k} {v}" for k, v in c["coding"].items()))
    if run["abstention_rate"] is not None:
        lines.append(f"flagged for review: {c['memos_flagged']} ({run['abstention_rate']:.1%} of memos)")
    for w in run["warnings"]:
        lines.append(f"WARNING: {w}")
    return "\n".join(lines)
