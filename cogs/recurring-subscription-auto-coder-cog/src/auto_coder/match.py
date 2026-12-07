"""Match each charge to a row of accounting's OT Vendor Subscription List.

No model, and no history of our own: accounting's spreadsheet is the record of
what's a subscription. A charge is compared with every row for the same vendor
(Brex's Merchant Name = the sheet's Vendor) on last month's tab and on the
yearly tab, on four things:

    date        last month's row: posted within `date_tolerance_days` of the
                same day this month (Aug 8 -> around Sep 8). Yearly row: posted
                in its "Month hitting the account".
    amount      within ±`amount_tolerance_percent` of the row's amount
    card        the same card (Payment Method = Brex's Last 4)
    cardholder  the row's account owner is Brex's User

Department isn't compared: Brex's Department is often inaccurate, per accounting.

A row matches only if the vendor matches, the date or the amount matches, and
the card or the cardholder matches. So an Amazon purchase on a
random day for a random amount doesn't take the AWS subscription's row: a vendor
can sell both subscriptions and one-off purchases.

Date and amount both matching is a clean match. Only one of them matching is
still a match, flagged: "amount up 20%" or "date: 15 days from last month's".
Neither matching is no match: not a subscription, so the chase-list builder
asks about it.

Each row matches one charge at most. A vendor with several subscriptions on
the list (two AWS accounts, a seat per person) has its charges and rows paired
all at once, the pairing with the best fits overall, rather than one charge at
a time: taking the single best-looking pair first can leave the next charge
with the wrong row, or none. A fitting date counts for more than a fitting
amount, since the date is what tells a vendor's subscriptions apart (prices
change, and seats cost the same). Among equally good pairings, the one whose
dates and amounts are closest, with no single pair far off, wins. A charge
whose only possible row went to another charge is a possible duplicate.

Pending charges are matched too, so they aren't chased, but their amounts are
provisional: an amount difference isn't flagged until they post.

Every charge compared with a row (the row it matched, or the closest one) gets
`mismatches`: each failed check, naming the Brex column and the list's column
with both values, so a person can see exactly what differed.

Rows nothing matched are returned as missing. A month-tab row charged at the
very end of its month is marked `month_end`: its next charge may have fallen
into next month (a 30-day billing cycle), so it's flagged for review rather
than read as cancelled.
"""
import re
from datetime import date, timedelta

from cog_transactions.shape import infer
from auto_coder.subscription_list import key

MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December"]


def _months_later(d, n):
    """The same day n months later, clamped to the month's end (Jan 31 -> Feb 28)."""
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    m += 1
    last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
    return date(y, m, min(d.day, last))


def words(v):
    """A name as words: case and punctuation ignored, and an email read as its
    name (jordan.lee@... -> jordan lee)."""
    v = str(v or "").lower().split("@")[0]
    return re.sub(r"[^a-z0-9]+", " ", v).split()


def same(sheet, brex):
    """Whether the list's wording and Brex's name the same person: the same
    words in any order or punctuation, or all of one's words in the other
    ("Lee, Jordan" and "Jordan Lee"; "Jordan" and "Jordan Lee")."""
    a, b = words(sheet), words(brex)
    if not a or not b:
        return False
    return set(a) <= set(b) or set(b) <= set(a)


def _when(tx):
    p = tx["parsed"]
    return p["posted_date"] or p["transaction_date"]


def compare(tx, row, settings):
    """How a charge compares with one row: which of the five match, and how far off."""
    p = tx["parsed"]
    when = _when(tx)
    if row["kind"] == "monthly":
        expected = _months_later(row["date"], row.get("months_back", 1))
        days = abs((when - expected).days)
        date_ok = days <= settings["date_tolerance_days"]
    else:
        expected, days = None, None
        date_ok = row["month"] is not None and row["month"] == when.month
    pct = (None if not row["amount"] else round((p["amount"] - row["amount"]) / abs(row["amount"]) * 100, 1))
    amount_ok = pct is not None and abs(pct) <= settings["amount_tolerance_percent"]
    checks = {
        "date": date_ok,
        "amount": amount_ok,
        "card": bool(row["card"]) and row["card"] == p["card_last4"],
        "cardholder": same(row["owner"], p["cardholder"]),
    }
    valid = (date_ok or amount_ok) and (checks["card"] or checks["cardholder"])
    # The date counts for most: it's what tells one of a vendor's subscriptions
    # from another when prices change or seats cost the same.
    score = 3 * date_ok + 2 * amount_ok + checks["card"] + checks["cardholder"]
    return {"valid": valid, "score": score, "checks": checks, "change_percent": pct,
            "days_off": days, "expected_date": expected}


