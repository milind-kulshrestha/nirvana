"""Unit tests for portfolio account-type derivation and fuzzy resolution."""

import pytest

from app.lib.portfolio_match import derive_account_type, resolve_accounts


@pytest.mark.parametrize(
    "name,expected",
    [
        ("ROTH IRA", "Roth IRA"),
        ("Jane Doe - Roth IRA", "Roth IRA"),
        ("TRADITIONAL IRA", "Traditional IRA"),
        ("IRA", "Traditional IRA"),
        ("Rollover IRA", "Rollover IRA"),
        ("SEP-IRA", "SEP IRA"),
        ("SIMPLE IRA", "SIMPLE IRA"),
        ("401(k) Plan", "401(k)"),
        ("My 403B", "403(b)"),
        ("Health Savings Account", "HSA"),
        ("HSA", "HSA"),
        ("529 College Savings", "529"),
        ("Joint Brokerage", "Joint"),  # Joint checked before Individual/Brokerage
        ("UTMA Custodial", "Custodial"),
        ("Family Trust", "Trust"),
        ("Individual Brokerage", "Individual"),
        ("Brokerage", "Individual"),
        ("", None),
        (None, None),
        ("Some Random Account", None),
    ],
)
def test_derive_account_type(name, expected):
    assert derive_account_type(name) == expected


@pytest.fixture
def accounts():
    return [
        {"number": "X1111", "name": "John Roth IRA", "type": "Roth IRA"},
        {"number": "X2222", "name": "John Traditional IRA", "type": "Traditional IRA"},
        {"number": "X3333", "name": "Joint Brokerage", "type": "Individual"},
    ]


def test_resolve_by_account_number_exact(accounts):
    res = resolve_accounts(accounts, account_number="X1111")
    assert [a["number"] for a in res["matched"]] == ["X1111"]


def test_resolve_by_account_number_suffix(accounts):
    res = resolve_accounts(accounts, account_number="2222")
    assert [a["number"] for a in res["matched"]] == ["X2222"]


def test_resolve_by_type(accounts):
    res = resolve_accounts(accounts, account_type="Roth IRA")
    assert [a["number"] for a in res["matched"]] == ["X1111"]


def test_resolve_by_type_derived_from_loose_input(accounts):
    # "roth" derives to Roth IRA
    res = resolve_accounts(accounts, account_type="roth")
    assert [a["number"] for a in res["matched"]] == ["X1111"]


def test_resolve_fuzzy_name(accounts):
    res = resolve_accounts(accounts, account_name="my roth")
    assert [a["number"] for a in res["matched"]] == ["X1111"]


def test_resolve_name_brokerage(accounts):
    res = resolve_accounts(accounts, account_name="brokerage")
    assert [a["number"] for a in res["matched"]] == ["X3333"]


def test_resolve_name_retirement_matches_all_iras(accounts):
    # "retirement" hint maps to IRA family; returns all matching accounts
    res = resolve_accounts(accounts, account_name="retirement")
    nums = {a["number"] for a in res["matched"]}
    assert nums == {"X1111", "X2222"}


def test_resolve_zero_match_returns_empty(accounts):
    res = resolve_accounts(accounts, account_type="401(k)")
    assert res["matched"] == []
    assert len(res["candidates"]) == 3


def test_resolve_no_filters_returns_all(accounts):
    res = resolve_accounts(accounts)
    assert len(res["matched"]) == 3
