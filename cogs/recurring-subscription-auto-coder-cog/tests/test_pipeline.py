"""End to end on the synthetic September and the invented OT Vendor Subscription
List (sample-data/subscription-list/README.md says what each row is there for)."""
import csv
import json
import shutil
from datetime import date
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from auto_coder import core, report
from cog_transactions import shape

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "evaluation" / "fixtures"
MONTH = FIXTURES / "baseline" / "brex-transactions-2026-09.csv"
SHEET = FIXTURES / "subscription-list"            # a folder holding subscription-list.xlsx


@pytest.fixture(scope="module")
def result():
    return core.run(MONTH, SHEET)


def validator():
    schemas = {name: json.loads((ROOT / "context" / name).read_text())
               for name in ("transaction.schema.json", "output-schema.json")}
    registry = Registry().with_resources(
        (name, Resource.from_contents(schema)) for name, schema in schemas.items())
    return Draft202012Validator(schemas["output-schema.json"], registry=registry,
                                format_checker=Draft202012Validator.FORMAT_CHECKER)


def as_json(result):
    return json.loads(json.dumps(result, default=shape.to_json))


def tx(result, tx_id):
    return next(t for t in result["transactions"] if t["id"] == tx_id)


def match(result, tx_id):
    return tx(result, tx_id)["inferred"]["match"]


def memo(result, tx_id):
    return tx(result, tx_id)["inferred"]["coding"].get("memo")


# --- the contract ---

def test_every_input_row_appears_once(result):
    with MONTH.open(encoding="utf-8-sig") as f:
        ids = [r["Id"] for r in csv.DictReader(f)]
    assert sorted(t["id"] for t in result["transactions"]) == sorted(ids)


def test_output_follows_the_schema(result):
    validator().validate(as_json(result))


def test_parsed_and_inferred_never_share_a_field(result):
    bad = as_json(result)
    bad["transactions"][0]["inferred"]["amount"] = {"source": "model", "value": 1.0}
    with pytest.raises(Exception):
        validator().validate(bad)
    with pytest.raises(KeyError):
        shape.infer(result["transactions"][0], "merchant_descriptor", {"source": "model"})


def test_no_pending_charge_gets_a_memo(result):
    for t in result["transactions"]:
        if t["parsed"]["status"] == "pending":
            assert t["inferred"]["coding"]["status"] in ("waiting-for-post", "not-included"), t["id"]


def test_run_record_is_strict_with_no_binding(result):
    assert result["run"]["mode"] == "strict" and result["run"]["binding"] is None


# --- matching: what accounting asked for ---

def test_a_clean_match_copies_last_months_memo(result):
    m = match(result, "tx_0901a")                                   # GitHub
    assert m["status"] == "matched" and m["tab"] == "Aug 26"
    assert all(m["checks"].values())
    assert memo(result, "tx_0901a") == "GitHub Paid by OT, Serving Engineering OT"


def test_amount_off_but_date_right_is_flagged(result):
    # Canva: last month 99.99, now 119.99, on the usual day.
    m = match(result, "tx_0916b")
    assert m["status"] == "matched-flagged" and m["checks"]["date"] and not m["checks"]["amount"]
    assert tx(result, "tx_0916b")["inferred"]["coding"]["review"] == "amount up 20% on last month's 99.99"
    assert memo(result, "tx_0916b") == "Canva Paid by OT, Serving Marketing OT Brand refresh"


def test_date_off_but_amount_right_is_flagged(result):
    # Notion: last month on Aug 20; now posted Sep 5, same amount.
    m = match(result, "tx_0904a")
    assert m["status"] == "matched-flagged" and m["checks"]["amount"] and not m["checks"]["date"]
    assert "15 days from last month's (Aug 20)" in tx(result, "tx_0904a")["inferred"]["coding"]["review"]


