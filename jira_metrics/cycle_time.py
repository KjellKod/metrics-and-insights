import argparse
import csv
import os
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

# pylint: disable=import-error
from cycle_time_exclusions import CYCLE_TIME_ZONE, Candidate, CycleSettings, comparison_candidates, read_settings
from jira_selectors import ReportError, quote_jql
from jira_utils import (
    JiraStatus,
    extract_status_timestamps,
    get_code_review_statuses,
    get_common_parser,
    get_completion_statuses,
    get_team,
    get_tickets_from_jira,
    interpret_status_timestamps,
    parse_common_arguments,
    print_env_variables,
    verbose_print,
)

# Note: Using direct v3 API calls with simple object conversion


HOURS_TO_DAYS = 8
SECONDS_TO_HOURS = 3600


def validate_issue(issue):
    # Validate simple issue objects from direct v3 API
    if not hasattr(issue, "key") or not hasattr(issue, "fields"):
        print(f"Unexpected issue format: {type(issue)}  -- ignoring")
        return False
    return True


def parse_month(value):
    try:
        month = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Expected a month number (1-12)") from exc
    if not 1 <= month <= 12:
        raise argparse.ArgumentTypeError("Expected a month number (1-12)")
    return month


def print_skip_issue(issue, team, month_display, reason):
    """Print a standardized skip line with helpful context."""
    issue_id = issue.key
    summary = getattr(issue.fields, "summary", None)
    assignee_name = None
    if getattr(issue.fields, "assignee", None):
        assignee_name = getattr(issue.fields.assignee, "displayName", None)

    summary_str = summary if summary else "no summary"
    assignee_str = assignee_name if assignee_name else "unassigned"

    print(
        f"[SKIP] {issue_id}: <{assignee_str}>, <{summary_str}>  — "
        f"Team: {team}, Month: {month_display} — No cycle time ({reason})"
    )


def get_assignee_name(issue):
    assignee = getattr(issue.fields, "assignee", None)
    if assignee:
        assignee_name = getattr(assignee, "displayName", None)
        if assignee_name:
            return assignee_name
    return "Unassigned"


def business_time_spent_in_seconds(start, end):
    """Extract only the time spent during business hours from a jira time range -- only count 8h per weekday.

    Important: This function measures elapsed time capped at 8 hours per weekday (Mon-Fri).
    It does NOT track specific business hours (e.g., 9am-5pm).

    When advancing to the next day (e.g., skipping a weekend), the time resets to midnight (00:00).
    Example: Start Sunday 9am, End Monday 2pm → counts from Monday 00:00 to 14:00 = 8 hours (capped).

    Args:
        start: datetime object for the start time
        end: datetime object for the end time

    Returns:
        int: Total business seconds (capped at 8 hours per weekday)
    """
    weekdays = [0, 1, 2, 3, 4]  # Monday to Friday
    total_business_seconds = 0
    seconds_in_workday = 8 * 60 * 60  # 8 hours * 60 minutes * 60 seconds

    current = start
    while current <= end:
        if current.weekday() in weekdays:
            day_end = current.replace(hour=23, minute=59)
            remaining_time_today = day_end - current

            if current.date() != end.date():
                total_business_seconds += min(remaining_time_today.total_seconds(), seconds_in_workday)
                current += timedelta(days=1)
                current = current.replace(hour=0, minute=0)
            else:
                remaining_time_on_last_day = end - current
                total_business_seconds += min(remaining_time_on_last_day.total_seconds(), seconds_in_workday)
                break
        else:
            # Skip weekend: advance to next day starting at midnight
            current += timedelta(days=1)
            current = current.replace(hour=0, minute=0)

    return total_business_seconds


def calculate_business_time(code_review_timestamp, released_timestamp):
    business_seconds = business_time_spent_in_seconds(code_review_timestamp, released_timestamp)
    business_days = business_seconds / (SECONDS_TO_HOURS * HOURS_TO_DAYS)
    return business_seconds, business_days


def localize_date(date_str):
    return CYCLE_TIME_ZONE.localize(datetime.strptime(date_str, "%Y-%m-%d"))


def process_changelog(issue):
    status_timestamps = extract_status_timestamps(issue)
    extracted_statuses = interpret_status_timestamps(status_timestamps)

    code_review_timestamp = extracted_statuses[JiraStatus.CODE_REVIEW.value]
    released_timestamp = extracted_statuses[JiraStatus.RELEASED.value]
    return code_review_timestamp, released_timestamp