def _flags(tx, row, c):
    p = tx["parsed"]
    where = ("the yearly list's" if row["kind"] == "yearly" else
             "last month's" if row.get("months_back", 1) == 1 else f"the {row['tab']} tab's")
    flags = []
    if not c["checks"]["amount"] and p["status"] == "posted":
        if c["change_percent"] is None:
            flags.append(f"amount: {where} row has no amount to compare")
        else:
            direction = "up" if c["change_percent"] > 0 else "down"
            flags.append(f"amount {direction} {abs(c['change_percent']):g}% on {where} {row['amount']:.2f}")
    if not c["checks"]["date"]:
        if row["kind"] == "monthly":
            flags.append(f"date: {c['days_off']} days from {where} ({row['date']:%b} {row['date'].day})")
        elif row["month"]:
            flags.append(f"date: the yearly list says it hits in {MONTH_NAMES[row['month'] - 1]}")
        else:
            flags.append("date: the yearly list has no month for it")
    if not c["checks"]["card"] and row["card"]:
        flags.append(f"card: {where} row is on the card ending {row['card']}")
    if not row["memo"]:
        flags.append(f"memo: {where} row has no memo")
    return flags


def mismatches(tx, row, c, settings):
    """Each check that failed, naming the Brex column and the list's column and
    giving both values: "card: Brex Last 4 '8823' vs list 'Payment Method'
    '9999'". Values are only ever quoted."""
    p, cols = tx["parsed"], row.get("columns") or {}
    def lst(role):
        if role not in cols:
            return f"the list (no {role} column found)"
        # A header, quoted; a blank header is named by its letter: "column A".
        return f"list {cols[role]}" if cols[role].startswith("column ") else f"list '{cols[role]}'"
    q = lambda v: f"'{v}'" if v else "blank"
    out = []
    if not c["checks"]["date"]:
        col, when = ("Posted Date", p["posted_date"]) if p["posted_date"] else ("Transaction Date", p["transaction_date"])
        if row["kind"] == "monthly":
            out.append(f"date: Brex {col} {when} vs {c['expected_date']} expected from {lst('date')} {row['date']} "
                       f"({c['days_off']} days off, {settings['date_tolerance_days']} allowed)")
        else:
            said = MONTH_NAMES[row["month"] - 1] if row["month"] else "blank"
            out.append(f"date: Brex {col} {when} is in {MONTH_NAMES[when.month - 1]} vs {lst('month')} {said}")
    if not c["checks"]["amount"]:
        if c["change_percent"] is None:
            out.append(f"amount: Brex Amount {p['amount']:.2f} vs {lst('amount')} blank")
        else:
            out.append(f"amount: Brex Amount {p['amount']:.2f} vs {lst('amount')} {row['amount']:.2f} "
                       f"({c['change_percent']:+g}%, {settings['amount_tolerance_percent']:g}% allowed)")
    if not c["checks"]["card"]:
        out.append(f"card: Brex Last 4 {q(p['card_last4'])} vs {lst('card')} {q(row.get('card_text'))}")
    if not c["checks"]["cardholder"]:
        out.append(f"cardholder: Brex User {q(p['cardholder'])} vs {lst('owner')} {q(row['owner'])}")
    return out


def _reference(row):
    return {"amount": row["amount"], "date": row["date"].isoformat() if row["date"] else None,
            "month": row["month"], "card": row["card"]}


def _closest(tx, rows, settings):
    """The same vendor's row that came nearest, and how it compared: for a charge
    that didn't match, it shows which check failed."""
    k = key(tx["parsed"].get("merchant_name"))
    best = None
    for row in rows:
        if row["key"] != k:
            continue
        c = compare(tx, row, settings)
        rank = (-c["score"], _closeness(c, settings))
        if best is None or rank < best[0]:
            best = (rank, row, c)
    if best is None:
        return None
    _, row, c = best
    return {"kind": row["kind"], "tab": row["tab"], "row": row["row"], "checks": c["checks"],
            "mismatches": mismatches(tx, row, c, settings),
            "reference": _reference(row), "change_percent": c["change_percent"], "days_off": c["days_off"]}