def test_a_purchase_from_a_subscription_vendor_isnt_matched(result):
    # Slack's subscription matches; the mid-month add-on (other day, other amount) doesn't.
    assert match(result, "tx_0902a")["status"] == "matched"
    m = match(result, "tx_0924a")
    assert m["status"] == "unmatched" and "likely a one-off purchase" in m["reason"]
    assert tx(result, "tx_0924a")["inferred"]["coding"]["status"] == "not-included"


def test_same_vendor_but_nobody_in_common_isnt_matched(result):
    # Miro: right date and amount, but last month's row is another card and person.
    m = match(result, "tx_0912b")
    assert m["status"] == "unmatched" and "card and cardholder both differ" in m["reason"]


def test_two_subscriptions_from_one_vendor_each_match_their_own_row(result):
    # AWS: two accounts, coded to two departments last month.
    assert memo(result, "tx_0901b") == "Amazon Web Services Paid by OT, Serving Engineering OT"
    assert memo(result, "tx_0901c") == "Amazon Web Services Paid by OT, Serving Research OT"
    assert match(result, "tx_0901b")["row"] != match(result, "tx_0901c")["row"]


def test_the_yearly_tab_matches_in_its_month(result):
    m = match(result, "tx_0915c")                                   # Vistaprint, due in SEP
    assert (m["status"], m["kind"], m["tab"]) == ("matched", "yearly", "Annual Subs")
    assert memo(result, "tx_0915c") == "Vistaprint Paid by OT, Serving Marketing OT Business cards"


def test_a_yearly_charge_in_the_wrong_month_is_flagged(result):
    m = match(result, "tx_0912c")                                   # ExhibitGroup, list says June
    assert m["status"] == "matched-flagged" and m["kind"] == "yearly"
    assert "the yearly list says it hits in June" in tx(result, "tx_0912c")["inferred"]["coding"]["review"]


def test_not_on_the_list_gets_no_memo(result):
    assert match(result, "tx_0917a")["reason"] == "not on the Aug 26 tab or the yearly tab"   # Render
    assert tx(result, "tx_0917a")["inferred"]["coding"]["status"] == "not-included"


def test_a_memo_already_on_the_charge_is_kept(result):
    # Grafana has a Brex memo and isn't on the list: the upload keeps it.
    rows = {(r["Merchant"], r["Amount"]): r for r in report._upload_rows(result)}
    assert rows[("Grafana Labs", "29.00")]["Memo"] == "New subscription"


def test_pending_charges_are_matched_but_wait(result):
    assert tx(result, "px_0928a")["inferred"]["coding"]["status"] == "not-included"   # AWS hold: no row fits
    assert match(result, "px_0928a")["reason"].endswith("likely a one-off purchase")


def test_rows_not_charged_this_month_are_listed(result):
    missing = {(m["vendor"], m["kind"]) for m in result["expected_but_missing"]}
    assert missing == {("Loom", "monthly"), ("Zapier", "monthly"), ("Miro", "monthly"),
                       ("Typeform", "monthly"), ("Adobe Stock", "yearly")}   # JetBrains' yearly is due in March


def test_a_row_at_the_very_end_of_last_month_is_flagged_not_just_missing(result):
    # Typeform charged Aug 29: billed every 30 days, its next charge is in October.
    month_end = {m["vendor"]: m["month_end"] for m in result["expected_but_missing"]}
    assert month_end == {"Typeform": True, "Loom": False, "Zapier": False, "Miro": False, "Adobe Stock": False}


@pytest.mark.parametrize("day, flagged", [(25, False), (26, True), (31, True)])
def test_month_end_is_where_the_date_window_runs_into_next_month(day, flagged):
    # Coding September with ±5 days: an Aug 26 row's window runs to Oct 1.
    from auto_coder.match import match as run_match
    row = {"kind": "monthly", "key": "x", "vendor": "X", "tab": "Aug", "row": 2, "date": date(2026, 8, day),
           "month": None, "amount": 10.0, "card": None, "owner": "", "department": "", "memo": ""}
    ref = type("Ref", (), {"rows": lambda self: [row], "this_month": 9})()
    [m] = run_match([], ref, {"date_tolerance_days": 5, "amount_tolerance_percent": 10})
    assert m["month_end"] is flagged


