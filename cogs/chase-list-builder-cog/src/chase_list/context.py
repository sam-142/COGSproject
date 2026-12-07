"""Load and check the files in context/: cards, chase policy and the message
template.

Everything is checked once, at load, so a typo fails the run instead of
producing a message with a broken placeholder or a card routed nowhere.
"""
import string
from pathlib import Path

import yaml

COG_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIR = COG_ROOT / "context"
TEMPLATE_NAME = "message-template.md"

# One message per person. The template has three parts, split by these two
# lines: the opening, one line per charge (repeated), and the closing.
EACH_CHARGE = "--- each charge ---"
AFTER_CHARGES = "--- after the charges ---"
# What each part may use. See context/README.md.
PLACEHOLDERS = {
    "opening": {"cardholder", "count", "charges"},
    "charge": {"n", "card_last4", "merchant", "descriptor", "vendor", "amount", "currency",
               "original_amount", "date", "status", "status_note", "transaction_id"},
    "closing": {"cardholder", "count", "charges", "questions", "reply_form"},
}


class ContextError(ValueError):
    pass


def check_override_dir(override_dir, names):
    """Fail loudly instead of silently falling back to the defaults."""
    if override_dir is None:
        return
    d = Path(override_dir)
    if d.is_file():
        raise ContextError(f"--context takes a folder, not a file: use --context {d.parent}")
    if not d.is_dir():
        raise ContextError(f"--context folder not found: {d}")
    if not any((d / n).exists() for n in names):
        raise ContextError(f"--context folder {d} has none of: {', '.join(names)}")


def _pick(override_dir, filename):
    """The override folder's copy of a file if it has one, else this Cog's default."""
    own = Path(override_dir) / filename if override_dir else None
    return own if own and own.exists() else DEFAULT_DIR / filename


def _yaml(path):
    if not path.exists():
        raise ContextError(f"missing context file {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        where = f" (line {mark.line + 1})" if mark else ""
        raise ContextError(f"{path.name} isn't valid YAML{where}") from None
    except UnicodeDecodeError:
        raise ContextError(f"{path.name} isn't a text file") from None
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ContextError(f"{path.name} should be a set of `key: value` settings, not a {type(data).__name__}")
    return data


def load_template(path):
    """-> {"opening": ..., "charge": ..., "closing": ...}, each checked."""
    path = Path(path)
    if not path.exists():
        raise ContextError(f"missing message template {path}")
    lines = path.read_text(encoding="utf-8").splitlines()
    marks = [i for i, line in enumerate(lines) if line.strip() in (EACH_CHARGE, AFTER_CHARGES)]
    if [lines[i].strip() for i in marks] != [EACH_CHARGE, AFTER_CHARGES]:
        raise ContextError(f"{path.name}: needs a line `{EACH_CHARGE}` and then a line `{AFTER_CHARGES}`, "
                           "splitting the opening, the line for each charge, and the closing")
    a, b = marks
    parts = {"opening": "\n".join(lines[:a]).strip("\n"), "charge": "\n".join(lines[a + 1:b]).strip("\n"),
             "closing": "\n".join(lines[b + 1:]).strip("\n")}
    for name, text in parts.items():
        try:
            used = {field for _, field, _, _ in string.Formatter().parse(text) if field is not None}
        except ValueError as e:
            raise ContextError(f"{path.name}: {e} (write {{{{ or }}}} for a literal brace)") from e
        unknown = used - PLACEHOLDERS[name]
        if unknown:
            raise ContextError(f"{path.name}: unknown placeholder(s) in the {name}: {', '.join(sorted(unknown))}; "
                               f"allowed there: {', '.join(sorted(PLACEHOLDERS[name]))}")
    if not parts["charge"]:
        raise ContextError(f"{path.name}: the line for each charge is empty")
    return parts


def load(override_dir=None, template_path=None):
    """Read the context files. A file in `override_dir` replaces this Cog's
    default, file by file, so real cards, policy or template can live outside
    the repo, in private/. `template_path` wins over both."""
    check_override_dir(override_dir, ["cards.yaml", "chase-policy.yaml", TEMPLATE_NAME])
    sources = {name: _pick(override_dir, f"{name}.yaml") for name in ("cards", "chase-policy")}
    raw = {name: _yaml(path) for name, path in sources.items()}

    cards = {}
    for c in raw["cards"].get("cards", []):
        last4 = str(c["last4"])
        if last4 in cards:
            raise ContextError(f"cards: {last4} listed twice")
        cards[last4] = {"cardholder": c.get("cardholder"), "channel": c.get("channel"),
                        "users": list(c.get("users") or []), "shared": bool(c.get("shared"))}

    policy = raw["chase-policy"]
    ask_for = policy.get("ask_for") or []
    if not ask_for:
        raise ContextError("chase-policy: ask_for is empty, so messages would ask nothing")
    for item in ask_for:
        if item.get("skip_if") not in (None, "receipt_attached"):
            raise ContextError(f"chase-policy: unknown skip_if {item['skip_if']!r}")

    template_path = Path(template_path) if template_path else _pick(override_dir, TEMPLATE_NAME)
    return {
        "cards": cards,
        "policy": {
            "skip_refunds": bool(policy.get("skip_refunds", True)),
            "skip_coded_by_auto_coder": bool(policy.get("skip_coded_by_auto_coder", True)),
            "skip_when_receipt_and_memo": bool(policy.get("skip_when_receipt_and_memo", False)),
            "skip_when_memo": bool(policy.get("skip_when_memo", True)),
            "subscription_memo_marker": str(policy.get("subscription_memo_marker") or ""),
            "ask_for": ask_for,
        },
        "template": load_template(template_path),
        "template_file": template_path.name,
        "versions": {name: {"version": str(raw[name].get("version")),
                            "status": raw[name].get("status", "unspecified"),
                            "from": "override" if sources[name].parent != DEFAULT_DIR else "default"}
                     for name in raw},
    }
