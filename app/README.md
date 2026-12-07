# app

A small web page for the accounting team, over both Cogs. Drop in this month's Brex statement
and the latest OT Vendor Subscription List, press **Run**, and get back (on the page: the downloads at the
top, then collapsible sections in this order: the charges to review, the subscriptions not charged
this month, the Slack messages and all transactions):

- **the QuickBooks upload file**: every posted charge in accounting's eight columns, with the memo
  copied from the subscription list where the charge matched (from the recurring subscription
  auto-coder);
- **the review report**: every charge, its outcome and why, also shown on the page as an "All
  transactions" table, with the spreadsheet row each charge matched or came closest to and each column
  that didn't match, with both values; and, flagged, last month's subscriptions with no charge
  this month (also a table on the page);
- **one Slack message per person** for the charges the list didn't match (from the chase-list
  builder), each with a Copy button. Nothing is sent;
- under **Other files**, for debugging, **the subscriptions identified**: only the charges matched
  to the list, each with its row and that row's memo beside what the upload file got.

There is also a **single-file version**, `dist/Card Reconciliation.html`, built from this page and
both Cogs by `tools/build_single_file.py`: it runs the same code in the browser, with nothing to
install.

## Context files

The Cogs' context comes from the **context folder** given at launch (`--context`, which the
launcher sets to `private/context`). The page takes one context file, the spreadsheet, because
it's the source of truth and changes every month:

**The OT Vendor Subscription List** has its own box: the .xlsx downloaded from Google Sheets (File →
Download → Microsoft Excel), under whatever name Google gave it. It's passed to the auto-coder as
`subscription-list.xlsx`. A file that isn't .xlsx is refused, with how to download it.

It replaces the context folder's copy for that run, and the page keeps it for every run until
Clear. Any other file sent with a run is ignored: `matching.yaml`, `cards.yaml`,
`chase-policy.yaml` and `message-template.md` come only from the context folder. Each Cog is given
the context folder only if it holds one of that Cog's files. The results say which context files
were used and where each came from. The uploaded list is deleted with everything else when the
page stops.

## Starting it

**Double-click `Start Card Reconciliation.command`** (Mac, Linux) or **`Start Card
Reconciliation.bat`** (Windows) at the repo root. On a Mac it opens in Terminal; on Linux, run it from
the file manager; on Windows it opens a Command Prompt window. It finds pixi (including in `~/.pixi/bin`), passes
`--context private/context` if that folder exists and `--log private/chase-log.json`, and starts the page.
Closing its window stops the page and deletes everything uploaded.

Or from the repo root, with any options:

```bash
pixi run --manifest-path app/pixi.toml ui --context private/context --log private/chase-log.json
```

The page opens at `http://127.0.0.1:8765/`. Both options are optional:

| Option | What it does |
|---|---|
| `--context DIR` | the folder of real context files (the subscription list, settings, cards). A subscription list uploaded on the page replaces its copy for a run. Without a subscription list, nothing is matched and every charge is chased |
| `--log FILE` | the chase-list builder's chase log, so charges already chased aren't drafted again. Without it, every charge without a memo is drafted |
| `--port N` | another port, if 8765 is taken |
| `--no-browser` | don't open the page automatically |

Stop it with **Ctrl+C**. Everything uploaded, and every result, is deleted when it stops, so save the
downloads first.

Recording which drafts were actually sent is still done on the command line, with the chase-list
builder's `pixi run sent`.

## How it works

The app contains **no Cog logic and imports no Cog code**. It runs each Cog exactly as a person would
from the terminal, through its pixi tasks, and reads the files they write:

```
statement + subscription list
  -> auto-coder:          pixi run code <statement> --context <run context> --out <run>/auto-coder
  -> chase-list builder:  pixi run draft <statement> --coded <run>/auto-coder/<statement>.recurring.json
                            --context <run context> --out <run>/chase-list
     (<run context>: the launch folder plus any uploaded files)
  -> the page shows both results and offers every output file for download
```

Each Cog runs in its own environment, and the page can't drift from what the command line does. A
Cog's error (a missing column, a bad context folder) is shown on the page as the Cog's own one-line
message.

## Keeping real data local

- It listens on `127.0.0.1` only: nothing outside this computer can reach it.
- The page loads nothing from the internet (no fonts, scripts or styles from elsewhere), and a strict
  Content-Security-Policy stops it from talking to anything but this server.
- Every run and download needs a random per-session token that only the page knows, so another website
  open in the same browser can't send it files.
- If a stop is cut short (the computer shuts down, or Windows ends the process before clean-up
  finishes), the next start deletes the leftover folder: only folders this app made, and only when
  their page isn't still running.
- Uploads and results live in a temporary folder, deleted however it stops: Ctrl+C, closing the
  terminal, or a kill signal.
- Statement text is always shown as text, never as part of the page.

## Files

| File | What |
|---|---|
| `server.py` | the local web server; standard library only |
| `static/index.html` | the page; inline CSS and JS, nothing loaded from elsewhere |
| `tests/test_app.py` | drives the page over HTTP with both Cogs run for real on their synthetic test data |
| `pixi.toml` | `ui` and `test` tasks; only Python itself as a dependency |
| `../Start Card Reconciliation.command`, `../Start Card Reconciliation.bat` | the double-click launchers (Mac and Linux; Windows), at the repo root |
