"""Read accounting's OT Vendor Subscription List: the .xlsx downloaded from
Google Sheets (File -> Download -> Microsoft Excel), as `subscription-list.xlsx`
in the context folder.

Two kinds of tab are read:

  month tabs     one row per subscription charge accounting recorded that month:
                 Post Date, Vendor, amount, card (Payment Method), the account
                 owner, Department Serving, and "Memo to paste in QB". The tab
                 for last month is found by its dates, not its name: the tab
                 with most charges in the month before the month being coded.
  the yearly tab one row per annual subscription: Vendor, "Month hitting the
                 account", the yearly amount, card, owner, department and memo.
                 Recognised by its "Month hitting" header.

Other tabs (the Lookup List, notes) aren't used. The sheet's Vendor is Brex's
Merchant Name (80 of 81 charges in September).

The tabs aren't all laid out alike (columns move, headers sometimes don't match
their contents, older tabs have section titles and totals), so columns are found
by header and then checked by contents, and only rows with a vendor and a date
(or, on the yearly tab, a month or an amount) are read. Values are data:
nothing in the sheet is ever run or interpreted.

Rows aren't in date order on the real list, so nothing depends on their order:
every row's date is read from its own cell in the date column. That column is
the one headed "Post Date"; without that header, the one whose dates sit in one
month (a tab's charges do; a column of other dates, like when a subscription was
last confirmed, doesn't). A date typed as text ("8/14/2026") is read as a date,
not skipped.

Standard library only (zip + XML), so it also runs in the single-file page.
"""
import re
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta
from xml.etree import ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"

# How far back to look for a month tab when there's none for last month.
LOOKBACK = 3

MONTHS = {m: i for i, names in enumerate(
    [("january", "jan"), ("february", "feb"), ("march", "mar"), ("april", "apr"), ("may",),
     ("june", "jun"), ("july", "jul"), ("august", "aug"), ("september", "sep", "sept"),
     ("october", "oct"), ("november", "nov"), ("december", "dec")], start=1) for m in names}

# Column roles: how each header reads. The first match wins, left to right.
ROLES = {
    "date": lambda h: "date" in h,
    "month": lambda h: h.startswith("month hitting"),
    "vendor": lambda h: h == "vendor",
    "amount": lambda h: "amount" in h,
    "card": lambda h: h.startswith("payment method"),
    "owner": lambda h: h.startswith("subscription/account owner"),
    "department": lambda h: h.startswith("department serving"),
    "memo": lambda h: h.startswith("memo"),
}


class SheetError(ValueError):
    pass


def key(name):
    """How a vendor or person is compared: case and spacing ignored."""
    return " ".join(str(name or "").split()).lower()


# --- reading the .xlsx ------------------------------------------------------------

