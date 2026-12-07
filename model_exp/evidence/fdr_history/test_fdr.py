import csv
from copy import deepcopy
from datetime import datetime,timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import experiment as e

HERE=Path(__file__).resolve().parent


class TestFdr(unittest.TestCase):
    def setUp(self):
        self.conf=json.loads((HERE/'protocol.json').read_bytes())
        self.chains=json.loads((HERE/'frozen_corridors.json').read_bytes())

    def test_date_exclusion(self):
        bad=deepcopy(self.conf)
        bad['test'].append(bad['calibration'][0])
        with self.assertRaises(ValueError): e.check_config(bad)

    def test_training_without_test_or_diagnostic_files(self):
        import shutil
        with TemporaryDirectory() as work:
            root=Path(work);(root/'raw').mkdir()
            for name in ['protocol.json','frozen_corridors.json']:shutil.copyfile(HERE/name,root/name)
            for d in self.conf['calibration']:
                for f in (HERE/'raw').glob('fdr_'+d.replace('-','')+'_*'):shutil.copyfile(f,root/'raw'/f.name)
            payload=e.train(root,root,self.conf,self.chains)
            self.assertEqual(payload,json.loads((HERE/'results/training_forecasts.json').read_bytes()))

    def test_raw_threshold_checks_status_and_times(self):
        source=HERE/'raw/fdr_20241002_am.csv'
        r=next(e.read_rows(source)); test_key=r['link_id']
        query_receipt=json.loads(source.with_suffix('.receipt.json').read_bytes())
        with TemporaryDirectory() as work:
            root=Path(work);(root/'raw').mkdir();raw=root/'raw'/source.name
            def save(records):
                with raw.open('w',encoding='utf-8',newline='') as f:
                    out=csv.DictWriter(f,fieldnames=list(r));out.writeheader();out.writerows(records)
                query_receipt.update(bytes=raw.stat().st_size,sha256=e.sha(raw),raw_rows=len(records))
                raw.with_suffix('.receipt.json').write_text(json.dumps(query_receipt))
            first=datetime(2024,10,2,7)
            records=[dict(r, data_as_of=(first+timedelta(minutes=5*i)).isoformat(),speed='25',travel_time='60',status='0') for i in range(18)]
            records[-1]['status']='-101'
            # One extra physical reading within the first slot cannot create an 18th eligible slot.
            records.append(dict(records[0],data_as_of=(first+timedelta(seconds=30)).isoformat(),travel_time='180'))
            save(records)
            out,_=e.data_for_date(root,'2024-10-02','am',self.conf,self.chains)
            rows={o['quality_rule']:o for o in out if o['link_id']==test_key}
            self.assertEqual(rows['status0_positive']['occupied_slots'],17)
            self.assertEqual(rows['status0_positive']['eligible'],0)
            self.assertEqual(rows['all_positive']['occupied_slots'],18)
            self.assertEqual(rows['all_positive']['eligible'],1)
            self.assertAlmostEqual(rows['all_positive']['observed_mean_min'],19/18)
            with raw.open('a') as f:f.write('\n')
            with self.assertRaisesRegex(ValueError,'Bad receipt'):e.data_for_date(root,'2024-10-02','am',self.conf,self.chains)
            save(records+[records[0]])
            with self.assertRaisesRegex(ValueError,'duplicate'):e.data_for_date(root,'2024-10-02','am',self.conf,self.chains)
            records[0]['link_points']='40.7234,-73.98'
            save(records)
            with self.assertRaisesRegex(ValueError,'Geometry'):e.data_for_date(root,'2024-10-02','am',self.conf,self.chains)


if __name__=='__main__':unittest.main()
