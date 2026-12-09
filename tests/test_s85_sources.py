import unittest
from lab.s85_sources import final_rows


def pair(a, b):
    return f"{a:56s}{b}"


def fixture():
    return "\n".join((
        "Half-Time Individual Statistics", pair("PASSING     ATT CMP YDS SK/YD TD LG IN RT", "PASSING"),
        pair("O.Qb 1 0 0 0/0 0 0 1 0", "Total 1 0 0 0/0 0 0 1 0"),
        "Final Individual Statistics", pair("RUSHING ATT YDS AVG LG TD", "RUSHING ATT YDS AVG LG TD"),
        pair("A.Back 2 -3 -1.5 1 0", "H.Back 1 7 7.0 7 0"),
        pair("Total 2 -3 -1.5 1 0", "Total 1 7 7.0 7 0"),
        pair("PASSING ATT CMP YDS SK/YD TD LG IN RT", "PASSING ATT CMP YDS SK/YD TD LG IN RT"),
        pair("A.Qb 4 0 0 1/8 0 0 0 39.6", "H.Qb 5 3 45 1/7 1 22 1 68.2"),
        pair("Total 4 0 0 1/8 0 0 0 39.6", "Total 5 3 45 1/7 1 22 1 68.2"),
        pair("PASS RECEIVING TAR REC YDS AVG LG TD", "PASS RECEIVING TAR REC YDS AVG LG TD"),
        pair("Total 4 0 0 0.0 0 0", "Total 5 3 45 15.0 22 1"), "Final Team Statistics",
        "Defense and interceptions", "H.Def 4 45",
    ))


class FinalSourceTests(unittest.TestCase):
    def test_signed_final_offensive_cells_and_team_side(self):
        rows = final_rows(fixture())
        counts = {(side, name, group): vals for side, group, name, vals in rows}
        self.assertEqual(counts[0, "A.Back", "RUSHING"]["rush_yd"], -3)
        self.assertEqual(counts[0, "A.Qb", "PASSING"]["pass_yd"], 0)
        self.assertEqual(counts[1, "H.Qb", "PASSING"]["pass_int"], 1)
        self.assertFalse(any(name in {"O.Qb","H.Def"} for _, _, name, _ in rows))

    def test_missing_opposing_total(self):
        with self.assertRaises(ValueError):
            final_rows(fixture().replace("Total 1 7 7.0 7 0", ""))

    def test_missing_explicit_cell(self):
        with self.assertRaises(ValueError):
            final_rows(fixture().replace("A.Qb 4 0 0 1/8 0 0 0 39.6","A.Qb 4 0 1/8 0 0 0 39.6"))
