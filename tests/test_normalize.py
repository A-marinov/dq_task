import unittest

from main import normalize


class NormalizeTest(unittest.TestCase):

    def test_column_names_become_upper_snake_case(self):
        cases = {
            'TicketID': 'TICKET_ID',
            'CreatedDate': 'CREATED_DATE',
            'CountryCode4': 'COUNTRY_CODE4',
            'NetWeightKg': 'NET_WEIGHT_KG',
            'TaxID': 'TAX_ID',
            'BaseUoM': 'BASE_UOM', #needs the FIXES exception
            'BaseUOM': 'BASE_UOM',
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(normalize(raw), expected)

    def test_spelling_styles_of_the_same_name_match(self):
        for raw in ['PayerTo', 'Payer To', 'Payer_To', 'PAYER_TO', 'payer_to', 'payer-to', '  Payer  To  ', 'Payer__To']:
            with self.subTest(raw=raw):
                self.assertEqual(normalize(raw), 'PAYER_TO')


if __name__ == '__main__':
    unittest.main()
