import re
import unittest

import app
from tests.helpers import DataTestCase

#Query -> number of issues shown
FILTER_CASES = {
    '': 19,
    'severity=HIGH': 10,
    'severity=MEDIUM': 9,
    'system=SFDC': 2,
    'ticketid=t-101': 11,
    'ticketid=t-1017': 2,
    'severity=HIGH&system=MDG': 8,
    'check_name=NET_WEIGHT_MISSING': 3,
    'ticketid=t-1013&severity=MEDIUM': 1,
    'ticketid=xyz': 0,
    'ticketid=T-10(': 0, #not read as a regex
    'severity=%20HIGH%20': 10, #spaces are trimmed
    'severity=high': 0, #exact match only
    'severity=LOW': 0,
    'colour=red': 19,
}

def boom(*args):
    raise RuntimeError('disk on fire')


#Each test starts like a freshly started app
class AppTestCase(DataTestCase):

    def setUp(self):
        super().setUp()
        self.patch(app, 'OUTPUT_PATH', self.output)
        self.client = app.app.test_client()
        self.start_app()

    def start_app(self):
        app.state.update(files=[], files_loaded_at=None, results=None, ran_at=None, errors=[], failed_at=None)
        app.load_files()

    def click_run_checks(self, back_to='home'):
        return self.client.post('/run', data={'back_to': back_to})

    #Returns (status, text, Content-Disposition)
    def get(self, url):
        response = self.client.get(url)
        try:
            return response.status_code, response.get_data(as_text=True), response.headers.get('Content-Disposition', '')
        finally:
            response.close()

    def page(self, url):
        return self.get(url)[1]

    def box(self, page):
        if 'class="warning"' in page:
            return 'warning'
        if 'class="error"' in page:
            return 'error'
        return None

    def shown(self, page):
        match = re.search(r'Showing (\d+) of \d+ issues', page)
        if match:
            return int(match.group(1))
        self.assertIn('No issues match these filters', page)
        return 0


class StartTest(AppTestCase):

    def test_files_are_listed_and_the_checks_wait_for_the_button(self):
        page = self.page('/')
        for line in ['[OK] tickets.csv (18 rows)', '[OK] customers.csv (9 rows)', '[OK] materials.csv (10 rows)', '[OK] country_map.csv (11 rows)']:
            self.assertIn(line, page)
        self.assertIn('Click <strong>Run checks</strong> to run the data quality checks', page)
        self.assertNotIn('Total issues', page)
        self.assertIsNone(self.box(page))

    def test_issues_page_before_the_first_run(self):
        self.assertIn("The checks haven't run yet", self.page('/issues'))

    def test_downloads_before_the_first_run(self):
        self.assertEqual(self.get('/download/dq_issues.csv')[0], 404)

    def test_broken_files_at_start(self):
        self.rename_column('customers.csv', 'PayerTo', 'Payer')
        self.start_app()
        home, issues = self.page('/'), self.page('/issues')
        self.assertEqual(self.box(home), 'error')
        self.assertIn('customers.csv is missing column PayerTo', home)
        self.assertNotIn('Files loaded', home)
        self.assertNotIn('Total issues', home)
        self.assertIn('Run checks</button>', home)
        self.assertIn('About the data', home)
        self.assertEqual(self.box(issues), 'error')
        self.assertNotIn("haven't run yet", issues)
        self.assertNotIn('class="filters"', issues)


