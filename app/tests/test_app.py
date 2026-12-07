"""The web page, driven over real HTTP the way the page does it, with both Cogs
run for real (through pixi) on their synthetic test data."""
import csv
import io
import json
import shutil
import sys
import threading
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
import server  # noqa: E402

COGS = APP.parent / "cogs"
AUTO = COGS / "recurring-subscription-auto-coder-cog"
FIXTURES = AUTO / "evaluation" / "fixtures"
MONTH = FIXTURES / "baseline" / "brex-transactions-2026-09.csv"
SHEET = FIXTURES / "subscription-list" / "subscription-list.xlsx"


@pytest.fixture(scope="module")
def context_dir(tmp_path_factory):
    """The synthetic context in one folder, as private/context would be: the
    invented subscription list and the chase-list builder's test cards."""
    folder = tmp_path_factory.mktemp("context")
    shutil.copy(SHEET, folder / "subscription-list.xlsx")
    for f in (COGS / "chase-list-builder-cog" / "evaluation" / "fixtures" / "context").glob("*.yaml"):
        shutil.copy(f, folder / f.name)
    return folder


@pytest.fixture()
def server_url(tmp_path, context_dir):
    app = server.App(context_dir=context_dir, workdir=tmp_path / "work")
    srv = server.serve(app, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield app, f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()
    app.close()


def post(base, fields, token):
    boundary = uuid.uuid4().hex
    body = io.BytesIO()
    for field, name, data in fields:
        body.write(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; "
                   f"filename=\"{name}\"\r\nContent-Type: text/csv\r\n\r\n".encode() + data + b"\r\n")
    body.write(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(f"{base}/run", data=body.getvalue(), method="POST", headers={
        "Content-Type": f"multipart/form-data; boundary={boundary}", "X-Token": token})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def get(url):
    try:
        with urllib.request.urlopen(url) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def fields():
    return [("statement", MONTH.name, MONTH.read_bytes())]


@pytest.fixture()
def result(server_url):
    app, base = server_url
    status, data = post(base, fields(), app.token)
    assert status == 200, data
    return app, base, data


def test_the_app_contains_no_cog_code():
    source = (APP / "server.py").read_text()
    assert "import auto_coder" not in source and "import chase_list" not in source
    assert "cog_transactions" not in source


def test_page_is_served_and_loads_nothing_external(server_url):
    app, base = server_url
    status, headers, body = get(base + "/")
    page = body.decode()
    assert status == 200 and app.token in page
    assert "https://" not in page and "http://" not in page
    assert "default-src 'self'" in headers["Content-Security-Policy"]


def test_one_run_gives_the_upload_file_the_report_and_the_drafts(result):
    app, base, data = result
    c = data["counts"]
    assert (c["transactions"], c["memos"], c["flagged"]) == (51, 30, 3)
    assert data["subscription_list"]["last_month_tab"] == "Aug 26"
    main = [d["name"] for d in data["downloads"] if d["main"]]
    assert main == ["brex-transactions-2026-09.upload.csv", "brex-transactions-2026-09.recurring-review.csv",
                    "chase_2026-09-01_to_2026-09-30.drafts.md"]

    status, headers, body = get(f"{base}/download/{data['run']}/{main[0]}?token={app.token}")
    assert status == 200 and "attachment" in headers["Content-Disposition"]
    rows = list(csv.DictReader(io.StringIO(body.decode("utf-8"))))
    assert list(rows[0]) == ["Transaction Date", "Amount", "Merchant", "Card Last 4", "User", "Memo",
                             "Department", "Receipt File Name"]
    github = next(r for r in rows if r["Merchant"] == "GitHub")
    assert github["Memo"] == "GitHub Paid by OT, Serving Engineering OT"


def test_one_message_per_person_for_charges_the_list_didnt_match(result):
    _, _, data = result
    people = [d["to"] for d in data["drafts"]]
    assert len(people) == len(set(people)) == data["counts"]["messages"]
    chased = [c["merchant"] for d in data["drafts"] for c in d["charges"]]
    assert len(chased) == data["counts"]["charges_chased"]
    assert "Delta Air Lines" in chased and "Render" in chased          # not on the list
    assert "GitHub" not in chased and "Canva" not in chased             # matched, even if flagged
    alex = next(d for d in data["drafts"] if d["to"] == "Alex Rivera")
    assert alex["text"].startswith("Hi Alex Rivera, accounting needs a few details on")
    assert "ref: tx_0910c" in alex["text"]


def test_flagged_matches_and_missing_ones_are_shown(result):
    _, _, data = result
    assert {f["merchant"] for f in data["flagged"]} == {"Canva", "Notion", "ExhibitGroup"}
    assert sorted(m["vendor"] for m in data["missing"]) == ["Adobe Stock", "Loom", "Miro", "Typeform", "Zapier"]
    assert data["counts"]["not_charged"] == 5
    loom = next(m for m in data["missing"] if m["vendor"] == "Loom")
    assert (loom["row"], loom["charged"], loom["amount"]) == ("Aug 26, row 22", "2026-08-21", "75.00")
    adobe = next(m for m in data["missing"] if m["vendor"] == "Adobe Stock")
    assert adobe["charged"] == "yearly, due in September"         # no date on the yearly tab
    assert loom["flag"].endswith("cancelled, missed, or billed differently?")


def test_requests_without_the_token_are_refused(result):
    app, base, data = result
    assert post(base, fields(), "wrong")[0] == 403
    assert get(f"{base}/download/{data['run']}/{data['downloads'][0]['name']}?token=wrong")[0] == 403


def test_only_files_from_a_run_can_be_downloaded(result):
    app, base, data = result
    for name in ("..%2Finputs%2Fbrex-transactions-2026-09.csv", "nope.csv"):
        assert get(f"{base}/download/{data['run']}/{name}?token={app.token}")[0] == 404


def test_bad_uploads_are_explained(server_url):
    app, base = server_url
    status, data = post(base, [("statement", "notes.txt", b"hello")], app.token)
    assert status == 400 and "isn't a CSV" in data["error"]
    status, data = post(base, [("statement", "a.csv", MONTH.read_bytes()), ("statement", "b.csv", MONTH.read_bytes())], app.token)
    assert status == 400 and "exactly one statement" in data["error"]
    bad = (FIXTURES / "malformed" / "missing-column.csv").read_bytes()
    status, data = post(base, [("statement", "m.csv", bad)], app.token)
    assert status == 400 and "missing column" in data["error"]      # the Cog's own error line


def test_uploads_and_results_are_deleted_when_it_stops(tmp_path, context_dir):
    app = server.App(context_dir=context_dir, workdir=tmp_path / "work")
    app.run((MONTH.name, MONTH.read_bytes()))
    assert any(app.workdir.rglob("*.upload.csv")) and any(app.workdir.rglob("*.drafts.md"))
    app.close()
    assert not app.workdir.exists()


# --- context files uploaded like the statements -----------------------------------

@pytest.fixture()
def bare_server(tmp_path):
    """No context folder at launch: everything comes from uploads."""
    app = server.App(workdir=tmp_path / "work")
    srv = server.serve(app, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield app, f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()
    app.close()


def test_only_the_subscription_list_can_be_uploaded(server_url):
    # The spreadsheet is the source of truth: other context files sent with a
    # run are ignored, and the launch --context folder's are used.
    app, base = server_url
    template = b"For {cardholder}:\n--- each charge ---\n{n}) {merchant}\n--- after the charges ---\n"
    status, data = post(base, fields() + [("context", "message-template.md", template),
                                          ("context", "vendors.yaml", b"vendors: []\n")], app.token)
    assert status == 200, data
    assert all(c["from"] == "context folder" for c in data["context"])
    assert not any(d["text"].startswith("For ") for d in data["drafts"])


def test_without_the_list_nothing_is_matched_and_everyone_is_asked(bare_server):
    app, base = bare_server
    status, data = post(base, fields(), app.token)
    assert status == 200 and data["context"] == [] and data["subscription_list"] is None
    assert data["counts"]["memos"] == 0
    assert any("no subscription list" in w for w in data["warnings"])


def test_an_uploaded_list_replaces_only_the_folders_list(server_url):
    app, base = server_url                      # launched with a context folder
    status, data = post(base, fields() + [("sublist", "OT Vendor Subscription List.xlsx", SHEET.read_bytes())],
                        app.token)
    assert status == 200, data
    sources = {c["file"]: c["from"] for c in data["context"]}
    assert sources["subscription-list.xlsx"] == "uploaded" and sources["cards.yaml"] == "context folder"


def test_the_subscription_list_box_is_used(bare_server):
    # Downloaded from Google Sheets, it keeps Google's name; the page passes it on
    # as subscription-list.xlsx. ExhibitGroup (Brex: advertising) is on the list.
    app, base = bare_server
    status, data = post(base, fields() + [("sublist", "OT Vendor Subscription List.xlsx", SHEET.read_bytes())],
                        app.token)
    assert status == 200, data
    assert {"file": "subscription-list.xlsx", "from": "uploaded"} in data["context"]
    name = next(d["name"] for d in data["downloads"] if d["name"].endswith(".upload.csv"))
    upload = get(f"{base}/download/{data['run']}/{name}?token={app.token}")[2].decode()
    memo = {(r["Merchant"], r["Amount"]): r["Memo"] for r in csv.DictReader(io.StringIO(upload))}
    assert memo[("ExhibitGroup", "2350.00")] == "ExhibitGroup Paid by OT, Serving Events OT Trade show 2026"
    assert memo[("Slack", "1068.75")] == "Slack Paid by OT, Serving Executive OT"
    assert memo[("Slack", "142.50")] == ""                       # the add-on: a purchase


def test_a_subscription_list_that_isnt_xlsx_is_refused(server_url):
    app, base = server_url
    status, data = post(base, fields() + [("sublist", "list.csv", b"Vendor\n")], app.token)
    assert status == 400 and "File → Download → Microsoft Excel" in data["error"]


def test_every_charge_is_on_the_page_with_its_outcome(result):
    _, _, data = result
    charges = [c for c in data["charges"] if not c["outcome"].startswith("not-charged")]
    assert len(charges) == data["counts"]["transactions"] == 51
    assert len(data["charges"]) - len(charges) == 5          # then the list's rows nothing matched
    by_merchant = {(c["merchant"], c["amount"]): c for c in data["charges"]}
    assert by_merchant[("Canva", "119.99")]["outcome"] == "matched-flagged"
    miro = by_merchant[("Miro", "32.00")]
    assert miro["outcome"] == "on-list-no-row-fits" and miro["card_matches"] == "no"
    assert "card: Brex Last 4 '8823' vs list 'Payment Method' '9999'" in miro["mismatches"]
    assert data["charges"][0]["outcome"] == "matched-flagged"
