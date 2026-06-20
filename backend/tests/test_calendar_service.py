"""Tests for app.lib.calendar_service — fetchers, classifier, refresh."""

import pytest

from app.lib import calendar_service


# ---------------------------------------------------------------------------
# Importance classifier
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "title",
    [
        "Consumer Price Index",
        "Employment Situation",
        "Gross Domestic Product",
        "Producer Price Index",
        "Personal Income and Outlays",
        "FOMC Press Conference",
    ],
)
def test_high_importance_releases(title):
    assert calendar_service.classify_importance(title) == "high"


@pytest.mark.parametrize(
    "title",
    [
        "Wholesale Trade",
        "Beige Book",
        "New Residential Sales",
        "",
    ],
)
def test_non_high_releases_default_medium(title):
    assert calendar_service.classify_importance(title) == "medium"


def test_classifier_is_case_insensitive():
    assert calendar_service.classify_importance("consumer price index") == "high"
    assert calendar_service.classify_importance("FOMC") == "high"
