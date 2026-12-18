"""Cycle time settings and historical matching."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "jira_metrics"))
# pylint: disable=wrong-import-position,import-error
from cycle_time_exclusions import exclusion_reason, read_settings
from jira_selectors import ReportError, normalize_changelog, parse_jira_timestamp


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("CYCLE_TIME_ISSUE_TYPES", "Story, "),
        ("CYCLE_TIME_EXCLUDE_LABELS", ""),
        ("CYCLE_TIME_EXCLUDE_FIELDS", "12345:Patch"),
        ("CYCLE_TIME_EXCLUDE_FIELDS", "CATEGORY"),
        ("CYCLE_TIME_EXCLUDE_FIELDS", "CATEGORY: "),
        ("CYCLE_TIME_EXCLUDE_FIELDS", "MISSING_FIELD:Patch"),
        ("CYCLE_TIME_EXCLUDE_FIELDS", "INVALID_FIELD:Patch"),
    ],
)
def test_invalid_rule_stops_report(monkeypatch, name, value):
    monkeypatch.setenv("CATEGORY", "12345")
    monkeypatch.setenv("INVALID_FIELD", "private-value")
    monkeypatch.delenv("MISSING_FIELD", raising=False)
    monkeypatch.setenv(name, value)
    with pytest.raises(ReportError) as error:
        read_settings()
    assert "private-value" not in str(error.value)


def test_excludes_at_completion_by_exact_label_or_field(monkeypatch):
    monkeypatch.setenv("CATEGORY", "12345")
    monkeypatch.setenv("SOURCE", "12346")
    monkeypatch.setenv("CYCLE_TIME_EXCLUDE_LABELS", " Auto , routine")
    monkeypatch.setenv("CYCLE_TIME_EXCLUDE_FIELDS", "CATEGORY:Maintenance, Patch ; SOURCE: Bot")
    settings = read_settings()
    end = parse_jira_timestamp("2026-02-02T09:00:00Z")
    fields = {"labels": ["automation"], "customfield_12345": None}
    issue = {"fields": fields}
    assert exclusion_reason(issue, [], end, settings) is None
    fields["customfield_12346"] = {"value": " bot "}
    assert "SOURCE" in exclusion_reason(issue, [], end, settings)
    fields.pop("customfield_12346")
    changes = normalize_changelog(
        [
            {"created": "2026-02-02T09:00:00Z", "items": [{"field": "labels", "fromString": "auto"}]},
            {"created": "2026-02-02T10:00:00Z", "items": [{"fieldId": "customfield_12345", "fromString": "PATCH"}]},
        ]
    )
    assert "CATEGORY" in exclusion_reason(issue, changes, end, settings)
    fields["labels"] = [" Auto "]
    assert "auto" in exclusion_reason(issue, [], end, settings).lower()