def match(transactions, reference, settings, month=None):
    """Set inferred.match on every transaction. Returns the rows nothing matched
    that were expected this month: every row of last month's tab, and yearly rows
    due this month.

    `month` ('2026-09') is the month being coded. Brex's export runs to the 1st
    of the next month, but the list's tabs end on the last day, so a charge
    dated after `month` is next month's: it isn't matched here (it would take
    this month's row from its own month's charge), and next month's run codes it."""
    later = lambda tx: month is not None and f"{tx['parsed']['transaction_date']:%Y-%m}" > month
    rows = reference.rows() if reference else []
    candidates, possible = [], {}
    for tx in transactions:
        p = tx["parsed"]
        if p["status"] == "declined" or p["amount"] < 0 or not p.get("merchant_name") or later(tx):
            continue
        k = key(p["merchant_name"])
        for i, row in enumerate(rows):
            if row["key"] != k:
                continue
            c = compare(tx, row, settings)
            if c["valid"]:
                candidates.append((tx["id"], i, c))
                possible.setdefault(tx["id"], []).append(i)

    # Pair each vendor's charges and rows all at once: the pairing with the
    # highest total score, then the closest dates and amounts.
    taken_row, matched = {}, {}
    by_vendor = {}
    for tx_id, i, c in candidates:
        by_vendor.setdefault(rows[i]["key"], []).append((tx_id, i, c))
    for pairs in by_vendor.values():
        for tx_id, i, c in _pair(pairs, settings):
            taken_row[i] = tx_id
            matched[tx_id] = (rows[i], c)

    for tx in transactions:
        p = tx["parsed"]
        if tx["id"] in matched:
            row, c = matched[tx["id"]]
            clean = c["checks"]["date"] and c["checks"]["amount"]
            infer(tx, "match", {
                "source": "context",
                "status": "matched" if clean else "matched-flagged",
                "outcome": "matched" if clean else "matched-flagged",
                "kind": row["kind"],
                "tab": row["tab"],
                "row": row["row"],
                "memo": row["memo"],
                "checks": c["checks"],
                "mismatches": mismatches(tx, row, c, settings),
                "reference": _reference(row),
                "change_percent": c["change_percent"],
                "days_off": c["days_off"],
                "flags": _flags(tx, row, c),
            })
        else:
            closest = None
            if later(tx):
                outcome = "next-month"
                reason = (f"dated {p['transaction_date']}, after {month}: Brex's export runs to the 1st of the "
                          f"next month, so next month's run codes it")
            elif p["status"] == "declined":
                outcome, reason = "declined", "declined charge"
            elif p["amount"] < 0:
                outcome, reason = "refund", "refund"
            elif not p.get("merchant_name"):
                outcome, reason = "no-merchant-name", "no Merchant Name on the export, so no vendor to look up"
            elif reference is None:
                outcome, reason = "no-list", "no subscription list was supplied"
            elif tx["id"] in possible:
                others = sorted({taken_row[i] for i in possible[tx["id"]] if i in taken_row})
                outcome = "possible-duplicate"
                reason = f"possible duplicate: its row on the list is already matched to {', '.join(others)}"
                closest = _closest(tx, rows, settings)
            elif any(r["key"] == key(p["merchant_name"]) for r in rows):
                # Say which test failed: a row with the right date or amount but
                # nobody in common, or no row with either.
                closest = _closest(tx, rows, settings)
                outcome = "on-list-no-row-fits"
                same = [compare(tx, r, settings) for r in rows if r["key"] == key(p["merchant_name"])]
                if any(c["checks"]["date"] or c["checks"]["amount"] for c in same):
                    reason = "on the list, but its card and cardholder both differ"
                else:
                    reason = "on the list, but neither its date nor its amount matches: likely a one-off purchase"
            elif reference.tab is None:
                outcome = "not-on-list"
                reason = (f"not on the yearly tab, and the list has no month tab from the 3 months before "
                          f"to look for it on")
            else:
                outcome, reason = "not-on-list", f"not on the {reference.tab} tab or the yearly tab"
            value = {"source": "none", "status": "unmatched", "outcome": outcome, "reason": reason}
            if closest:
                value["closest"] = closest
            infer(tx, "match", value)

    # Subscriptions from last month (and yearly ones due now) with no charge this
    # month are flagged for a person: cancelled, missed, or billed differently.
    # Say so when the vendor was charged but the charge didn't fit the row, or
    # when its charge is dated next month.
    vendor_key = lambda tx: key(tx["parsed"].get("merchant_name"))
    didnt_fit = {vendor_key(tx) for tx in transactions
                 if tx["inferred"]["match"]["outcome"] in ("on-list-no-row-fits", "possible-duplicate")}
    next_month = {vendor_key(tx) for tx in transactions if tx["inferred"]["match"]["outcome"] == "next-month"}
    missing = []
    for i, row in enumerate(rows):
        if i in taken_row:
            continue
        if row["kind"] == "yearly" and row["month"] != (reference.this_month if reference else None):
            continue
        # A row charged at the very end of its month may not be missing at all:
        # if its date window this month runs past the month's end (a 30-day cycle
        # from Aug 29 lands on Sep 28, but from Jan 31 on Mar 2), the next charge
        # can fall in next month. Flagged for a person instead of read as cancelled.
        month_end = False
        if row["kind"] == "monthly":
            expected = _months_later(row["date"], row.get("months_back", 1))
            month_end = (expected + timedelta(days=settings["date_tolerance_days"])).month != expected.month
        m = {"vendor": row["vendor"], "kind": row["kind"], "tab": row["tab"], "row": row["row"],
             "amount": row["amount"], "card": row["card"], "owner": row["owner"],
             "department": row["department"],
             "date": row["date"].isoformat() if row["date"] else None,
             "month": row["month"], "month_end": month_end}
        m["flag"] = _missing_flag(m, row["key"] in didnt_fit, row["key"] in next_month)
        missing.append(m)
    return missing


