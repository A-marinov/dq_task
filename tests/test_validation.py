import unittest

import main
from tests.helpers import DataTestCase


class SampleFilesTest(DataTestCase):

    def test_sample_files_pass(self):
        self.assertEqual(self.validation_messages(), [])

    def test_ids_and_codes_are_read_as_text(self):
        frames = main.load_and_validate()
        self.assertEqual(frames['materials.csv']['MATERIAL_ID'].iloc[0], '100001')
        self.assertEqual(frames['country_map.csv']['COUNTRY_CODE4'].iloc[0], '0430')


class MissingOrUnreadableFilesTest(DataTestCase):

    def test_missing_file(self):
        (self.data / 'tickets.csv').unlink()
        self.assertEqual(self.validation_messages(), ['tickets.csv not found in data/'])

    def test_empty_file(self):
        self.write('materials.csv', '')
        self.assertEqual(self.validation_messages(), ['materials.csv is empty'])

    def test_file_not_saved_as_utf8(self):
        #What Excel's "CSV (Comma delimited)" and "Unicode Text" options save
        text = self.read('customers.csv').replace('Alpha Store', 'Alpha Störe')
        for encoding in ['cp1252', 'utf-16']:
            with self.subTest(encoding=encoding):
                self.write('customers.csv', text, encoding=encoding)
                self.assertEqual(self.validation_messages(), [
                    'customers.csv is not saved as UTF-8: in Excel use Save As -> CSV UTF-8 (Comma delimited)',
                ])

    def test_row_with_too_many_fields(self):
        self.add_row('tickets.csv', 'T-1019,2025-12-09,2025-12-10,530,MDG,Completed,aneta,CU-001,100001,EXTRA')
        messages = self.validation_messages()
        self.assertEqual(len(messages), 1)
        self.assertTrue(messages[0].startswith('tickets.csv could not be read as CSV:'), messages[0])

    def test_file_without_header_row(self):
        self.write('country_map.csv', self.read('country_map.csv').split('\n', 1)[1])
        self.assertEqual(self.validation_messages(), [
            'country_map.csv is missing column CountryCode4',
            'country_map.csv is missing column CountryName',
            'country_map.csv is missing column Region',
        ])


class ColumnsTest(DataTestCase):

    def test_missing_column_is_reported_as_written(self):
        self.rename_column('customers.csv', 'PayerTo', 'Payer')
        self.assertEqual(self.validation_messages(), ['customers.csv is missing column PayerTo'])

    def test_problems_in_several_files_are_reported_together(self):
        self.drop_column('customers.csv', 'TaxID')
        self.drop_column('country_map.csv', 'Region')
        (self.data / 'materials.csv').unlink()
        self.assertEqual(self.validation_messages(), [
            'customers.csv is missing column TaxID',
            'materials.csv not found in data/',
            'country_map.csv is missing column Region',
        ])

    def test_semicolon_separator(self):
        self.write('country_map.csv', self.read('country_map.csv').replace(',', ';'))
        self.assertEqual(self.validation_messages(), [
            'country_map.csv is missing column CountryCode4',
            'country_map.csv is missing column CountryName',
            'country_map.csv is missing column Region',
            'country_map.csv: check that the file uses commas as separators',
        ])

    def test_tab_separator(self):
        self.write('tickets.csv', self.read('tickets.csv').replace(',', '\t'))
        messages = self.validation_messages()
        self.assertEqual(len(messages), 10) #9 missing columns + the hint
        self.assertEqual(messages[-1], 'tickets.csv: check that the file uses commas as separators')

    def test_extra_columns_and_column_order_do_not_matter(self):
        self.save_rows('materials.csv', [row + ['extra'] for row in self.rows('materials.csv')])
        self.save_rows('customers.csv', [row[::-1] for row in self.rows('customers.csv')])
        self.assertEqual(self.validation_messages(), [])

    def test_header_spelling_style_does_not_matter(self):
        self.rename_column('customers.csv', 'CustomerID', 'Customer ID')
        self.rename_column('customers.csv', 'CustomerName', 'CUSTOMER_NAME')
        self.rename_column('customers.csv', 'PayerTo', 'payer-to')
        self.assertEqual(self.validation_messages(), [])

    def test_spaces_around_headers_and_values_are_removed(self):
        self.rename_column('customers.csv', 'PayerTo', '  PayerTo  ')
        self.set_value('customers.csv', 'CU-001', 'CustomerName', '  Alpha Store  ')
        customers = main.load_and_validate()['customers.csv']
        self.assertEqual(customers['CUSTOMER_NAME'].iloc[0], 'Alpha Store')

    def test_cells_with_only_spaces_count_as_missing(self):
        self.set_value('tickets.csv', 'T-1001', 'CustomerID', '   ')
        tickets = main.load_and_validate()['tickets.csv']
        self.assertTrue(tickets['CUSTOMER_ID'].isna().iloc[0])

    def test_na_like_text_is_kept_as_text(self):
        #"NA" is also a country code (Namibia)
        self.set_value('tickets.csv', 'T-1001', 'Country', 'NA')
        self.set_value('tickets.csv', 'T-1001', 'CustomerID', 'NULL')
        ticket = main.load_and_validate()['tickets.csv'].iloc[0]
        self.assertEqual((ticket['COUNTRY'], ticket['CUSTOMER_ID']), ('NA', 'NULL'))


