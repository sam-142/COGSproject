"""The reader, the spreadsheet reader, the outputs, the context folder and the
command line. One section per concern; the case folders' READMEs in sample-data/
say what each file is for."""
import csv
import filecmp
import shutil
from pathlib import Path

from datetime import date

import pytest

from auto_coder import context, core, report
from auto_coder.subscription_list import SubscriptionList, as_card, as_month
from cog_transactions import load

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "evaluation" / "fixtures"
SAMPLE_DATA = ROOT.parents[1] / "sample-data"
MONTH = FIXTURES / "baseline" / "brex-transactions-2026-09.csv"
SHEET = FIXTURES / "subscription-list"


# --- malformed exports --------------------------------------------------------

def test_bad_rows_are_listed_with_a_reason_not_fatal():
    txs, bad, _ = load.load_csv(FIXTURES / "malformed" / "bad-rows.csv")
    assert [t["id"] for t in txs] == ["m_ok", "m_refund"]
    reasons = {b["row"]: b["reason"] for b in bad}
    assert reasons[4] == "empty required field(s): amount"
    assert "13/01/2026" in reasons[5]                          # day/month swapped
    assert "Settled" in reasons[6]                             # unknown Payment Status
    assert "twelve" in reasons[7]
    assert "2026-09-07" in reasons[9]                          # ISO, not MM/DD/YYYY


def test_money_formatted_amount_is_not_parsed_yet():
    _, bad, _ = load.load_csv(FIXTURES / "malformed" / "bad-rows.csv")
    assert any("$1,234.56" in b["reason"] for b in bad)


def test_missing_column_stops_the_run():
    with pytest.raises(load.ExportError, match="missing column"):
        load.load_csv(FIXTURES / "malformed" / "missing-column.csv")


def test_excel_style_file_with_bom_reads():
    txs, bad, _ = load.load_csv(FIXTURES / "malformed" / "excel-bom.csv")
    assert [t["id"] for t in txs] == ["m_bom"] and bad == []


def test_only_the_required_columns_is_enough():
    txs, bad, columns = load.load_csv(FIXTURES / "malformed" / "required-columns-only.csv")
    assert [t["id"] for t in txs] == ["m_min"] and bad == []
    assert columns["read"] == 10 and columns["ignored"] == 0
    assert "Receipt URL" in columns["optional_missing"]
    assert txs[0]["parsed"]["receipt_attached"] is None      # unknown, not "no receipt"


def test_brex_export_is_trimmed_to_the_columns_we_use():
    txs, _, columns = load.load_csv(MONTH)
    assert columns == {"file": MONTH.name, "read": 17, "ignored": 53, "optional_missing": []}
    assert txs[0]["parsed"]["transaction_date"].isoformat() == "2026-09-01"   # from 09/01/2026


def test_brexs_suggested_coding_isnt_read():
    # Brex Category and the Integration columns: accounting says they're often wrong.
    txs, _, _ = load.load_csv(MONTH)
    assert not {"brex_category", "brex_account", "brex_class", "brex_department", "brex_vendor"} & set(txs[0]["parsed"])


def test_declined_charge_is_never_coded():
    result = core.run(FIXTURES / "declined" / "export.csv", SHEET)
    tx = next(t for t in result["transactions"] if t["id"] == "dc_declined")
    assert tx["inferred"]["coding"]["status"] == "not-included"
    assert tx["inferred"]["match"]["reason"] == "declined charge"


def test_empty_export_runs_cleanly():
    result = core.run(FIXTURES / "malformed" / "header-only.csv", SHEET)
    assert result["transactions"] == [] and result["run"]["abstention_rate"] is None


# --- the statement runs to the 1st of next month --------------------------------

PERIOD = FIXTURES / "statement-period" / "export.csv"


