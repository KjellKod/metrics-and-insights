"""Run the individual metrics CLI against synthetic Jira responses."""

import csv
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "jira_metrics"))
# pylint: disable=wrong-import-position,import-error
import individual
import jira_utils

POINTS = "customfield_10016"


@pytest.fixture(autouse=True)
def configure(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["individual.py", "-project", "AA", "--year", "2026", "-csv"])
    for key in ("CYCLE_TIME_EXCLUDE_FIELDS", "CYCLE_TIME_EXCLUDE_LABELS", "CYCLE_TIME_ISSUE_TYPES"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("JIRA_LINK", "https://example.invalid")
    monkeypatch.setenv("USER_EMAIL", "test@example.invalid")
    monkeypatch.setenv("JIRA_API_KEY", "test")
    monkeypatch.setenv("COMPLETION_STATUSES", "released,done")
    monkeypatch.setattr(individual, "CUSTOM_FIELD_STORYPOINTS", "10016")
    monkeypatch.setattr(jira_utils, "CUSTOM_FIELD_STORYPOINTS", "10016")
    jira_utils.reset_status_caches()
    yield
    jira_utils.reset_status_caches()


def issue(index, assignee, points, **fields):
    return {
        "id": str(index),
        "key": f"AA-{index}",
        "fields": {
            "project": {"key": "AA"},
            "assignee": {"displayName": assignee},
            "status": {"name": "Released"},
            POINTS: points,
            **fields,
        },
    }


STATUS_CHANGES = [
    {"created": "2026-02-02T08:00:00.000+0000", "items": [{"field": "status", "toString": "Code Review"}]},
    {"created": "2026-02-03T08:00:00.000+0000", "items": [{"field": "status", "toString": "Released"}]},
]


def jira_pages(monkeypatch, issues, histories):
    search = Mock(status_code=200)
    search.json.return_value = {"issues": issues}
    meta = Mock(status_code=200)
    meta.json.return_value = [{"id": "customfield_12345"}]
    get = Mock(side_effect=lambda url, **_: meta if url.endswith("/field") else search)
    monkeypatch.setattr(requests, "get", get)
    bulk = Mock(status_code=200)
    bulk.json.return_value = {"issueChangeLogs": histories}
    post = Mock(return_value=bulk)
    monkeypatch.setattr(requests, "post", post)
    return get, post


def csv_blocks():
    with Path("AA_individual_metrics.csv").open(encoding="utf-8") as stream:
        rows = list(csv.reader(stream))
    return [row for row in rows if row]


def test_exclusions_show_all_excluded_and_remaining(monkeypatch, capsys):
    monkeypatch.setenv("CATEGORY", "12345")
    monkeypatch.setenv("CYCLE_TIME_EXCLUDE_FIELDS", "CATEGORY:Patch")
    patch = {"customfield_12345": {"value": "Patch"}}
    issues = [issue(1, "Alex", 3), issue(2, "Alex", 1, **patch), issue(3, "Bo", 2, **patch)]
    histories = [{"issueId": str(i), "changeHistories": STATUS_CHANGES} for i in (1, 2, 3)]
    get, _ = jira_pages(monkeypatch, issues, histories)

    individual.main()

    search_params = next(c.kwargs["params"] for c in get.call_args_list if "jql" in c.kwargs.get("params", {}))
    assert "status" in search_params["fields"] and POINTS in search_params["fields"]
    output = capsys.readouterr().out
    assert "Exclusions on: CATEGORY=patch" in output
    assert output.count("[EXCLUDED]") == 2
    assert "[EXCLUDED] AA-3 | AA | 2026-02 | Bo | CATEGORY=Patch" in output
    # Bo has only excluded tickets: not a member in the monthly team view, so averages use Alex alone.
    assert "Average Tickets per Member: 1.00" in output
    assert "Bo: Points" not in output
    assert (
        "Total (Year): 3 tickets, 6 points | excluded 2 tickets, 3 points | after exclusions 1 tickets, 3 points"
        in output
    )
    assert "Bo: 1 tickets, 2 points | excluded 1 tickets, 2 points | after exclusions 0 tickets, 0 points" in output
    assert csv_blocks() == [
        ["Assignee Released Points", "2026 Feb"],
        ["Alex", "4"],
        ["Bo", "2"],
        ["Assignee Released Tickets", "2026 Feb"],
        ["Alex", "2"],
        ["Bo", "1"],
        ["Assignee Released Points (after exclusions)", "2026 Feb"],
        ["Alex", "3"],
        ["Bo", "0"],
        ["Assignee Released Tickets (after exclusions)", "2026 Feb"],
        ["Alex", "1"],
        ["Bo", "0"],
    ]


def test_without_settings_output_and_csv_are_unchanged(monkeypatch, capsys):
    tickets = []
    for index, (assignee, points) in enumerate([("Alex", 3), ("Bo", 2)], 1):
        ticket = issue(index, assignee, points)
        ticket["changelog"] = {"histories": STATUS_CHANGES}
        tickets.append(ticket)
    _, post = jira_pages(monkeypatch, tickets, [])

    individual.main()

    post.assert_not_called()
    output = capsys.readouterr().out
    assert "Exclusions on" not in output and "[EXCLUDED]" not in output
    assert "Total Completed Tickets (Year): 2" in output
    assert "  Alex: 1 tickets, 3 points" in output
    assert csv_blocks() == [
        ["Assignee Released Points", "2026 Feb"],
        ["Alex", "3"],
        ["Bo", "2"],
        ["Assignee Released Tickets", "2026 Feb"],
        ["Alex", "1"],
        ["Bo", "1"],
    ]
