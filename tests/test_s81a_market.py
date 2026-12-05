import unittest
from lab.s81a_market import counts, role_targets
from lab.s81a_market_sources import board_rows


class MarketAudit(unittest.TestCase):
    def test_source_hash_and_research_threshold_cannot_make_an_offer(self):
        result=counts(dict(kind="fixed",research_threshold=20,actual=26))
        self.assertEqual(result["fixed_research_cases"],1)
        self.assertEqual(result["exact_terms"],0)
        self.assertEqual(result["statistical_more"],0)

    def test_equality_and_native_reboot_do_not_settle_statistical_legs(self):
        r=dict(kind="recovered",line=12.5,actual=12.5,sides=["over","under"],outcome_state="qualified offensive appearance")
        c=counts(r)
        self.assertEqual((c["statistical_tie"],c["venue_settled"],c["sides_both"]),(1,0,1))
        self.assertEqual(counts(dict(r,actual=None,outcome_state="statistical DNP"))["statistical_dnp"],1)
        self.assertEqual(counts(dict(r,outcome_state="known statistical outcome; offensive use unconfirmed"))["use_unconfirmed"],1)
        self.assertEqual(counts(dict(r,sides=["at_least"]))["sides_milestone"],1)

    def test_native_source_ambiguity_and_internal_threshold(self):
        player=dict(id="34",game_id="a",team="BUF",opp="NE",pos="RB",props=[
            {"key":"rush_yd","line":44,"line_from":"ours"},
            {"key":"rush_yd","line":45,"line_from":None},
            {"key":"rush_yd","line":46,"line_from":"sleeper"}])
        board=dict(season=2026,week=1,games=[dict(id="a",kickoff="a")],players=[player])
        terms=list(board_rows(board,"test","recovered","abc"))
        self.assertEqual([(r["venue"],r["kind"]) for r in terms],[("Website House","internal"),("Unattributed","partial"),("Sleeper","recovered")])
        self.assertEqual(counts(terms[-1])["sides_unestablished"],1)
        player["props"][0]["line_from"]="unknown vendor alias"
        with self.assertRaisesRegex(ValueError,"Unreviewed"):list(board_rows(board,"test","later","abc"))

    def test_subject_denominators_preserve_role_and_entity(self):
        targets=[dict(id="longest_rush",role="RB QB"),dict(id="first_five_qualified",role="RB"),dict(id="pass_yd",role="Inherited roles")]
        self.assertEqual(set(role_targets("QB",targets)),{"longest_rush","pass_yd"})
        self.assertEqual(set(role_targets("RB",targets)),{"longest_rush","first_five_qualified"})
        self.assertNotIn("named_punter_punts",role_targets("Team",targets))
