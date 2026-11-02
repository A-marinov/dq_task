import unittest

import pandas as pd

import main
from tests.helpers import DataTestCase

EXPECTED_COUNTS = {
    'MISSING_CUSTOMER_ID': 2,
    'MISSING_MATERIAL_ID': 2,
    'CUSTOMER_NOT_FOUND': 2,
    'MATERIAL_NOT_FOUND': 1,
    'COUNTRY_NOT_MAPPED': 2,
    'MISSING_COMPLETION_DATE': 1,
    'COMPLETION_BEFORE_CREATED': 2,
    'UNKNOWN_STATUS': 1,
    'PAYER_TO_SELF': 0,
    'NET_WEIGHT_NOT_NUMERIC': 3,
    'NET_WEIGHT_MISSING': 3,
}


class SampleDataTest(DataTestCase):

    def test_totals(self):
        results = self.run_checks()
        totals = (results['total_tickets'], results['total_issues'], results['tickets_with_issues'])
        self.assertEqual(totals, (18, 19, 13))

    def test_issue_count_per_check(self):
        self.assertEqual(self.counts(self.run_checks()), EXPECTED_COUNTS)

    def test_output_columns_and_result(self):
        issues = self.run_checks()['dq_issues']
        self.assertEqual(list(issues.columns), ['TICKETID', 'CHECK_NAME', 'RESULT', 'SEVERITY', 'MESSAGE', 'SYSTEM'])
        self.assertEqual(set(issues['RESULT']), {'NOT_OK'})
        self.assertEqual(set(issues['SEVERITY']), {'HIGH', 'MEDIUM'})

    def test_output_files(self):
        self.run_checks()
        issues = pd.read_csv(self.output / 'dq_issues.csv', dtype=str)
        summary = pd.read_csv(self.output / 'dq_summary.csv', dtype=str, keep_default_na=False)
        self.assertEqual(len(issues), 19)
        self.assertEqual(list(summary['CHECK_NAME'][:11]), list(EXPECTED_COUNTS))
        self.assertEqual(list(summary.columns), ['CHECK_NAME', 'SEVERITY', 'COUNT', 'COUNT_MDG', 'COUNT_SFDC'])
        self.assertEqual(summary.iloc[11:].values.tolist(), [
            ['TOTAL_TICKETS', '', '18', '', ''],
            ['TOTAL_ISSUES', '', '19', '', ''],
            ['TICKETS_WITH_ISSUES', '', '13', '', ''],
        ])

    def test_counts_per_system(self):
        summary = self.run_checks()['dq_summary'].set_index('CHECK_NAME')
        self.assertEqual(summary.loc['MISSING_CUSTOMER_ID', ['COUNT_MDG', 'COUNT_SFDC']].tolist(), [1, 1])
        self.assertEqual(summary.loc['CUSTOMER_NOT_FOUND', ['COUNT_MDG', 'COUNT_SFDC']].tolist(), [2, 0])
        self.assertTrue((summary['COUNT_MDG'] + summary['COUNT_SFDC'] == summary['COUNT']).all())

    def test_system_without_issues_gets_a_column_of_zeros(self):
        self.set_value('tickets.csv', 'T-1001', 'System', 'SAP') #T-1001 has no issues
        summary = self.run_checks()['dq_summary']
        self.assertEqual(summary['COUNT_SAP'].tolist(), [0] * 11)

    def test_ticket_without_problems_has_no_issues(self):
        self.assertEqual(self.issues_of(self.run_checks(), 'T-1001'), {})


class CountryTest(DataTestCase):

    #Returns (COUNTRY_RAW, COUNTRY_4) for T-1001
    def country_of(self, raw):
        self.set_value('tickets.csv', 'T-1001', 'Country', raw)
        tickets = main.prepare(main.load_and_validate())[0]
        ticket = tickets[tickets['TICKETID'] == 'T-1001'].iloc[0]
        return ticket['COUNTRY_RAW'], ticket['COUNTRY_4']

    def test_country_4_rules(self):
        cases = {'530': '0530', '0530': '0530', 'NMK': 'NMK', '5': '0005', '12345': '12345'}
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(self.country_of(raw), (raw, expected))

    def test_blank_country_stays_missing(self):
        raw, country_4 = self.country_of('')
        self.assertTrue(pd.isna(raw) and pd.isna(country_4))

    def test_only_numeric_codes_are_checked_against_country_map(self):
        cases = {'530': False, '999': True, '0999': True, 'NMK': False, 'XYZ': False, '': False}
        for raw, flagged in cases.items():
            with self.subTest(raw=raw):
                self.set_value('tickets.csv', 'T-1001', 'Country', raw)
                issues = self.issues_of(self.run_checks(), 'T-1001')
                self.assertEqual('COUNTRY_NOT_MAPPED' in issues, flagged)


