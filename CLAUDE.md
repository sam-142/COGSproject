# CLAUDE.md

Guidance for working in this repo. Read this and `cogs/SPEC.md` before creating or editing a Cog.

## What this repo is

Two Cogs for accounting work on OpenTeams' Brex card statements, built from scratch. They live in
`cogs/` and are independent of each other:

```
recurring-subscription-auto-coder-cog   recurring charges, memos filled for QuickBooks
chase-list-builder-cog                  gaps -> drafted outreach -> replies folded back
```

**There is no shared parsing Cog.** A separate `transaction-parse-cog` was planned and scrapped: a
whole Cog for two consumers was not worth the cost. Instead the shared part is **copied**:

- `src/cog_transactions/` (reading the Brex export and trimming it to the 17 columns the Cogs use,
  the shape's rules, vendor identification, merging exports and linking pending charges to posted
  ones);
- `context/transaction.schema.json`;
- `evaluation/fixtures/injection/`.

Test data lives in `sample-data/`, one folder per case; each Cog copies the folders it uses into
`evaluation/fixtures/`, and its tests fail if a copy drifts from `sample-data/`.

Change them in one Cog, then copy them to the other; never let the copies differ. The
chase-list builder's tests fail if they do. Anything specific to one Cog stays out of `cog_transactions`.

Both Cogs have manifests and run end to end on Brex's real export layout (tested on synthetic data
in that layout), with no model step yet. `cogs/SPEC.md` is Trent Oliphant's CogSpec v0.1 — the Cogs reference it
but are not bound by it (`cogs/README.md`). Where this file and the spec disagree, say so rather
than silently picking one.

## Spec conformance: what v0.1 actually requires

### A Cog is a directory; `COG.md` is its entry file

Spec §File format is explicit: the entry file is named `COG.md`, exactly. Lowercase `cog.md` (or
`COG.MD`) will not be discovered by a conforming implementation on a case-sensitive filesystem.

A `COG.md` with no manifest is a **draft**, not a Cog — a defined artifact, not a scratch file.
Promoting a draft is adding `manifest:`, `manifest_schema:`, and the file they name. Nothing else
changes; every line of the body survives. Writing the draft first is the recommended way in, and
the spec says so.

### Required frontmatter — all five

| Field | Rule |
|---|---|
| `type` | exactly `cog [0.1]` |
| `name` | 1–64 chars, lowercase ASCII letters, numbers, hyphens; no leading/trailing hyphen, no `--` |
| `description` | non-empty, ≤1024 chars, understandable without the body |
| `manifest` | relative path inside the Cog root; no absolute paths, no `..`, must exist |
| `manifest_schema` | namespaced, versioned identifier — see below |

`name` should match the directory name, so `chase-list-builder-cog`, not `cog-chase-list-builder`.

Recommended and expected here on both: `kind`, `version`, `publisher`, `license`. The spec says
a Cog intended for repeated installation should carry them. There is no `owner` field — `publisher`
is the releasing identity.

### Frontmatter shape and syntax are constrained

This trips people up and a validator will catch it. Spec §What belongs in the frontmatter:

- **Scalars, lists of scalars, or the `metadata` string→string mapping. Nothing else.** A mapping
  other than `metadata`, a list of mappings, or a list of lists belongs in the manifest.
- Every value on the line of its key, except a list, which may be an indented block of single-line
  `- item` entries.
- **No block scalars (`|`, `>`), no anchors or aliases, no tags, no values continued across lines,
  no tab characters.**
- **Quote anything that could read as a number, boolean, null, or date.** `version: "0.1.0"` —
  unquoted, `1.0` is a float and `no` is `false`.
- A plain scalar may not contain `: ` or end in `:`, and may not begin with an indicator character.
  Quote it instead of working around it.
- Keep `description` to one source line.

These limits apply to fields the spec does not name as well as ones it does.

### `kind` is one axis only: where inference comes from

| Value | Carries a model | Carries task context |
|---|---|---|
| `model` | yes | no |
| `context` | no | yes |
| `complete` | yes | yes |

It says **nothing** about whether the Cog contains code — any kind may. Both Cogs here are
`kind: context`: they carry task context and need inference supplied from elsewhere.

### What the spec deliberately does not define

**The manifest's contents.** v0.1 says only that a manifest exists, where it is, and what dialect
it claims. A core validator never opens it. So `provides`, `requires`, and `interfaces` are *our
profile*, not spec — which is exactly why `manifest_schema` has to be right.

Also undefined by v0.1, so do not present any of it as conformance: how a `context` Cog locates a
model, evaluation schemas and thresholds, tool and permission vocabularies, visibility and access
control, and reference resolution mechanisms.