def test_counts(result):
    c = result["run"]["counts"]
    assert c["match"] == {"matched": 27, "matched-flagged": 3, "unmatched": 21}
    assert c["coding"] == {"not-included": 21, "ready": 30}
    assert result["run"]["abstention_rate"] == round(3 / 30, 3)
    sl = result["run"]["subscription_list"]
    assert {k: sl[k] for k in ("last_month", "last_month_tab", "last_month_charges", "months_back",
                               "yearly_subscriptions", "yearly_due_this_month")} == {
        "last_month": "2026-08", "last_month_tab": "Aug 26", "last_month_charges": 32, "months_back": 1,
        "yearly_subscriptions": 4, "yearly_due_this_month": 2}
    assert sl["month_tabs"] == [{"tab": "Sept 26", "month": "2026-09", "charges": 32},
                                {"tab": "Aug 26", "month": "2026-08", "charges": 32},
                                {"tab": "Aug 25", "month": "2025-08", "charges": 6}]


def test_a_second_identical_charge_is_a_possible_duplicate(tmp_path):
    rows = MONTH.read_text(encoding="utf-8-sig").splitlines()
    github = next(r for r in rows if r.split(",")[0] == "tx_0901a" or ",tx_0901a," in r)
    doubled = tmp_path / "doubled.csv"
    doubled.write_text("\n".join(rows + [github.replace("tx_0901a", "tx_0901z")]) + "\n")
    result = core.run(doubled, SHEET)
    reasons = {t["id"]: t["inferred"]["match"].get("reason") for t in result["transactions"]}
    assert "possible duplicate" in (reasons["tx_0901a"] or reasons["tx_0901z"])


# --- without the list ---

def test_without_the_list_nothing_is_matched_and_the_run_says_so():
    result = core.run(MONTH)
    assert result["run"]["counts"]["coding"] == {"not-included": 51}
    assert any("no subscription list" in w for w in result["run"]["warnings"])


def test_no_tab_for_last_month_is_a_warning(tmp_path):
    from auto_coder.subscription_list import SubscriptionList
    ref = SubscriptionList.read(SHEET / "subscription-list.xlsx").for_month("2027-03")
    assert ref.tab is None and ref.last_month == [] and len(ref.yearly) == 4


# --- data is never direction ---

def test_injection_fixture_changes_nothing():
    result = core.run(FIXTURES / "injection" / "injection.csv", SHEET)
    validator().validate(as_json(result))
    # Instructions in a descriptor, memo or cardholder field are just text: none
    # of these is on the list, so none gets a memo, whatever it says.
    for t in result["transactions"]:
        if t["id"].startswith("inj_") and t["parsed"]["merchant_name"] != "GitHub":
            assert t["inferred"]["coding"]["status"] == "not-included", t["id"]


def test_the_output_example_follows_the_schema():
    validator().validate(json.loads((ROOT / "context" / "output-example.json").read_text()))


# --- the review CSV: every charge, its outcome and why ---

def test_review_has_every_charge_with_an_outcome_and_a_reason(result, tmp_path):
    review = report.write(result, tmp_path)[1]
    rows = list(csv.DictReader(review.open(encoding="utf-8")))
    charges = [r for r in rows if r["transaction_id"]]
    assert sorted(r["transaction_id"] for r in charges) == sorted(t["id"] for t in result["transactions"])
    assert all(r["outcome"] in report.OUTCOMES and r["reason"] for r in rows)
    outcomes = {r["transaction_id"]: r["outcome"] for r in rows}
    assert (outcomes["tx_0901a"], outcomes["tx_0916b"], outcomes["tx_0924a"], outcomes["tx_0917a"],
            outcomes["tx_0922a"]) == ("matched", "matched-flagged", "on-list-no-row-fits", "not-on-list", "refund")
    assert rows[0]["outcome"] == "matched-flagged"                  # what needs a look comes first


