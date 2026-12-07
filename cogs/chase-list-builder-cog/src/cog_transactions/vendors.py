"""Merchant -> one vendor id, from Brex's Merchant Name.

Brex's cleaned-up Merchant Name is the vendor: it's also what accounting's OT
Vendor Subscription List calls the vendor. Charges from the same merchant group
under one id across exports (`Amazon Web Services` -> `amazon-web-services`).

There is no vendor list: accounting's own spreadsheet is the list of what
matters. The memo is never looked at: it is free text a cardholder typed and can
say anything, including things written to look like instructions.
"""
import re

from cog_transactions.shape import infer


def slug(name):
    """'Amazon Web Services' -> 'amazon-web-services'."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def identify(transactions):
    """Set inferred.vendor on each transaction. Returns the descriptors of
    charges with no Merchant Name, which therefore have no vendor."""
    unmatched = set()
    for tx in transactions:
        name = tx["parsed"].get("merchant_name")
        if name and slug(name):
            infer(tx, "vendor", {"id": slug(name), "source": "export"})
        else:
            infer(tx, "vendor", {"id": None, "source": "none", "reason": "no Merchant Name on the export"})
            unmatched.add(tx["parsed"]["merchant_descriptor"])
    return sorted(unmatched)
