import csv
import hashlib
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import main

PROJECT = Path(__file__).resolve().parent.parent
SAMPLE_DATA = PROJECT / 'data'

def fingerprint():
    files = sorted(p for folder in ('data', 'output') for p in (PROJECT / folder).glob('*') if p.is_file())
    return {str(p.relative_to(PROJECT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}

REAL_FILES = fingerprint()


#Each test works on its own copy of data/ in a temporary folder
class DataTestCase(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / 'data'
        self.output = self.root / 'output'
        shutil.copytree(SAMPLE_DATA, self.data)
        self.patch(main, 'DATA_PATH', self.data)
        self.patch(main, 'OUTPUT_PATH', self.output)

    #The tests must never touch the real files
    @classmethod
    def tearDownClass(cls):
        if fingerprint() != REAL_FILES:
            raise AssertionError('The real data/ or output/ folder changed while the tests ran')

    def patch(self, target, name, value):
        patcher = mock.patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def read(self, file_name):
        return (self.data / file_name).read_text(encoding='utf-8')

    #As bytes, so Windows doesn't change the line endings
    def write(self, file_name, text, encoding='utf-8'):
        (self.data / file_name).write_bytes(text.encode(encoding))

    def add_row(self, file_name, row):
        self.write(file_name, self.read(file_name) + row + '\n')

    def rows(self, file_name):
        return list(csv.reader(io.StringIO(self.read(file_name))))

    def save_rows(self, file_name, rows):
        out = io.StringIO()
        csv.writer(out, lineterminator='\n').writerows(rows)
        self.write(file_name, out.getvalue())

    #The row is found by its first column, e.g. a TicketID
    def set_value(self, file_name, row_key, column, value):
        rows = self.rows(file_name)
        index = rows[0].index(column)
        matches = [row for row in rows[1:] if row[0] == row_key]
        self.assertEqual(len(matches), 1, f'{row_key} should appear once in {file_name}')
        matches[0][index] = value
        self.save_rows(file_name, rows)

    def rename_column(self, file_name, old, new):
        rows = self.rows(file_name)
        rows[0][rows[0].index(old)] = new
        self.save_rows(file_name, rows)

    def drop_column(self, file_name, column):
        rows = self.rows(file_name)
        index = rows[0].index(column)
        self.save_rows(file_name, [row[:index] + row[index + 1:] for row in rows])

    def validation_messages(self):
        try:
            main.load_and_validate()
        except main.DataValidationError as e:
            return e.messages
        return []

    def run_checks(self):
        return main.run_checks()

    #{check name: message} for one ticket
    def issues_of(self, results, ticket_id):
        rows = results['dq_issues'][results['dq_issues']['TICKETID'] == ticket_id]
        return dict(zip(rows['CHECK_NAME'], rows['MESSAGE']))

    def tickets_with(self, results, check_name):
        issues = results['dq_issues']
        return set(issues.loc[issues['CHECK_NAME'] == check_name, 'TICKETID'])

    def counts(self, results):
        return dict(zip(results['dq_summary']['CHECK_NAME'], results['dq_summary']['COUNT']))
