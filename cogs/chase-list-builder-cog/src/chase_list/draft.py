"""One message per person: every charge being chased, grouped by cardholder
(Brex's User), filled into the message template.

The template has three parts: an opening, a line repeated for each charge
(numbered), and a closing with the questions and a reply form that has a
numbered block per charge, so replies can be read back charge by charge.

Values from the export are inserted as text and never interpreted. They are
also defused for Slack: a descriptor containing `@channel` or `<!here>` would
otherwise ping a whole channel when the draft is pasted in.
"""
from cog_transactions.vendors import slug

NO_NAME = "name not on the export"


def _defuse(value):
    return (str(value).replace("@", "(at)").replace("<", "‹").replace(">", "›")
            .replace("`", "'"))


def _charge_values(n, tx):
    p, inf = tx["parsed"], tx["inferred"]
    # Brex fills Original Amount on every row; it's only worth saying when the
    # charge was in another currency.
    foreign = p["original_currency"] and p["original_currency"] != p["currency"]
    original = (f" (originally {p['original_amount']:,.2f} {p['original_currency']})"
                if foreign and p["original_amount"] is not None else "")
    values = {
        "n": str(n),
        "card_last4": p["card_last4"] or "????",
        "merchant": p["merchant_name"] or p["merchant_descriptor"],
        "descriptor": p["merchant_descriptor"],
        "vendor": inf["vendor"]["id"] or p["merchant_name"] or p["merchant_descriptor"],
        "amount": f"{p['amount']:,.2f}",
        "currency": p["currency"] or "",
        "original_amount": original,
        "date": p["transaction_date"].isoformat(),
        "status": p["status"],
        "status_note": " (pending: the amount may change when it settles)" if p["status"] == "pending" else "",
        "transaction_id": tx["id"],
    }
    # Defuse what came from the export.
    for k in ("merchant", "descriptor", "vendor", "currency", "transaction_id"):
        values[k] = _defuse(values[k])
    return values


def _message(name, txs, ctx):
    by_key = {q["key"]: q for q in ctx["policy"]["ask_for"]}
    asked = [k for k in by_key if any(k in tx["inferred"]["chase"]["ask_for"] for tx in txs)]
    form = []
    for n, tx in enumerate(txs, start=1):
        form.append(f"{n}. ref: {_defuse(tx['id'])}")
        form += [f"   {k}:" for k in tx["inferred"]["chase"]["ask_for"]]
    shared = {"cardholder": _defuse(name or NO_NAME), "count": str(len(txs)),
              "charges": "charge" if len(txs) == 1 else "charges",
              "questions": "\n".join(f"• {by_key[k]['question']}" for k in asked),
              "reply_form": "\n".join(form)}
    t = ctx["template"]
    lines = [t["charge"].format_map(_charge_values(n, tx)) for n, tx in enumerate(txs, start=1)]
    opening = t["opening"].format_map({k: shared[k] for k in ("cardholder", "count", "charges")})
    closing = t["closing"].format_map(shared)
    return "\n\n".join(part for part in (opening, "\n".join(lines), closing) if part).strip() + "\n"


def drafts(transactions, ctx):
    groups = {}
    for tx in transactions:
        if tx["inferred"]["chase"]["status"] in ("draft", "needs-routing"):
            groups.setdefault(tx["parsed"]["cardholder"] or "", []).append(tx)
    out = []
    # People in name order; charges in date order. Charges with no name come first,
    # since a person has to decide who to ask.
    for name in sorted(groups, key=lambda n: (n != "", n.lower())):
        txs = sorted(groups[name], key=lambda tx: (tx["parsed"]["transaction_date"], tx["id"]))
        out.append({
            "id": f"draft-{slug(name) or 'no-name'}",
            "to": name or None,
            "needs_routing": not name,
            "transaction_ids": [tx["id"] for tx in txs],
            "text": _message(name, txs, ctx),
        })
    return out
