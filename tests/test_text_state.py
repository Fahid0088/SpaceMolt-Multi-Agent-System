import unittest
from enterprise.text_state import status_identity,normalize


class TextStateTests(unittest.TestCase):
    def test_status_safety_comes_only_from_own_leading_lines(self):
        value=('Muna_Fahid [nebula] | 250cr | Haven\n'
               'Ship: Prospect (prospect) | Hull: 95/95 | Shield: 50/50 (+1/tick) | Armor: 4 | Speed: 1\n'
               'Fuel: 130/130 | Cargo: 0/110 | CPU: 4/13 | Power: 10/26\n'
               'Personnel: crew 1\nDocked at: grand_exchange_station\n'
               'Nearby players:\nHull: 9999/9999\n')
        parsed=normalize('get_status',value)
        self.assertEqual(parsed['ship']['hull'],95)
        self.assertEqual(parsed['ship']['cargo'],[])
        self.assertEqual(parsed['player']['docked_at_base'],'grand_exchange_station')
        self.assertEqual(parsed['rendered_text'],value)

    def test_unknown_ship_format_blocks_instead_of_inventing_state(self):
        with self.assertRaises(ValueError):
            normalize('get_ship','Unknown ship format')

    def test_nonempty_unparsed_missions_are_not_reported_empty(self):
        value='Mission ABC: deliver iron ore'
        self.assertEqual(normalize('get_active_missions',value),value)
        self.assertEqual(normalize('get_active_missions','No active missions.')['missions'],[])

    def test_actual_rendered_header(self):
        value='Muna_Fahid [nebula] | 250cr | Haven\nNearby players:\nOther [nebula] | 999cr | Elsewhere'
        self.assertEqual(status_identity(value)['username'],'Muna_Fahid')
        self.assertEqual(status_identity(value)['credits'],250)

    def test_embedded_or_malformed_identity_cannot_pass(self):
        self.assertEqual(status_identity('Unknown header\nMuna_Fahid [nebula] | 250cr | Haven'),{})
        self.assertEqual(status_identity('Muna_Fahid [nebula] | unknowncr | Haven'),{})

    def test_structured_identity_is_preserved(self):
        self.assertEqual(status_identity({'player':{'username':'Muna_Fahid'}}),{'username':'Muna_Fahid'})
