"""Describe the shape of accounting's subscription spreadsheet (the OT Vendor
Subscription List) without revealing its contents.

Run this yourself, in your own terminal, on a file in private/:

    python3 tools/profile_subscription_list.py private/<the list>.xlsx
    python3 tools/profile_subscription_list.py private/<the list>.csv

The .xlsx is better if you have it: it shows every tab, which columns are
formulas (and the formulas' structure), and which cells are dates. A CSV holds
one tab, and only the formulas' results.

Don't run it through Claude or with Claude Code's `!` prefix: anything that
reaches the conversation goes to the cloud. Read the output first, then share
only what you're comfortable with. The one thing it prints that you should look
at is the header row: check that it really is column titles, not a row of data.

What it prints, for each tab:
  - its size, and a sketch of the first rows by kind of cell (T text, N number,
    D date, F formula, . empty), so the header row and any title rows show up;
  - the header row, with digits masked;
  - for every column: how often it is filled, what kind of values it holds,
    and their *pattern* (2026-09-14 -> 9999-99-99, 1,234.56 -> N,N.DD; text as
    "UPPER with digits, 1-3 words"), how many are distinct, and counts for a
    few checks (cells exactly "OT", cells containing "Paid by");
  - formulas with cell references kept and every number and piece of text in
    them masked, except the memo formula's own words (" Paid by ", ", Serving ");
  - a guess at what each column is (amounts, dates, the memo, descriptors).

What it never prints: any value from a data row (vendor, descriptor, amount,
date, department, name, memo) or a tab name that isn't a month or a generic
word. Standard library only; no network.
"""
import csv
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
R_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"

MONTHS = {m.lower() for m in (
    "January February March April May June July August September October November December "
    "Jan Feb Mar Apr Jun Jul Aug Sep Sept Oct Nov Dec").split()}
GENERIC = {"sheet", "list", "subscription", "subscriptions", "vendor", "vendors", "summary",
           "archive", "old", "cancelled", "canceled", "active", "inactive", "template", "master",
           "data", "notes", "total", "totals", "current", "new", "monthly", "annual", "yearly",
           "ot", "copy", "of", "and", "the", "to", "month", "months", "year", "history", "charges",
           "memo", "memos", "lookup", "settings", "pivot", "report", "fy", "q", "draft"}
# Text in the memo formula itself. Anything else inside a formula's quotes is masked.
SAFE_LITERALS = {" Paid by ", ", Serving ", " ", "", "OT", ", ", "-", "/", " - "}

DATE_RE = re.compile(r"^\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}([ T]\d{1,2}:\d{2}(:\d{2})?)?$")
NUM_RE = re.compile(r"^\(?\s*[-+]?\s*[$£€]?\s*[-+]?(\d{1,3}(,\d{3})+|\d+)?(\.\d+)?\s*\)?$")
CELL_RE = re.compile(r"^([A-Z]+)(\d+)$")


# --- reading -------------------------------------------------------------------

class Cell:
    __slots__ = ("kind", "text", "formula", "typed")

    def __init__(self, kind, text, formula=None, typed=False):
        self.kind = kind          # text, number, date, bool, error
        self.text = text          # the value as a string, for checks; never printed
        self.formula = formula    # the formula's masked structure, or None
        self.typed = typed        # True for a CSV: the text is as typed, with its formatting


def kind_of_string(s):
    s = s.strip()
    if not s:
        return None
    if DATE_RE.match(s):
        return "date"
    if NUM_RE.match(s) and re.search(r"\d", s):
        return "number"
    return "text"


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        rows = []
        for raw in csv.reader(f):
            row = {}
            for i, v in enumerate(raw):
                k = kind_of_string(v)
                if k:
                    row[i] = Cell(k, v.strip(), typed=True)
            rows.append(row)
    return [{"name": None, "state": "visible", "rows": rows}]