def test_charges_dated_next_month_are_left_for_next_months_run(tmp_path):
    # Brex's export runs Sep 1 to Oct 1; the list's tabs end on the last day.
    result = core.run(PERIOD, SHEET)
    assert result["run"]["month"] == "2026-09"
    by = {t["id"]: t["inferred"] for t in result["transactions"]}
    for tx_id in ("tx_1001a", "tx_1001b"):                     # GitHub's October renewal; a one-off
        assert by[tx_id]["match"]["outcome"] == "next-month"
        assert by[tx_id]["coding"]["status"] == "next-month"
        assert "next month's run codes it" in by[tx_id]["match"]["reason"]
    # October's GitHub doesn't take September's row, or make September's a duplicate.
    assert by["tx_0901a"]["match"]["outcome"] == "matched"
    upload, review, *_ = report.write(result, tmp_path)
    assert not any(r["Transaction Date"].startswith("10/") for r in csv.DictReader(upload.open(encoding="utf-8")))
    outcomes = {r["transaction_id"]: r["outcome"] for r in csv.DictReader(review.open(encoding="utf-8"))}
    assert outcomes["tx_1001a"] == outcomes["tx_1001b"] == "next-month"


def test_the_rest_of_the_month_is_coded_as_without_them():
    with_next = core.run(PERIOD, SHEET)
    without = core.run(MONTH, SHEET)
    status = lambda r: {t["id"]: t["inferred"]["coding"]["status"] for t in r["transactions"]
                        if not t["id"].startswith("tx_10")}
    assert status(with_next) == status(without)
    assert with_next["run"]["counts"]["coding"]["next-month"] == 2


# --- the upload file -----------------------------------------------------------

def test_upload_file_has_exactly_accountings_columns(tmp_path):
    upload = report.write(core.run(MONTH, SHEET), tmp_path)[0]
    rows = list(csv.reader(upload.open(encoding="utf-8")))
    assert rows[0] == ["Transaction Date", "Amount", "Merchant", "Card Last 4", "User", "Memo",
                       "Department", "Receipt File Name"]
    first = dict(zip(rows[0], rows[1]))
    assert first == {"Transaction Date": "09/01/2026", "Amount": "252.00", "Merchant": "GitHub",
                     "Card Last 4": "4417", "User": "Jordan Lee",
                     "Memo": "GitHub Paid by OT, Serving Engineering OT",
                     "Department": "Engineering", "Receipt File Name": ""}


def test_upload_file_has_every_posted_charge_and_nothing_else(tmp_path):
    result = core.run(MONTH, SHEET)
    rows = list(csv.DictReader(report.write(result, tmp_path)[0].open(encoding="utf-8")))
    posted = [t for t in result["transactions"] if t["parsed"]["status"] == "posted"]
    assert len(rows) == len(posted) == 46                         # 5 pending charges left out
    assert sum(bool(r["Memo"]) for r in rows) == 34               # 30 matched, and 4 memos cardholders wrote in Brex


# --- dropped columns never reach an output ----------------------------------

# Values that only exist in columns the reader drops, including Brex's own
# suggestions. None may appear anywhere in what the Cog writes.
DROPPED = ["fake-spender.example", "receipts.fake-brex.example", "dashboard.fake-brex.example",
           "Fake Approver", "Fake Attendee", "Fake Team Budget", "Fake Card Policy",
           "Liabilities:2100", "15:30:00", "Expenses:6110 Software Subscriptions", "Recurring software & SaaS"]


def test_dropped_columns_never_reach_an_output(tmp_path):
    result = core.run(MONTH, SHEET)
    written = "".join(p.read_text() for p in report.write(result, tmp_path)) + report.summary(result)
    leaked = [v for v in DROPPED if v in written]
    assert not leaked, f"dropped columns leaked into the output: {leaked}"
    raw = MONTH.read_text()
    assert all(v in raw for v in DROPPED), "the fixture should contain every dropped value"


# --- reading the spreadsheet ------------------------------------------------------

def test_tabs_are_told_apart():
    sl = SubscriptionList.read(SHEET / "subscription-list.xlsx")
    assert [m["tab"] for m in sl.months] == ["Sept 26", "Aug 26", "Aug 25"]   # Lookup List, Notes skipped
    assert {r["vendor"] for r in sl.yearly} == {"Vistaprint", "ExhibitGroup", "Adobe Stock", "JetBrains"}


