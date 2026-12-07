"""Write subscription-list.xlsx: an INVENTED OT Vendor Subscription List in the
real spreadsheet's layout, built from the baseline months. Standard library only;
the output is byte-for-byte the same every run.

    python3 sample-data/subscription-list/make_subscription_list.py

Tabs, newest first, as in the real file:
  Sept 26       September's charges, with the names under Payment Method and the
                cards under the owner's header (a real tab has this): the month
                being coded, never used
  Lookup List   one row per vendor (not read by the Cogs)
  Aug 26        August's subscription charges: last month, when coding September.
                Not in date order (by vendor, as on the real list), with a second
                date column (Last confirmation) and one date typed as text
  Annual Subs   the yearly subscriptions, with "Month hitting the account"
  Notes         no header row: skipped
  Aug 25        a year earlier, in the older layout: a section title and a
                totals row

See README.md for what each row is there to test.
"""
import csv
import zipfile
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
BASELINE = HERE.parent / "baseline"
EPOCH = date(1899, 12, 30)

# Accounting's Department Serving where it isn't Brex's Department.
SERVING = {("Amazon Web Services", 405.13): "Research", "OpenAI": "Research", "Anthropic": "Research",
           "Figma": "Design"}
ENTITY = {"Figma": "QLLC"}
CATEGORY = {"Canva": "Brand refresh"}
LEFT_OFF = {"Render", "Grafana Labs"}        # subscriptions accounting hasn't listed


