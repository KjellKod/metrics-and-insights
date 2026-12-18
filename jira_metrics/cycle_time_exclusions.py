"""Opt-in scope and historical exclusions for the cycle time report."""

import argparse
import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pytz

# pylint: disable=import-error
from jira_selectors import (
    FieldEvent,
    ReportError,
    normalize_changelog,
    parse_csv_values,
    resolve_field_id,
    selector_snapshot_at,
    status_events_from_history,
)
from jira_utils import (
    CUSTOM_FIELD_TEAM,
    JiraStatus,
    SimpleNamespace,
    convert_raw_issue_to_simple_object,
    fetch_complete_changelogs,
    get_jira_field_metadata,
    interpret_status_timestamps,
    search_jira_issues_raw,
)

CYCLE_TIME_ZONE = pytz.timezone("America/Denver")


@dataclass(frozen=True)
class FieldRule:
    name: str
    field_id: str
    values: frozenset[str]


@dataclass(frozen=True)
class CycleSettings:
    issue_types: tuple[str, ...] = ("Task", "Bug", "Story", "Spike")
    labels: frozenset[str] = frozenset()
    fields: tuple[FieldRule, ...] = ()

    @property
    def compare(self) -> bool:
        return bool(self.labels or self.fields)


def read_settings() -> CycleSettings:
    """Read optional rules once, before starting the Jira search."""
    types = CycleSettings.issue_types
    labels = frozenset()
    rules = []
    try:
        if "CYCLE_TIME_ISSUE_TYPES" in os.environ:
            types = tuple(parse_csv_values(os.environ["CYCLE_TIME_ISSUE_TYPES"], "CYCLE_TIME_ISSUE_TYPES"))
        if "CYCLE_TIME_EXCLUDE_LABELS" in os.environ:
            values = parse_csv_values(os.environ["CYCLE_TIME_EXCLUDE_LABELS"], "CYCLE_TIME_EXCLUDE_LABELS")
            labels = frozenset(value.casefold() for value in values)
        fields = os.getenv("CYCLE_TIME_EXCLUDE_FIELDS")
        for rule in fields.split(";") if fields is not None else ():
            name, separator, raw = rule.partition(":")
            name = name.strip()
            if not separator or not name.isidentifier():
                raise ReportError("CYCLE_TIME_EXCLUDE_FIELDS expects FIELD_ID_ENV:Value,OtherValue")
            field_id = resolve_field_id(name, "CYCLE_TIME_EXCLUDE_FIELDS")
            values = parse_csv_values(raw, "CYCLE_TIME_EXCLUDE_FIELDS")
            rules.append(FieldRule(name, field_id, frozenset(value.casefold() for value in values)))
        return CycleSettings(types, labels, tuple(rules))
    except argparse.ArgumentTypeError as exc:
        raise ReportError(str(exc)) from exc


def exclusion_reason(
    issue: dict[str, Any], events: list[FieldEvent], completed: datetime, settings: CycleSettings
) -> str | None:
    """Return the first matching rule so overlapping rules count only once."""
    if settings.labels:
        labels = selector_snapshot_at(issue, events, completed, None).labels
        for label in sorted(labels):
            if label.casefold() in settings.labels:
                return f"label={label}"
    for rule in settings.fields:
        value = selector_snapshot_at(issue, events, completed, rule.field_id).field_value
        if value.casefold() in rule.values:
            return f"{rule.name}={value}"
    return None


def _candidate_fields(settings: CycleSettings, extra_fields: tuple[str, ...] = ()) -> list[str]:
    fields = {"project", "assignee", "summary", "labels", *extra_fields}
    if CUSTOM_FIELD_TEAM:
        fields.add(f"customfield_{CUSTOM_FIELD_TEAM}")
    if settings.fields:
        metadata = get_jira_field_metadata()
        if not metadata.complete:
            raise ReportError("Could not verify configured exclusion fields against Jira field metadata")
        visible = {item.get("id") for item in metadata.fields}
        for rule in settings.fields:
            field = f"customfield_{rule.field_id}"
            if field not in visible:
                raise ReportError(f"{rule.name} references an unknown or inaccessible Jira field")
            fields.add(field)
    return sorted(fields)


@dataclass(frozen=True)
class Candidate:
    issue: SimpleNamespace
    timestamps: tuple[datetime | None, datetime | None] | None = None
    exclusion: str | None = None


def comparison_candidates(jql: str, settings: CycleSettings, extra_fields: tuple[str, ...] = ()) -> Iterator[Candidate]:
    """Use one complete history for both measurement and classification."""
    search = search_jira_issues_raw(jql, _candidate_fields(settings, extra_fields))
    if not search.complete:
        raise ReportError("Incomplete Jira issue search. Check Jira access and retry.")
    issues = {}
    id_to_key = {}
    for raw in search.issues:
        key, issue_id = raw.get("key"), str(raw.get("id") or "")
        if not key or not issue_id:
            raise ReportError("Jira search returned a ticket without a key or ID")
        issues[key] = raw
        id_to_key[issue_id] = key

    changes = fetch_complete_changelogs(list(id_to_key), id_to_key)
    if not changes.complete or not issues.keys() <= changes.records_by_issue.keys():
        raise ReportError("Incomplete Jira history. Check changelog permissions and retry.")
    for key, raw in issues.items():
        events = normalize_changelog(changes.records_by_issue[key], epoch_zone=CYCLE_TIME_ZONE)
        statuses = interpret_status_timestamps(
            [
                {"status": event.to_status, "timestamp": event.timestamp}
                for event in reversed(status_events_from_history(events))
            ]
        )
        start = statuses[JiraStatus.CODE_REVIEW.value]
        completed = statuses[JiraStatus.RELEASED.value]
        reason = exclusion_reason(raw, events, completed, settings) if completed else None
        yield Candidate(convert_raw_issue_to_simple_object(raw), (start, completed), reason)
