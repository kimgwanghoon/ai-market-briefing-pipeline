import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

import requests
from pipeline.analysis.calendar import KST, resolve_dispatch_slot
from pipeline.analysis.editorial import ranked_news, classify_freshness
from pipeline.analysis.filings import fetch_original
from pipeline.analysis.market_context import economic_calendar
from pipeline.analysis.official import collect_company_filings


class OpsAuditTests(unittest.TestCase):
    now = datetime(2026,12,9,8,0,tzinfo=KST)

    def test_old_dispatch_skips_and_regular_dispatch_aligns(self):
        at = datetime(2026,12,9,15,20,tzinfo=KST)
        self.assertIsNone(resolve_dispatch_slot(at))
        self.assertEqual(resolve_dispatch_slot(at.replace(minute=31)),at.replace(minute=30))
        with self.assertRaises(ValueError):
            resolve_dispatch_slot(at,'2026-12-09 15:30:00')

    def test_same_us_close_clusters_without_merging_futures(self):
        titles = ['[3분증시] 뉴욕증시, 기술주 강세에 사흘만에 반등 마감',
                  '뉴욕증시, FOMC 앞두고 기술주 반등에 일제히 상승…나스닥 0.84%↑',
                  '뉴욕증시, 기술주 강세에 일제히 상승…엔비디아 등 반도체주는 하락',
                  '[글로벌증시] 기술주 반등에 뉴욕증시 3대 지수 일제 상승',
                  '뉴욕증시 선물 상승…기술주 체크']
        items = [{'title':t,'url':f'https://example.com/{i}','published_at':'2026-12-09 07:00:00'} for i,t in enumerate(titles)]
        rows=ranked_news(items,self.now)
        self.assertEqual(len(rows),2)
        self.assertEqual(max(len(x['related_sources']) for x in rows),3)
        previous={'timestamp':'2026-12-09 07:45:00','events':{'news':[items[0]]}}
        alternate=classify_freshness([items[2]],[previous],self.now)[0]
        self.assertEqual(alternate['event_freshness'],'carry')
        self.assertEqual(alternate['first_seen_at'],'2026-12-09T07:45:00+09:00')

    def test_calendar_fallback_preserves_http_error_and_et_conversion(self):
        bad=requests.Response()
        bad.status_code=403
        def page(text):
            r=MagicMock()
            r.content=text.encode()
            r.text=text
            return r
        html='<table class="release-calendar"><tr><td id="d1210"><p><strong>Consumer Price Index</strong><br>November<br>08:30 AM</p></td></tr></table>'
        fed='<h4>2026 FOMC Meetings</h4><div class="fomc-meeting"><div class="fomc-meeting__month">December</div><div class="fomc-meeting__date">8-9</div></div>'
        http=MagicMock()
        http.get.side_effect=[bad,page(html),page(fed)]
        result=economic_calendar(self.now,http)
        self.assertEqual(result['status'],'ok')
        self.assertEqual(result['diagnostics']['bls_ics'],'HTTP_403')
        self.assertIn('2026-12-10T22:30:00+09:00',[x['at'] for x in result['rows']])

    def test_dart_api_status_only(self):
        response=MagicMock()
        response.__enter__.return_value=response
        response.status_code=200
        response.iter_content.return_value=[b'<result><status>013</status><message>DO NOT LOG THIS</message></result>']
        detail={}
        with patch('pipeline.analysis.filings.requests.get',return_value=response):
            self.assertEqual(fetch_original('20261208800328','test',diagnostics=detail),'')
        self.assertEqual(detail,{'status':'DART_013'})

    def test_dart_viewer_with_seventh_toc_argument(self):
        from intraday import fetch_dart_document_excerpt
        landing, document = MagicMock(), MagicMock()
        landing.text = 'viewDoc("20261208900278", "11693803", "0", "0", "0", "HTML", "");'
        document.text = '<p>' + '실제 계약 원문 내용과 계약 금액, 납기 및 상대 거래처입니다. ' * 6 + '</p>'
        diagnostics = {}
        with patch('intraday.requests.get',side_effect=[landing,document]) as get:
            self.assertIn('계약 금액',fetch_dart_document_excerpt('20261208900278', diagnostics=diagnostics))
        self.assertEqual(diagnostics,{'status':'verified'})
        self.assertEqual(get.call_args.kwargs['params']['dcmNo'],'11693803')

    def test_sec_submissions_http_status_without_key_or_ticker_directory(self):
        response=requests.Response()
        response.status_code=403
        cm=MagicMock()
        cm.__enter__.return_value=response
        with patch.dict('os.environ',{'SEC_USER_AGENT':'Test Desk test@example.com'}), patch('pipeline.analysis.official.requests.get',return_value=cm) as get:
            _,status=collect_company_filings(self.now,('NVDA',))
        self.assertEqual(status['company_errors'],{'NVDA':'HTTP_403'})
        self.assertEqual(get.call_args.args[0],'https://data.sec.gov/submissions/CIK0001045810.json')
