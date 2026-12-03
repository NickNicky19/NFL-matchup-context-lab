from http.client import IncompleteRead
from unittest import TestCase
from unittest.mock import MagicMock
from https_readback import complete_response


class CompleteResponseTests(TestCase):
    def test_transient_truncated_body_is_discarded(self):
        interrupted,complete=MagicMock(),MagicMock()
        interrupted.read.side_effect=IncompleteRead(b'partial',5)
        complete.read.return_value=b'whole'
        complete.status=200
        open_=MagicMock(side_effect=[interrupted,complete])
        self.assertEqual(complete_response('https://example.test/',opener=open_,pause=lambda _:None)[3],b'whole')
        self.assertEqual(open_.call_count,2)

    def test_persistent_truncation_cannot_pass(self):
        open_=MagicMock(side_effect=IncompleteRead(b'',1))
        with self.assertRaises(IncompleteRead):
            complete_response('https://example.test/',opener=open_,pause=lambda _:None)
        self.assertEqual(open_.call_count,3)