def test_last_month_is_found_by_its_dates_not_its_name():
    sl = SubscriptionList.read(SHEET / "subscription-list.xlsx")
    assert sl.for_month("2026-09").tab == "Aug 26"
    # Coding October, "Sept 26" is last month, and its cards are under the owner's
    # header and the names under Payment Method: each is found by its contents.
    oct = sl.for_month("2026-10")
    assert oct.tab == "Sept 26" and all(r["card"] and len(r["card"]) == 4 for r in oct.last_month)
    assert all(r["owner"] and not r["owner"][0].isdigit() for r in oct.last_month)    # not blank
    assert oct.last_month[0]["columns"]["card"] == \
        "column F (headed 'Subscription/Account Owner (Person who uses it)')"
    assert oct.last_month[0]["columns"]["owner"] == "column E (headed 'Payment Method')"


def test_a_column_of_numbers_under_the_owners_header_isnt_read_as_names(tmp_path):
    from auto_coder.subscription_list import _columns
    rows = [{0: "Post Date", 1: "Vendor", 2: "Amount", 3: "Payment Method", 4: "Subscription/Account Owner"}]
    rows += [{0: date(2026, 8, d), 1: "X", 2: 10.0, 3: 4417.0, 4: 1234.0} for d in range(1, 5)]
    cols = _columns(rows, 0, ("date", "amount", "card", "memo"))
    assert cols["card"] == 3 and "owner" not in cols       # "no owner column found", not blank


def test_yearly_months_and_cards_in_any_form():
    assert [as_month(v) for v in ("SEP", "September", "Sept 2026", 9.0, "March", "soon")] == [9, 9, 9, 9, 3, None]
    assert [as_card(v) for v in (4417.0, "4417", "Brex card ending 4417", "Amex")] == ["4417"] * 3 + [None]


def test_titles_totals_and_blank_rows_are_skipped():
    sl = SubscriptionList.read(SHEET / "subscription-list.xlsx")
    old = next(m for m in sl.months if m["tab"] == "Aug 25")
    assert len(old["rows"]) == 6 and all(r["vendor"] != "Total" for r in old["rows"])
    assert all(r["vendor"] != "Total" for r in sl.yearly)


def test_a_file_that_isnt_xlsx_is_explained(tmp_path):
    (tmp_path / "subscription-list.xlsx").write_text("Vendor,Amount\n")
    with pytest.raises(context.ContextError, match="subscription-list.xlsx isn't an .xlsx file"):
        context.load(tmp_path)


# --- comparing people -------------------------------------------------------------

@pytest.mark.parametrize("sheet, brex, matches", [
    ("Jordan Lee", "jordan  lee", True),
    ("Lee, Jordan", "Jordan Lee", True),
    ("Jordan", "Jordan Lee", True),                     # first name only
    ("jordan.lee@example.com", "Jordan Lee", True),     # an email
    ("Casey Morgan", "Morgan Chen", False),
    ("", "Jordan Lee", False),
])
def test_people_are_compared_as_words(sheet, brex, matches):
    from auto_coder.match import same
    assert same(sheet, brex) is matches


def test_department_isnt_compared():
    # Brex's Department is often inaccurate, per accounting: it plays no part in a match.
    result = core.run(MONTH, SHEET)
    aws = next(t for t in result["transactions"] if t["id"] == "tx_0901c")   # list: Research; Brex: Engineering
    assert set(aws["inferred"]["match"]["checks"]) == {"date", "amount", "card", "cardholder"}
    assert aws["inferred"]["match"]["status"] == "matched" and aws["inferred"]["match"]["mismatches"] == []


# --- settings and the context folder ------------------------------------------

def test_tolerances_can_be_changed(tmp_path):
    shutil.copy(SHEET / "subscription-list.xlsx", tmp_path)
    (tmp_path / "matching.yaml").write_text("amount_tolerance_percent: 25\n")
    result = core.run(MONTH, tmp_path)
    canva = next(t for t in result["transactions"] if t["id"] == "tx_0916b")    # +20%
    assert canva["inferred"]["match"]["status"] == "matched"