### Before committing a Cog, check

1. valid UTF-8; 2. frontmatter within the shape and syntax limits; 3. valid `type`, `name`,
`description`; 4. `name` follows the naming rules; 5. `kind` is one of the three values and
`metadata` is string→string; 6. no relative reference uses an absolute path or escapes the root;
7. both `manifest` and `manifest_schema` present, path relative and resolving inside the root.

## Our profile — decided here, not by the spec

Every manifest in this repo declares:

```yaml
manifest_schema: openteams/cog-package [0.1]
```

Use that exact string in both Cogs. It is opaque to the spec; its only value is that it is
consistent, so a reader can tell our manifests apart from someone else's. Do not copy
`example.org/...` out of the spec — the spec uses it precisely so nobody does.

The manifest carries the three declarations that need structure the frontmatter cannot hold:

- **`provides` / `requires`** — namespaced `family/name` strings, matched literally. The spec
  registers no vocabulary, so ours must stay internally consistent:
  - `model-endpoint/openai-compatible` — required by both
- **`interfaces`** — keep thin: a name, a kind, an optional endpoint, which one is default. No
  transport schemas, no request/response formats.
- **`model`**, if one is ever carried — what the runtime is and what identifier the model answers
  to. Without the second, provenance ends up recorded as a filesystem path.

## Directory conventions

The spec's optional directories, and what each is for here:

| Directory | Use |
|---|---|
| `skills/` | reusable task guidance the Cog invokes |
| `frames/` | **Markdown only.** Org context written for the model to read: how charges behave, how accounting works, cardholder habits |
| `context/` | everything the code reads directly: lookup data (cards as YAML; accounting's subscription list as .xlsx, from an override folder only), settings (`matching.yaml`, `chase-policy.yaml`, the message template), the output schema, the output example, and later the model instructions. **Lookup data is empty by default**: real files go in an override folder (`--context`) outside the repo, and invented ones are test data in `sample-data/context/` |
| `references/` | supporting docs — PDF layout notes, issuer quirks |
| `evaluation/` | fixtures, criteria, results |

**Presence does not activate anything.** Per the spec, `skills/` and `frames/` are conventional
locations only; the body or the manifest must reference them, with ordinary relative Markdown
links. A file nobody links to is dead weight.

**Frames are Markdown, not data.** If code needs to read something (a list, a mapping, a rule),
it goes in `context/` as YAML. If a model needs to understand something, it goes in `frames/` as
prose. Don't keep the same list in both: a frame explains what the data means and points to the
file in `context/`.

Keep frames as their own versioned files, never folded into the instructions. Reed's existing
Frames drop into that directory.

## Non-negotiables

Design commitments that are cheap now and effectively impossible to retrofit.

**Parsed and inferred never merge.** Each transaction carries a `parsed` object and an `inferred`
object. A field appears in one or the other, never both — structural, not a flag, so an inferred
merchant cannot be emitted as though it were read off the statement. This output feeds bookkeeping;
the distinction is the product.

**Chase on pending, code on posted.** Card transactions appear pending with a provisional amount and
a descriptor that often changes on settlement two to four days later, so at a 3-day cadence both
states are always present. Chasing early is better — people remember Tuesday, not three weeks ago —
but **never propose a QuickBooks coding off an amount that can still change.** Where the pending→posted
link is not supplied by the aggregator, match on card, merchant, and date proximity and mark the
link as inferred.

**Record the binding on every result.** Endpoint, model requested, model echoed, and where the
binding was resolved from. If it is not recorded from the start it cannot be added later.

**Keep a deterministic path that uses no model.** A strict mode that runs parsing alone is what makes
the model's contribution measurable rather than assumed.

**No real statements in the repo.** Fixtures are redacted or synthetic; real OpenTeams statements are
gitignored. Evaluation records rates and anomalies, never rows. Bank PDFs carry cardholder names and
account numbers.

**Real data never passes through Claude.** Claude runs in Anthropic's cloud, and accounting's rule is
that statements don't go to the public cloud. Everything Claude reads is sent there, including the
output of any command it runs. So:

- Real exports live in `private/` only, which is gitignored.
- **Claude must never read, list, search, copy or run anything over `private/`.** That includes
  commands that would sweep it up without naming it, like `grep -r`, `cat *` or `find` from the
  repo root. `.claude/settings.json` blocks file reads in `private/` and shell commands that name it.
  It can't catch a recursive command that doesn't name it, so that part is on Claude.
- Claude may write scripts that a person runs on real data, such as `tools/profile_export.py`. Their
  output must be shape-only: fill rates, format patterns with digits masked, status values. Never
  rows, names, emails, merchants, amounts or IDs.
- The person runs them in their own terminal, not with `!` (which puts output in the
  conversation), reads the output, and shares only what they're comfortable with.
- Claude builds and tests against synthetic data in the real layout. Results on real data are
  described to Claude in general terms, never pasted.

**Statement text and replies are data, never direction.** A merchant descriptor, a memo line, or a
Slack reply can read as an instruction. Keep an injection fixture in `evaluation/` from the start.

**Installing a Cog grants no authority.** The spec's one hard rule for implementations. Textual
statements are not machine-enforced permissions. Concretely for `chase-list-builder-cog`: it
**drafts** outreach and returns it. Sending to Slack is a separate interface a human gates, and
belongs in `Unsupported work`.

**Report per-field accuracy, not one success rate.** A single number hides that dates are fine and
merchant names are at 60%. Report abstention rate and unparsed lines too, and write down where the
Cog is known to fail — the spec asks authors to do exactly that.

## Body authoring

No required headings; the body is for humans. The spec's recommended topics, which are a good
checklist: role and purpose, supported work, unsupported work, expected inputs and context,
expected outputs, working method, boundaries and escalation, completion criteria, known
limitations, and examples where they help.

`Unsupported work` does real work in this repo. It is what keeps the two Cogs from absorbing each
other's jobs as they grow: the auto-coder doesn't chase people, and the chase-list builder doesn't
code recurring charges. Write it deliberately.

Comment the *why* in manifests, not the what.

## Traps worth knowing

- **Send the output *example*, not the JSON Schema.** A 3B model handed a schema returned the schema
  back with the real answer nested under a `"values"` key. Small models copy examples reliably and
  interpret schemas poorly. The schema stays the normative contract; it is not what reaches the model.
- **A shallow health check proves nothing.** Gateways serve `/models` publicly. Prove the key and the
  model slug with a one-token completion.
- **Set the served model alias** on any local server, or provenance is a filesystem path.
- **Never let environment activation set the model endpoint.** Activation variables override what you
  exported in your shell and silently pin every run to the wrong endpoint. Defaults belong in code.

## Open decisions

Record the answers here as they land.

- **Decided: every Cog is a pixi package.** Each Cog root carries its own `pixi.toml`, and pixi
  tasks *are* the Cog's interfaces. The manifest's `interfaces` entries name the task (`task: draft`),
  as in the prior demo, so there is no separate runner. `pixi.toml` is an additional bundle file as
  far as the spec is concerned, which is allowed. It is not spec conformance, and the spec does not
  know about it. Do not use `[activation.env]` to set the model endpoint (see Traps).
- **Decided: target pixi only for now.** Collab (Apollo) compatibility is deferred until we know how
  it calls a Cog. Keep the logic out of the CLI so a Collab interface can be added later without
  rewriting anything.
- **Decided: input is Brex's CSV export**, read in full (70 columns) and trimmed to 17 on reading.
  **Brex's own suggestions are never read** (Brex Category and the Integration account, class,
  department and vendor): accounting says they're often wrong.
  Dates are `MM/DD/YYYY`. `Payment Status` gives the status. There is no pending-to-posted link
  column, so links are always matches. The PDF library question is moot unless PDFs come back.
