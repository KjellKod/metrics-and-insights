# Engineering Metrics and Insights

This repository contains a collection of scripts for gathering and analyzing engineering metrics from Jira and GitHub. The goal is to help engineering teams identify areas for process improvement, track progress, and make data-driven decisions.

# Purpose and Usage

These tools are designed to provide insights into various aspects of the software development lifecycle:

- **Delivery Performance**: Track cycle times, release frequencies, and release failures
- **Engineering Excellence**: Monitor balance between product work and technical improvements
- **Code Review Process**: Analyze PR review times and patterns
- **Team Workload**: Understand ticket distribution and completion patterns

### Important Note on Metrics
**These metrics should be used as conversation starters and indicators, not as absolute measures of performance**. They are most valuable when:
- Used to identify trends over time
- Combined with qualitative feedback
- Discussed openly with teams
- Used to find areas needing support or improvement

### Data Export and Visualization
Most scripts include a `-csv` flag that exports data to CSV files, making it easy to:
- Import into spreadsheet tools (Google Sheets, Excel)
- Create custom dashboards
- Combine with other data sources
- Share insights with stakeholders
- Track trends over time

Example workflow:
1. Run scripts regularly (e.g., monthly)
2. Export to CSV
3. Import into shared spreadsheet
4. Create visualizations
5. Discuss trends with team

### Engineering Throughput Build Flow
The committed engineering throughput workflow is agent-driven.

- `scripts/engineering_throughput_show_config.py` resolves runtime config and repo coverage
- `scripts/engineering_throughput_build.py` writes local metrics artifacts and a `recommendation_signals.json` file
- the final `Recommendations` tab is mandatory, but it must be authored by an agent, not by repo code

This means:
- a human-only local run can generate local JSON artifacts
- a human-only local run cannot produce the final `sheet_payload.json` without an agent-authored recommendations file
- creating or updating a real Google Sheet also requires an agent/runtime with Google Sheets write capability

If you only need local analysis artifacts, MCP/Sheets access is not required. If you need the actual Google spreadsheet, an agent with Sheets write access is required.

## Repository Structure

```
├── git_metrics/                        # Scripts for analyzing GitHub repository metrics
│   ├── README.md                      # Documentation for git metrics scripts
│   ├── developer_activity_insight.py   # Comprehensive PR metrics and developer activity analysis
│   ├── releases.py                     # Analyze release patterns
│   ├── lines_changed.py                # Track code volume changes
│   ├── repo_commit_report.sh           # Generate commit reports for multiple repos
│   ├── code_review_metrics.py          # Analyze code review patterns and timing
│   ├── ci_pr_performance_metrics.py    # Analyze PR and CI metrics
│   ├── org_merged_prs_per_month.py     # Count org-wide merged PRs per month
│   ├── active_devs_one_off.py          # Track active developers
│   ├── active_repositories_in_organization.py  # Identify active repositories
│
├── jira_metrics/                       # Scripts for extracting metrics from Jira
│   ├── epic_tracking.py                # Track epic completion metrics with time-based analysis
│   ├── engineering_excellence.py       # Track engineering excellence vs product work
│   ├── cycle_time.py                   # Analyze time from code review to release
│   ├── development_time.py             # Analyze total completed time spent in In Progress
│   ├── bug_health.py                   # Track bug flow, backlog, priority, and SLA health
│   ├── release_failure.py              # Analyze release failures and impact
│   ├── individual.py                   # Individual contributor metrics analysis
│   ├── released_tickets.py             # Track monthly released ticket counts
│   ├── archived-old/                   # Retired one-off Jira bug scripts
│   ├── jira_utils.py                   # Helper utility 
│
├── tests/                              # Test suite
│   ├── __init__.py       
│   ├── test_engineering_excellence.py
│ 
├── .gitignore                          # Git ignore file
├── requirements.txt                    # Python dependencies
└── README.md                           # This file
```

## Requirements

Install the necessary python frameworks with: 
```bash
python3 -m venv venv
source venv/bin/activate
pip3 install --upgrade -r requirements.txt
```

If you make python dependency changes, please update requirements.txt with:
```bash
pip3 freeze > requirements.txt
```

## Key Components

