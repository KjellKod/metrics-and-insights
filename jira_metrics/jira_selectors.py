"""Shared Jira selection settings and historical field snapshots."""

import argparse
import os
from dataclasses import dataclass
from datetime import datetime, timezone, tzinfo
from typing import Any


class ReportError(RuntimeError):
    """An actionable fatal report error."""


def parse_csv_values(value: str, option_name: str) -> list[str]:
    values = [item.strip() for item in value.split(",")]
    if not values or any(not item for item in values):
        raise argparse.ArgumentTypeError(f"{option_name} must not contain empty values")
    return values


def resolve_field_id(field_id_env: str | None, source: str = "--field-id-env") -> str | None:
    if field_id_env is None:
        return None
    raw = os.environ.get(field_id_env)
    if raw is None or not raw.strip():
        raise ReportError(f"Environment variable '{field_id_env}' named by {source} is not set or is empty")
    field_id = raw.strip()
    if not field_id.isdecimal():
        raise ReportError(f"{field_id_env} must contain a numeric Jira custom field ID")
    return field_id


def quote_jql(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


@dataclass(frozen=True)
class StatusEvent:
    timestamp: datetime
    from_status: str
    to_status: str
    history_id: str


@dataclass(frozen=True)
class FieldEvent:  # pylint: disable=too-many-instance-attributes
    timestamp: datetime
    field_name: str
    field_id: str
    from_value: Any
    from_string: Any
    to_value: Any
    to_string: Any
    history_id: str


@dataclass(frozen=True)
class SelectorSnapshot:
    labels: frozenset[str]
    field_value: str
    issue_type: str


def parse_jira_timestamp(value: Any, epoch_zone: tzinfo | None = None) -> datetime:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        seconds = float(value) / 1000 if abs(float(value)) >= 100_000_000_000 else float(value)
        return datetime.fromtimestamp(seconds, timezone.utc).astimezone(epoch_zone)
    if not isinstance(value, str):
        raise ValueError("unsupported Jira timestamp")
    normalized = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Jira timestamp must include a UTC offset")
    return parsed


def _history_sort_key(history_id: str) -> tuple[int, int | str]:
    stripped = history_id.strip()
    if stripped.isdecimal():
        return (0, int(stripped))
    return (1, stripped.casefold())


def normalize_value(value: Any, string_value: Any = None) -> str:
    for candidate in (string_value, value):
        if isinstance(candidate, dict):
            for key in ("value", "name", "key", "id"):
                nested = candidate.get(key)
                if nested not in (None, ""):
                    return str(nested).strip()
        elif candidate not in (None, ""):
            return str(candidate).strip()
    return ""


def _split_label_value(value: Any, string_value: Any = None) -> frozenset[str]:
    raw = string_value if string_value not in (None, "") else value
    if raw in (None, ""):
        return frozenset()
    if isinstance(raw, list):
        return frozenset(str(item).strip() for item in raw if str(item).strip())
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return frozenset()
        separators = [",", " "]
        for separator in separators:
            parts = [part.strip() for part in text.split(separator) if part.strip()]
            if len(parts) > 1:
                return frozenset(parts)
        return frozenset({text})
    return frozenset({str(raw).strip()})


def normalize_changelog(histories: list[dict[str, Any]], epoch_zone: tzinfo | None = None) -> list[FieldEvent]:
    events: list[FieldEvent] = []
    for history in histories:
        history_id = str(history.get("id", ""))
        timestamp = parse_jira_timestamp(history.get("created"), epoch_zone)
        items = history.get("items", [])
        if not isinstance(items, list):
            raise ReportError(f"Changelog history {history_id or '(unknown)'} had invalid items")
        for item in items:
            if not isinstance(item, dict):
                raise ReportError(f"Changelog history {history_id or '(unknown)'} had an invalid item")
            events.append(
                FieldEvent(
                    timestamp=timestamp,
                    field_name=str(item.get("field") or ""),
                    field_id=str(item.get("fieldId") or ""),
                    from_value=item.get("from"),
                    from_string=item.get("fromString"),
                    to_value=item.get("to"),
                    to_string=item.get("toString"),
                    history_id=history_id,
                )
            )
    events.sort(key=lambda event: (event.timestamp, _history_sort_key(event.history_id), event.field_id))
    return events


def issue_fields(issue: dict[str, Any]) -> dict[str, Any]:
    fields = issue.get("fields")
    if not isinstance(fields, dict):
        raise ReportError(f"Issue {issue.get('key', '(unknown)')} did not include fields")
    return fields


def _current_labels(issue: dict[str, Any]) -> frozenset[str]:
    labels = issue_fields(issue).get("labels", [])
    if not isinstance(labels, list):
        return frozenset()
    return frozenset(str(label).strip() for label in labels if str(label).strip())


def _current_issue_type(issue: dict[str, Any]) -> str:
    issue_type = issue_fields(issue).get("issuetype", {})
    if isinstance(issue_type, dict):
        return str(issue_type.get("name") or "").strip()
    return ""


def _current_field_value(issue: dict[str, Any], field_id: str | None) -> str:
    if field_id is None:
        return ""
    return normalize_value(issue_fields(issue).get(f"customfield_{field_id}"))


def _is_labels_event(event: FieldEvent) -> bool:
    return event.field_name.casefold() == "labels" or event.field_id.casefold() == "labels"


def _is_issue_type_event(event: FieldEvent) -> bool:
    return event.field_name.casefold() == "issuetype" or event.field_id.casefold() == "issuetype"


def _is_selected_custom_field_event(event: FieldEvent, field_id: str | None) -> bool:
    if field_id is None:
        return False
    expected = f"customfield_{field_id}".casefold()
    return event.field_id.casefold() == expected or event.field_name.casefold() == expected


def selector_snapshot_at(
    issue: dict[str, Any], histories: list[FieldEvent], timestamp: datetime, field_id: str | None
) -> SelectorSnapshot:
    labels = set(_current_labels(issue))
    field_value = _current_field_value(issue, field_id)
    issue_type = _current_issue_type(issue)
    for event in reversed(histories):
        if event.timestamp <= timestamp:
            continue
        if _is_labels_event(event):
            labels = set(_split_label_value(event.from_value, event.from_string))
        elif _is_selected_custom_field_event(event, field_id):
            field_value = normalize_value(event.from_value, event.from_string)
        elif _is_issue_type_event(event):
            issue_type = normalize_value(event.from_value, event.from_string)
    return SelectorSnapshot(frozenset(labels), field_value, issue_type)


def status_events_from_history(histories: list[FieldEvent]) -> list[StatusEvent]:
    events = [
        StatusEvent(
            timestamp=event.timestamp,
            from_status=normalize_value(event.from_value, event.from_string),
            to_status=normalize_value(event.to_value, event.to_string),
            history_id=event.history_id,
        )
        for event in histories
        if event.field_name.casefold() == "status" or event.field_id.casefold() == "status"
    ]
    events.sort(key=lambda event: (event.timestamp, _history_sort_key(event.history_id)))
    return events
