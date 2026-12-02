import unittest

from lab.peer_identity import present, team, unique_player


class PeerIdentity(unittest.TestCase):
    def test_consensus_requires_one_candidate(self):
        self.assertEqual(unique_player({'G'},{'G'}),('G','Both ID paths'))
        self.assertEqual(unique_player(set(),{'G'}),('G','One ID path'))
        self.assertEqual(unique_player({'G'},{'H'}),(None,'Conflicting player IDs'))
        self.assertEqual(unique_player({'G','H'},set()),(None,'Conflicting player IDs'))
        self.assertEqual(unique_player(set(),set()),(None,'Missing player ID'))

    def test_component_missing_and_source_team_aliases(self):
        self.assertTrue(present('0'))
        for value in (None, '', 'NA', 'N/A'):
            self.assertFalse(present(value))
        self.assertEqual(team('LA'),team('LAR'))
        self.assertNotEqual(team('LA'),team('LAC'))