### Git Metrics
Scripts for analyzing GitHub repository metrics and developer activity. For detailed documentation of each script and its usage, see [git_metrics/README.md](git_metrics/README.md).

- `developer_activity_insight.py`: Comprehensive PR metrics including monthly aggregations, review metrics, and volume metrics per author
- `releases.py`: Analyze release patterns and frequencies
- `lines_changed.py`: Track code volume changes between dates
- `repo_commit_report.sh`: Generate detailed commit reports for multiple repositories
- `code_review_metrics.py`: Analyze code review patterns and timing
- `ci_pr_performance_metrics.py`: Track CI performance metrics for PRs
- `ci_maturity_report.py`: Grade repository CI maturity across a GitHub user or organization profile
- `org_merged_prs_per_month.py`: Count org-wide merged PRs per month, with optional per-repo and LOC totals
- `active_devs_one_off.py`: Identify and analyze active developers
- `active_repositories_in_organization.py`: Identify and analyze active repositories

### Jira Metrics
Scripts for extracting and analyzing Jira metrics:
- `epic_tracking.py`: Track epic completion metrics with time-based analysis
- `engineering_excellence.py`: Track engineering excellence vs product work
- `cycle_time.py`: Calculate cycle time metrics
- `filtered_delivery_time.py`: Measure selected tickets' active delivery time by historical completion month
- `development_time.py`: Calculate total completed time spent in `In Progress`
- `bug_health.py`: Generate monthly bug flow, backlog, priority, and SLA health CSVs
- `release_failure.py`: Analyze release failures and impact
- `individual.py`: Individual contributor metrics analysis
- `released_tickets.py`: Track monthly released ticket counts
- `jira_utils.py`: Helper utility module

#### Completion Status Configuration (Applies to All Jira Scripts)
All Jira metrics scripts use the `COMPLETION_STATUSES` environment variable to determine which ticket 
statuses count as "done" or "completed". This affects cycle time calculations, epic tracking, individual 
metrics, and all other completion-based analyses.

Defaults:
- Code review states: `{"code review", "in code review", "to review", "to code review", "in review", "in design review"}`
- Completion states: `["released", "done"]`
- Excluded states: `["closed"]` (not counted as Done or Other)

Override completion states in your `.env` file to match your workflow:
```bash
# Example: Include "to release" and "staged release" as completion statuses
COMPLETION_STATUSES=released,done,to release,staged release

# Example: Exclude certain statuses from metrics (neither Done nor Other)
EXCLUDED_STATUSES=closed,cancelled,duplicate
```

**Note**: Status names are case-insensitive and whitespace is trimmed. 

**Excluded Statuses**: These are tickets that shouldn't count toward completion (no credit to team) but also 
shouldn't be counted as open/active work. Examples include "closed", "cancelled", or "duplicate" tickets.

This configuration affects:
- `cycle_time.py` - Determines the end point of cycle time measurements
- `epic_tracking.py` - Determines which child tickets count as completed vs excluded
- `individual.py` - Determines which tickets count toward individual completion metrics
- All other scripts that analyze ticket completion

Scripts print the active completion statuses at the start of execution for verification.

#### Filtered Delivery Time
`jira_metrics/filtered_delivery_time.py` reports active human effort for selected Jira tickets month by month for one required completion year. Selection can use a label, a custom field display value, or both. When both are supplied, both must match at the same historical completion timestamp.

The script reconstructs labels, the selected custom field value, and issue type from complete changelog history at each completion timestamp. Candidate search filters only by project scope, issue types, accepted completion transitions, and a padded year window. It does not filter candidates by current label or current custom field value, so tickets changed after completion can still be counted correctly.

Cycle model:
- `--start-statuses` is priority-ordered. For example, `"In Progress,Code Review,In Validation"` uses `In Progress` when that transition exists in the cycle, otherwise `Code Review`, otherwise `In Validation`.
- CLI and Jira status values are trimmed and compared case-insensitively.
- A cycle starts when a ticket enters the highest-priority available start status and ends when it next enters any completion status.
- When a ticket is created in a configured start status, its creation timestamp is a start candidate. A later higher-priority start status still wins.
- Moving among start statuses or among completion statuses does not create duplicate cycles.
- A later start after completion is counted as a reopened cycle.
- Idle time between completion and reopened start is excluded.
- A completion without a prior accepted start counts as a completed cycle with missing start and no measured duration.
- Detail cycle evidence identifies whether the selected start came from ticket creation, a later transition, or was missing.
- Each ticket is counted once per year and attributed to the month of its latest matching completion.

