import unittest

from lab.s85_punts import card_state, final_punts, relation


class PuntCloseoutTests(unittest.TestCase):
    def test_final_table_excludes_halftime(self):
        text = ('Final Team Statistics\nPUNTS Number and Average 0-0.0    2-45.5\n'
                'Halftime Summary\nPunts-Number and Average 0 - 0.0   1 - 43.0\n')
        self.assertEqual((0, 2), final_punts(text))
        with self.assertRaises(ValueError):
            final_punts(text.split('Halftime Summary')[1])

    def test_inactive_is_not_zero(self):
        self.assertEqual(('inactive', None), card_state(None, 'INA'))
        with self.assertRaises(ValueError):
            card_state({'state':'known','value':0}, 'INA')

    def test_missing_credit_is_unknown(self):
        self.assertEqual(('unknown', None), card_state(None, 'ACT'))
        self.assertEqual(('unknown', None), card_state({'state':'missing','value':None}, 'ACT'))
        self.assertEqual(('known', 0), card_state({'state':'known','value':0}, 'ACT'))

    def test_equal_is_distinct_from_decided_or_void(self):
        self.assertEqual('equal', relation('known', 5, '5'))
        self.assertEqual('above', relation('known', 5, '4.5'))
        self.assertEqual('below', relation('known', 0, '4.5'))
        self.assertEqual('inactive', relation('inactive', None, '4.5'))
