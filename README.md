# Data Quality Checks — Mini FTR

`main.py` runs the checks from `TASK.md` (Parts A–D) on the CSVs in `data/` and writes
`output/dq_issues.csv` and `output/dq_summary.csv`. `app.py` is the Flask web app (Part E).

## How to run

Requires Python 3.11 or newer.

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt

python main.py                    # run the checks, print the totals, write output/
flask --app app run               # web app on http://127.0.0.1:5000
```

On startup the app loads the input files. Click **Run checks** to see the results: the home page shows
the totals, summary and CSV downloads, and the **Issues** page lets you filter by `ticketid`,
`check_name`, `system` and `severity`.

## Replacing the input files

Put the new exports in `data/` with the same file names and click **Run checks**. The files are validated
first: each must exist, be a UTF-8 CSV with commas, have the required columns, and have filled-in, unique
keys.
The home page lists the exact requirements.

## Tests

```bash
python -m unittest
```

The tests in `tests/` cover file validation (missing, empty, broken or wrongly separated files, duplicate
or empty keys), every check, the web app and the command-line script. Each test uses a temporary copy of
`data/`, so the real files are never changed. No extra packages are needed.

## Assumptions

- Column names become UPPER_SNAKE_CASE, so `PayerTo`, `Payer To` and `PAYER_TO` all work.
- Only empty cells count as missing (`NA` stays text), and fully empty rows are ignored.
- Dates must be `YYYY-MM-DD` (a time after it is fine); other formats count as missing.
- Numeric country codes are padded to 4 digits (`530` → `0530`). Non-numeric codes like `NMK` are kept and
  never reported as `COUNTRY_NOT_MAPPED`.
- `MISSING_COMPLETION_DATE` uses `STATUS_CLEAN`, so `Finally Rejected (R)` counts as Finally Rejected.
- Checks run per ticket, because every issue needs a `TICKETID`. That's why `PAYER_TO_SELF` is 0:
  `CU-005` and `CU-007` pay for themselves, but no ticket uses them.
- `dq_summary.csv` lists all 11 checks, including those with 0 issues, with the count in total and per
  system (`COUNT_MDG`, `COUNT_SFDC`), followed by the rows `TOTAL_TICKETS`, `TOTAL_ISSUES` and
  `TICKETS_WITH_ISSUES`.