The script prints the exact candidate JQL before making any Jira API request. It then validates every configured start and end status against active Jira workflows in the selected project scope. Unknown statuses print the failing value and a close-match suggestion when available, then exit nonzero without writing CSVs. A status configured as both a start and end status is also rejected. With `--all-projects`, validation uses all active statuses visible to the Jira account.

Required environment:
```bash
JIRA_LINK="https://your_jira_instance.atlassian.net"
USER_EMAIL="your_email@example.com"
JIRA_API_KEY="your_jira_api_key"
JIRA_PROJECTS="PROJECT1,PROJECT2" # unless --all-projects is supplied
COMPLETION_STATUSES=released,done # optional when --end-statuses is supplied
CUSTOM_FIELD_TICKET_CATEGORY=12345 # example only, used with --field-id-env
```

Help:
```bash
python3 jira_metrics/filtered_delivery_time.py --help
```

Field-only example:
```bash
python3 jira_metrics/filtered_delivery_time.py \
  --year 2026 \
  --issue-types "Story,Task,Bug" \
  --field-id-env CUSTOM_FIELD_TICKET_CATEGORY \
  --field-value "Bugs" \
  --start-statuses "In Progress,Implementing" \
  --output-dir reports/filtered-delivery-time \
  -csv
```

Label-only example:
```bash
python3 jira_metrics/filtered_delivery_time.py \
  --year 2026 \
  --issue-types "Story,Task,Bug" \
  --label "example-label" \
  --start-statuses "In Progress,Implementing" \
  --end-statuses "Done,Released" \
  --output-dir reports/filtered-delivery-time \
  -csv
```

Combined selector example:
```bash
python3 jira_metrics/filtered_delivery_time.py \
  --year 2026 \
  --issue-types "Story,Task,Bug" \
  --field-id-env CUSTOM_FIELD_TICKET_CATEGORY \
  --field-value "Bugs" \
  --label "example-label" \
  --start-statuses "In Progress,Implementing" \
  --end-statuses "Done,Released" \
  --output-dir reports/filtered-delivery-time \
  -csv
```

CSV output:
- `filtered_delivery_time_summary_<year>.csv`: all 12 months, completed tickets, completed cycles, reopened cycles, measured cycles, missing-start counts, total measured active ticket days, median business days per ticket, P85 business days per ticket, and `Data Complete`.
- `filtered_delivery_time_details_<year>.csv`: per-ticket audit rows with selector evidence, latest matching completion, cycle counts, reopened counts, missing-start counts, and total measured active ticket days.

`Total Measured Active Ticket Days` sums elapsed measured ticket time. Missing-start cycles contribute no time, while tickets active in parallel are added independently. This metric is not actual person-hours, human effort, or financial cost.

The report fails closed. Incomplete candidate search, incomplete changelog retrieval, invalid custom field configuration, or calculation failure exits nonzero before writing successful CSV output.

## Environment Variables

Create an `.env` file in the root directory with the following variables:

```
# GitHub Configuration
GITHUB_TOKEN_READONLY_WEB="your_github_token"
GITHUB_METRIC_OWNER_OR_ORGANIZATION="your_github_org"
GITHUB_REPO_FOR_RELEASE_TRACKING="your_repo_name"
GITHUB_REPO_FOR_PR_TRACKING="your_repo_name"

# Jira Configuration
USER_EMAIL="your_email@example.com"
JIRA_API_KEY="your_jira_api_key"
JIRA_LINK="https://your_jira_instance.atlassian.net"
JIRA_GRAPHQL_URL="https://your_jira_instance.atlassian.net/gateway/api/graphql"
JIRA_PROJECTS="PROJECT1,PROJECT2,PROJECT3"

# Team Configuration
TEAM_<NAME>="team_name"  # Used when team field isn't available in project

# Jira Custom Fields (example values - replace with your actual field IDs)
CUSTOM_FIELD_STORYPOINTS=10025
CUSTOM_FIELD_TEAM=10075
CUSTOM_FIELD_WORK_TYPE=10079
CUSTOM_FIELD_BUG_PRIORITY=10080

# Bug health SLA targets in calendar days (optional)
BUG_HEALTH_SLA_DAYS=P0:0,P1:1,P2:10,P3:20

# Git metric pattern overrides (optional)
CI_MATURITY_AGENTIC_PATTERNS=agentic,ai review,ai code review,llm review

# Cache Controls (Git metrics)
# Time-to-live for PR cache file in hours (default: 8)
PR_CACHE_TTL_HOURS=8
# Force fresh fetch (ignore and delete cache when set to "1")
PR_CACHE_FORCE_FRESH=0
```