@pytest.mark.parametrize("make, message", [
    (lambda d: (d / "matching.yaml").write_text("x: 1\n") and d / "matching.yaml", "takes a folder, not a file"),
    (lambda d: d / "nope", "folder not found"),
    (lambda d: (d / "notes.txt").write_text("x") and d, "has none of"),
])
def test_wrong_context_is_an_error(make, message, tmp_path):
    with pytest.raises(context.ContextError, match=message):
        context.load(make(tmp_path))


@pytest.mark.parametrize("content, message", [
    ("amount_tolerance_percent: [unclosed\n", "isn't valid YAML"),
    ("- just\n- a list\n", "should be a set of `key: value` settings"),
    ("date_tolerance_days: soon\n", "must be a number"),
])
def test_broken_settings_are_explained(tmp_path, content, message):
    (tmp_path / "matching.yaml").write_text(content)
    with pytest.raises(context.ContextError, match=message):
        context.load(tmp_path)


# --- the command line --------------------------------------------------------

def test_the_command_line_writes_four_files(tmp_path, capsys):
    from auto_coder import cli
    cli.main(["code", str(MONTH), "--context", str(SHEET), "--out", str(tmp_path)])
    out = capsys.readouterr().out
    assert "month tab 'Aug 26' (2026-08, 32 charges)" in out
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "brex-transactions-2026-09.recurring-review.csv", "brex-transactions-2026-09.recurring.json",
        "brex-transactions-2026-09.subscriptions.csv", "brex-transactions-2026-09.upload.csv"]


# --- the copies match sample-data/ -------------------------------------------

@pytest.mark.skipif(not SAMPLE_DATA.exists(), reason="sample-data/ not alongside this Cog")
@pytest.mark.parametrize("path", sorted(p.relative_to(FIXTURES) for p in FIXTURES.rglob("*")
                                        if p.suffix in (".csv", ".yaml", ".xlsx")), ids=str)
def test_fixture_matches_sample_data(path):
    assert filecmp.cmp(FIXTURES / path, SAMPLE_DATA / path, shallow=False), \
        f"{path} differs from sample-data/{path}; change sample-data, then copy it here"


# --- the date column ----------------------------------------------------------------

def test_dates_are_read_from_the_date_column_whatever_the_row_order():
    # The August tab is in vendor order, not date order, with a second column of
    # dates (Last confirmation, spread over the past year) and GitHub's date typed
    # as text: every row still gets its own charge date from Post Date.
    sl = SubscriptionList.read(SHEET / "subscription-list.xlsx")
    aug = sl.for_month("2026-09")
    rows = aug.last_month
    assert [r["date"] for r in rows] != sorted(r["date"] for r in rows)       # not in date order
    assert {r["columns"]["date"] for r in rows} == {"Post Date"}
    assert all(r["date"].month == 8 for r in rows) and len(rows) == 32
    assert next(r["date"] for r in rows if r["vendor"] == "GitHub") == date(2026, 8, 2)


def test_the_charge_date_column_is_the_one_whose_dates_sit_in_one_month():
    from auto_coder.subscription_list import _columns
    # Column 0's dates are all in August (one typed as text); column 4's, when the
    # subscription was last confirmed, are spread over the year and fill every row.
    rows = [{1: "Vendor", 2: "Amount", 3: "Payment Method", 4: "Last confirmation"}]
    rows += [{0: date(2026, 8, 30 - d) if d else "8/30/2026", 1: "X", 2: 10.0, 3: 4417.0,
              4: date(2025, 1 + d, 3)} for d in range(6)]
    assert _columns(rows, 0, ("date", "amount", "card", "memo"))["date"] == 0
    # A headed date column wins a tie: Post Date over an unheaded column of the same month.
    rows = [{0: "Renewal", 1: "Vendor", 2: "Post Date"}] + [{0: date(2026, 8, 1), 1: "X", 2: date(2026, 8, d)}
                                                            for d in range(1, 5)]
    assert _columns(rows, 0, ("date",))["date"] == 2