def _closeness(c, settings):
    """How far a fitting pair is off, squared so one pair far off counts for more
    than several a little off (seats a day apart, all posted a day late, pair
    each with its own row, not one with a row three days away)."""
    days = min(c["days_off"] or 0, 10 * settings["date_tolerance_days"]) / settings["date_tolerance_days"]
    pct = (abs(c["change_percent"]) if c["change_percent"] is not None else 1000)
    pct = min(pct, 10 * settings["amount_tolerance_percent"]) / settings["amount_tolerance_percent"]
    return days ** 2 + pct ** 2       # at most 200: never outweighs one point of score


def _pair(pairs, settings):
    """One vendor's possible (charge, row) pairs -> the pairing, each charge and
    each row used once, with the highest total score, then the least total
    closeness. The assignment problem, solved exactly (Hungarian method)."""
    txs = sorted({t for t, _, _ in pairs})
    rws = sorted({i for _, i, _ in pairs})
    weight = {(txs.index(t), rws.index(i)): (c["score"] * 1000 - _closeness(c, settings), c) for t, i, c in pairs}
    n = max(len(txs), len(rws))
    # Minimise cost: a fitting pair costs minus its weight (every weight is
    # positive), anything else 0, the same as leaving both unmatched.
    cost = [[-weight[(a, b)][0] if (a, b) in weight else 0.0 for b in range(n)] for a in range(n)]
    INF = float("inf")
    u, v, p, way = [0.0] * (n + 1), [0.0] * (n + 1), [0] * (n + 1), [0] * (n + 1)
    for a in range(1, n + 1):
        p[0], b0 = a, 0
        minv, used = [INF] * (n + 1), [False] * (n + 1)
        while True:
            used[b0] = True
            a0, delta, b1 = p[b0], INF, 0
            for b in range(1, n + 1):
                if not used[b]:
                    cur = cost[a0 - 1][b - 1] - u[a0] - v[b]
                    if cur < minv[b]:
                        minv[b], way[b] = cur, b0
                    if minv[b] < delta:
                        delta, b1 = minv[b], b
            for b in range(n + 1):
                if used[b]:
                    u[p[b]] += delta
                    v[b] -= delta
                else:
                    minv[b] -= delta
            b0 = b1
            if p[b0] == 0:
                break
        while b0:
            b1 = way[b0]
            p[b0] = p[b1]
            b0 = b1
    out = []
    for b in range(1, n + 1):
        a = p[b] - 1
        if (a, b - 1) in weight:
            out.append((txs[a], rws[b - 1], weight[(a, b - 1)][1]))
    return out


def _missing_flag(m, charged_but_didnt_fit, charged_next_month):
    where = f"{m['tab']} row {m['row']}"
    who = ", ".join(x for x in (f"card {m['card']}" if m["card"] else "", m["owner"]) if x)
    who = f" ({who})" if who else ""
    if m["kind"] == "yearly":
        flag = f"due this month on the yearly tab, {where}{who}, but no charge this month matches it"
    elif m["month_end"]:
        flag = (f"charged {m['date']} on {where}{who}, at the very end of its month, and no charge this month "
                f"matches it: it may bill early next month (e.g. every 30 days). Check next month's statement "
                f"before treating it as cancelled")
    else:
        flag = (f"charged {m['date']} on {where}{who}, but no charge this month matches it: cancelled, "
                f"missed, or billed differently?")
    if charged_but_didnt_fit:
        flag += f"; a {m['vendor']} charge this month didn't fit this row (see its mismatches in the review)"
    if charged_next_month:
        flag += f"; a {m['vendor']} charge is dated next month: it may be this one, billed late"
    return flag
