"""Why charges didn't match: run the auto-coder's matching on a month and print
only counts, so the reason can be shared without sharing the data.

Run it yourself, in your own terminal, from the repo root, with the same export
and context folder you give the auto-coder (it uses the Cog's environment):

    pixi run --manifest-path cogs/recurring-subscription-auto-coder-cog/pixi.toml \\
      python tools/diagnose_matching.py private/Brex_11.csv private/context

Don't run it through Claude or with Claude Code's `!` prefix: anything that
reaches the conversation goes to the cloud. Read the output first, then share
only what you're comfortable with.

What it prints:
  - which tab it matched against, and which sheet column it used for each role
    (by header text and letter), and whether it found it by header or by contents;
  - for last month's tab, how its dates read: whether the rows are in date order,
    how many dates were typed as text, how many fall outside the tab's month, and
    every other column holding dates (by letter and header), so you can see the
    charge date column was the one chosen;
  - every charge's outcome, counted;
  - why memos in the upload file are blank: of the posted charges with no memo,
    how many didn't match a row (by outcome) and how many matched a row whose
    memo read as blank (and whether that tab's memo column was found);
  - for each check (date, amount, card, cardholder): how often it
    passed, on matched charges and on charges whose vendor is on the list but
    which fit no row;
  - for the ones that failed, how they failed: blank on one side, near misses
    (one name contains the other, same first word, an email), how many days or
    what percent off.

What it never prints: any row, vendor, amount, date, card number, person,
department or memo. Only counts, column headers and tab names. No network.
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COG = ROOT / "cogs" / "recurring-subscription-auto-coder-cog"
sys.path.insert(0, str(COG / "src"))

from auto_coder import core  # noqa: E402
from auto_coder.match import compare  # noqa: E402
from auto_coder.subscription_list import (ROLES, _columns, _header_row, as_date,  # noqa: E402
                                          key, read_xlsx)

CHECKS = ("date", "amount", "card", "cardholder")


def letters(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def columns_used(xlsx, tab_names):
    """For each tab used: role -> (letter, header text, found by)."""
    out = {}
    for tab in read_xlsx(xlsx):
        if tab["name"] not in tab_names:
            continue
        rows = tab["rows"]
        h = _header_row(rows)
        if h is None:
            continue
        titles = {key(v) for v in rows[h].values() if isinstance(v, str)}
        yearly = any(t.startswith("month hitting") for t in titles)
        cols = _columns(rows, h, ("month", "amount", "card", "memo") if yearly
                        else ("date", "amount", "card", "memo"))
        info = {}
        for role, c in cols.items():
            header = rows[h].get(c)
            by_header = isinstance(header, str) and ROLES[role](key(header))
            info[role] = (letters(c), header if isinstance(header, str) else "(no header)",
                          "header" if by_header else "contents")
        missing = [r for r in ROLES if r not in cols and not (yearly and r == "date")
                   and not (not yearly and r == "month")]
        out[tab["name"]] = (h + 1, info, missing)
    return out


def dates_used(xlsx, tab_name):
    """How last month's tab's dates read: counts, letters and headers only."""
    tab = next(t for t in read_xlsx(xlsx) if t["name"] == tab_name)
    rows = tab["rows"]
    h = _header_row(rows)
    data = rows[h + 1:]
    chosen = _columns(rows, h, ("date", "amount", "card", "memo")).get("date")
    print(f"\ndates on {tab_name!r}")
    if chosen is None:
        print("  no date column found")
        return
    dates = [as_date(r.get(chosen)) for r in data if r.get(chosen) is not None]
    dates = [d for d in dates if d]
    month = Counter((d.year, d.month) for d in dates).most_common(1)[0][0] if dates else None
    earlier = sum(1 for a, b in zip(dates, dates[1:]) if b < a)
    typed = sum(1 for r in data if isinstance(r.get(chosen), str) and as_date(r[chosen]))
    print(f"  charge dates from column {letters(chosen)}: {len(dates)} dates, "
          f"{'in date order' if not earlier else f'not in date order ({earlier} rows dated before the row above)'}")
    print(f"    typed as text (read as dates): {typed}")
    print(f"    outside the tab's main month: {sum(1 for d in dates if (d.year, d.month) != month)}")
    for c in sorted({c for r in data for c in r} - {chosen}):
        ds = [as_date(r[c]) for r in data if c in r]
        ds = [d for d in ds if d]
        if len(ds) >= 3:
            head = rows[h].get(c)
            top = Counter((d.year, d.month) for d in ds).most_common(1)[0][1] / len(ds)
            print(f"  other dates: column {letters(c)} {head if isinstance(head, str) else '(no header)'!r}: "
                  f"{len(ds)} dates, {top:.0%} in one month (not used)")


def names_compare(sheet, brex):
    """How two names differ, as a category: never the names."""
    a, b = key(sheet), key(brex)
    if not a:
        return "blank on the sheet"
    if not b:
        return "blank on Brex"
    if a == b:
        return "same"
    if "@" in a:
        return "sheet has an email"
    if a in b or b in a:
        return "one contains the other"
    if a.split()[0] == b.split()[0]:
        return "same first word"
    return "different"


def bucket_days(d):
    if d is None:
        return "yearly row (month only)"
    for limit, label in ((5, "0-5 days"), (10, "6-10 days"), (25, "11-25 days"), (35, "26-35 days (a month?)")):
        if d <= limit:
            return label
    return "over 35 days"


def bucket_percent(p):
    if p is None:
        return "no amount on the sheet"
    p = abs(p)
    for limit, label in ((10, "within 10%"), (25, "10-25%"), (50, "25-50%"), (100, "50-100%")):
        if p <= limit:
            return label
    return "over 100% (sign or wrong column?)"


def table(title, counter, total):
    if title:
        print(f"  {title}")
    for k, n in counter.most_common():
        print(f"    {k:<38} {n:>4}  ({n / total:.0%})" if total else f"    {k:<38} {n:>4}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("export", help="the Brex CSV export")
    ap.add_argument("context", help="the context folder holding subscription-list.xlsx")
    args = ap.parse_args(argv)

    result = core.run(args.export, args.context)
    run = result["run"]
    sl = run["subscription_list"]
    if sl is None:
        print("No subscription list was read: is subscription-list.xlsx in the context folder?")
        return 1

    # Rebuild what the matcher compared against, to look at the closest rows.
    from auto_coder import context
    ctx = context.load(args.context)
    month = Counter(f"{t['parsed']['transaction_date']:%Y-%m}" for t in result["transactions"]).most_common(1)[0][0]
    ref = ctx["subscription_list"].for_month(month)
    rows = {(r["tab"], r["row"]): r for r in ref.rows()}

    print(f"coding {month}: {len(result['transactions'])} charges")
    print(f"month tab used: {sl['last_month_tab']!r} ({sl['last_month']}, {sl['last_month_charges']} rows, "
          f"{sl['months_back']} month(s) back); yearly rows: {sl['yearly_subscriptions']}")
    print("month tabs found: " + ", ".join(f"{t['tab']!r} {t['month']}" for t in sl["month_tabs"]))
    for w in run["warnings"]:
        print(f"WARNING: {w}")

    print("\ncolumns used")
    yearly_tabs = {r["tab"] for r in ref.yearly}
    for tab, (header_row, info, missing) in columns_used(
            Path(args.context) / "subscription-list.xlsx", {ref.tab} | yearly_tabs).items():
        print(f"  {tab!r} (headers on row {header_row})")
        for role, (letter, header, by) in info.items():
            print(f"    {role:<11} column {letter:<3} {header!r}, found by {by}")
        if missing:
            print(f"    not found: {', '.join(missing)}")

    if ref.tab:
        dates_used(Path(args.context) / "subscription-list.xlsx", ref.tab)

    outcomes = Counter(t["inferred"]["match"]["outcome"] for t in result["transactions"])
    print("\noutcomes")
    table("", outcomes, len(result["transactions"]))

    # Blank memos in the upload file, and why: counts only.
    blank = [t for t in result["transactions"] if t["parsed"]["status"] == "posted"
             and t["inferred"]["coding"]["status"] != "next-month"
             and not (t["inferred"]["coding"].get("memo") or (t["parsed"]["memo"] or "").strip())]
    upload = sum(1 for t in result["transactions"] if t["parsed"]["status"] == "posted"
                 and t["inferred"]["coding"]["status"] != "next-month")
    print(f"\nblank memos in the upload file: {len(blank)} of {upload}")
    why = Counter()
    memo_cols = {tab: "memo" in info for tab, (_, info, _) in columns_used(
        Path(args.context) / "subscription-list.xlsx", {ref.tab} | yearly_tabs).items()}
    for t in blank:
        m = t["inferred"]["match"]
        if m["status"] == "unmatched":
            why[f"didn't match a row: {m['outcome']}"] += 1
        elif not memo_cols.get(m["tab"], True):
            why[f"matched, but no memo column found on {m['tab']!r}"] += 1
        else:
            why[f"matched, but the row's memo cell is blank ({m['kind']} tab)"] += 1
    table("", why, len(blank))

    groups = {"matched": [], "on-list-no-row-fits": []}
    for t in result["transactions"]:
        m = t["inferred"]["match"]
        if m["status"] != "unmatched":
            groups["matched"].append((t, rows.get((m["tab"], m["row"]))))
        elif m["outcome"] == "on-list-no-row-fits" and m.get("closest"):
            c = m["closest"]
            groups["on-list-no-row-fits"].append((t, rows.get((c["tab"], c["row"]))))

    for name, pairs in groups.items():
        pairs = [(t, r) for t, r in pairs if r is not None]
        if not pairs:
            continue
        n = len(pairs)
        cmp = [(t, r, compare(t, r, ctx["settings"])) for t, r in pairs]
        print(f"\n{name}: {n} charges, compared with {'their' if name == 'matched' else 'the closest'} row")
        print("  check passed: " + ", ".join(
            f"{c} {sum(x[2]['checks'][c] for x in cmp)}/{n}" for c in CHECKS))
        if name == "on-list-no-row-fits":
            reasons = Counter(t["inferred"]["match"]["reason"] for t, _ in pairs)
            table("reason", reasons, n)
            combos = Counter(" + ".join(c for c in CHECKS if x[2]["checks"][c]) or "nothing" for x in cmp)
            table("which checks passed together", combos, n)
        failed = lambda c: [x for x in cmp if not x[2]["checks"][c]]
        if failed("date"):
            table("date, where it failed: days off", Counter(bucket_days(x[2]["days_off"]) for x in failed("date")),
                  len(failed("date")))
            used_tx = sum(1 for t, r, c in failed("date") if r["kind"] == "monthly" and t["parsed"]["posted_date"]
                          and abs((t["parsed"]["transaction_date"] - c["expected_date"]).days)
                          <= ctx["settings"]["date_tolerance_days"])
            if used_tx:
                print(f"    would pass on Transaction Date instead of Posted Date: {used_tx}")
        if failed("amount"):
            table("amount, where it failed: how far off", Counter(
                bucket_percent(x[2]["change_percent"]) for x in failed("amount")), len(failed("amount")))
            flipped = sum(1 for t, r, _ in failed("amount") if r["amount"] and t["parsed"]["amount"]
                          and r["amount"] < 0 < t["parsed"]["amount"])
            if flipped:
                print(f"    sheet amount negative, Brex positive: {flipped}")
        if failed("card"):
            table("card, where it failed", Counter(
                "blank or no 4 digits on the sheet" if not r["card"] else
                "blank on Brex" if not t["parsed"]["card_last4"] else "different card"
                for t, r, _ in failed("card")), len(failed("card")))
        if failed("cardholder"):
            table("cardholder, where it failed", Counter(
                names_compare(r["owner"], t["parsed"]["cardholder"]) for t, r, _ in failed("cardholder")),
                len(failed("cardholder")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
