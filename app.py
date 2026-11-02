from datetime import datetime

from flask import Flask, abort, redirect, render_template, request, send_from_directory, url_for

from main import OUTPUT_PATH, REQUIRED_COLUMNS, DataValidationError, load_and_validate, run_checks

app = Flask(__name__)

state = {
    'files': [],
    'files_loaded_at': None,
    'results': None,
    'ran_at': None,
    'errors': [],
    'failed_at': None,
}

DOWNLOADS = {'dq_issues.csv', 'dq_summary.csv'}

def record_failure(messages):
    state['errors'] = messages
    state['failed_at'] = datetime.now()

#Returns None if the files can't be used
def load_files():
    state['files'] = []
    try:
        frames = load_and_validate()
    except DataValidationError as e:
        record_failure(e.messages)
        return None
    except Exception as e:
        record_failure([f'Unexpected error while loading the files: {e}'])
        return None

    state['files'] = [(file_name, len(df)) for file_name, df in frames.items()]
    state['files_loaded_at'] = datetime.now()
    state['errors'] = []
    state['failed_at'] = None
    return frames

#The files may have been replaced, so load them again first
def run_all():
    frames = load_files()
    if frames is None:
        return
    try:
        results = run_checks(frames)
    except Exception as e:
        record_failure([f'Unexpected error while running the checks: {e}'])
        return

    state['results'] = results
    state['ran_at'] = datetime.now()

#Only load the files at startup, the checks run when the button is clicked
load_files()

@app.route('/')
def home():
    results = state['results']
    summary_table = results['dq_summary'].to_html(index=False) if results else None
    return render_template(
        'home.html',
        state=state,
        summary_table=summary_table,
        required_columns=REQUIRED_COLUMNS,
    )

#Redirect so that refreshing the page doesn't run the checks again
@app.route('/run', methods=['POST'])
def run():
    run_all()
    back_to = request.form.get('back_to')
    if back_to not in ('home', 'issues'):
        back_to = 'home'
    return redirect(url_for(back_to))

@app.route('/issues')
def issues():
    results = state['results']
    if not results:
        return render_template('issues.html', state=state)

    filters = {name: request.args.get(name, '').strip() for name in ['ticketid', 'check_name', 'system', 'severity']}
    dq_issues = results['dq_issues']
    filtered = dq_issues

    #regex=False so that input like "T-10(" doesn't break the search
    if filters['ticketid']:
        filtered = filtered[filtered['TICKETID'].str.contains(filters['ticketid'], case=False, regex=False, na=False)]
    if filters['check_name']:
        filtered = filtered[filtered['CHECK_NAME'] == filters['check_name']]
    if filters['system']:
        filtered = filtered[filtered['SYSTEM'] == filters['system']]
    if filters['severity']:
        filtered = filtered[filtered['SEVERITY'] == filters['severity']]

    #Use the full table, otherwise options disappear while filtering
    options = {
        'check_name': sorted(dq_issues['CHECK_NAME'].dropna().unique()),
        'system': sorted(dq_issues['SYSTEM'].dropna().unique()),
        'severity': sorted(dq_issues['SEVERITY'].dropna().unique()),
    }

    return render_template(
        'issues.html',
        state=state,
        filters=filters,
        options=options,
        shown=len(filtered),
        total=len(dq_issues),
        issues_table=filtered.to_html(index=False, na_rep=''),
    )

#Only the two output files can be downloaded
@app.route('/download/<name>')
def download(name):
    if name not in DOWNLOADS or not state['results']:
        abort(404)
    return send_from_directory(OUTPUT_PATH, name, as_attachment=True)

if __name__ == '__main__':
    app.run(debug=True)