def test_post_date_is_the_charge_date_when_it_holds_dates():
    from auto_coder.subscription_list import _columns
    # Post Date has two rows outside August; every Last confirmation date is the
    # same day (one review sweep), so it sits in one month more tightly. Post Date wins.
    rows = [{0: "Last confirmation", 1: "Vendor", 2: "Post Date"}]
    rows += [{0: date(2026, 1, 15), 1: "X", 2: date(2026, 8, d) if d > 2 else date(2026, 7, 28 + d)}
             for d in range(1, 7)]
    assert _columns(rows, 0, ("date",))["date"] == 2


@pytest.mark.parametrize("text, expected", [
    ("8/14/2026", date(2026, 8, 14)), ("08/14/26", date(2026, 8, 14)), ("2026-08-14", date(2026, 8, 14)),
    ("Aug 14, 2026", date(2026, 8, 14)), ("14 Sept 2026", date(2026, 9, 14)), ("August 14 2026", date(2026, 8, 14)),
    ("soon", None), ("4417", None),
])
def test_dates_typed_as_text_are_read(text, expected):
    from auto_coder.subscription_list import as_date
    assert as_date(text) == expected


def test_a_row_dated_outside_its_tabs_month_is_read_by_its_own_date(tmp_path):
    from auto_coder import match
    from auto_coder.subscription_list import SubscriptionList as SL
    # The August tab holds a row dated July 30 (entered late) and one dated
    # September 3 (this month's charge, on the wrong tab).
    tab = [dict(kind="monthly", tab="Aug 26", row=i, vendor=v, key=v.lower(), date=d, month=None, amount=10.0,
                card="4417", card_text="4417", owner="Jordan Lee", department="", memo="m", columns={})
           for i, (v, d) in enumerate([("A", date(2026, 8, 5))] * 3 + [("B", date(2026, 7, 30)),
                                                                        ("C", date(2026, 9, 3))], start=2)]
    ref = SL([{"tab": "Aug 26", "rows": tab}], []).for_month("2026-09")
    assert [r["vendor"] for r in ref.last_month] == ["A", "A", "A", "B"] and ref.dated_later == 1
    july = next(r for r in ref.last_month if r["vendor"] == "B")
    assert july["months_back"] == 2
    assert match._months_later(july["date"], july["months_back"]) == date(2026, 9, 30)   # same day, this month


# --- a vendor with several subscriptions --------------------------------------------

def _acme_row(n, d, amount):
    return dict(kind="monthly", tab="Aug 26", row=n, vendor="Acme", key="acme", date=d, month=None, amount=amount,
                card="4417", card_text="4417", owner="Jordan Lee", department="", memo=f"memo {n}", columns={},
                months_back=1)


def _acme_charge(tx_id, d, amount):
    return {"id": tx_id, "parsed": {"merchant_name": "Acme", "status": "posted", "amount": amount, "posted_date": d,
            "transaction_date": d, "card_last4": "4417", "cardholder": "Jordan Lee", "memo": None}, "inferred": {}}


class _Ref:
    tab, this_month = "Aug 26", 9

    def __init__(self, rows):
        self._rows = rows

    def rows(self):
        return self._rows


SEP = lambda d: date(2026, 9, d)
AUG = lambda d: date(2026, 8, d)