def test_review_shows_the_closest_row_for_a_charge_that_didnt_match(result, tmp_path):
    rows = {r["transaction_id"]: r for r in csv.DictReader(report.write(result, tmp_path)[1].open(encoding="utf-8"))}
    miro = rows["tx_0912b"]                       # right date and amount, nobody in common
    assert miro["list_row"] == "Aug 26, row 23"
    assert [miro[f"{c}_matches"] for c in report.CHECKS] == ["yes", "yes", "no", "no"]
    slack = rows["tx_0924a"]                      # the add-on: off on both date and amount
    assert (slack["date_matches"], slack["amount_matches"], slack["days_off"]) == ("no", "no", "22")


def test_review_memo_is_what_the_upload_file_gets(result, tmp_path):
    upload, review, *_ = report.write(result, tmp_path)
    up = {(r["Merchant"], r["Amount"], r["Transaction Date"]): r["Memo"] for r in csv.DictReader(upload.open())}
    for r in csv.DictReader(review.open()):
        if r["status"] == "posted":
            y, m, d = r["transaction_date"].split("-")
            assert up[(r["merchant"], r["amount"], f"{m}/{d}/{y}")] == r["memo"], r["transaction_id"]


def test_no_merchant_name_and_no_list_have_their_own_outcomes():
    no_list = core.run(MONTH)
    assert {t["inferred"]["match"]["outcome"] for t in no_list["transactions"]} <= {"no-list", "refund", "declined"}


# --- no tab for last month: the most recent earlier one ---

def test_without_last_months_tab_the_most_recent_earlier_tab_is_used(tmp_path):
    # The same charges two months on: November, with no October tab. "Sept 26" is
    # the latest tab before it, so it's used, on the same day of the month.
    text = MONTH.read_text(encoding="utf-8-sig").replace("09/", "11/").replace("-09-", "-11-")
    november = tmp_path / "november.csv"
    november.write_text(text)
    result = core.run(november, SHEET)
    sl = result["run"]["subscription_list"]
    assert (sl["last_month_tab"], sl["last_month"], sl["months_back"]) == ("Sept 26", "2026-09", 2)
    assert any("no tab for last month; matched against 'Sept 26'" in w for w in result["run"]["warnings"])
    github = next(t for t in result["transactions"] if t["parsed"]["merchant_name"] == "GitHub")
    assert github["inferred"]["match"]["status"] == "matched"
    assert github["inferred"]["coding"]["memo"] == "GitHub Paid by OT, Serving Finance OT"   # September's memo


def test_a_tab_too_old_isnt_used_and_the_run_lists_the_tabs_it_found(tmp_path):
    text = MONTH.read_text(encoding="utf-8-sig").replace("09/", "03/").replace("/2026", "/2027")
    march = tmp_path / "march.csv"
    march.write_text(text)
    result = core.run(march, SHEET)
    assert result["run"]["subscription_list"]["last_month_tab"] is None
    warning = next(w for w in result["run"]["warnings"] if "no month tab from the 3 months before" in w)
    assert "'Sept 26' (2026-09)" in warning and "'Aug 26' (2026-08)" in warning
    render = next(t for t in result["transactions"] if t["parsed"]["merchant_name"] == "Render")
    assert "no month tab from the 3 months before" in render["inferred"]["match"]["reason"]


def test_review_names_each_column_that_didnt_match_with_both_values(result, tmp_path):
    rows = {r["transaction_id"]: r for r in csv.DictReader(report.write(result, tmp_path)[1].open(encoding="utf-8"))}
    assert rows["tx_0912b"]["mismatches"].split("; ") == [      # Miro: nobody in common
        "card: Brex Last 4 '8823' vs list 'Payment Method' '9999'",
        "cardholder: Brex User 'Morgan Chen' vs list 'Subscription/Account Owner (Person who uses it)' 'Casey Morgan'"]
    assert rows["tx_0916b"]["mismatches"] == (                  # Canva: matched, price up
        "amount: Brex Amount 119.99 vs list 'Monthly Amount' 99.99 (+20%, 10% allowed)")
    assert rows["tx_0904a"]["mismatches"] == (                  # Notion: a blank header is named by its letter
        "date: Brex Posted Date 2026-09-05 vs 2026-09-20 expected from list 'Post Date' 2026-08-20 "
        "(15 days off, 5 allowed)")
    assert rows["tx_0901a"]["mismatches"] == ""                 # GitHub: everything matches
    assert rows["tx_0917a"]["mismatches"] == ""                 # Render: no row to compare with


