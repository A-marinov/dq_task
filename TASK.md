# Junior Data Quality Analyst Exercise (Mini FTR)

## Goal
Join several weekly exports, run data quality checks, and produce:
- `dq_issues.csv` (long format, one row per issue)
- `dq_summary.csv` (counts per check + overall numbers)
- A **small web app** that shows the results (summary + issues with filters)

## Input
CSV files in `./data`:
- tickets.csv
- customers.csv
- materials.csv
- country_map.csv

## Part A — Data prep
- Load CSVs
- Standardize column names to UPPER_SNAKE_CASE
- Strip whitespace
- Treat IDs as strings (TicketID, CustomerID, MaterialID)
- Parse CreatedDate and CompletionDate with errors='coerce'

### Country normalization
Create:
- COUNTRY_RAW (original)
- COUNTRY_4 (normalized)
Rules:
- numeric length 3 -> left pad to 4 (530 -> 0530)
- numeric length 4 -> keep
- non-numeric (NMK) -> keep as-is

## Part B — Master join
Build MASTER_DF starting from tickets:
- left join customers on CustomerID
- left join materials on MaterialID
- left join country_map on COUNTRY_4 = CountryCode4

## Part C — Checks (output only NOT_OK rows)
Output schema:
TICKETID | CHECK_NAME | RESULT | SEVERITY | MESSAGE | SYSTEM

Checks:
1) Missing keys (HIGH)
- MISSING_CUSTOMER_ID
- MISSING_MATERIAL_ID

2) Missing joins (HIGH)
- CUSTOMER_NOT_FOUND (when CustomerID provided)
- MATERIAL_NOT_FOUND (when MaterialID provided)

3) Country invalid (MEDIUM)
- COUNTRY_NOT_MAPPED: COUNTRY_4 is numeric but not found in country_map
- Do NOT trigger this for non-numeric codes like NMK

4) Date logic (HIGH)
- MISSING_COMPLETION_DATE: status Completed/Finally Rejected and completion missing
- COMPLETION_BEFORE_CREATED: completion < created

5) Status normalization (MEDIUM)
Create STATUS_CLEAN:
- if raw contains '(R)' -> Finally Rejected else keep
Then:
- UNKNOWN_STATUS if STATUS_CLEAN not in {Completed, Open, Finally Rejected}

6) Customer payer rule (MEDIUM)
- PAYER_TO_SELF if PayerTo == CustomerID

7) Material numeric fields (MEDIUM)
- NET_WEIGHT_NOT_NUMERIC if provided but not numeric
- NET_WEIGHT_MISSING if MaterialType == FG and net weight missing

## Part D — Reporting
Create dq_summary.csv with counts per CHECK_NAME (+ severity, optionally system).
Also provide (in summary output or logs):
- total tickets
- total issues
- tickets with >= 1 issue

Export to `./output`:
- dq_issues.csv
- dq_summary.csv

## Part E — Web app (Flask or Django; Flask is enough)
Build a small web app that:
- Has a home page with overall totals + the summary table
- Has an Issues page that shows the issues table with filters (query params are fine):
  - ticketid
  - check_name
  - system
  - severity
- Bonus: buttons/links to download the generated CSVs

Constraint: results can be computed at startup (no DB needed).

Expected effort: 3–6 hours.