class RunChecksTest(AppTestCase):

    def test_run_shows_the_results(self):
        self.assertEqual(self.click_run_checks().status_code, 302)
        page = self.page('/')
        for text in ['Last run:', 'Total tickets: 18', 'Total issues: 19', 'Tickets with at least one issue: 13', 'PAYER_TO_SELF']:
            self.assertIn(text, page)
        self.assertNotIn('TOTAL_TICKETS', page) #the total rows are only in the CSV
        self.assertNotIn('to run the data quality checks', page)

    def test_run_goes_back_to_the_page_it_was_clicked_on(self):
        cases = {'home': '/', 'issues': '/issues', 'https://evil.example': '/', '': '/'}
        for back_to, location in cases.items():
            with self.subTest(back_to=back_to):
                self.assertEqual(self.click_run_checks(back_to).headers['Location'], location)

    def test_run_needs_a_post(self):
        self.assertEqual(self.get('/run')[0], 405)

    def test_failed_run_keeps_the_last_results(self):
        self.click_run_checks()
        self.rename_column('customers.csv', 'PayerTo', 'Payer')
        self.click_run_checks()
        home, issues = self.page('/'), self.page('/issues')
        self.assertEqual(self.box(home), 'warning')
        self.assertIn('customers.csv is missing column PayerTo', home)
        self.assertIn('Total issues: 19', home)
        self.assertNotIn('Files loaded', home)
        self.assertEqual(self.box(issues), 'warning')
        self.assertEqual(self.shown(issues), 19)

    def test_download_after_a_failed_run_is_the_last_good_file(self):
        self.click_run_checks()
        self.write('materials.csv', '')
        self.click_run_checks()
        status, text, _ = self.get('/download/dq_issues.csv')
        self.assertEqual(status, 200)
        self.assertEqual(len(text.strip().splitlines()), 20) #header + 19 issues

    def test_fixing_the_file_clears_the_warning(self):
        self.click_run_checks()
        self.rename_column('customers.csv', 'PayerTo', 'Payer')
        self.click_run_checks()
        self.rename_column('customers.csv', 'Payer', 'PayerTo')
        self.click_run_checks()
        page = self.page('/')
        self.assertIsNone(self.box(page))
        self.assertIn('Files loaded', page)

    def test_unexpected_error_while_loading(self):
        self.patch(app, 'load_and_validate', boom)
        self.click_run_checks()
        page = self.page('/')
        self.assertEqual(self.box(page), 'error')
        self.assertIn('Unexpected error while loading the files: disk on fire', page)

    def test_unexpected_error_while_running_the_checks(self):
        self.click_run_checks()
        self.patch(app, 'run_checks', boom)
        self.click_run_checks()
        page = self.page('/')
        self.assertEqual(self.box(page), 'warning')
        self.assertIn('Unexpected error while running the checks: disk on fire', page)
        self.assertIn('Files loaded', page) #the files themselves were fine


class IssuesPageTest(AppTestCase):

    def setUp(self):
        super().setUp()
        self.click_run_checks()

    def test_filters(self):
        for query, expected in FILTER_CASES.items():
            with self.subTest(query=query):
                self.assertEqual(self.shown(self.page('/issues?' + query)), expected)

    def test_chosen_filters_stay_selected(self):
        page = self.page('/issues?ticketid=t-10&check_name=MISSING_CUSTOMER_ID&system=MDG&severity=HIGH')
        for text in ['value="t-10"', 'value="MISSING_CUSTOMER_ID" selected', 'value="MDG" selected', 'value="HIGH" selected']:
            self.assertIn(text, page)

    def test_dropdowns_apply_as_soon_as_a_value_is_picked(self):
        page = self.page('/issues')
        for name in ['check_name', 'system', 'severity']:
            self.assertIn(f'<select name="{name}" onchange="this.form.submit()">', page)

    def test_dropdowns_keep_all_options_while_filtering(self):
        self.assertIn('<option value="MEDIUM"', self.page('/issues?severity=HIGH'))

    def test_html_in_the_data_is_escaped(self):
        self.set_value('tickets.csv', 'T-1011', 'Status', '<script>alert(1)</script>')
        self.click_run_checks()
        page = self.page('/issues')
        self.assertNotIn('<script>alert(1)</script>', page)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', page)

    def test_no_issues_at_all(self):
        self.write('tickets.csv', self.read('tickets.csv').split('\n', 1)[0] + '\n')
        self.click_run_checks()
        self.assertIn('Total issues: 0', self.page('/'))
        status, page, _ = self.get('/issues')
        self.assertEqual(status, 200)
        self.assertEqual(self.shown(page), 0)


class DownloadTest(AppTestCase):

    def setUp(self):
        super().setUp()
        self.click_run_checks()

    def test_both_files_download(self):
        for name in ['dq_issues.csv', 'dq_summary.csv']:
            with self.subTest(name=name):
                response = self.client.get(f'/download/{name}')
                self.addCleanup(response.close)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers['Content-Disposition'], f'attachment; filename={name}')
                self.assertEqual(response.get_data(), (self.output / name).read_bytes())

    def test_only_the_two_output_files_can_be_downloaded(self):
        for url in ['/download/main.py', '/download/../main.py', '/download/..%2Fmain.py', '/download/tickets.csv', '/download/DQ_ISSUES.CSV']:
            with self.subTest(url=url):
                self.assertEqual(self.get(url)[0], 404)


if __name__ == '__main__':
    unittest.main()