def _col(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _letters(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _text(v):
    """A cell as it reads: 4417.0 -> "4417"."""
    if v is None:
        return ""
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    return str(v)


def _date_styles(z):
    try:
        root = ET.fromstring(z.read("xl/styles.xml"))
    except KeyError:
        return set()
    custom = {}
    for nf in root.iterfind("m:numFmts/m:numFmt", NS):
        code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", nf.get("formatCode", "")).lower()
        custom[int(nf.get("numFmtId"))] = bool(re.search(r"[dy]", code))
    builtin = set(range(14, 23)) | set(range(27, 37)) | set(range(50, 59))
    return {i for i, xf in enumerate(root.iterfind("m:cellXfs/m:xf", NS))
            if int(xf.get("numFmtId", "0")) in builtin or custom.get(int(xf.get("numFmtId", "0")))}


def read_xlsx(path):
    """-> [{"name": tab name, "rows": [{column index: value}]}], values being
    str, float or date (formulas give their last calculated value)."""
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError):
        raise SheetError("isn't an .xlsx file (in Google Sheets: File → Download → "
                         "Microsoft Excel)") from None
    with z:
        try:
            wb = ET.fromstring(z.read("xl/workbook.xml"))
            rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        except (KeyError, ET.ParseError):
            raise SheetError("isn't a spreadsheet .xlsx file") from None
        pr = wb.find("m:workbookPr", NS)
        epoch = date(1904, 1, 1) if pr is not None and pr.get("date1904") in ("1", "true") else date(1899, 12, 30)
        targets = {r.get("Id"): r.get("Target") for r in rels.iter(PKG)}
        try:
            sst = ET.fromstring(z.read("xl/sharedStrings.xml"))
            strings = []
            for si in sst.iterfind("m:si", NS):
                parts = [t.text or "" for t in si.iterfind("m:t", NS)]
                parts += [t.text or "" for t in si.iterfind("m:r/m:t", NS)]
                strings.append("".join(parts))
        except KeyError:
            strings = []
        dates = _date_styles(z)
        tabs = []
        for sheet in wb.iterfind("m:sheets/m:sheet", NS):
            target = targets.get(sheet.get(REL), "")
            target = target.lstrip("/") if target.startswith("/") else "xl/" + target
            tabs.append({"name": sheet.get("name") or "",
                         "rows": _read_sheet(z.read(target), strings, dates, epoch)})
    return tabs


def _read_sheet(data, strings, date_styles, epoch):
    rows = {}
    for row in ET.fromstring(data).iterfind("m:sheetData/m:row", NS):
        for c in row.iterfind("m:c", NS):
            m = re.match(r"^([A-Z]+)(\d+)$", c.get("r", ""))
            if not m:
                continue
            t, v = c.get("t", "n"), c.find("m:v", NS)
            raw = v.text if v is not None and v.text is not None else ""
            if t == "s":
                value = strings[int(raw)] if raw else ""
            elif t == "inlineStr":
                value = "".join(x.text or "" for x in c.iter("{%s}t" % NS["m"]))
            elif t in ("str", "d"):
                value = raw
            elif t in ("b", "e") or raw == "":
                continue
            else:
                try:
                    num = float(raw)
                except ValueError:
                    continue
                value = (epoch + timedelta(days=int(num))) if int(c.get("s", "0")) in date_styles else num
            if isinstance(value, str):
                value = value.strip()
                if not value:
                    continue
            rows.setdefault(int(m.group(2)), {})[_col(m.group(1))] = value
    last = max(rows, default=0)
    return [rows.get(i, {}) for i in range(1, last + 1)]


# --- values ---------------------------------------------------------------------

def as_card(v):
    """4417.0, "4417", "Brex card ending 4417" -> "4417"."""
    if isinstance(v, float) and v == int(v) and 0 <= v <= 9999:
        return f"{int(v):04d}"
    if isinstance(v, str):
        m = re.search(r"(\d{4})\D*$", v)
        return m.group(1) if m else None
    return None


def as_date(v):
    """A date cell, or a date typed as text ("8/14/2026", "2026-08-14",
    "Aug 14, 2026", "14 Sept 2026") -> date; anything else -> None."""
    if isinstance(v, date):
        return v
    if not isinstance(v, str):
        return None
    s = re.sub(r"[,\s]+", " ", v.strip())
    s = re.sub(r"(?i)\bsept\b", "Sep", s)
    if re.match(r"\d{4}-\d{2}-\d{2}", s):
        s = s[:10]
    for f in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d", "%b %d %Y", "%B %d %Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            pass
    return None


def as_month(v):
    """A date, 1-12, "SEP", "September", "Sept 2026" -> 9; anything else -> None."""
    if isinstance(v, date):
        return v.month
    if isinstance(v, float) and v == int(v) and 1 <= v <= 12:
        return int(v)
    if isinstance(v, str):
        word = re.match(r"[a-z]+", v.strip().lower())
        return MONTHS.get(word.group()) if word else None
    return None


CHECKS = {
    "date": lambda v: as_date(v) is not None,
    "month": lambda v: as_month(v) is not None,
    "amount": lambda v: isinstance(v, float),
    "card": lambda v: as_card(v) is not None,
    # Only for finding a memo column by its contents (no memo header, or one
    # over the wrong column): the memo formula writes "Paid by".
    "memo": lambda v: isinstance(v, str) and "paid by" in v.lower(),
}
# Words: what a memo column headed as one must hold. Any wording counts.
WORDS = lambda v: isinstance(v, str) and bool(re.search(r"[A-Za-z]", v))
# A name or a department: words, not a number or a card.
TEXT = lambda v: isinstance(v, str) and bool(re.search(r"[A-Za-z]", v)) and as_card(v) is None


def _header_row(rows):
    for i, row in enumerate(rows[:10]):
        if any(isinstance(v, str) and key(v) == "vendor" for v in row.values()):
            return i
    return None


def _columns(rows, h, checks):
    header = {c: key(v) for c, v in rows[h].items() if isinstance(v, str)}
    data = rows[h + 1:]
    found = {}
    for role, match in ROLES.items():
        for c, title in sorted(header.items()):
            if match(title) and role not in found and c not in found.values():
                found[role] = c

    def share(c, test):
        vals = [r[c] for r in data if c in r]
        return sum(1 for v in vals if test(v)) / len(vals) if vals else 0

    def in_one_month(c):
        """The share of a column's dates in its most common month."""
        ds = [d for d in (as_date(r.get(c)) for r in data) if d]
        return Counter((d.year, d.month) for d in ds).most_common(1)[0][1] / len(ds) if ds else 0

    def headed(c, role):
        """2: headed as this role; 1: no header; 0: headed as something else."""
        return 2 if header.get(c) and ROLES[role](header[c]) else 0 if header.get(c) else 1

    def fits(role, c):
        # "Memo to paste in QB" holding words is the memo, however they're
        # worded: not every memo says "Paid by".
        return share(c, CHECKS[role]) >= 0.5 or (role == "memo" and share(c, WORDS) >= 0.5)

    ncols = 1 + max((max(r) for r in data if r), default=0)
    # The vendor's column, and every column whose contents fit its own header,
    # stay put: another role's search by contents can't take them (a memo
    # ending in a year, "Trade show 2026", reads like a card number).
    locked = {found["vendor"]} if "vendor" in found else set()
    locked |= {found[r] for r in checks if r in found and r != "date" and fits(r, found[r])}
    for role in checks:
        test = CHECKS[role]
        if role == "date":
            # A tab can have more than one column of dates (when the subscription
            # was last confirmed, say), and its rows aren't in date order. The
            # charge dates are the column headed "Post Date", as on accounting's
            # list, if it holds dates. Failing that (no header, or a header over
            # the wrong column), the column whose dates sit in one month, then
            # the one headed as a date (or not headed at all), then the leftmost.
            options = [c for c in range(ncols) if c not in locked and share(c, test) >= 0.5]
            best = max(options, key=lambda c: (header.get(c) == "post date", round(in_one_month(c), 1),
                                               headed(c, role), -c), default=None)
            if best is None:
                found.pop(role, None)
                continue
        elif role in found and fits(role, found[role]):
            continue
        else:
            best = max((c for c in range(ncols) if c not in locked), key=lambda c: share(c, test), default=None)
            if best is None or share(best, test) < 0.5:
                found.pop(role, None)
                continue
        # The contents are under another role's header: the two headers are
        # swapped (a real tab has the cards under the owner's header and the
        # names under Payment Method), so that role gets this one's column.
        holder = next((r for r, c in found.items() if c == best and r != role), None)
        old = found.get(role)
        found[role] = best
        locked.add(best)
        if holder:
            if old is not None:
                found[holder] = old
            else:
                del found[holder]
    # The people and departments are words: a column of numbers under their
    # header isn't them (it reads as blank on every row otherwise).
    for role in ("owner", "department"):
        if role in found and share(found[role], TEXT) < 0.5:
            del found[role]
    return found


# --- the list ------------------------------------------------------------------

class SubscriptionList:
    """Every month tab's charges, and the yearly tab's subscriptions."""

    def __init__(self, months, yearly):
        self.months = months        # [{"tab": name, "rows": [row, ...]}]
        self.yearly = yearly        # [row, ...]

    @classmethod
    def read(cls, path):
        months, yearly = [], []
        for tab in read_xlsx(path):
            rows = tab["rows"]
            h = _header_row(rows)
            if h is None:
                continue
            titles = {key(v) for v in rows[h].values() if isinstance(v, str)}
            is_yearly = any(t.startswith("month hitting") for t in titles)
            cols = _columns(rows, h, ("month", "amount", "card", "memo") if is_yearly
                            else ("date", "amount", "card", "memo"))
            if "vendor" not in cols or (not is_yearly and "date" not in cols):
                continue
            get = lambda r, role: r.get(cols[role]) if role in cols else None
            text = lambda r, role: get(r, role) if isinstance(get(r, role), str) else ""
            # Each column as the review names it: by its header, or, where it was
            # found by its contents (a blank or wrong header), by its letter.
            labels = {}
            for role, c in cols.items():
                head = rows[h].get(c) if isinstance(rows[h].get(c), str) else None
                if head and ROLES[role](key(head)):
                    labels[role] = head
                else:
                    labels[role] = f"column {_letters(c)}" + (f" (headed '{head}')" if head else "")
            found = []
            for i, r in enumerate(rows[h + 1:], start=h + 2):
                vendor = text(r, "vendor")
                amount = get(r, "amount") if isinstance(get(r, "amount"), float) else None
                when = as_date(get(r, "date"))
                month = as_month(get(r, "month")) if is_yearly else None
                if not vendor or (not is_yearly and when is None) or (is_yearly and month is None and amount is None):
                    continue                   # section titles, totals, notes
                found.append({"kind": "yearly" if is_yearly else "monthly", "tab": tab["name"], "row": i,
                              "vendor": vendor, "key": key(vendor), "date": when, "month": month,
                              "amount": amount, "card": as_card(get(r, "card")),
                              "card_text": _text(get(r, "card")),
                              "owner": text(r, "owner"), "department": text(r, "department"),
                              "memo": text(r, "memo"), "columns": labels})
            if not found:
                continue
            if is_yearly:
                yearly.extend(found)
            else:
                months.append({"tab": tab["name"], "rows": found})
        if not months and not yearly:
            raise SheetError("has no month tab with Vendor and date columns, and no yearly tab")
        return cls(months, yearly)

    def tabs(self):
        """Each month tab, the month most of its charges are in, and how many: no rows."""
        out = []
        for tab in self.months:
            months = Counter(f"{r['date']:%Y-%m}" for r in tab["rows"])
            month, n = months.most_common(1)[0]
            out.append({"tab": tab["tab"], "month": month, "charges": n})
        return out

    def for_month(self, month):
        """What coding `month` ('2026-09') is matched against: the yearly tab, and
        last month's tab: the tab whose charges are mostly in the month before.
        If there's no such tab, the most recent tab from up to LOOKBACK months
        before, judged the same way. A tab mostly in this month or later is never
        used: that's the month being coded."""
        y, m = map(int, month.split("-"))
        index = lambda ym: int(ym[:4]) * 12 + int(ym[5:7]) - 1
        best = None
        for tab, info in zip(self.months, self.tabs()):
            back = index(month) - index(info["month"])
            if 1 <= back <= LOOKBACK and (best is None or (back, -info["charges"]) < (best[0], -best[1]["charges"])):
                best = (back, info, tab)
        prev = f"{y - (m == 1):04d}-{(m - 2) % 12 + 1:02d}"
        if best is None:
            return Reference([], self.yearly, None, prev, m, 0, self.tabs())
        back, info, tab = best
        # Every row is read by its own date, whatever its place on the tab: it
        # remembers how many months before the coded month that date is, for the
        # date check (so a row dated in July on the August tab still expects the
        # same day this month). A row dated in the coded month or later isn't
        # last month's charge: it's left out, and counted for a warning.
        rows, later = [], 0
        for r in tab["rows"]:
            row_back = index(month) - index(f"{r['date']:%Y-%m}")
            if row_back >= 1:
                rows.append(dict(r, months_back=row_back))
            else:
                later += 1
        return Reference(rows, self.yearly, tab["tab"], info["month"], m, back, self.tabs(), later)


class Reference:
    def __init__(self, last_month, yearly, tab, month, this_month, months_back, tabs, dated_later=0):
        self.last_month = last_month   # the rows of the month tab used
        self.yearly = yearly           # the yearly tab's rows
        self.tab = tab                 # that tab's name, or None
        self.month = month             # its month, '2026-08' (or last month, if none)
        self.this_month = this_month   # the month being coded, 1-12
        self.months_back = months_back # 1 for last month; more if it fell back; 0 if none
        self.month_tabs = tabs         # every month tab found: name, month, charges
        self.dated_later = dated_later # its rows dated in the coded month or later: left out

    def rows(self):
        return self.last_month + self.yearly

    def summary(self):
        return {"last_month": self.month, "last_month_tab": self.tab,
                "last_month_charges": len(self.last_month), "months_back": self.months_back,
                "yearly_subscriptions": len(self.yearly),
                "yearly_due_this_month": sum(1 for r in self.yearly if r["month"] == self.this_month),
                "month_tabs": self.month_tabs}
