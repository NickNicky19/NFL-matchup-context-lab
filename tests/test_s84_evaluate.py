"""Focused integrity checks for rescoring frozen coefficients and exact offers."""
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from lab import s84_evaluate as e


def row(name,p,side,athlete=None):
    return dict(case_id=name,athlete=athlete or name,game='g',week=10,qualified=True,side=side,
                probabilities={'law':p},supported=True)


class EvaluationTests(unittest.TestCase):
    def test_duplicate_presentations_share_one_athlete_game_in_sensitivity(self):
        rows=[row('a',.8,'over','p'),row('b',.8,'over','p'),row('c',.2,'over','q')]
        weighted=e.probability_score(rows,'law',True)
        ordinary=e.probability_score(rows,'law',False)
        self.assertAlmostEqual(weighted['binary_brier'],.34)
        self.assertAlmostEqual(ordinary['binary_brier'],.24)
        self.assertEqual(weighted['athlete_game_units'],2)

    def test_unknown_has_no_success_or_probability_score(self):
        a=row('a',.99,'unknown');a['qualified']=False
        result=e.probability_score([a,row('b',.5,'under')],'law')
        self.assertEqual((result['issued'],result['graded'],result['unknown']),(2,1,1))
        self.assertAlmostEqual(result['binary_brier'],.25)

    def test_infinite_loss_preserved_without_clipping(self):
        result=e.probability_score([row('a',0.,'over')],'law')
        self.assertTrue(result['log_loss_infinite'])
        self.assertEqual(result['zero_mass'],1)
        self.assertIsNone(result['log_loss'])

    def test_constant_paired_losses_keep_blocks_and_seed(self):
        rows=[dict(game='a',week=10),dict(game='a',week=10),dict(game='b',week=11)]
        self.assertEqual(e.interval(rows,[0,0,0]),dict(game_interval=[0,0],week_interval=[0,0]))
        a=e.interval(rows,[1,-1,2]);b=e.interval(list(reversed(rows)),[2,-1,1])
        self.assertEqual(a,b)

    def test_consumed_fit_cannot_substitute_a_prediction_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);folder=base/'section81/fits'/'example';folder.mkdir(parents=True)
            body=gzip.compress(b'{"x":1}\n');(folder/'predictions.ndjson.gz').write_bytes(body)
            (folder/'fit-receipt.json').write_text(json.dumps(dict(charged_fits=1,model_id='example',files={'predictions.ndjson.gz':hashlib.sha256(body).hexdigest()})))
            (folder/'consumed.json').write_text('{"charged_fits":1}')
            self.assertEqual(e.fitted(base,'example')[0],[{'x':1}])
            (folder/'predictions.ndjson.gz').write_bytes(gzip.compress(b'{"x":2}\n'))
            with self.assertRaisesRegex(ValueError,'artifact changed'):e.fitted(base,'example')


if __name__=='__main__':unittest.main()
