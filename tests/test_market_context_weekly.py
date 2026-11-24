import unittest
from datetime import datetime, date
from zoneinfo import ZoneInfo
from pipeline.analysis.market_context import parse_bls
from pipeline.analysis.weekly_close import completed_week, close_metrics, sample_refs
from pipeline.analysis.research import evidence_counts, enrich_events

KST=ZoneInfo('Asia/Seoul')

class MarketContextTests(unittest.TestCase):
    def test_bls_timezone_and_future_window(self):
        ics='BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART;TZID=US-Eastern:20261125T083000\nSUMMARY:Consumer Price Index\nEND:VEVENT\nEND:VCALENDAR'
        rows=parse_bls(ics,datetime(2026,11,24,tzinfo=KST))
        self.assertEqual(rows[0]['at'],'2026-11-25T22:30:00+09:00')

    def test_weekday_manual_uses_completed_week(self):
        self.assertEqual(completed_week(datetime(2026,11,24,tzinfo=KST)),date(2026,11,16))
        self.assertEqual(completed_week(datetime(2026,11,28,tzinfo=KST)),date(2026,11,23))

    def test_close_metrics_exact_close_and_missing(self):
        def report(day,price,clock='15:30:00',status='최근 종가'):
            q={'price':str(price),'source_timestamp':f'{day}T{clock}+09:00',
               'collected_at':f'{day}T16:00:00+09:00','market_status':status}
            return {'market_signals':{'kospi':q,'kosdaq':q}}
        history=[report('2026-11-13',100),report('2026-11-20',110)]
        metrics,_,expected=close_metrics(history,date(2026,11,16))
        self.assertEqual(expected,5)
        self.assertEqual(metrics[0]['change_pct'],10)
        metrics,_,_=close_metrics([history[0],report('2026-11-20',110,'11:30:00','장중')],date(2026,11,16))
        self.assertIsNone(metrics[0]['change_pct'])

    def test_evidence_uses_strongest_and_compact_refs(self):
        quality,assessment=evidence_counts([[{'url':'a','content_status':'title_only'},{'url':'a','content_status':'article_verified'}]])
        self.assertEqual(assessment['total'],1)
        self.assertEqual(assessment['verified'],1)
        p={'weekly_basis':'close-to-close-v1','evidence_quality':quality,'evidence_assessment':assessment}
        self.assertEqual(enrich_events(p)['evidence_quality']['article_verified'],1)
        self.assertNotIn('events',sample_refs([{'id':'id','events':{'news':[{'url':'a'}]}}])[0])

    def test_prospective_requires_frozen_record(self):
        from pipeline.analysis.direction import prospective_record, prospective_results
        def report(hour,price):
            stamp=f'2026-11-20T{hour:02d}:30:00+09:00'
            q={'price':str(price),'change':'▲ 1.00 (+1.00%)','source_timestamp':stamp,'market_status':'장중'}
            return {'timestamp':stamp,'market_signals':{'kospi':q,'kosdaq':q}}
        first, later=report(9,100),report(11,102)
        self.assertEqual(prospective_results([first],later)['horizons']['120']['evaluated'],0)
        first['direction_benchmark']=prospective_record(first)
        self.assertEqual(prospective_results([first],later)['horizons']['120']['hit_rate'],100)