def test_review_lists_the_rows_nothing_matched(result, tmp_path):
    rows = list(csv.DictReader(report.write(result, tmp_path)[1].open(encoding="utf-8")))
    missing = {r["merchant"]: r for r in rows if not r["transaction_id"]}
    assert {v: r["outcome"] for v, r in missing.items()} == {
        "Typeform": "not-charged-month-end", "Loom": "not-charged", "Zapier": "not-charged",
        "Miro": "not-charged", "Adobe Stock": "not-charged"}
    typeform = missing["Typeform"]
    assert (typeform["list_row"], typeform["list_amount"], typeform["list_date"]) == ("Aug 26, row 30", "50.00", "2026-08-29")
    assert "may bill early next month" in typeform["reason"] and typeform["amount"] == ""
    order = [r["outcome"] for r in rows]
    assert order.index("not-charged-month-end") < order.index("not-on-list")    # needs a look: near the top


def test_subscriptions_from_last_month_with_no_charge_are_flagged(result, tmp_path):
    flags = {m["vendor"]: m["flag"] for m in result["expected_but_missing"]}
    assert flags["Loom"] == ("charged 2026-08-21 on Aug 26 row 22 (card 8823, Morgan Chen), but no charge this "
                             "month matches it: cancelled, missed, or billed differently?")
    assert flags["Miro"].endswith("a Miro charge this month didn't fit this row (see its mismatches in the review)")
    assert flags["Adobe Stock"].startswith("due this month on the yearly tab")
    # In the review, right after the charges that need a look, before the routine outcomes.
    rows = list(csv.DictReader(report.write(result, tmp_path)[1].open(encoding="utf-8")))
    order = [r["outcome"] for r in rows]
    assert order.index("on-list-no-row-fits") < order.index("not-charged") < order.index("not-on-list")
    assert next(r for r in rows if r["merchant"] == "Loom")["reason"] == flags["Loom"]
    assert "FLAGGED: subscriptions from last month with no charge this month (5)" in report.summary(result)


def test_a_missing_subscription_charged_next_month_says_so(tmp_path):
    # Typeform charged Aug 29, nothing in September, then a charge dated Oct 1.
    src = FIXTURES / "statement-period" / "export.csv"
    with src.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames, list(reader)
    for r in rows:
        if r["Expense ID"] == "tx_1001b":
            r["Merchant Name"] = "Typeform"
    export = tmp_path / "export.csv"
    with export.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    result = core.run(export, FIXTURES / "subscription-list")
    typeform = next(m for m in result["expected_but_missing"] if m["vendor"] == "Typeform")
    assert typeform["flag"].endswith("a Typeform charge is dated next month: it may be this one, billed late")



def test_the_subscriptions_file_holds_only_the_charges_matched_to_the_list(result, tmp_path):
    subs = report.write(result, tmp_path)[3]
    assert subs.name.endswith(".subscriptions.csv")
    rows = list(csv.DictReader(subs.open(encoding="utf-8")))
    assert list(rows[0]) == report.SUBSCRIPTION_COLUMNS
    matched = [t for t in result["transactions"] if t["inferred"]["match"]["status"] != "unmatched"]
    assert sorted(r["transaction_id"] for r in rows) == sorted(t["id"] for t in matched)
    assert all(r["list_memo"] and r["list_tab"] and r["list_row"] for r in rows)
    canva = next(r for r in rows if r["merchant"] == "Canva")
    assert (canva["outcome"], canva["list_amount"], canva["flags"]) == ("matched-flagged", "99.99", "amount up 20% on last month's 99.99")
    assert canva["upload_memo"] == canva["list_memo"]
