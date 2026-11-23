import unittest
from datetime import datetime
from unittest.mock import MagicMock
from pipeline.analysis.calendar import KST, session_bounds, scheduled_slot, valid_live_quote, latest_completed_session
from pipeline.analysis.direction import evaluate_history
from pipeline.safe_http import read_html
from pipeline.jobs.health import due_slots

class Stage12Tests(unittest.TestCase):
    def at(self, day, hour, minute):
        return datetime(2026,11,day,hour,minute,tzinfo=KST)

    def test_schedule_and_special_session(self):
        self.assertEqual(scheduled_slot(self.at(23,11,35)),self.at(23,11,30))
        self.assertIsNone(scheduled_slot(self.at(23,10,30)))
        self.assertEqual(session_bounds(self.at(19,10,0).date()),(self.at(19,10,0),self.at(19,16,30)))
        self.assertEqual(due_slots(self.at(19,10,15)),[])
        self.assertEqual(due_slots(self.at(23,10,15)),[('live',self.at(23,9,30))])
        self.assertIsNone(session_bounds(self.at(22,10,0).date()))
        self.assertEqual(latest_completed_session(self.at(23,8,0),'XNYS')[1],self.at(21,6,0))

    def quote(self, at, price='100', status='장중'):
        return {'price':price,'change':'▲ 1 (+1.00%)','source_timestamp':at.isoformat(),'market_status':status}

    def test_stale_future_and_close(self):
        now=self.at(23,9,30); bounds=session_bounds(now.date())
        self.assertFalse(valid_live_quote(self.quote(self.at(23,9,0)),now,bounds))
        self.assertFalse(valid_live_quote(self.quote(self.at(23,9,31)),now,bounds))
        self.assertTrue(valid_live_quote(self.quote(self.at(23,9,29)),now,bounds))
        self.assertFalse(valid_live_quote(self.quote(self.at(23,15,29)),self.at(23,15,31),bounds))
        self.assertTrue(valid_live_quote(self.quote(self.at(23,15,29),status='최근 종가'),self.at(23,15,31),bounds))

    def test_direction_uses_chronological_holdout_and_exact_horizon(self):
        rows=[]
        for day in (16,17,18,20,23):
            for h,price in ((9,'100'),(11,'101'),(13,'102')):
                at=self.at(day,h,30)
                rows.append({'timestamp':at.isoformat(),'market_signals':{k:self.quote(at,price) for k in ('kospi','kosdaq')},'sentiment':{'raw_label':'bearish'}})
        result=evaluate_history(rows)
        self.assertEqual(result['horizons']['60']['samples'],0)
        self.assertEqual(result['horizons']['120']['samples'],4)
        self.assertEqual(result['horizons']['120']['momentum']['hit_rate'],100)
        self.assertEqual(result['horizons']['120']['legacy']['hit_rate'],0)

    def test_v3_temperature_drops_unavailable_news_and_filing_weights(self):
        from intraday import build_sentiment
        quotes={k:{'change':'▼ 1 (-1.00%)'} for k in ('kospi','kosdaq')}
        quotes['nasdaq']={'change':'▲ 10 (+10.00%)'}
        cal={'mode':'descriptive_fixed','model_version':'v3.0-descriptive','weights':{'market':.65,'news':.2,'dart':.1,'sector':.05}}
        result=build_sentiment(quotes,[],[],{'scores':[]},cal)
        self.assertEqual(result['weights'],{'market':1.0,'news':0.0,'dart':0.0,'sector':0.0})
        self.assertEqual(result['market_score'],-4)
        self.assertLess(result['score'],40)

    def test_bounded_fetch(self):
        response=MagicMock(); response.__enter__.return_value=response
        response.status_code=200; response.headers={'Content-Type':'text/html'};response.iter_content.return_value=[b'x'*11]
        getter=MagicMock(return_value=response)
        self.assertIsNone(read_html('https://n.news.naver.com/article',{'n.news.naver.com'},getter,10))
        self.assertFalse(getter.call_args.kwargs['allow_redirects'])

if __name__=='__main__': unittest.main()
