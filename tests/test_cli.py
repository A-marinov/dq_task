import shutil
import subprocess
import sys
import unittest

from tests.helpers import PROJECT, DataTestCase


#Runs a copy of main.py next to the copied data
class CommandLineTest(DataTestCase):

    def run_script(self):
        shutil.copy(PROJECT / 'main.py', self.root / 'main.py')
        return subprocess.run([sys.executable, 'main.py'], cwd=self.root, capture_output=True, text=True, timeout=120)

    def test_prints_the_totals_and_writes_the_outputs(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        for line in ['Total tickets: 18', 'Total issues: 19', 'Tickets with >= 1 issue: 13']:
            self.assertIn(line, result.stdout)
        self.assertTrue((self.output / 'dq_issues.csv').exists())
        self.assertTrue((self.output / 'dq_summary.csv').exists())

    def test_problems_are_listed_without_a_traceback(self):
        self.rename_column('customers.csv', 'PayerTo', 'Payer')
        self.write('materials.csv', '')
        result = self.run_script()
        self.assertEqual(result.returncode, 0)
        self.assertIn('Data validation failed:', result.stdout)
        self.assertIn(' - customers.csv is missing column PayerTo', result.stdout)
        self.assertIn(' - materials.csv is empty', result.stdout)
        self.assertNotIn('Traceback', result.stderr)
        self.assertFalse((self.output / 'dq_issues.csv').exists()) #nothing is written for bad files


if __name__ == '__main__':
    unittest.main()