class KeysTest(DataTestCase):

    def test_missing_id_is_not_also_reported_as_not_found(self):
        self.assertEqual(set(self.issues_of(self.run_checks(), 'T-1007')), {'MISSING_CUSTOMER_ID', 'NET_WEIGHT_NOT_NUMERIC'})

    def test_unknown_ids_are_not_found(self):
        self.set_value('tickets.csv', 'T-1001', 'CustomerID', 'CU-404')
        self.set_value('tickets.csv', 'T-1001', 'MaterialID', '424242')
        self.assertEqual(self.issues_of(self.run_checks(), 'T-1001'), {
            'CUSTOMER_NOT_FOUND': 'Customer CU-404 not found in customers table',
            'MATERIAL_NOT_FOUND': 'Material 424242 not found in materials table',
        })

    def test_ids_are_compared_as_text(self):
        #As numbers these two would be equal
        self.set_value('tickets.csv', 'T-1001', 'MaterialID', '0100001')
        self.assertIn('MATERIAL_NOT_FOUND', self.issues_of(self.run_checks(), 'T-1001'))

    def test_spaces_around_ids_are_ignored(self):
        self.set_value('tickets.csv', 'T-1001', 'CustomerID', '  CU-001  ')
        self.assertEqual(self.issues_of(self.run_checks(), 'T-1001'), {})

    def test_na_like_id_is_not_treated_as_missing(self):
        self.set_value('tickets.csv', 'T-1001', 'CustomerID', 'NA')
        self.assertEqual(self.issues_of(self.run_checks(), 'T-1001'), {
            'CUSTOMER_NOT_FOUND': 'Customer NA not found in customers table',
        })


class StatusTest(DataTestCase):

    def status_issues(self, status):
        self.set_value('tickets.csv', 'T-1001', 'Status', status)
        return self.issues_of(self.run_checks(), 'T-1001')

    def test_status_with_r_counts_as_finally_rejected(self):
        self.assertEqual(self.status_issues('Rejected (R)'), {})

    def test_known_statuses(self):
        for status in ['Completed', 'Open', 'Finally Rejected', '  Completed  ']:
            with self.subTest(status=status):
                self.assertEqual(self.status_issues(status), {})

    def test_unknown_status(self):
        self.assertEqual(self.issues_of(self.run_checks(), 'T-1011'), {'UNKNOWN_STATUS': 'Unknown status In Progress'})

    def test_status_values_are_case_sensitive(self):
        self.assertEqual(self.status_issues('completed'), {'UNKNOWN_STATUS': 'Unknown status completed'})

    def test_blank_status(self):
        self.assertEqual(self.status_issues(''), {'UNKNOWN_STATUS': 'Unknown status (blank)'})


class DatesTest(DataTestCase):

    def test_missing_completion_date_for_closed_statuses(self):
        self.set_value('tickets.csv', 'T-1006', 'CompletionDate', '') #status "Finally Rejected (R)"
        results = self.run_checks()
        self.assertEqual(self.issues_of(results, 'T-1012'), {
            'MISSING_COMPLETION_DATE': 'Completion date is missing for status Completed',
            'NET_WEIGHT_MISSING': 'Net weight is missing for FG material 100004',
        })
        self.assertEqual(self.issues_of(results, 'T-1006'), {
            'MISSING_COMPLETION_DATE': 'Completion date is missing for status Finally Rejected',
        })

    def test_no_completion_date_needed_for_other_statuses(self):
        self.set_value('tickets.csv', 'T-1011', 'CompletionDate', '') #status "In Progress"
        results = self.run_checks()
        self.assertEqual(self.issues_of(results, 'T-1003'), {})
        self.assertEqual(set(self.issues_of(results, 'T-1011')), {'UNKNOWN_STATUS'})

    def test_completion_before_created(self):
        #T-1011 is completed on the same day, which is fine
        self.assertEqual(self.tickets_with(self.run_checks(), 'COMPLETION_BEFORE_CREATED'), {'T-1004', 'T-1013'})

    def test_missing_created_date_is_not_compared(self):
        self.set_value('tickets.csv', 'T-1004', 'CreatedDate', '')
        self.assertEqual(self.tickets_with(self.run_checks(), 'COMPLETION_BEFORE_CREATED'), {'T-1013'})

    def test_unreadable_completion_date_counts_as_missing(self):
        self.set_value('tickets.csv', 'T-1009', 'CompletionDate', 'not a date')
        self.assertEqual(self.tickets_with(self.run_checks(), 'MISSING_COMPLETION_DATE'), {'T-1009', 'T-1012'})

    def test_date_with_time_is_read(self):
        self.set_value('tickets.csv', 'T-1009', 'CompletionDate', '2025-12-05 14:30')
        self.assertEqual(self.issues_of(self.run_checks(), 'T-1009'), {})

    def test_one_differently_formatted_date_does_not_break_the_others(self):
        #pandas would guess the date format from the first ticket, T-1001
        original = self.read('tickets.csv')
        for column, expected_missing in [('CreatedDate', {'T-1012'}), ('CompletionDate', {'T-1001', 'T-1012'})]:
            with self.subTest(column=column):
                self.write('tickets.csv', original)
                self.set_value('tickets.csv', 'T-1001', column, '25/11/2025')
                results = self.run_checks()
                self.assertEqual(self.tickets_with(results, 'COMPLETION_BEFORE_CREATED'), {'T-1004', 'T-1013'})
                self.assertEqual(self.tickets_with(results, 'MISSING_COMPLETION_DATE'), expected_missing)