def calculate_cycle_time_seconds(start_date_str, end_date_str, issue, timestamps=None):
    """
    Calculate the cycle time in seconds for a Jira issue from code review to release.

    Args:
        start_date_str (str): Start date in YYYY-MM-DD format for filtering
        end_date_str (str): End date in YYYY-MM-DD format for filtering
        issue (Issue): Jira issue object to process
        timestamps: Optional review and completion timestamps from complete histories

    Returns:
        tuple: A 3-tuple containing:
            - business_seconds (float|None): Cycle time in business seconds, or None if calculation failed
            - month_key (str|None): Month in YYYY-MM format when issue was released, or None if no release
            - reason (str|None): Reason for failure if cycle time couldn't be calculated, or None if successful

    Possible failure reasons:
        - "invalid issue": Issue object failed validation
        - "missing release timestamp": Issue has no release timestamp
        - "released outside date range": Issue was released outside the specified date range
        - "missing review start": Issue has no code review timestamp
        - "unknown error": Unexpected error condition
    """
    if not validate_issue(issue):
        return None, None, "invalid issue"

    start_date = localize_date(start_date_str)
    end_date = localize_date(end_date_str)
    verbose_print(f"Processing {issue.key}")
    code_review_timestamp, released_timestamp = timestamps or process_changelog(issue)

    if released_timestamp is None:
        return None, None, "missing release timestamp"

    month_key = released_timestamp.strftime("%Y-%m")

    if released_timestamp < start_date or released_timestamp > end_date:
        return None, month_key, "released outside date range"

    if not code_review_timestamp:
        return None, month_key, "missing review start"

    if released_timestamp and code_review_timestamp:
        business_seconds, business_days = calculate_business_time(code_review_timestamp, released_timestamp)
        log_string = f"{issue.key} cycle time in business hours: {business_seconds / SECONDS_TO_HOURS:.2f} --> days: {business_seconds / (SECONDS_TO_HOURS * 8):.2f}\n"
        log_string += f"Review started at: {code_review_timestamp}, released at: {released_timestamp}, Cycle time: {business_days} days\n"
        log_string += (
            f"Cycle time in hours: {business_seconds / 3600:.2f} --> days: {business_seconds / (3600 * 8):.2f}\n"
        )
        verbose_print(f"{log_string}")
        verbose_print(f"SUMMARY: \n{log_string}")
        return business_seconds, month_key, None

    return None, None, "unknown error"


@dataclass(frozen=True)
class Measurement:
    seconds: float
    excluded: bool


def calculate_monthly_cycle_time(  # pylint: disable=too-many-locals
    projects, start_date, end_date, individuals_month_key=None, settings: CycleSettings = CycleSettings()
):
    """
    Calculate cycle time metrics for tickets released within the date range.
    Uses JIRA REST API v3 via jira_utils for efficient server-side date filtering.
    """
    project_keys = ", ".join(quote_jql(project.strip().strip("'")) for project in projects)
    jql_query = (
        f"project in ({project_keys}) AND status in (Released) "
        f"AND status changed to Released during ({start_date}, {end_date}) "
        f"AND issueType in ({', '.join(map(quote_jql, settings.issue_types))}) ORDER BY updated ASC"
    )
    if settings.compare:
        tickets = comparison_candidates(jql_query, settings)
    else:
        tickets = (Candidate(issue) for issue in get_tickets_from_jira(jql_query))
    cycle_times_per_month = defaultdict(lambda: defaultdict(list))
    assignee_cycle_times = defaultdict(lambda: defaultdict(list))

    retrieved = measured = excluded = 0
    for candidate in tickets:
        retrieved += 1
        issue = candidate.issue
        cycle_time, month_key, reason = calculate_cycle_time_seconds(start_date, end_date, issue, candidate.timestamps)
        team = get_team(issue)
        if cycle_time:
            measured += 1
            if candidate.exclusion:
                excluded += 1
                print(f"[EXCLUDED] {issue.key} | {team} | {month_key} | {candidate.exclusion}")
            measurement = Measurement(cycle_time, bool(candidate.exclusion))
            cycle_times_per_month[team][month_key].append(measurement)
            cycle_times_per_month["all"][month_key].append(measurement)
            if individuals_month_key and month_key == individuals_month_key:
                assignee_name = get_assignee_name(issue)
                assignee_cycle_times[team][assignee_name].append(measurement)
        else:
            month_display = month_key if month_key else "unknown"
            print_skip_issue(issue, team, month_display, reason)
    if settings.compare:
        print(
            f"Retrieved: {retrieved}, Skipped: {retrieved - measured}, Measured: {measured}, "
            f"Excluded: {excluded}, Remaining: {measured - excluded}"
        )
    return cycle_times_per_month, assignee_cycle_times if individuals_month_key else None


BASE_COLUMNS = ["Team", "Month", "Median Cycle Time (days)", "Average Cycle Time (days)", "Number of Released Tickets"]
COMPARISON_COLUMNS = [
    "Excluded Tickets",
    "Tickets After Exclusions",
    "Median Cycle Time After Exclusions (days)",
    "Average Cycle Time After Exclusions (days)",
]


