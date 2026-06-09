"""Derive and fuzzy-match brokerage account types from account names.

Humans rarely know their account numbers — they say "my Roth IRA" or
"my brokerage". This module turns a free-form account name into a canonical
account *type* at import time, and resolves loose name/type references from the
agent back to concrete accounts.

Used by:
- `app/lib/portfolio_csv.py` — `derive_account_type` at parse time.
- `app/lib/agent/builtin_tools.py` — `resolve_accounts` in the portfolio tools.
"""

import re
import string

# Canonical type labels, with the substrings that imply them. Order matters:
# qualified IRA variants must be checked before the bare "IRA" fallback, and
# "brokerage"/"individual" is the last resort before giving up.
_TYPE_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("Roth IRA", ("ROTH",)),
    ("Rollover IRA", ("ROLLOVER",)),
    ("SEP IRA", ("SEP",)),
    ("SIMPLE IRA", ("SIMPLE",)),
    ("Traditional IRA", ("TRADITIONAL IRA", "TRADITIONAL", "IRA")),
    ("401(k)", ("401",)),
    ("403(b)", ("403",)),
    ("HSA", ("HSA", "HEALTH SAVINGS")),
    ("529", ("529",)),
    ("Joint", ("JOINT",)),
    ("Custodial", ("CUSTODIAL", "UTMA", "UGMA")),
    ("Trust", ("TRUST",)),
    ("Individual", ("INDIVIDUAL", "BROKERAGE", "TAXABLE")),
]

# Loose natural-language hints the agent might use that don't appear verbatim in
# account names. Each maps a query phrase to substrings that should appear in a
# matched account's *type* — a family, so "retirement" hits every IRA/401k/403b.
_FAMILY_HINTS: list[tuple[tuple[str, ...], tuple[str, ...]]] = [
    (("RETIREMENT",), ("IRA", "401", "403")),
    (("TAXABLE",), ("INDIVIDUAL", "JOINT")),
]

_JACCARD_THRESHOLD = 0.5


def _upper_alnum(s: str) -> str:
    """Uppercase and collapse to space-separated alphanumeric tokens."""
    return re.sub(r"[^A-Z0-9]+", " ", (s or "").upper()).strip()


def _normalize(s: str | None) -> str:
    """Uppercase, strip all non-alphanumerics — for equality matching."""
    return re.sub(r"[^A-Z0-9]+", "", (s or "").upper())


def derive_account_type(account_name: str | None) -> str | None:
    """Map a brokerage account name to a canonical account-type label.

    Returns None when nothing recognizable is present (e.g. an empty name).
    """
    name = _upper_alnum(account_name)
    if not name:
        return None
    for label, needles in _TYPE_RULES:
        for needle in needles:
            if needle in name:
                return label
    return None


def _tokenize(text: str) -> set[str]:
    """Punctuation-free, lowercased token set (words longer than 2 chars)."""
    translator = str.maketrans("", "", string.punctuation)
    words = (text or "").translate(translator).lower().split()
    return {w for w in words if len(w) > 2}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def _name_matches(query: str, account: dict) -> bool:
    """True if `query` plausibly refers to this account by name or type."""
    name = account.get("name") or ""
    atype = _normalize(account.get("type"))
    qn = _normalize(query)
    nn = _normalize(name)
    if qn and nn and (qn in nn or nn in qn):
        return True
    if _jaccard(_tokenize(query), _tokenize(name)) >= _JACCARD_THRESHOLD:
        return True
    # Query that derives to a concrete type (e.g. "roth") matches that type.
    implied = derive_account_type(query)
    if implied and atype and _normalize(implied) == atype:
        return True
    # Loose family phrases (e.g. "retirement") match a whole type family.
    q = _upper_alnum(query)
    for needles, families in _FAMILY_HINTS:
        if any(n in q for n in needles) and atype:
            if any(_normalize(f) in atype for f in families):
                return True
    return False


def resolve_accounts(
    accounts: list[dict],
    *,
    account_number: str | None = None,
    account_name: str | None = None,
    account_type: str | None = None,
) -> dict:
    """Resolve loose account references to concrete accounts.

    `accounts` is a list of ``{"number", "name", "type"}`` dicts. Each provided
    filter narrows the set (logical AND across the different filter kinds);
    within a kind the match is fuzzy. Returns
    ``{"matched": [...], "candidates": [...]}`` where ``candidates`` is always
    the full input list (for graceful "did you mean" responses) and ``matched``
    holds every account passing the filters — multi-match returns all of them.
    """
    matched = list(accounts)

    if account_number:
        num = account_number.strip()
        matched = [
            a
            for a in matched
            if a.get("number") and (a["number"] == num or a["number"].endswith(num))
        ]

    if account_type:
        want = _normalize(derive_account_type(account_type) or account_type)
        matched = [
            a for a in matched if a.get("type") and _normalize(a["type"]) == want
        ]

    if account_name:
        matched = [a for a in matched if _name_matches(account_name, a)]

    return {"matched": matched, "candidates": list(accounts)}
