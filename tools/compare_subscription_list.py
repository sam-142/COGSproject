"""Compare the auto-coder's results for a month with accounting's own record of
it, the month's tab in the OT Vendor Subscription List, and print only counts.

Run it yourself, in your own terminal, on files in private/. First run the
auto-coder on the month (from the repo root):

    pixi run --manifest-path cogs/recurring-subscription-auto-coder-cog/pixi.toml code \\
      private/brex-2026-09.csv --context private/context --out private/output

then compare its JSON with the spreadsheet:

    python3 tools/compare_subscription_list.py \\
      private/output/brex-2026-09.recurring.json "private/<the list>.xlsx"

The tab is picked automatically: the one whose dates fall most in the month the
JSON covers (`--tab N` picks one by number, as the profiler numbers them).

Don't run it through Claude or with Claude Code's `!` prefix: anything that
reaches the conversation goes to the cloud. Read the output first, then share
only what you're comfortable with.

What it prints:
  - which tab and which columns it used (by header and letter);
  - how many sheet rows matched a Brex charge: same card, same amount, posted
    within 3 days; then looser matches (another card; the amount within 10%);
  - coverage: how many of the charges accounting recorded the Cog matched to the
    subscription list, why it didn't match the rest, and how many it matched that
    accounting didn't record;
  - which Brex field the sheet's Vendor is (Statement Descriptor, Merchant
    Name...), whether Department Serving is Brex's Department, and which date
    the sheet's Post Date is;
  - how often the Cog's memo equals the sheet's, which part differs, and how
    often other ways of building the memo would have matched.

What it never prints: any row, vendor, descriptor, amount, date, card number,
department, person or memo. Only counts and column headers. Standard library
only; no network.
"""
import argparse
import json
import re
import sys
import zipfile
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profile_subscription_list import col_letters, digits_masked, read_csv, read_xlsx, tab_label  # noqa: E402

DAYS = 3                    # posting dates this far apart can still be the same charge
MATCHED = {"ready", "waiting-for-post"}       # what the auto-coder matched to the list

# Column roles: how to recognise the header, and what the contents must look like.
ROLES = {
    "date": lambda h: "date" in h,
    "vendor": lambda h: h == "vendor",
    "amount": lambda h: "amount" in h,
    "card": lambda h: h.startswith("payment method"),
    "department": lambda h: h.startswith("department serving"),
    "entity": lambda h: h.startswith("entity serving"),
    "category": lambda h: h.startswith("category"),
    "memo": lambda h: h.startswith("memo"),
}
REQUIRED = ("date", "vendor", "amount", "card", "memo")


# --- reading the spreadsheet ----------------------------------------------------

def excel_epoch(path):
    """Workbooks saved by old Mac Excel count days from 1904."""
    if Path(path).suffix.lower() not in (".xlsx", ".xlsm"):
        return date(1899, 12, 30)
    with zipfile.ZipFile(path) as z:
        wb = z.read("xl/workbook.xml").decode("utf-8", "replace")
    return date(1904, 1, 1) if re.search(r'date1904="(1|true)"', wb) else date(1899, 12, 30)


def as_date(cell, epoch):
    if cell is None or cell.kind != "date":
        return None
    t = cell.text
    try:
        return epoch + timedelta(days=int(float(t)))
    except ValueError:
        pass
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{2,4})", t)          # a CSV: MM/DD/YYYY
    if m:
        mo, d, y = map(int, m.groups())
        return date(y + 2000 if y < 100 else y, mo, d)
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", t)
    return date(*map(int, m.groups())) if m else None


def as_amount(cell):
    if cell is None or cell.kind != "number":
        return None
    t = re.sub(r"[$£€,\s]", "", cell.text)
    neg = t.startswith("(") and t.endswith(")")
    try:
        v = float(t.strip("()"))
    except ValueError:
        return None
    return -v if neg else v


def as_card(cell):
    if cell is None or cell.kind != "number":
        return None
    try:
        v = float(cell.text.replace(",", ""))
    except ValueError:
        return None
    return f"{int(v):04d}" if v == int(v) and 0 <= v <= 9999 else None


def text(cell):
    return (cell.text if cell is not None and cell.kind == "text" else "").strip()


def find_header(rows):
    for i, row in enumerate(rows[:10]):
        if any(c.kind == "text" and c.text.strip().lower() == "vendor" for c in row.values()):
            return i
    return None


