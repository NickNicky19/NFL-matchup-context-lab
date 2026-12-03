import json
from pathlib import Path
import unittest

from lab.venue_publication import ROOT, grib_origin, index_field, published_clocks


class NativeWeatherReplayTests(unittest.TestCase):
    def test_index_bounds_reject_repeats_and_reverse_offsets(self):
        header=b'71:55:d=2026112100:TMP:2 m above ground:45 hour fcst:\n'
        after=b'72:66:d=2026112100:POT:2 m above ground:45 hour fcst:\n'
        self.assertEqual(index_field(header+after),(55,65))
        for malformed in (header,header+header+after,header+after.replace(b'72:66',b'72:55')):
            with self.assertRaises(ValueError):index_field(malformed)

    def test_reference_is_an_operational_two_metre_temperature_forecast(self):
        def section(n, body):return (5+len(body)).to_bytes(4,'big')+bytes([n])+body
        ref=bytes([0,7,0,0,2,1,1,7,234,11,21,0,0,0,0,1])
        prod=bytes([0,0,0,0,0,0,2,0,83,0,0,0,1,0,0,0,45,103,0,0,0,0,2,255,0,0,0,0,0])
        def message(product):
            body=section(1,ref)+section(3,b'')+section(4,product)+section(5,b'')+section(6,b'')+section(7,b'')+b'7777'
            return b'GRIB'+bytes([0,0,0,2])+(len(body)+16).to_bytes(8,'big')+body
        init,valid,lead=grib_origin(message(prod))
        self.assertEqual((init.isoformat(),valid.isoformat(),lead),('2026-11-21T00:00:00+00:00','2026-11-22T21:00:00+00:00',45))
        substituted=bytearray(prod);substituted[22]=10
        with self.assertRaises(ValueError):grib_origin(message(substituted))
        with self.assertRaises(ValueError):grib_origin(message(prod)[:-1])

    def test_server_modified_clock_is_distinct_from_initialization_or_first_public(self):
        lock=json.loads((ROOT/'registry/external-hrrr.json').read_bytes())
        row=json.loads((ROOT/'reports/external-weather-origin.json').read_bytes())
        spec=lock['files']['hrrr-metlife-tmp2m.grib2'];idx=lock['files']['hrrr-idx.doc'];head=lock['head']
        data_at,idx_at=published_clocks(spec,idx,head,spec['headers']['Content-Range'])
        self.assertLess(row['initialized'],data_at.isoformat());self.assertLess(idx_at.isoformat(),row['kickoff'])
        self.assertIsNone(row['source_first_disseminated']);self.assertEqual(row['field_sha256'],spec['sha256'])
        changed=dict(spec,headers=dict(spec['headers'],ETag='other'))
        with self.assertRaises(ValueError):published_clocks(changed,idx,head,spec['headers']['Content-Range'])


if __name__=='__main__':unittest.main()
