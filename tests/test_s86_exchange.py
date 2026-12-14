"""Synthetic owner-export safety checks, without network or owner inputs."""
from fractions import Fraction as F
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lab import s86_exchange as ex


def sample():
    return dict(book="draftkings", week=2, event="test", athlete="x", team="A", opponent="B",
                position="WR", category="rec", period="full-game statistical", line="7/2",
                variant="over-under", law_threshold="7/2",
                scheduled_kickoff="2026-09-20T17:00:00Z", cutoff="2026-09-20T16:30:00Z",
                sides=["over", "under"], laws={ex.MARKET: ["1/2", "0", "1/2"]},
                observations={s: dict(ids=[s], quote_at="2026-09-20T16:20:00Z",
                                      price_american=-110) for s in ("over", "under")})


class TestExchange(unittest.TestCase):
    def test_no_unsigned_or_unavailable_coercion(self):
        p = ["1/4", "1/4", "1/2"]
        self.assertEqual(ex.value(p, "over", 100), F(1, 4))
        self.assertEqual(ex.value(p, "under", 100), -F(1, 4))
        self.assertEqual(ex.sign(ex.value(p, "over", -200)), "zero")
        for price in (None, True, 1.78, 0):
            self.assertIsNone(ex.value(p, "over", price))
        self.assertIsNone(ex.value(None, "over", 120))
        with self.assertRaises(ValueError):
            ex.value(p, "at_least", 130)
        with self.assertRaises(ValueError):
            ex.value([0, 0, 0], "under", -115)

    def test_reject_wrong_time_identity_price_or_scope(self):
        r = sample()
        obs = r["observations"]["over"]
        index = {ex.key(r, "over", obs["quote_at"]): [obs]}
        ex.validate_quote(r, "over", obs, index)
        for changed in (dict(athlete="y"), dict(period="H1"), dict(line=4),
                        dict(book="fanduel"), dict(opponent="C"), dict(event="other")):
            with self.assertRaises((KeyError, ValueError)):
                ex.validate_quote(dict(r, **changed), "over", obs, index)
        for changed in (dict(cutoff="2026-09-20T16:19:00Z"), dict(cutoff=r["scheduled_kickoff"])):
            with self.assertRaises(ValueError):
                ex.validate_quote(dict(r, **changed), "over", obs, index)
        for changed in (dict(ids=["x"]), dict(price_american=115)):
            with self.assertRaises(ValueError):
                ex.validate_quote(r, "over", dict(obs, **changed), index)

    def test_simultaneous_pair_only(self):
        r = sample()
        self.assertTrue(ex.validate_market(r))
        for field in (dict(book="sleeper"), dict(line="3", law_threshold="3"),
                      dict(variant="milestone"), dict(sides=["under"])):
            with self.assertRaises(ValueError):
                ex.validate_market(dict(r, **field))
        r["observations"]["under"]["quote_at"] = "2026-09-20T16:20:01Z"
        with self.assertRaises(ValueError):
            ex.validate_market(r)
        r["laws"].clear()
        self.assertFalse(ex.validate_market(r))

    def test_original_grade_order_and_zero(self):
        ids = ["a", "b"]
        d = dict(case_identity_sha256=ex.digest(ids), units=[["under", 0], ["unresolved", None]])
        self.assertEqual(ex.align(ids, d), {"a": ["under", 0], "b": ["unresolved", None]})
        for wrong in (["a", "a"], ["b", "a"]):
            with self.assertRaises(ValueError):
                ex.align(wrong, d)

    def test_tamper_detection(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            x = ex.Exchange(root, root)
            x.save("row", [sample()])
            key = x.finish()["manifest_sha256"]
            ex.verify(root, key)
            (root / "row.ndjson.gz").write_bytes(b"tamper")
            with self.assertRaises(ValueError):
                ex.verify(root, key)