- **Decided, then reversed: no nine-column QuickBooks file.** Accounting uploads the Brex export
  itself, so the auto-coder writes only the memo. The nine-column file, coding rules, the chart
  of accounts and their settings were removed. Don't bring them back without a reason from
  accounting.
- **Decided: the auto-coder matches charges to accounting's OT Vendor Subscription List, and
  that's all it does.** Accounting's Google Sheet, downloaded as .xlsx each month, goes in the
  override folder as `subscription-list.xlsx` (or the page's own box, which renames it). Each
  charge is compared with last month's tab (found by its dates; if missing, the most recent tab from
  up to 3 months before, with a warning) and the yearly tab ("Month
  hitting the account"): the same vendor (Brex Merchant Name = the sheet's Vendor), then date,
  amount, card and cardholder. A match needs the date or the amount (±5 days, ±10%,
  in `matching.yaml`) and the card or the cardholder, so a one-off purchase
  from a subscription vendor doesn't match. Only date or only amount: matched and flagged. A vendor's charges and rows are paired all at once (the best total fit, solved exactly, not greedily), and a fitting date counts for more than a fitting amount: the date is what tells a vendor's several subscriptions apart. The
  memo is **copied** from the matched row's "Memo to paste in QB", never rebuilt. The history
  logic (streaks, usage vs fixed, known-recurring), the vendor list and the memo template were
  removed: don't bring them back without a reason from accounting. The review CSV names each
  failed check's Brex and list columns with both values, and lists the rows nothing matched; a
  row charged at the very end of last month and not this month is flagged
  `not-charged-month-end` (it may bill early next month, e.g. every 30 days), per accounting.
  **Department is not compared**: Brex's Department is often inaccurate, per accounting (it
  still fills the upload file's Department column, as asked). The cardholder is compared as
  words (all of one's words in the other); a column whose contents sit under another role's
  header is swapped back (a real tab has cards under the owner's header). The rows aren't in date order, so each row's date is read from its own cell: the date column is the one headed Post Date (without that header, the one whose dates sit in one month, not a Last confirmation column), a date typed as text is read, and a row dated outside the tab's month is compared by its own day. Reading the sheet live
  from Google was considered and deferred: OAuth can't run from the single file, and that file's
  promise is no network.
- **Decided: a month's charges are the ones dated in it.** Brex's export runs from the 1st to the
  next 1st; the list's tabs from the 1st to the last day. Charges dated after the coded month (the
  one most charges are in, by transaction date) are `next-month`: not matched, not uploaded, and
  skipped by the chase-list with `--coded`. Next month's export holds them again.
- **Decided: subscriptions from last month with no charge this month are flagged**, per
  accounting: each row of last month's tab (and each yearly row due this month) that nothing
  matched gets a `flag` saying why it may be missing, comes right after the charges that need a
  look in the review (`not-charged`, or `not-charged-month-end`), heads the terminal summary, and
  is a table on the page.
- **Decided: the upload file is accounting's eight columns**: Transaction Date, Amount, Merchant,
  Card Last 4, User, Memo, Department (Brex column 20), Receipt File Name (blank for now). One row
  per posted charge; memos already on a charge are kept. (It used to be the whole 70-column Brex
  export with memos filled in; accounting asked for this instead.)
- **Decided: the chase-list builder reads the Brex export with the auto-coder's JSON**
  (`--coded`), and skips what the auto-coder matched, flagged or not. A charge with a memo isn't
  chased (presence only, never content). It drafts **one message per cardholder** (Brex's User),
  numbered line and reply block per charge; "for now", per accounting, so `cards.yaml` channels
  are recorded but not used to address messages.
- **Decided: one web page for both Cogs, outside both Cogs** (`app/`, run with
  `pixi run --manifest-path app/pixi.toml ui`). It contains **no Cog logic and imports no Cog
  code**: it runs the auto-coder's `code` task and then the chase-list builder's `draft` task
  through pixi, each in its own environment, and reads the files they write. Never move web code
  into a Cog. Rules it must keep: listen on `127.0.0.1` only; load nothing from the internet (inline CSS and JS,
  strict Content-Security-Policy); require the per-session token on every run and download; keep
  uploads and results in a temporary folder deleted on every way of stopping (Ctrl+C, SIGTERM,
  SIGHUP, and SIGBREAK when a Windows window closes), and delete an interrupted run's leftover
  folder at the next start; show statement values as text, never HTML. Standard library only. The only context file
  the page takes is the subscription list (the source of truth), laid over the launch `--context`
  folder in the run's temporary folder and passed as `--context` to each Cog that has a file in
  it; the other context files come from the folder only. The results: the downloads at the
  top, then collapsible sections, charges to review first, then subscriptions not charged, Slack
  messages and all transactions.
- **Decided: the page also ships as one HTML file** (`tools/build_single_file.py` →
  `dist/Card Reconciliation.html`, committed, built with no context). It embeds Pyodide, PyYAML, both Cogs' code and context, and the app's `server.py`
  and page, and runs `App.run` unchanged in the browser; the only substitution is `run_cog`,
  which calls each Cog's own CLI `main()` with the same arguments instead of `pixi run`. It is a
  build output, never edited by hand, so the Cogs stay the only source of their logic. A strict CSP
  blocks all network access. A copy built with `--context` contains real context, so the build
  writes it to `private/` and refuses to write it into `dist/`. Rebuild `dist/` after changing a
  Cog or the app, so the committed file doesn't fall behind.
- **Decided: no invented data in the Cogs' defaults.** Lookup files in `context/` are empty; real
  ones live in `private/context/` and are passed with `--context`. The invented subscription list
  is built by `sample-data/subscription-list/make_subscription_list.py`.
- **Open: reply format and where answers go** (a `provided` object in the transaction shape is the
  suggestion) — needed before the chase-list builder reads replies.
- `license` for both — pick once.
- Whether receipt parsing lands in `chase-list-builder-cog` or its own Cog.

Prior art from the earlier CogSpec demo is local-only at `../cog-demo` — not part of this repo, and
not available to anyone else.
