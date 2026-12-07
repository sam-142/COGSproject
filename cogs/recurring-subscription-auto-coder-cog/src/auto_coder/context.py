"""Load and check what the auto-coder reads besides the export:

  matching.yaml           the tolerances for "roughly the same amount" and
                          "roughly the same date". Settings, so the defaults are real.
  subscription-list.xlsx  accounting's OT Vendor Subscription List. Never in
                          context/: only from an override folder (--context),
                          because it's real data.

Checked here, once, so a typo fails at load time instead of turning into a
quietly wrong match.
"""
import hashlib
from pathlib import Path

import yaml

COG_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIR = COG_ROOT / "context"
SETTINGS = "matching.yaml"
SUBSCRIPTION_LIST = "subscription-list.xlsx"
DEFAULTS = {"amount_tolerance_percent": 10, "date_tolerance_days": 5}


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


def _read(path):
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


def load(override_dir=None):
    """A file in `override_dir` replaces this Cog's default; the subscription
    list only ever comes from there."""
    check_override_dir(override_dir, [SETTINGS, SUBSCRIPTION_LIST])
    own = Path(override_dir) / SETTINGS if override_dir else None
    settings_path = own if own and own.exists() else DEFAULT_DIR / SETTINGS
    raw = _read(settings_path)
    settings = dict(DEFAULTS)
    for k in DEFAULTS:
        if k in raw:
            v = raw[k]
            if not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0:
                raise ContextError(f"{SETTINGS}: {k} must be a number of at least 0, not {v!r}")
            settings[k] = v

    sheet, sheet_version = None, {"version": "None", "status": "empty", "from": "default"}
    own = Path(override_dir) / SUBSCRIPTION_LIST if override_dir else None
    if own and own.exists():
        from auto_coder.subscription_list import SheetError, SubscriptionList
        try:
            sheet = SubscriptionList.read(own)
        except SheetError as e:
            raise ContextError(f"{SUBSCRIPTION_LIST} {e}") from None
        sheet_version = {"version": hashlib.sha256(own.read_bytes()).hexdigest()[:12],
                         "status": "real", "from": "override"}

    return {
        "settings": settings,
        # The whole spreadsheet; core picks last month's tab once it knows the month.
        "subscription_list": sheet,
        # Recorded on every run, so a result says what it was matched against.
        "versions": {
            "matching": {"version": str(raw.get("version")), "status": raw.get("status", "unspecified"),
                         "from": "override" if settings_path.parent != DEFAULT_DIR else "default"},
            "subscription-list": sheet_version,
        },
    }
