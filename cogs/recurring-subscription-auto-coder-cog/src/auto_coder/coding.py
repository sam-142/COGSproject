"""Decide each charge's memo from its match on the subscription list.

    ready             posted and matched: the memo is last month's (or the yearly
                      tab's) "Memo to paste in QB" for that row
    waiting-for-post  matched, but pending: the amount can still change, so no
                      memo until it posts
    not-included      no match (not a subscription), a refund, or declined
    next-month        dated after the month being coded (Brex's export runs to
                      the 1st of the next month): next month's run codes it

A memo already on the Brex charge is never overwritten. A match that was
flagged (amount off by more than the tolerance, date off, another card) still
gets its memo; the flag is a note for a person in the review file.
"""
from cog_transactions.shape import infer


def propose(transactions):
    for tx in transactions:
        p, m = tx["parsed"], tx["inferred"]["match"]
        if m["outcome"] == "next-month":
            coding = {"status": "next-month", "source": "none", "reason": m["reason"]}
        elif m["status"] == "unmatched":
            coding = {"status": "not-included", "source": "none", "reason": m["reason"]}
        elif p["status"] == "pending":
            coding = {"status": "waiting-for-post", "source": "none",
                      "reason": "pending: the amount can still change"}
        else:
            existing = (p["memo"] or "").strip()
            coding = {
                "status": "ready",
                # export: the memo was already on the charge and is kept;
                # context: copied from the subscription list.
                "source": "export" if existing else "context",
                "memo": existing or m["memo"],
                "review": "; ".join(m["flags"]) or None,
            }
        infer(tx, "coding", coding)