Note: The custom field IDs are examples. You'll need to find your actual field IDs in Jira under Settings → Issues → Custom Fields.

## Example Usage

### GitHub Metrics
To analyze developer activity and PR metrics:
```bash
python3 git_metrics/developer_activity_insight.py \
  --owner myorg \
  --repos 'repo1,repo2' \
  --users 'user1,user2' \
  --date_start '2024-01-01' \
  --date_end '2024-03-31' \
  [--output pr_metrics.csv] [--debug] [--dry-run]
```

To analyze release patterns:
```bash
python3 git_metrics/releases.py
```

### Jira Metrics
To track epic completion with time-based analysis:
```bash
# Epic Tracking with Time-Based Analysis

The epic_tracking.py script provides detailed completion metrics for epics, including a powerful time-based analysis feature through the --periods option. This option shows when tickets were actually completed (marked as Done/Released) during specific time periods.

Key Features of --periods:
- Shows completion timeline data backwards from your specified time period
- Helps track when work was actually completed over time
- Default periods vary by time unit:
  - Quarters: 4 periods (1 year of data)
  - Months: 6 periods (half year of data)
  - Years: 1 period (full year)

Examples:

# Analyze specific epic with quarterly completion timeline (last 4 quarters)
python3 jira_metrics/epic_tracking.py --epic PROJ-123 --quarter 2024-Q4 --periods 4
# Shows completion data for: 2024-Q1, Q2, Q3, Q4

# Analyze epics by label with monthly completion timeline (last 6 months)
python3 jira_metrics/epic_tracking.py --label 2025-Q3 --month 2024-06 --periods 6
# Shows completion data for: Jan, Feb, Mar, Apr, May, Jun 2024

# Multiple epics with custom yearly periods
python3 jira_metrics/epic_tracking.py --epics PROJ-123,PROJ-456 --year 2024 --periods 2
# Shows completion data for: 2023, 2024

The output includes:
- Total tickets and story points for each epic
- Current completion status (Done vs Other)
- Completion timeline showing:
  - Number of tickets completed in each period
  - Story points completed in each period
  - Helps identify completion patterns and velocity
```

To audit historical epic membership changes from issue changelogs, use the separate
`epic_membership_history.py` tool. Date-only boundaries default to `America/Denver`
(Mountain time with daylight-saving transitions); override that default with `--timezone`.
Full timestamps must still include an explicit UTC offset or `Z`:

```bash
# Audit one epic over an inclusive interval
python3 jira_metrics/epic_membership_history.py \
  --epic <EPIC_KEY> \
  --since <YYYY-MM-DD> \
  --until <YYYY-MM-DD>

# Audit every accessible Epic currently carrying a label and export event rows
python3 jira_metrics/epic_membership_history.py \
  --label <LABEL> \
  --since <ISO_8601_TIMESTAMP_WITH_OFFSET> \
  --timezone <IANA_TIMEZONE> \
  --csv <OUTPUT_PATH> \
  --verbose
```

A date-only `--since` resolves to the start of that day, while a date-only `--until`
resolves to the end of that day. The CLI prints the resolved inclusive interval and offsets
before making its first Jira request. Naive clock timestamps such as
`2026-07-06T12:00:00` remain invalid because they do not identify an unambiguous instant.