def find_columns(rows, h, epoch):
    """Columns by header, then checked by contents; a column whose contents don't
    fit its header is replaced by the column whose contents fit best."""
    header = {c: cell.text.strip().lower() for c, cell in rows[h].items() if cell.kind == "text"}
    data = rows[h + 1:]
    found, notes = {}, []
    for role, match in ROLES.items():
        for c, title in sorted(header.items()):
            if match(title) and role not in found:
                found[role] = c

    def share(c, test):
        cells = [r[c] for r in data if c in r and (r[c].kind != "empty" or r[c].formula)]
        return sum(1 for x in cells if test(x)) / len(cells) if cells else 0

    checks = {
        "date": lambda x: as_date(x, epoch) is not None,
        "amount": lambda x: as_amount(x) is not None,
        "card": lambda x: as_card(x) is not None,
        "memo": lambda x: "Paid by" in x.text,
    }
    ncols = 1 + max((max(r) for r in data if r), default=0)
    for role, test in checks.items():
        if role in found and share(found[role], test) >= 0.5:
            continue
        taken = {v for k, v in found.items() if k != role}
        best = max((c for c in range(ncols) if c not in taken), key=lambda c: share(c, test), default=None)
        if best is not None and share(best, test) >= 0.5:
            if role in found:
                notes.append(f"the column headed like '{role}' ({col_letters(found[role])}) doesn't hold "
                             f"{role}s; using column {col_letters(best)}, which does")
            found[role] = best
        elif role in found:
            notes.append(f"column {col_letters(found[role])} is headed like '{role}' but mostly isn't one")
    return found, header, notes


def pick_tab(tabs, month_dates, epoch, exclude=None, quiet=False):
    lo, hi = min(month_dates) - timedelta(days=5), max(month_dates) + timedelta(days=5)
    scores = []
    for i, tab in enumerate(tabs):
        if i == exclude:
            continue
        h = find_header(tab["rows"])
        if h is None:
            continue
        cols, _, _ = find_columns(tab["rows"], h, epoch)
        if "date" not in cols:
            continue
        dates = [as_date(r.get(cols["date"]), epoch) for r in tab["rows"][h + 1:]]
        scores.append((sum(1 for d in dates if d and lo <= d <= hi), i))
    scores.sort(reverse=True)
    if not scores or scores[0][0] == 0:
        if quiet:
            return None
        sys.exit("no tab has dates in the month the JSON covers; pick one with --tab N")
    if not quiet and len(scores) > 1 and scores[1][0] > scores[0][0] / 2:
        print(f"note: tab {scores[1][1] + 1} also has many dates in this month; "
              f"using tab {scores[0][1] + 1} (--tab N to choose)")
    return scores[0][1]


def read_charges(rows, h, cols, epoch):
    charges, skipped = [], 0
    for r in rows[h + 1:]:
        if not r:
            continue
        d, a, c = as_date(r.get(cols["date"]), epoch), as_amount(r.get(cols["amount"])), as_card(r.get(cols["card"]))
        if d is None or a is None or c is None:
            skipped += 1
            continue
        get = lambda role: text(r.get(cols[role])) if role in cols else ""
        charges.append({"date": d, "amount": a, "card": c, "vendor": get("vendor"),
                        "department": get("department"), "entity": get("entity"),
                        "category": get("category"), "memo": (r[cols["memo"]].text if cols["memo"] in r else "")})
    return charges, skipped


def previous_month(txs):
    month = Counter((t["date"].year, t["date"].month) for t in txs).most_common(1)[0][0]
    y, m = (month[0], month[1] - 1) if month[1] > 1 else (month[0] - 1, 12)
    first = date(y, m, 1)
    last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
    return first + timedelta(days=5), last - timedelta(days=5)      # pick_tab widens by 5 days


def last_month_source(charges):
    """What last month's tab says for a charge, looked up the way the Cog could:
    by Brex's Merchant Name, then the card, then the nearest amount."""
    by_vendor = {}
    for c in charges:
        by_vendor.setdefault(c["vendor"].lower(), []).append(c)

    def parts(c):
        return c["department"], c["entity"], c["category"]

    def exact(merchant, card, amount):
        rows = by_vendor.get(merchant.lower(), [])
        same_card = [c for c in rows if c["card"] == card] or rows
        if not same_card:
            return ("", "", "")
        return parts(min(same_card, key=lambda c: abs(c["amount"] - amount)))

    def usual(merchant):
        rows = by_vendor.get(merchant.lower(), [])
        return Counter(parts(c) for c in rows).most_common(1)[0][0] if rows else ("", "", "")

    return by_vendor, exact, usual


