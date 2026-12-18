"""Run the cycle time CLI against synthetic Jira responses."""

import csv
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "jira_metrics"))
# pylint: disable=wrong-import-position,import-error
import cycle_time
import jira_utils


@pytest.fixture(autouse=True)
def configure(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["cycle_time.py", "--year", "2026", "--individuals-month", "2", "-csv"])
    for key in ("CYCLE_TIME_EXCLUDE_FIELDS", "CYCLE_TIME_EXCLUDE_LABELS", "CYCLE_TIME_ISSUE_TYPES"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("JIRA_LINK", "https://example.invalid")
    monkeypatch.setenv("USER_EMAIL", "test@example.invalid")
    monkeypatch.setenv("JIRA_API_KEY", "test")
    monkeypatch.setenv("JIRA_PROJECTS", "AA,BB")
    monkeypatch.setenv("COMPLETION_STATUSES", "released,done")
    jira_utils.reset_status_caches()
    yield
    jira_utils.reset_status_caches()


def rows():
    with Path("cycle_times.csv").open(encoding="utf-8") as stream:
        return list(csv.reader(stream))


def issue(index, **fields):
    project = "AA" if index <= 3 else "BB"
    return {
        "id": str(index),
        "key": f"{project}-{index}",
        "fields": {"project": {"key": project}, "assignee": {"displayName": "Alex"}, **fields},
    }


def history(index, hours):
    changes = [
        {"created": "2026-02-02T08:00:00+0000", "items": [{"field": "status", "toString": "Code Review"}]},
        {"created": f"2026-02-02T{8+hours:02}:00:00Z", "items": [{"field": "status", "toString": "Released"}]},
    ]
    if index == 3:
        changes.append({"created": "2026-02-04T08:00:00Z", "items": [{"field": "labels", "fromString": "auto"}]})
    if index == 4:
        changes.append(
            {"created": "2026-02-04T08:00:00Z", "items": [{"fieldId": "customfield_12345", "fromString": "Patch"}]}
        )
    if index == 5:
        changes[0]["created"] = 1770019200000  # 2026-02-02 08:00 UTC, bulk API milliseconds
        changes[1]["created"] = 1770022800000
    if index == 6:
        changes.pop(0)
    return {"issueId": str(index), "changeHistories": changes}


def jira_pages(monkeypatch, issues, histories):
    search = Mock()
    search.json.return_value = {"issues": issues}
    search.status_code = 200
    meta = Mock(status_code=200)
    meta.json.return_value = [{"id": "customfield_12345"}]
    get = Mock(side_effect=lambda url, **_: meta if url.endswith("/field") else search)
    monkeypatch.setattr(requests, "get", get)
    bulk = Mock(status_code=200)
    bulk.json.return_value = {"issueChangeLogs": histories}
    post = Mock(return_value=bulk)
    monkeypatch.setattr(requests, "post", post)
    return get, post


@pytest.mark.parametrize("types", [None, 'Task,Custom "Type"'])
def test_defaults_and_issue_type_override(monkeypatch, types):
    if types:
        monkeypatch.setenv("CYCLE_TIME_ISSUE_TYPES", types)
    ticket = issue(1)
    ticket["changelog"] = {
        "histories": [
            {"created": "2026-02-02T08:00:00.000+0000", "items": [{"field": "status", "toString": "Code Review"}]},
            {"created": "2026-02-02T16:00:00.000+0000", "items": [{"field": "status", "toString": "Released"}]},
        ]
    }
    get, post = jira_pages(monkeypatch, [ticket], [])
    cycle_time.main()
    clause = r'"Task", "Custom \"Type\""' if types else '"Task", "Bug", "Story", "Spike"'
    assert f"issueType in ({clause})" in get.call_args.kwargs["params"]["jql"]
    post.assert_not_called()
    assert rows()[-1] == ["All", "2026-02", "1.00", "1.00", "1"]


def test_comparison_console_and_csv(monkeypatch, capsys):
    monkeypatch.setenv("CATEGORY", "12345")
    monkeypatch.setenv("CYCLE_TIME_EXCLUDE_LABELS", "auto")
    monkeypatch.setenv("CYCLE_TIME_EXCLUDE_FIELDS", "CATEGORY:Patch")
    issues = [
        issue(1),
        issue(2),
        issue(3),
        issue(4),
        issue(5, labels=["auto"], customfield_12345={"value": "Patch"}),
        issue(6, labels=["auto"]),
        issue(1),
    ]
    histories = [history(i, hours) for i, hours in enumerate([6, 8, 1, 1, 1, 1], 1)]
    get, _ = jira_pages(monkeypatch, issues, histories)
    cycle_time.main()
    params = get.call_args.kwargs["params"]
    assert "customfield_12345" in params["fields"] and "labels" in params["fields"]
    assert "labels" not in params["jql"] and "customfield" not in params["jql"]
    output = capsys.readouterr().out
    assert "Retrieved: 6, Skipped: 1, Measured: 5, Excluded: 3, Remaining: 2" in output
    assert output.count("[EXCLUDED]") == 3
    assert "[EXCLUDED] AA-3 | Aa | 2026-02 | label=auto" in output
    assert "[EXCLUDED] BB-4 | Bb | 2026-02 | CATEGORY=Patch" in output
    assert "Alex | All measured: 2 tickets" in output
    assert "After exclusions: 0 tickets, median N/A, average N/A" in output
    assert "All measured: 5 tickets, median 0.12 days, average 0.42 days" in output
    assert "After exclusions: 2 tickets, median 0.88 days, average 0.88 days" in output
    assert rows()[1:] == [
        ["Aa", "2026-02", "0.75", "0.62", "3", "1", "2", "0.88", "0.88"],
        ["Bb", "2026-02", "0.12", "0.12", "2", "2", "0", "", ""],
        ["All", "2026-02", "0.12", "0.42", "5", "3", "2", "0.88", "0.88"],
    ]


def test_latest_completion_uses_report_month_for_bulk_timestamps(monkeypatch):
    monkeypatch.setenv("CYCLE_TIME_EXCLUDE_LABELS", "auto")

    # Thursday evening in Denver, Friday morning in UTC. A label was removed between releases.
    def epoch(hour):
        return int(datetime.fromisoformat(f"2026-05-01T{hour:02}:00:00+00:00").timestamp() * 1000)

    changes = [
        {"created": epoch(2), "items": [{"field": "status", "toString": "Code Review"}]},
        {"created": epoch(3), "items": [{"field": "status", "toString": "Released"}]},
        {"created": epoch(4), "items": [{"field": "labels", "fromString": "auto"}]},
        {"created": epoch(5), "items": [{"field": "status", "toString": "Done"}]},
    ]
    jira_pages(monkeypatch, [issue(1)], [{"issueId": "1", "changeHistories": changes}])
    cycle_time.main()
    assert rows()[-1] == ["All", "2026-04", "0.38", "0.38", "1", "0", "1", "0.38", "0.38"]


def test_empty_search_writes_only_comparison_header(monkeypatch):
    monkeypatch.setenv("CYCLE_TIME_EXCLUDE_LABELS", "auto")
    _, post = jira_pages(monkeypatch, [], [])
    cycle_time.main()
    post.assert_not_called()
    assert len(rows()) == 1
    assert rows()[0][5:] == [
        "Excluded Tickets",
        "Tickets After Exclusions",
        "Median Cycle Time After Exclusions (days)",
        "Average Cycle Time After Exclusions (days)",
    ]


@pytest.mark.parametrize("failure", ["search", "history", "unknown field"])
def test_invalid_or_incomplete_comparison_stops_export(monkeypatch, failure):
    monkeypatch.setenv("CATEGORY", "999" if failure == "unknown field" else "12345")
    monkeypatch.setenv("CYCLE_TIME_EXCLUDE_FIELDS", "CATEGORY:Patch")
    get, post = jira_pages(monkeypatch, [issue(1)], [history(1, 1)])
    if failure == "search":
        get.side_effect = [Mock(status_code=200, json=lambda: [{"id": "customfield_12345"}]), Mock(status_code=403)]
    if failure == "history":
        post.return_value.status_code = 403
    path = Path("cycle_times.csv")
    path.write_text("old data", encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        cycle_time.main()
    assert error.value.code != 0
    assert path.read_text(encoding="utf-8") == "old data"
