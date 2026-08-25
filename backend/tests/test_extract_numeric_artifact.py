"""Regex extractor that turns answer prose into a NumericArtifact (#277).

Conservative by contract: false negatives (missed numbers) are fine; false
positives (version numbers, dates, page refs, FY labels) must be filtered so the
verifier doesn't block on non-figures.
"""

from app.lib.agent.numeric_claims import _extract_numeric_artifact


def _values(text):
    return sorted(c.value for c in _extract_numeric_artifact(text).claims)


def test_extracts_dollar_amount():
    art = _extract_numeric_artifact("Revenue was $29.10 last quarter.")
    assert 29.1 in [c.value for c in art.claims]
    assert art.prose == "Revenue was $29.10 last quarter."


def test_extracts_percentage_and_ratio():
    assert 6.44 in _values("Margin held at 6.44% on a 29.1x multiple.")
    assert 29.1 in _values("Margin held at 6.44% on a 29.1x multiple.")


def test_claims_have_no_source():
    art = _extract_numeric_artifact("It traded at $42.00.")
    assert all(c.source is None for c in art.claims)


def test_filters_fiscal_year():
    assert _extract_numeric_artifact("Results for FY2024 were strong.").claims == []


def test_filters_version_number():
    assert _extract_numeric_artifact("Upgraded to v1.2 recently.").claims == []


def test_filters_page_reference():
    assert _extract_numeric_artifact("See page 3 of the filing.").claims == []


def test_filters_bare_year():
    assert _extract_numeric_artifact("Back in 2024 things changed.").claims == []


def test_no_numbers_is_empty():
    assert _extract_numeric_artifact("A purely qualitative answer.").claims == []
