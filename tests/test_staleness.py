from app.services.staleness_service import diff_summary


def test_numeric_threshold_change_is_high_severity_even_if_small_edit():
    d = diff_summary(
        "2.2 Cuff Pressure Safety Limit",
        "The device enforces a hard safety ceiling of 280 mmHg cuff pressure.",
        "2.2 Cuff Pressure Safety Limit",
        "The device enforces a hard safety ceiling of 300 mmHg cuff pressure.",
    )
    assert d.changed is True
    assert d.severity == "high"
    assert "280" in d.changed_numbers and "300" in d.changed_numbers


def test_pure_wording_change_with_no_numbers_is_low_or_medium_not_high():
    d = diff_summary(
        "1.2 Indications", "Contraindicated for patients with severe arrhythmia.",
        "1.2 Indications", "Contraindicated for patients with significant arrhythmia.",
    )
    assert d.changed is True
    assert d.severity in ("low", "medium")
    assert d.changed_numbers == []


def test_identical_text_is_not_changed():
    d = diff_summary("x", "same body text here", "x", "same body text here")
    assert d.changed is False
    assert d.severity == "none"


def test_heavily_rewritten_paragraph_with_no_numbers_is_medium_not_high():
    old = "The cuff must be positioned over the brachial artery for accurate readings."
    new = "Place the sensor band directly above the elbow joint to obtain reliable results."
    d = diff_summary("3.2", old, "3.2", new)
    assert d.changed is True
    assert d.changed_numbers == []
    assert d.severity == "medium"