class PayerTest(DataTestCase):

    def test_payer_to_self_is_flagged_for_tickets_of_that_customer(self):
        #CU-005 pays for itself, but no sample ticket uses it
        self.set_value('tickets.csv', 'T-1001', 'CustomerID', 'CU-005')
        self.assertEqual(self.issues_of(self.run_checks(), 'T-1001'), {
            'PAYER_TO_SELF': 'Customer CU-005 is set as its own payer',
        })

    def test_other_payer_or_no_payer_is_fine(self):
        results = self.run_checks()
        #T-1002's customer pays CU-001, T-1001's customer has no payer
        self.assertNotIn('PAYER_TO_SELF', self.issues_of(results, 'T-1002'))
        self.assertNotIn('PAYER_TO_SELF', self.issues_of(results, 'T-1001'))


class NetWeightTest(DataTestCase):

    def test_text_weight_is_not_numeric(self):
        issues = self.issues_of(self.run_checks(), 'T-1002')
        self.assertEqual(issues['NET_WEIGHT_NOT_NUMERIC'], 'Net weight abc is not numeric')

    def test_decimal_comma_is_not_numeric(self):
        self.set_value('tickets.csv', 'T-1001', 'MaterialID', '100009') #net weight "1,2"
        self.assertEqual(self.issues_of(self.run_checks(), 'T-1001'), {
            'NET_WEIGHT_NOT_NUMERIC': 'Net weight 1,2 is not numeric',
        })

    def test_numeric_weights_are_accepted(self):
        for weight in ['0', '0.0', '2.5', '  2.5  ', '1e3', '-1']:
            with self.subTest(weight=weight):
                self.set_value('materials.csv', '100001', 'NetWeightKg', weight)
                self.assertEqual(self.issues_of(self.run_checks(), 'T-1001'), {})

    def test_missing_weight_only_matters_for_fg(self):
        self.set_value('materials.csv', '100003', 'NetWeightKg', '') #RM material used by T-1003
        results = self.run_checks()
        self.assertEqual(self.issues_of(results, 'T-1003'), {})
        self.assertEqual(self.issues_of(results, 'T-1005'), {'CUSTOMER_NOT_FOUND': 'Customer CU-XXX not found in customers table'})
        self.assertEqual(self.tickets_with(results, 'NET_WEIGHT_MISSING'), {'T-1004', 'T-1012', 'T-1018'})


class EmptyAndLeftoverRowsTest(DataTestCase):

    def test_no_tickets(self):
        self.write('tickets.csv', self.read('tickets.csv').split('\n', 1)[0] + '\n')
        results = self.run_checks()
        self.assertEqual((results['total_tickets'], results['total_issues'], results['tickets_with_issues']), (0, 0, 0))
        self.assertEqual(self.counts(results), dict.fromkeys(EXPECTED_COUNTS, 0))
        self.assertTrue((self.output / 'dq_issues.csv').exists())

    def test_fully_empty_ticket_rows_are_ignored(self):
        #Excel can leave rows like this at the end of a file
        self.add_row('tickets.csv', ',,,,,,,,')
        results = self.run_checks()
        self.assertEqual((results['total_tickets'], results['total_issues'], results['tickets_with_issues']), (18, 19, 13))


if __name__ == '__main__':
    unittest.main()