def lookup_list(tabs):
    """The Lookup List tab: vendor (lower case) -> (department, entity, category)."""
    for tab in tabs:
        if (tab["name"] or "").strip().lower() != "lookup list":
            continue
        rows = tab["rows"]
        h = find_header(rows)
        if h is None:
            return None
        header = {c: cell.text.strip().lower() for c, cell in rows[h].items() if cell.kind == "text"}
        col = {role: next((c for c, t in sorted(header.items()) if ROLES[role](t)), None)
               for role in ("vendor", "department", "entity", "category")}
        if col["vendor"] is None:
            return None
        out = {}
        for r in rows[h + 1:]:
            v = text(r.get(col["vendor"])).lower()
            if v:
                out[v] = tuple(text(r.get(col[k])) if col[k] is not None else ""
                               for k in ("department", "entity", "category"))
        return out
    return None


# --- comparing --------------------------------------------------------------------

def norm(s):
    return " ".join((s or "").split())


def memo(vendor, department, entity, category):
    return norm(f"{vendor} Paid by OT, Serving {department} {entity} {category}")


def iso(s):
    return date.fromisoformat(s) if s else None


def match(sheet_rows, txs):
    """Pair sheet rows with Brex charges, one to one: the strictest test first."""
    passes = [
        ("same card, same amount, dates within 3 days",
         lambda s, t: s["card"] == t["card"] and abs(s["amount"] - t["amount"]) < 0.005),
        ("same amount, dates within 3 days, but another card",
         lambda s, t: abs(s["amount"] - t["amount"]) < 0.005),
        ("same card, dates within 3 days, amount within 10%",
         lambda s, t: s["card"] == t["card"] and t["amount"]
         and abs(s["amount"] - t["amount"]) <= 0.1 * abs(t["amount"])),
    ]
    pairs, used_s, used_t, how = {}, set(), set(), Counter()
    for name, test in passes:
        candidates = []
        for i, s in enumerate(sheet_rows):
            if i in used_s:
                continue
            for j, t in enumerate(txs):
                if j in used_t or not test(s, t):
                    continue
                gap = min(abs((s["date"] - d).days) for d in (t["posted"], t["date"]) if d)
                if gap <= DAYS:
                    candidates.append((gap, i, j))
        for gap, i, j in sorted(candidates):
            if i not in used_s and j not in used_t:
                pairs[i] = j
                used_s.add(i)
                used_t.add(j)
                how[name] += 1
    return pairs, how, passes