def col_index(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def col_letters(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _date_styles(z):
    """Indexes of cell styles that display a date or time."""
    try:
        root = ET.fromstring(z.read("xl/styles.xml"))
    except KeyError:
        return set()
    custom = {}
    for nf in root.iterfind("m:numFmts/m:numFmt", NS):
        code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", nf.get("formatCode", "")).lower()
        custom[int(nf.get("numFmtId"))] = bool(re.search(r"[dy]|h.*:|:.*s", code))
    builtin = set(range(14, 23)) | set(range(27, 37)) | {45, 46, 47} | set(range(50, 59))
    dates = set()
    for i, xf in enumerate(root.iterfind("m:cellXfs/m:xf", NS)):
        fid = int(xf.get("numFmtId", "0"))
        if fid in builtin or custom.get(fid):
            dates.add(i)
    return dates


def _shared_strings(z):
    try:
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    out = []
    for si in root.iterfind("m:si", NS):
        parts = [t.text or "" for t in si.iterfind("m:t", NS)]
        parts += [t.text or "" for t in si.iterfind("m:r/m:t", NS)]
        out.append("".join(parts))
    return out


def read_xlsx(path):
    with zipfile.ZipFile(path) as z:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        targets = {r.get("Id"): r.get("Target") for r in rels.iter(PKG + "Relationship")}
        strings = _shared_strings(z)
        date_styles = _date_styles(z)
        sheets = []
        for sh in wb.iterfind("m:sheets/m:sheet", NS):
            target = targets[sh.get(R_ID)]
            target = target.lstrip("/") if target.startswith("/") else "xl/" + target
            sheets.append({"name": sh.get("name"), "state": sh.get("state", "visible"),
                           "rows": _read_sheet(z.read(target), strings, date_styles)})
    return sheets


def _read_sheet(data, strings, date_styles):
    root = ET.fromstring(data)
    rows, shared = {}, {}
    for row in root.iterfind("m:sheetData/m:row", NS):
        for c in row.iterfind("m:c", NS):
            m = CELL_RE.match(c.get("r", ""))
            if not m:
                continue
            r, col = int(m.group(2)), col_index(m.group(1))
            t, v, f = c.get("t", "n"), c.find("m:v", NS), c.find("m:f", NS)
            value = v.text if v is not None and v.text is not None else ""
            if t == "s" and value:
                value = strings[int(value)]
            elif t == "inlineStr":
                value = "".join(x.text or "" for x in c.iter("{%s}t" % NS["m"]))
            formula = None
            if f is not None:
                text = f.text or ""
                if f.get("t") == "shared":
                    if text:
                        shared[f.get("si")] = (text, r)
                    elif f.get("si") in shared:
                        # Copied down from the first cell: same structure as it.
                        formula = mask_formula(*shared[f.get("si")])
                if formula is None and text:
                    formula = mask_formula(text, r)
            if t in ("s", "inlineStr", "str"):
                kind = "text" if value.strip() else None
            elif t == "b":
                kind = "bool"
            elif t == "e":
                kind = "error"
            elif t == "d":
                kind = "date"
            elif value:
                kind = "date" if int(c.get("s", "0")) in date_styles else "number"
            else:
                kind = None
            if kind or formula:
                rows.setdefault(r, {})[col] = Cell(kind or "empty", value.strip(), formula)
    last = max(rows, default=0)
    return [rows.get(i, {}) for i in range(1, last + 1)]


# --- masking -------------------------------------------------------------------

def mask_formula(text, row):
    """Keep the structure: function names and cell references (rows relative to
    the formula's own row). Mask every number and every piece of quoted text,
    except the memo formula's own words, and every tab or range name."""
    kept = []

    # Placeholders are private-use characters: no digits or letters, so the
    # masking below can't touch what they hold.
    def hold(s):
        kept.append(s)
        return chr(0xE000 + len(kept) - 1)

    def literal(m):
        s = m.group(1).replace('""', '"')
        return hold(f'"{s}"' if s in SAFE_LITERALS else f'"<text, {len(s)} chars>"')

    s = re.sub(r'"((?:[^"]|"")*)"', literal, text)
    # Error values (#REF!, #N/A) are kept as they are: they aren't tab names.
    s = re.sub(r"#(?:REF!|NAME\?|VALUE!|DIV/0!|N/A|NULL!|NUM!)", lambda m: hold(m.group()), s)
    s = re.sub(r"'(?:[^']|'')+'!|\b[A-Za-z_][\w.]*!", lambda m: hold("<tab>!"), s)

    def ref(m):
        col_abs, col, row_abs, r = m.groups()
        r = int(r)
        if row_abs:
            rr = f"${r}"
        elif r == row:
            rr = "{r}"
        else:
            rr = "{r%+d}" % (r - row)
        return hold(f"{col_abs}{col}{rr}")

    s = re.sub(r"(?<![\w.])(\$?)([A-Z]{1,3})(\$?)(\d+)(?![\w(])", ref, s)
    s = re.sub(r"(?<![\w.])\d+(\.\d+)?(?![\w])", "N", s)
    # Anything left that is a bare word and not a function call is a named range.
    s = re.sub(r"\b(?!TRUE\b|FALSE\b|N\b)[A-Za-z_][\w.]*\b(?!\s*\()", "<name>", s)
    s = re.sub("[\ue000-\uf8ff]", lambda m: kept[ord(m.group()) - 0xE000], s)
    return "=" + s


def digits_masked(s):
    return re.sub(r"\d", "9", s)


def tab_label(name):
    if name is None:
        return "(CSV: one tab)"
    words = [w for w in re.split(r"[^A-Za-z0-9]+", name) if w]
    if words and all(w.isdigit() or w.lower() in MONTHS | GENERIC for w in words):
        return repr(digits_masked(name))
    return f"(name hidden: {len(name)} characters)"


def header_label(s):
    s = digits_masked(s)
    return s if len(s) <= 40 else s[:37] + "..."


def number_shape(cell):
    v = cell.text
    if cell.typed:
        # As typed in a CSV: keep sign, currency and separators, hide size.
        v = re.sub(r"(?<=\.)\d+", lambda m: "D" * len(m.group()), v)
        return re.sub(r"\d+", "N", v)
    try:
        f = float(v)
    except ValueError:
        return "N"
    sign = "-" if f < 0 else ""
    if f == int(f):
        return sign + ("9999 (4 digits)" if 1000 <= abs(f) <= 9999 else "N")
    decimals = len(repr(abs(f)).split(".")[1]) if "." in repr(abs(f)) else 0
    return sign + ("N." + "D" * decimals if decimals <= 4 else "N.(more than 4 decimals)")


def text_shape(s):
    letters = re.sub(r"[^A-Za-z]", "", s)
    if not letters:
        case = "no letters"
    elif letters.isupper():
        case = "UPPER"
    elif letters.islower():
        case = "lower"
    else:
        case = "Mixed"
    return case + (" with digits" if re.search(r"\d", s) else "")


def top(counter, n=4):
    return ", ".join(f"{k} x{c}" for k, c in counter.most_common(n)) or "-"


# --- profiling -----------------------------------------------------------------

def guess_header(rows):
    """(row index, confirmed). The candidate is the first row with 2+ cells, all
    plain text that doesn't read as a number or date. It is only *confirmed*,
    and so printed, when the rows below look different: 2+ rows of data, a
    column where the candidate has text and the data is mostly numbers, dates
    or formulas, and no candidate value repeated in its column below. A tab
    with no header would otherwise print its first row of data."""
    for i, row in enumerate(rows[:30]):
        cells = [c for c in row.values() if c.kind != "empty" or c.formula]
        if len(cells) < 2 or not all(c.kind == "text" and not c.formula
                                     and kind_of_string(c.text) == "text" for c in cells):
            continue
        below = [r for r in rows[i + 1:i + 51] if r]
        differs = False
        for col, cell in row.items():
            under = [r[col] for r in below if col in r]
            if any(u.text == cell.text for u in under):
                return i, False
            if under and sum(u.kind != "text" or bool(u.formula) for u in under) > len(under) / 2:
                differs = True
        return i, len(below) >= 2 and differs
    return None, False


def sketch(rows, n=8, width=30):
    lines = []
    ncols = min(width, 1 + max((max(r) for r in rows if r), default=-1))
    for i, row in enumerate(rows[:n]):
        marks = ""
        for c in range(ncols):
            cell = row.get(c)
            if cell is None:
                marks += "."
            elif cell.formula:
                marks += "F"
            else:
                marks += {"text": "T", "number": "N", "date": "D", "bool": "B",
                          "error": "E"}.get(cell.kind, ".")
        lines.append(f"  row {i + 1:>3}: {marks}")
    return lines


def profile_column(cells, n_rows):
    filled = [c for c in cells if c.kind != "empty" or c.formula]
    out = {"filled": len(filled), "kinds": Counter(c.kind for c in filled)}
    values = [c.text for c in filled if c.text]
    out["distinct"] = len(set(values))
    out["max_repeat"] = max(Counter(values).values(), default=0)
    out["formulas"] = Counter(c.formula for c in filled if c.formula)
    out["numbers"] = Counter(number_shape(c) for c in filled if c.kind == "number")
    out["dates"] = Counter(digits_masked(c.text) if c.typed else "Excel date"
                           for c in filled if c.kind == "date")
    texts = [c.text for c in filled if c.kind == "text"]
    out["texts"] = Counter(text_shape(t) for t in texts)
    words = [len(t.split()) for t in texts]
    out["words"] = (min(words), max(words)) if words else None
    out["checks"] = {
        'exactly "OT"': sum(t == "OT" for t in texts),
        'contains "Paid by"': sum("Paid by" in t for t in texts),
        'contains ", Serving"': sum(", Serving" in t for t in texts),
        "looks like an email": sum(bool(re.search(r"\S@\S+\.\w", t)) for t in texts),
        "looks like a link": sum(t.lower().startswith(("http:", "https:", "www.")) for t in texts),
    }
    return out


def guess_role(p):
    n = p["filled"]
    if not n:
        return "empty"
    k = p["kinds"]
    hints = []
    if p["checks"]['contains "Paid by"'] >= n / 2:
        hints.append("the subscription memo")
    if p["checks"]['exactly "OT"'] == n:
        hints.append('always "OT"')
    if k["date"] >= n / 2:
        hints.append("dates")
    if k["number"] >= n / 2:
        four = sum(c for s, c in p["numbers"].items() if "4 digits" in s)
        two_dp = sum(c for s, c in p["numbers"].items() if s.endswith((".DD", ".D", "N")))
        hints.append("4-digit numbers (card last 4?)" if four >= n / 2
                     else "amounts" if two_dp >= n / 2 else "numbers")
    if k["text"] >= n / 2 and not hints:
        upper = sum(c for s, c in p["texts"].items() if s.startswith("UPPER"))
        hints.append("uppercase text (statement descriptors?)" if upper >= n / 2 else "text")
    if p["formulas"] and sum(p["formulas"].values()) >= n / 2:
        hints.append("a formula")
    if n > 1 and p["distinct"] == n:
        hints.append("unique on every row")
    return ", ".join(hints) or "mixed"


def profile_tab(index, tab):
    rows = tab["rows"]
    state = "" if tab["state"] == "visible" else f" ({tab['state']})"
    print(f"\n=== tab {index}: {tab_label(tab['name'])}{state}")
    if not any(rows):
        print("  empty")
        return
    ncols = 1 + max(max(r) for r in rows if r)
    print(f"  {len(rows)} rows, {ncols} columns (up to column {col_letters(ncols - 1)})")
    print("  first rows (T text, N number, D date, F formula, B true/false, E error, . empty):")
    print("\n".join(sketch(rows)))

    h, confirmed = guess_header(rows)
    header = {}
    if h is None:
        print("  header row: none found (no row of 2+ text cells in the first 30)")
        data = rows
    elif not confirmed:
        print(f"  header row: maybe row {h + 1}, but it can't be told apart from data, so it isn't "
              f"printed; columns are shown by letter")
        data = rows[h + 1:]
    else:
        header = {c: header_label(cell.text) for c, cell in rows[h].items()}
        print(f"  header row: row {h + 1}  <- check this is column titles before sharing")
        data = rows[h + 1:]
    blank = sum(1 for r in data if not r)
    lone = sum(1 for r in data if len(r) == 1)
    sums = sum(1 for r in data if any(c.formula and "SUM(" in c.formula.upper() for c in r.values()))
    print(f"  {len(data)} {'rows below it' if h is not None else 'rows'}: {blank} blank, {lone} with only one cell filled "
          f"(section titles?), {sums} with a SUM formula (totals?)")

    print("\n  -- columns")
    n = max(len(data), 1)
    for c in range(min(ncols, 60)):
        cells = [r[c] for r in data if c in r]
        p = profile_column(cells, n)
        if not p["filled"] and c not in header:
            continue
        title = header.get(c, "(no header)")
        print(f"\n  {col_letters(c)}  {title!r}")
        print(f"     filled {p['filled']}/{len(data)} ({p['filled'] / n:.0%}); "
              f"{p['distinct']} distinct, most repeated x{p['max_repeat']}")
        print(f"     kinds: {top(p['kinds'], 6)}")
        print(f"     looks like: {guess_role(p)}")
        if p["numbers"]:
            print(f"     numbers: {top(p['numbers'])}")
        if p["dates"]:
            print(f"     dates: {top(p['dates'])}")
        if p["texts"]:
            lo, hi = p["words"]
            print(f"     text: {top(p['texts'])}; {lo}-{hi} words")
        checks = {k: v for k, v in p["checks"].items() if v}
        if checks:
            print("     checks: " + ", ".join(f"{k} x{v}" for k, v in checks.items()))
        for structure, count in p["formulas"].most_common(3):
            print(f"     formula x{count}: {structure}")
        if len(p["formulas"]) > 3:
            print(f"     ...and {len(p['formulas']) - 3} other formula shapes")
    if ncols > 60:
        print(f"\n  ({ncols - 60} more columns not shown)")


def main(path):
    path = Path(path)
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        tabs = read_xlsx(path)
    elif path.suffix.lower() in (".csv", ".txt"):
        tabs = read_csv(path)
    else:
        sys.exit("give it the list as .xlsx or .csv (an .xls or Google Sheet: save it as .xlsx first)")
    print(f"file: {path.suffix} file, {len(tabs)} tab(s)")
    for i, tab in enumerate(tabs, 1):
        profile_tab(i, tab)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 tools/profile_subscription_list.py private/<the list>.xlsx")
    main(sys.argv[1])