class Book:
    def __init__(self):
        self.strings, self.sheets = [], []

    def s(self, v):
        if v not in self.strings:
            self.strings.append(v)
        return self.strings.index(v)

    def cell(self, ref, v, style=None, formula=None):
        if v is None or v == "":
            return ""
        st = f' s="{style}"' if style else ""
        if formula:
            return f'<c r="{ref}" t="str"{st}><f>{escape(formula)}</f><v>{escape(str(v))}</v></c>'
        if isinstance(v, date):
            return f'<c r="{ref}" s="1"><v>{(v - EPOCH).days}</v></c>'
        if isinstance(v, (int, float)):
            return f'<c r="{ref}"{st}><v>{v}</v></c>'
        return f'<c r="{ref}" t="s"{st}><v>{self.s(v)}</v></c>'

    def sheet(self, name, rows, hidden=False):
        """rows: [(row number, {column letter: value or (value, formula)})]."""
        xml = []
        for r, cells in rows:
            parts = []
            for col in sorted(cells, key=lambda c: (len(c), c)):
                v = cells[col]
                v, f = v if isinstance(v, tuple) else (v, None)
                parts.append(self.cell(f"{col}{r}", v, formula=f))
            xml.append(f'<row r="{r}">{"".join(parts)}</row>')
        self.sheets.append((name, hidden, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                            f'<sheetData>{"".join(xml)}</sheetData></worksheet>'))

    def save(self, path):
        def w(z, name, data):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
        with zipfile.ZipFile(path, "w") as z:
            w(z, "[Content_Types].xml",
              '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="xml" ContentType="application/xml"/>'
              '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
              + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                        for i in range(1, len(self.sheets) + 1))
              + '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
              '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>')
            w(z, "_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
              '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
            w(z, "xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
              'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
              + "".join('<sheet name="%s" sheetId="%d"%s r:id="rId%d"/>' % (escape(n), i, ' state="hidden"' if h else "", i)
                        for i, (n, h, _) in enumerate(self.sheets, 1)) + '</sheets></workbook>')
            w(z, "xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
              + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                        for i in range(1, len(self.sheets) + 1)) + '</Relationships>')
            w(z, "xl/styles.xml", '<?xml version="1.0" encoding="UTF-8"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>')
            for i, (_, _, xml) in enumerate(self.sheets, 1):
                w(z, f"xl/worksheets/sheet{i}.xml", xml)
            w(z, "xl/sharedStrings.xml", '<?xml version="1.0" encoding="UTF-8"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              + "".join(f'<si><t xml:space="preserve">{escape(x)}</t></si>' for x in self.strings) + '</sst>')


def brex(month):
    return list(csv.DictReader((BASELINE / f"brex-transactions-2026-{month}.csv").open(encoding="utf-8-sig")))


def memo(vendor, dept, entity, cat):
    return " ".join(f"{vendor} Paid by OT, Serving {dept} {entity} {cat}".split())


def august_rows():
    """August's subscription charges as accounting recorded them, with the cases."""
    out = []
    for r in brex("08"):
        name, amount = r["Merchant Name"], float(r["Amount"])
        if r["Payment Status"] != "Cleared" or r["Brex Category"] != "Recurring software & SaaS" or name in LEFT_OFF:
            continue
        m, d, y = map(int, r["Posted Date"].split("/"))
        row = {"date": date(y, m, d), "vendor": name, "amount": amount, "card": r["Last 4"],
               "owner": r["User"], "dept": SERVING.get((name, amount), SERVING.get(name, r["Department"])),
               "entity": ENTITY.get(name, "OT"), "cat": CATEGORY.get(name, "")}
        if name == "Canva":       # recorded at 99.99: September's 119.99 is 20% up, on the usual date
            row["amount"] = 99.99
        if name == "Notion":      # recorded on Aug 20: September's posts on Sep 5, 15 days early, same amount
            row["date"] = date(2026, 8, 20)
        if name == "Miro":        # another card, person and department: no longer the same subscription
            row.update(card="9999", owner="Casey Morgan", dept="Finance")
        out.append(row)
    # On the list, never charged in September.
    out.append({"date": date(2026, 8, 20), "vendor": "Zapier", "amount": 29.99, "card": "4417",
                "owner": "Jordan Lee", "dept": "Operations", "entity": "OT", "cat": ""})
    # Charged at the very end of August, not in September: billed every 30 days,
    # its next charge lands in early October. Flagged, not just listed as missing.
    out.append({"date": date(2026, 8, 29), "vendor": "Typeform", "amount": 50.00, "card": "4417",
                "owner": "Jordan Lee", "dept": "Operations", "entity": "OT", "cat": ""})
    return out


HEAD = ["Post Date", "Vendor", "Monthly Amount", "Paid by Entity", "Payment Method",
        "Subscription/Account Owner (Person who uses it)", "Department Serving",
        "Owner (Person to ask about account needs)", "Entity Serving", "Category and/or Event",
        "Bill to Entity", "Memo to paste in QB", "", "Last confirmation that subscription is needed"]


def month_tab(rows, swap=False):
    # swap: the headers are in their usual places, but the data under Payment
    # Method and the owner's header is the other way round: names under Payment
    # Method, card numbers under the owner's header (a real tab has this).
    # Every row also has a "Last confirmation" date in column N, spread over the
    # past year: a second column of dates that isn't the charge date. A row may
    # carry "typed": its date as text instead of a date cell.
    out = [(1, {c: h for c, h in zip("ABCDEFGHIJKLMN", HEAD) if h})]
    for r, c in enumerate(rows, start=2):
        card = int(c["card"])
        confirmed = date(2025 + (r % 2), 1 + (r * 5) % 12, 1 + (r * 7) % 28)
        out.append((r, {"A": c.get("typed", c["date"]), "N": confirmed,
                        "B": c["vendor"], "C": c["amount"], "D": "OT",
                        "E": c["owner"] if swap else card, "F": card if swap else c["owner"],
                        "G": c["dept"], "I": c["entity"], "J": c["cat"], "K": c["entity"],
                        "L": (memo(c["vendor"], c["dept"], c["entity"], c["cat"]),
                              f'CONCATENATE(B{r}," Paid by ",D{r},", Serving ",G{r}," ", I{r}," ", J{r})')}))
    return out


YEARLY_HEAD = ["Vendor", "Month hitting the account", "Approx Yearly Amount", "Paid by Entity", "Payment Method",
               "Subscription/Account Owner (Person who uses it)", "Department Serving", "Entity Serving",
               "Employee Serving", "Cost covered under QLLC to OT RevShare?", "Bill to Entity", "Memo to paste in QB"]
YEARLY = [
    # vendor, month, yearly amount, card, owner, department, category
    ("Vistaprint", "SEP", 214.58, "Brex card 5561", "Priya Nair", "Marketing", "Business cards"),     # due, charged
    ("ExhibitGroup", "JUN", 2350.00, "Brex card 5561", "Priya Nair", "Events", "Trade show 2026"),  # amount, not month
    ("Adobe Stock", 9.0, 299.00, "Brex card 5561", "Priya Nair", "Marketing", ""),                 # due, not charged
    ("JetBrains", "March", 779.00, "Brex card 4417", "Jordan Lee", "Engineering", ""),              # not due
]


def yearly_tab():
    out = [(1, dict(zip("ABCDEFGHIJKL", YEARLY_HEAD)))]
    r = 3                                   # row 2 left blank, as in the real tab
    for vendor, month, amount, card, owner, dept, cat in YEARLY:
        out.append((r, {"A": vendor, "B": month, "C": amount, "D": "OT", "E": card, "F": owner, "G": dept,
                        "H": "OT", "J": "No", "K": "OT",
                        "L": (memo(vendor, dept, "OT", cat),
                              f'CONCATENATE(A{r}," Paid by ",D{r},", Serving ",G{r}," ", H{r}," ", I{r})')}))
        r += 1
    out.append((r + 1, {"A": "Total", "C": (sum(y[2] for y in YEARLY), f"SUM(C3:C{r - 1})")}))
    return out


def main():
    book = Book()
    sept = []
    for r in brex("09"):
        if r["Payment Status"] == "Cleared" and r["Brex Category"] == "Recurring software & SaaS":
            m, d, y = map(int, r["Posted Date"].split("/"))
            sept.append({"date": date(y, m, d), "vendor": r["Merchant Name"], "amount": float(r["Amount"]),
                         "card": r["Last 4"], "owner": r["User"], "dept": "Finance", "entity": "OT", "cat": ""})
    book.sheet("Sept 26", month_tab(sept, swap=True))

    aug = august_rows()
    lookup = [(1, {"B": "Vendor", "C": "Paid by Entity", "D": "Department Serving", "E": "Entity Serving",
                   "F": "Category and/or Event", "G": "Bill to Entity", "H": "Memo to paste in QB"})]
    for r, c in enumerate(aug, start=2):
        lookup.append((r, {"B": c["vendor"], "C": "OT", "D": c["dept"], "E": c["entity"], "F": c["cat"],
                           "G": c["entity"], "H": memo(c["vendor"], c["dept"], c["entity"], c["cat"])}))
    book.sheet("Lookup List", lookup)
    # The real tabs aren't in date order: August's rows are by vendor here, and
    # GitHub's date was typed as text.
    by_vendor = sorted(aug, key=lambda c: c["vendor"].lower())
    for c in by_vendor:
        if c["vendor"] == "GitHub":
            c["typed"] = f"{c['date'].month}/{c['date'].day}/{c['date'].year}"
    book.sheet("Aug 26", month_tab(by_vendor))
    book.sheet("Annual Subs", yearly_tab())
    book.sheet("Notes", [(1, {"A": "Remember to check the Figma seats"}), (3, {"B": "Ask about Loom"})])

    old = [(1, {"A": "Post Date", **{c: h for c, h in zip("BCDEFGHIJKL", HEAD[1:12])}}),
           (3, {"A": "Engineering cards"})]
    for i, c in enumerate(aug[:6]):
        old.append((4 + i, {"A": date(2025, 8, c["date"].day), "B": c["vendor"].upper(), "C": c["amount"],
                            "D": "OT", "E": int(c["card"]), "G": "Old Team", "I": "OT",
                            "L": memo(c["vendor"], "Old Team", "OT", "")}))
    old.append((11, {"B": "Total", "C": (sum(c["amount"] for c in aug[:6]), "SUM(C4:C9)")}))
    book.sheet("Aug 25", old)

    book.save(HERE / "subscription-list.xlsx")
    print(f"wrote {HERE / 'subscription-list.xlsx'}")


if __name__ == "__main__":
    main()
