# context

Files the code reads directly. Edit them; nothing needs rebuilding.

| File | What it controls |
|---|---|
| `cards.yaml` | each card's channel and users. Empty: real cards go in an override folder (`--context`). Messages go to each person for now, so channels are recorded but not used |
| `chase-policy.yaml` | which charges are chased (`skip_when_memo`, `subscription_memo_marker`, refunds, `--coded` subscriptions) and what each message asks for |
| `message-template.md` | the wording of every drafted message |
| `transaction.schema.json` | the transaction shape. **Shared** with the auto-coder; keep the copies identical |
| `output-schema.json`, `output-example.json` | this Cog's output contract, and a short example of it |

## Editing the message template

Each person gets one message covering all of their charges. `message-template.md` has three parts,
split by two marker lines that must stay exactly as they are:

```
Hi {cardholder}, ...            <- the opening
--- each charge ---
{n}. {merchant}, {amount} ...    <- repeated for each charge, numbered
--- after the charges ---
For each one, ...                <- the closing, with the questions and reply form
```

Placeholders are in `{braces}`. Each part has its own:

| Placeholder | Becomes | Opening | Each charge | Closing |
|---|---|---|---|---|
| `{cardholder}` | Brex `User`; `name not on the export` if blank | yes | | yes |
| `{count}` | how many charges the message covers: `3` | yes | | yes |
| `{charges}` | `charge` or `charges`, to match the count | yes | | yes |
| `{n}` | the charge's number in this message: `1`, `2`… | | yes | |
| `{merchant}` | Brex's cleaned-up merchant name, e.g. `Delta Air Lines` | | yes | |
| `{descriptor}` | the raw statement descriptor, e.g. `DELTA AIR 0062384719263` | | yes | |
| `{vendor}` | the vendor id, e.g. `delta-air-lines` | | yes | |
| `{card_last4}` | `1290`; `????` if blank | | yes | |
| `{amount}`, `{currency}` | `684.40`, `USD` | | yes | |
| `{original_amount}` | ` (originally 398.00 GBP)` when the original currency differs, otherwise empty | | yes | |
| `{date}` | `2026-09-10` | | yes | |
| `{status}` | `posted` or `pending` | | yes | |
| `{status_note}` | for pending charges, a note that the amount may still change; otherwise empty | | yes | |
| `{transaction_id}` | `tx_0910c` | | yes | |
| `{questions}` | the questions from `chase-policy.yaml` that any of the charges needs, one bullet each | | | yes |
| `{reply_form}` | the fill-in form: a numbered block per charge, `1. ref: <transaction id>` then a line per question | | | yes |

A placeholder that isn't allowed in its part stops the run with an error naming it, so a typo can't
send a message with `{amonut}` in it. To print a literal brace, double it: `{{` or `}}`.

The memo is deliberately not available. It's free text that can say anything, and the person
who wrote it doesn't need it read back to them.

`--template PATH` uses a different template for one run.