class KeysTest(DataTestCase):

    def test_duplicate_key(self):
        self.add_row('materials.csv', '100001,FG,EA,0.5')
        self.assertEqual(self.validation_messages(), ['materials.csv has duplicate MaterialID values: 100001'])

    def test_at_most_five_duplicates_are_listed(self):
        for row in self.rows('materials.csv')[1:8]:
            self.add_row('materials.csv', ','.join(row[:3]) + ',1')
        self.assertEqual(self.validation_messages(), [
            'materials.csv has duplicate MaterialID values: 100001, 100002, 100003, 100004, 100005',
        ])

    def test_empty_key(self):
        for count in [1, 2]:
            with self.subTest(empty_keys=count):
                self.add_row('customers.csv', ',Ghost Ltd,0530,,')
                self.assertEqual(self.validation_messages(), [f'customers.csv has {count} row(s) with an empty CustomerID'])

    def test_country_codes_without_leading_zeros(self):
        #Excel turns 0530 into 530 when it saves the file again
        rows = self.rows('country_map.csv')
        self.save_rows('country_map.csv', [rows[0]] + [[row[0].lstrip('0')] + row[1:] for row in rows[1:]])
        self.assertEqual(self.validation_messages(), [
            'country_map.csv has CountryCode4 values that are not 4 digits: 430, 438, 460, 470, 472 '
            '(Excel may have removed the leading zeros: format the column as Text)',
        ])

    def test_non_numeric_country_codes_are_allowed(self):
        self.add_row('country_map.csv', 'NMK,North Macedonia,NON_EU')
        self.assertEqual(self.validation_messages(), [])


class FileFormatTest(DataTestCase):

    def test_utf8_bom_from_excel(self):
        self.write('tickets.csv', '﻿' + self.read('tickets.csv'))
        self.assertEqual(self.validation_messages(), [])

    def test_windows_line_endings(self):
        for file_name in main.REQUIRED_COLUMNS:
            self.write(file_name, self.read(file_name).replace('\n', '\r\n'))
        self.assertEqual(self.validation_messages(), [])

    def test_blank_lines_are_ignored(self):
        self.write('customers.csv', self.read('customers.csv') + '\n\n\n')
        self.assertEqual(len(main.load_and_validate()['customers.csv']), 9)

    def test_header_only_file_is_valid(self):
        self.write('tickets.csv', self.read('tickets.csv').split('\n', 1)[0] + '\n')
        self.assertEqual(self.validation_messages(), [])

    def test_fully_empty_rows_are_ignored(self):
        #Excel can leave rows like this at the end of a file
        self.add_row('customers.csv', ',,,,')
        self.assertEqual(self.validation_messages(), [])
        self.assertEqual(len(main.load_and_validate()['customers.csv']), 9)


if __name__ == '__main__':
    unittest.main()