The audit uses the Jira credentials loaded from the root `.env`, searches all accessible
projects using a broad current `updated` boundary, fetches complete changelogs, and filters
events locally to the exact interval. Terminal events are shown as width-limited chronological
cards so every evidence field remains readable without horizontal scrolling; CSV exports retain
the same data as flat event rows. Label selection finds only accessible Epics that carry the
label now; an Epic whose label was removed earlier cannot be discovered that way. Jira permissions
or issue security can hide issues or history. Current parent and status columns are execution-time
snapshots. Failed pages, unresolved histories, or unknown relationship snapshots are reported as
limitations with a nonzero exit status. CSV fields contain untrusted Jira text; review them before
opening an export in spreadsheet software. Formula-like cells are prefixed with an apostrophe so
spreadsheet applications treat them as text instead of evaluating them.

To analyze engineering excellence:
```bash
python3 jira_metrics/engineering_excellence.py
```

To analyze cycle times:
```bash
python3 jira_metrics/cycle_time.py
python3 jira_metrics/cycle_time.py --year 2026 --individuals-month 2 -csv
```

Cycle time runs from first code review to the latest configured completion. The report selects
tickets currently in Released that transitioned to Released during the year. By default it includes
Task, Bug, Story and Spike. Override the current issue types or compare work mixes with optional
settings in your local `.env`:

```dotenv
CYCLE_TIME_ISSUE_TYPES=Task,Bug,Story,Spike
CYCLE_TIME_EXCLUDE_LABELS=automated,dependency-update
CUSTOM_FIELD_CATEGORY=12345
CYCLE_TIME_EXCLUDE_FIELDS=CUSTOM_FIELD_CATEGORY:Maintenance,Automated
```

Either exclusion setting enables comparison. A ticket matches **any** listed label or single
custom field display value at the measured completion. Matching ignores case and surrounding
spaces. Empty fields stay included. Use an environment variable name for each numeric field ID.
Separate additional rules with a semicolon, for example `CATEGORY:Maintenance;SOURCE:Bot`.
Leave unused settings unset.

The console lists each excluded ticket key and its first matching rule once. Monthly team,
combined and optional assignee summaries compare ticket counts, median and average business days:

```text
Month: 2026-02 | All measured: 5 tickets, median 0.12 days, average 0.42 days | Excluded: 3 | After exclusions: 2 tickets, median 0.88 days, average 0.88 days
```

Skipped tickets contribute to neither group. With `-csv`, the original five columns of
`cycle_times.csv` show all measured tickets. Comparison adds excluded and remaining counts
and the remaining median and average. A group with no remaining tickets shows `N/A` times
in the console and blank times in CSV. Comparison fetches complete changelogs and stops
before export if retrieval is incomplete. Numeric Jira timestamps use the report's Denver
time zone. Timestamps with explicit offsets keep them. Compare both groups **from the same run** since
older exports may have used truncated history. Without exclusions the original retrieval
path and CSV schema stay unchanged.

`individual.py` honors the same `CYCLE_TIME_EXCLUDE_LABELS` and `CYCLE_TIME_EXCLUDE_FIELDS`
settings. `CYCLE_TIME_ISSUE_TYPES` does not apply to it, but an invalid value still stops the run.
With an exclusion set, the monthly team metrics and top contributors count only the tickets that
remain after exclusions, and the year-end summary shows each person three ways:

```text
Alex: 274 tickets, 247 points | excluded 229 tickets, 160 points | after exclusions 45 tickets, 87 points
```

With `-csv`, the existing points and tickets blocks keep all tickets, and two blocks for the tickets
after exclusions are appended with the same rows and months.

To analyze development time for selected Jira issue types:
```bash
python3 jira_metrics/development_time.py --issue-types Story,Task,Bug
python3 jira_metrics/development_time.py --issue-types Bug
python3 jira_metrics/development_time.py --issue-types Bug --start-year 2024 --end-year 2026
```
When `--year` is omitted, development time defaults to the current calendar year. Use `--start-year` and `--end-year` together to report a multi-year range; the script queries each year separately so a multi-year report matches the same annual slices run one at a time. The report prints the Jira validation query, monthly median/P85/ticket/skip metrics for `All` and available team groups, plus selected-period median/P85/ticket-count summaries over all measured tickets.

To generate monthly bug health dashboard CSVs:
```bash
python3 jira_metrics/bug_health.py --start-date 2024-01-01 --end-date 2024-03-31 --output-dir reports
```
The script also prints a concise end-of-run summary with company-level flow, latest backlog, SLA/data-quality signals, close-time percentiles, and the top teams to inspect.