def pct(n, d):
    return f"{n}/{d} ({n / d:.0%})" if d else f"{n}/0"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("result", help="the auto-coder's .recurring.json for the month")
    ap.add_argument("sheet", help="the OT Vendor Subscription List, .xlsx (or one tab as .csv)")
    ap.add_argument("--tab", type=int, help="the tab to use, numbered as the profiler numbers them")
    ap.add_argument("--previous-tab", type=int, help="last month's tab, if the automatic pick is wrong")
    args = ap.parse_args()

    result = json.loads(Path(args.result).read_text(encoding="utf-8"))
    txs = []
    for tx in result["transactions"]:
        p, inf = tx["parsed"], tx["inferred"]
        txs.append({
            "card": (p.get("card_last4") or "").zfill(4), "amount": p["amount"],
            "date": iso(p["transaction_date"]), "posted": iso(p.get("posted_date")),
            "status": p["status"], "descriptor": p.get("merchant_descriptor") or "",
            "merchant": p.get("merchant_name") or "",
            "department": p.get("spender_department") or "",
            "matched": inf["coding"]["status"] in MATCHED,
            # Why it wasn't matched, without the transaction ids a duplicate names.
            "reason": (inf["match"].get("reason") or "").split(":")[0],
            "flagged": bool(inf["match"].get("flags")), "kind": inf["match"].get("kind"),
            "coding": inf["coding"],
        })
    if not txs:
        sys.exit("the JSON has no transactions")

    path = Path(args.sheet)
    epoch = excel_epoch(path)
    tabs = read_xlsx(path) if path.suffix.lower() in (".xlsx", ".xlsm") else read_csv(path)
    index = args.tab - 1 if args.tab else pick_tab(tabs, [t["date"] for t in txs], epoch)
    if not 0 <= index < len(tabs):
        sys.exit(f"there is no tab {args.tab}; the file has {len(tabs)}")
    tab = tabs[index]
    rows = tab["rows"]
    h = find_header(rows)
    if h is None:
        sys.exit(f"tab {index + 1} has no header row with a 'Vendor' column")
    cols, header, notes = find_columns(rows, h, epoch)
    missing = [r for r in REQUIRED if r not in cols]
    if missing:
        sys.exit(f"tab {index + 1}: can't find the {', '.join(missing)} column(s)")

    print(f"Brex: {len(txs)} transactions in {result['run']['inputs']['month']['file']}")
    print(f"sheet: tab {index + 1} of {len(tabs)}, {tab_label(tab['name'])}; header on row {h + 1}")
    for role in ROLES:
        if role in cols:
            title = rows[h][cols[role]].text.strip() if cols[role] in rows[h] else "(no header)"
            print(f"  {role:<10} column {col_letters(cols[role]):<2} {digits_masked(title)[:50]!r}")
        else:
            print(f"  {role:<10} (not found)")
    for n in notes:
        print(f"  note: {n}")

    sheet_rows, n_skipped = read_charges(rows, h, cols, epoch)
    print(f"\n== rows: {len(sheet_rows)} sheet charges read" +
          (f"; {n_skipped} skipped: no date, amount or card number (titles, totals, notes)" if n_skipped else ""))
    if not sheet_rows:
        sys.exit("no charges read from that tab")

    pairs, how, passes = match(sheet_rows, txs)
    print(f"\n== matching sheet charges to Brex charges")
    for name, _ in passes:
        print(f"  {how[name]:>4}  {name}")
    unmatched = [s for i, s in enumerate(sheet_rows) if i not in pairs]
    cards = {t["card"] for t in txs}
    print(f"  {len(unmatched):>4}  no Brex charge found; of these, {sum(s['card'] not in cards for s in unmatched)} "
          f"are on a card that isn't in this export at all")

    # --- coverage
    matched_tx = set(pairs.values())
    print("\n== coverage")
    on_sheet = [txs[j] for j in matched_tx]
    found = [t for t in on_sheet if t["matched"]]
    print(f"  of the {len(on_sheet)} matched charges accounting recorded, the Cog matched "
          f"{pct(len(found), len(on_sheet))} to the list ({sum(t['flagged'] for t in found)} of them flagged)")
    missed = [t for t in on_sheet if not t["matched"]]
    if missed:
        print(f"    why it didn't match the other {len(missed)}: {dict(Counter(t['reason'] for t in missed).most_common())}")
    extra = [t for j, t in enumerate(txs) if j not in matched_tx and t["matched"] and t["status"] == "posted"]
    print(f"  {len(extra)} posted charges the Cog matched aren't on this month's tab"
          + (f" (by the tab it matched: {dict(Counter(t['kind'] for t in extra).most_common())})" if extra else ""))

    # --- which Brex field each sheet column is
    both = [(sheet_rows[i], txs[j]) for i, j in pairs.items()]
    n = len(both)
    if not n:
        print("\nNo sheet charge matched a Brex charge, so there is nothing more to compare. Is this the "
              "right tab for the month? (--tab N picks another.)")
        return
    print(f"\n== what the sheet's columns are, on the {n} matched charges")
    same = lambda a, b: bool(a) and norm(a).lower() == norm(b).lower()
    for field, label in (("descriptor", "Statement Descriptor"), ("merchant", "Merchant Name")):
        exact = sum(norm(s["vendor"]) == norm(t[field]) and bool(s["vendor"]) for s, t in both)
        loose = sum(same(s["vendor"], t[field]) for s, t in both)
        starts = sum(bool(s["vendor"]) and bool(t[field]) and
                     (t[field].lower().startswith(s["vendor"].lower()) or s["vendor"].lower().startswith(t[field].lower()))
                     for s, t in both)
        print(f"  Vendor is Brex's {label}: exactly {exact}, ignoring case {loose}, one starts with the other {starts}")
    if "department" in cols:
        exact = sum(norm(s["department"]) == norm(t["department"]) and bool(s["department"]) for s, t in both)
        print(f"  Department Serving is Brex's Department: {pct(exact, n)} "
              f"(Brex's is blank on {sum(not t['department'] for _, t in both)}, "
              f"the sheet's on {sum(not s['department'] for s, _ in both)})")
    if "entity" in cols:
        print(f"  Entity Serving is \"OT\" on {pct(sum(s['entity'] == 'OT' for s, _ in both), n)}")
    if "category" in cols:
        print(f"  Category and/or Event is filled on {pct(sum(bool(s['category']) for s, _ in both), n)}")
    print(f"  Post Date is Brex's Posted Date on {pct(sum(s['date'] == t['posted'] for s, t in both), n)}, "
          f"its Transaction Date on {pct(sum(s['date'] == t['date'] for s, t in both), n)}")

    # --- memos
    print(f"\n== memos (spaces collapsed before comparing)")
    ready = [(s, t) for s, t in both if t["coding"]["status"] == "ready"]
    eq = sum(norm(t["coding"]["memo"]) == norm(s["memo"]) for s, t in ready)
    print(f"  the Cog wrote a memo on {len(ready)} of the matched charges; it equals the sheet's on "
          f"{pct(eq, len(ready))}, ignoring case on "
          f"{sum(norm(t['coding']['memo']).lower() == norm(s['memo']).lower() for s, t in ready)}")
    if ready:
        def parts(m):
            m = norm(m)
            a, _, rest = m.partition(" Paid by ")
            return a, rest
        first = sum(parts(t["coding"]["memo"])[0] == parts(s["memo"])[0] for s, t in ready)
        rest = sum(parts(t["coding"]["memo"])[1] == parts(s["memo"])[1] for s, t in ready)
        print(f"    the part before \" Paid by \" matches on {first}; the part after it on {rest}")
    own = sum(memo(s["vendor"], s["department"], s["entity"], s["category"]) == norm(s["memo"]) for s, _ in both)
    print(f"  the sheet's memo equals its own Vendor/Department/Entity/Category columns on {pct(own, n)}"
          f" (the rest: hand edits, or formulas pointing at the wrong row)")

    lookup = lookup_list(tabs)
    rest_sources = [("Brex's Department + \"OT\"", lambda s, t: (t["department"], "OT", "")),
                    ("this tab's Department/Entity/Category", lambda s, t: (s["department"], s["entity"], s["category"]))]
    if lookup is not None:
        hits = sum(s["vendor"].lower() in lookup for s, _ in both)
        agree = sum(lookup.get(s["vendor"].lower()) == (s["department"], s["entity"], s["category"]) for s, _ in both)
        print(f"  Lookup List: {len(lookup)} vendors; {pct(hits, n)} matched charges' Vendor is on it, and on "
              f"{agree} its Department/Entity/Category are the same as this tab's")
        rest_sources.append(("the Lookup List's Department/Entity/Category",
                             lambda s, t: lookup.get(s["vendor"].lower(), ("", "", ""))))
    # Vendors charged more than once this month with different departments,
    # entities or categories: a vendor alone can't say which one a charge is.
    groups = {}
    for s_, _ in both:
        groups.setdefault(s_["vendor"].lower(), set()).add((s_["department"], s_["entity"], s_["category"]))
    repeat = Counter(s_["vendor"].lower() for s_, _ in both)
    multi = [v for v, k in repeat.items() if k > 1]
    split = [v for v in multi if len(groups[v]) > 1]
    print(f"  {len(multi)} vendors are charged more than once this month; {len(split)} of them are split across "
          f"different Department/Entity/Category, covering {sum(repeat[v] for v in split)} charges")

    prev_index = (args.previous_tab - 1 if args.previous_tab
                  else pick_tab(tabs, list(previous_month(txs)), epoch, exclude=index, quiet=True))
    if prev_index is not None and 0 <= prev_index < len(tabs):
        prev_rows = tabs[prev_index]["rows"]
        ph = find_header(prev_rows)
        pcols = find_columns(prev_rows, ph, epoch)[0] if ph is not None else {}
        if ph is not None and all(k in pcols for k in REQUIRED):
            prev, _ = read_charges(prev_rows, ph, pcols, epoch)
            by_vendor, exact, usual = last_month_source(prev)
            seen = sum(t["merchant"].lower() in by_vendor for _, t in both)
            print(f"  last month's tab: tab {prev_index + 1}, {tab_label(tabs[prev_index]['name'])}, "
                  f"{len(prev)} charges; {pct(seen, n)} matched charges' Merchant Name is on it")
            rest_sources.append(("last month's tab, by vendor, card and nearest amount",
                                 lambda s, t: exact(t["merchant"], t["card"], t["amount"])))
            rest_sources.append(("last month's tab, by vendor (its usual one)",
                                 lambda s, t: usual(t["merchant"])))
        else:
            print(f"  last month's tab (tab {prev_index + 1}) couldn't be read; --previous-tab N picks another")
    else:
        print("  last month's tab: not found (--previous-tab N picks one)")
    print("  how often other ways of building the memo would equal the sheet's:")
    for vlabel, vget in (("Statement Descriptor", lambda s, t: t["descriptor"]),
                         ("Merchant Name", lambda s, t: t["merchant"]),
                         ("the sheet's Vendor", lambda s, t: s["vendor"])):
        for rlabel, rget in rest_sources:
            hit = sum(memo(vget(s, t), *rget(s, t)) == norm(s["memo"]) for s, t in both)
            print(f"    {hit:>4}/{n}  {vlabel} + {rlabel}")


if __name__ == "__main__":
    main()