@pytest.mark.parametrize("rows, charges, expected", [
    # A price rise of about 12% on both: the first charge's amount is now nearer
    # the second subscription's. Its date says which it is.
    ([(2, AUG(5), 100.0), (3, AUG(20), 110.0)], [("sep5", SEP(5), 112.0), ("sep20", SEP(20), 125.0)],
     {"sep5": 2, "sep20": 3}),
    # Amounts the other way round from the dates: the dates win.
    ([(2, AUG(1), 100.0), (3, AUG(15), 200.0)], [("s1", SEP(1), 205.0), ("s15", SEP(15), 95.0)],
     {"s1": 2, "s15": 3}),
    # Seats at the same price a day apart, all posted a day late: each its own row.
    ([(2, AUG(3), 20.0), (3, AUG(4), 20.0), (4, AUG(5), 20.0)],
     [("a", SEP(4), 20.0), ("b", SEP(5), 20.0), ("c", SEP(6), 20.0)], {"a": 2, "b": 3, "c": 4}),
    ([(2, AUG(3), 20.0), (3, AUG(6), 20.0), (4, AUG(9), 20.0)],
     [("c", SEP(9), 20.0), ("a", SEP(3), 20.0), ("b", SEP(6), 20.0)], {"a": 2, "b": 3, "c": 4}),
    # Two accounts billed the same day: the amount tells them apart.
    ([(2, AUG(2), 1702.55), (3, AUG(2), 405.13)], [("big", SEP(2), 1843.27), ("small", SEP(2), 412.90)],
     {"big": 2, "small": 3}),
])
def test_a_vendors_subscriptions_each_get_the_charge_on_their_date(rows, charges, expected):
    from auto_coder import match
    txs = [_acme_charge(*c) for c in charges]
    match.match(txs, _Ref([_acme_row(*r) for r in rows]), {"date_tolerance_days": 5, "amount_tolerance_percent": 10},
                "2026-09")
    assert {t["id"]: t["inferred"]["match"].get("row") for t in txs} == expected


def test_the_pairing_is_the_best_possible():
    # Against every possible pairing, on random vendors with several subscriptions.
    import itertools
    import random
    from auto_coder import match
    settings = {"date_tolerance_days": 5, "amount_tolerance_percent": 10}
    rng = random.Random(7)
    for _ in range(300):
        rows = [_acme_row(i + 2, AUG(rng.randint(1, 28)), rng.choice([20.0, 50.0, 55.0, 100.0]))
                for i in range(rng.randint(1, 4))]
        txs = [_acme_charge(f"t{j}", SEP(rng.randint(1, 28)), rng.choice([20.0, 22.0, 50.0, 56.0, 100.0, 115.0]))
               for j in range(rng.randint(1, 4))]
        pairs = [(t["id"], i, c) for t in txs for i, r in enumerate(rows)
                 if (c := match.compare(t, r, settings))["valid"]]
        weight = {(t, i): c["score"] * 1000 - match._closeness(c, settings) for t, i, c in pairs}
        got = sum(weight[(t, i)] for t, i, _ in match._pair(pairs, settings)) if pairs else 0
        best = 0
        ids = [t["id"] for t in txs]
        for perm in itertools.permutations(list(range(len(rows))) + [None] * len(ids), len(ids)):
            best = max(best, sum(weight.get((t, i), 0) for t, i in zip(ids, perm) if i is not None))
        assert abs(got - best) < 1e-6


def test_the_memo_column_is_read_however_its_memos_are_worded():
    from auto_coder.subscription_list import _columns
    # Headed "Memo to paste in QB", but the memos don't say "Paid by": still the memo.
    rows = [{0: "Post Date", 1: "Vendor", 2: "Amount", 3: "Memo to paste in QB"}]
    rows += [{0: date(2026, 8, d), 1: "X", 2: 10.0, 3: f"Figma - Design team - OT {2026}"} for d in range(1, 5)]
    assert _columns(rows, 0, ("date", "amount", "card", "memo"))["memo"] == 3
    # No memo header: found by "paid by", in any case.
    rows[0][3] = "Notes"
    for r in rows[1:]:
        r[3] = "Figma paid by OT, Serving Design"
    assert _columns(rows, 0, ("date", "amount", "card", "memo"))["memo"] == 3


def test_a_memo_ending_in_a_year_isnt_taken_for_a_card():
    from auto_coder.subscription_list import _columns
    # No Payment Method header: the card column is found by its contents, and
    # the memos ending in "2026" mustn't be it.
    rows = [{0: "Post Date", 1: "Vendor", 2: "Amount", 3: "Card", 4: "Memo to paste in QB"}]
    rows += [{0: date(2026, 8, d), 1: "X", 2: 10.0, 3: 4417.0, 4: "X Paid by OT, Serving Events OT Trade show 2026"}
             for d in range(1, 5)]
    cols = _columns(rows, 0, ("date", "amount", "card", "memo"))
    assert (cols["card"], cols["memo"]) == (3, 4)