@dataclass(frozen=True)
class Summary:
    count: int
    median: str
    average: str

    @classmethod
    def from_seconds(cls, durations: list[float]) -> "Summary":
        if not durations:
            return cls(0, "", "")
        seconds_per_day = SECONDS_TO_HOURS * HOURS_TO_DAYS
        median = statistics.median(durations) / seconds_per_day
        average = sum(durations) / len(durations) / seconds_per_day
        return cls(len(durations), f"{median:.2f}", f"{average:.2f}")

    def __str__(self) -> str:
        if not self.count:
            return "0 tickets, median N/A, average N/A"
        unit = "ticket" if self.count == 1 else "tickets"
        return f"{self.count} {unit}, median {self.median} days, average {self.average} days"


def report_group(label: str, measurements: list[Measurement], compare: bool) -> list[str | int]:
    """Print one group and return its CSV metrics, always keeping the baseline first."""
    baseline = Summary.from_seconds([item.seconds for item in measurements])
    values: list[str | int] = [baseline.median, baseline.average, baseline.count]
    if compare:
        remaining = Summary.from_seconds([item.seconds for item in measurements if not item.excluded])
        excluded = baseline.count - remaining.count
        print(f"{label} | All measured: {baseline} | Excluded: {excluded} | After exclusions: {remaining}")
        values.extend([excluded, remaining.count, remaining.median, remaining.average])
    else:
        print(
            f"{label}, Median Cycle Time: {baseline.median} days, "
            f"Average Cycle Time: {baseline.average} days, Total tickets: {baseline.count}"
        )
    return values


def show_cycle_time_metrics(
    csv_output, cycle_times_per_month, individuals_month_key=None, assignee_cycle_times=None, compare=False
):
    rows = []
    # Show the combined group last and keep individual breakdowns within each team.
    for team in sorted(cycle_times_per_month, key=lambda name: (name == "all", name)):
        print(f"Team: {team.capitalize()}")
        for month, measurements in sorted(cycle_times_per_month[team].items()):
            values = report_group(f"Month: {month}", measurements, compare)
            rows.append([team.capitalize(), month, *values])
            if team != "all" and month == individuals_month_key and assignee_cycle_times:
                assignees = assignee_cycle_times.get(team, {})
                for name in sorted(assignees, key=str.casefold):
                    report_group(name, assignees[name], compare)

    if csv_output:
        with open("cycle_times.csv", "w", newline="", encoding="utf-8") as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow(BASE_COLUMNS + (COMPARISON_COLUMNS if compare else []))
            writer.writerows(rows)
        print("Cycle time data has been exported to cycle_times.csv")
    else:
        print("To save output to a CSV file, use the -csv flag.")


def main():
    parser = get_common_parser()
    parser.add_argument(
        "--year",
        type=int,
        help="Year (YYYY) for cycle time metrics; defaults to the current year.",
    )
    parser.add_argument(
        "--individuals-month",
        type=parse_month,
        help="Show per-assignee cycle time stats for a specific month (1-12).",
    )
    args = parse_common_arguments(parser)
    try:
        settings = read_settings()
    except ReportError as exc:
        parser.error(str(exc))
    print_env_variables()
    # Print measurement configuration (start)
    review_statuses = sorted(get_code_review_statuses())
    completion_statuses = get_completion_statuses()
    print("Measuring cycle time between: FIRST code review entry and LATEST completion status (per configuration).")
    print(f"Code review statuses: {review_statuses}")
    print(f"Completion statuses: {completion_statuses} (override via environment variable COMPLETION_STATUSES)")
    target_year = args.year or datetime.now().year
    start_date = f"{target_year}-01-01"
    end_date = f"{target_year}-12-31"
    individuals_month_key = f"{target_year}-{args.individuals_month:02d}" if args.individuals_month else None
    projects = os.environ.get("JIRA_PROJECTS").split(",")
    print(f"Projects: {projects}")
    print(f"Issue types: {', '.join(settings.issue_types)}")
    try:
        cycle_times_per_month, assignee_cycle_times = calculate_monthly_cycle_time(
            projects, start_date, end_date, individuals_month_key, settings
        )
    except (ReportError, ValueError) as exc:
        parser.error(str(exc))
    show_cycle_time_metrics(
        args.csv,
        cycle_times_per_month,
        individuals_month_key,
        assignee_cycle_times,
        compare=settings.compare,
    )
    # Print measurement configuration (end)
    print("Completed cycle time measurement using: FIRST code review status and LATEST completion status.")
    print(f"Code review statuses: {review_statuses}")
    print(f"Completion statuses: {completion_statuses} (override via environment variable COMPLETION_STATUSES)")
    if not args.individuals_month:
        print("Tip: add per-assignee stats for a month with --individuals-month 12 (optionally set --year).")


if __name__ == "__main__":
    main()
