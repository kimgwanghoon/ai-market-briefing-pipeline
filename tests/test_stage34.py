import unittest,io,zipfile
from datetime import datetime
from unittest.mock import Mock, MagicMock, patch
from pipeline.analysis.calendar import KST
from pipeline.analysis.editorial import ranked_news, enrich_candidates, scoring_events, new_events
from pipeline.analysis.filings import extract_document
from pipeline.analysis.synthesis import synthesize
from pipeline.analysis.official import collect_company_filings

class Stage34Tests(unittest.TestCase):
    now=datetime(2026,11,23,13,30,tzinfo=KST)
    def event(self,title,url='https://n.news.naver.com/a',status='article_verified',**kw):
        return {'title':title,'url':url,'source':'테스트','published_at':'2026-11-23 13:00:00','content_status':status,'article_excerpt':'실제 확인한 기사 원문 내용입니다. 시장에 미칠 수 있는 영향을 분석하기 위해 원문을 확인했습니다.',**kw}
    def test_market_priority_and_new_over_carry(self):
        rows=[self.event('메탈카드 공개'),self.event('기업 수주 발표','https://n.news.naver.com/b'),self.event('코스피 급락과 환율 상승','https://n.news.naver.com/c'),self.event('코스닥 급락','https://n.news.naver.com/d',event_freshness='carry')]
        result=ranked_news(rows,self.now,2)
        self.assertEqual(result[0]['title'],'코스피 급락과 환율 상승')
        self.assertNotIn('메탈카드 공개',[r['title'] for r in result]);self.assertEqual(len(scoring_events(rows)),3)
    def test_alternate_keeps_own_source_and_date(self):
        rows=[self.event('연준 금리 동결 발표',status='headline_only',listing_summary=''),self.event('연준 금리 동결 발표','https://n.news.naver.com/b',status='headline_only')]
        rows[0]['article_excerpt']='';rows[1]['article_excerpt']='';rows[1]['source']='대체 언론';rows[1]['published_at']='2026-11-23 13:10:00'
        def fetch(url,media):return '원문 내용 확인. 금리 결정 내용을 읽고 후속 시장 반응을 확인합니다. 자료를 제공한 언론사의 실제 본문입니다.' if url.endswith('/b') else ''
        result=enrich_candidates(rows,self.now,fetch,{})[0]
        self.assertEqual(result['url'],'https://n.news.naver.com/b');self.assertEqual(result['source'],'대체 언론');self.assertEqual(result['published_at'],'2026-11-23 13:10:00')
        self.assertEqual(result['content_status'],'article_verified')
    def test_zip_original_and_reject_error(self):
        data=io.BytesIO()
        with zipfile.ZipFile(data,'w') as f:f.writestr('report.xml','<DOCUMENT><P>'+('계약 기간과 금액 및 주요 내용을 확인합니다. '*10)+'</P></DOCUMENT>')
        self.assertIn('계약 기간',extract_document(data.getvalue()));self.assertEqual(extract_document(b'<result><status>013</status></result>'),'')
    def test_same_event_not_repeated_as_new(self):
        a=self.event('코스피 매도 사이드카 발동');b=self.event('코스피 매도 사이드카 발동 재보도','https://n.news.naver.com/b')
        self.assertEqual(new_events([b],[{'events':{'news':[a]}}],self.now),[])
    def test_ai_selection_validates_and_facts_stable(self):
        indexes={'kospi':{'price':'2,500.00','change':'▼ 10 (-0.40%)','market_status':'장중'}}
        news=[self.event('코스피 급락')]
        with patch('pipeline.analysis.synthesis.create_structured_completion',side_effect=[{'evidence_id':'fabricated','channel':'market'},{'evidence_id':'event-1','channel':'market'}]):
            _,facts,_,meta=synthesize(indexes,news,[],self.now,Mock())
        self.assertEqual(meta['mode'],'ai');self.assertEqual(len(meta['errors']),1);self.assertIn('2,500.00',facts[0]);self.assertEqual(meta['focus']['url'],news[0]['url'])
        with patch('pipeline.analysis.synthesis.create_structured_completion',return_value={'evidence_id':'event-1','channel':'policy'}):
            _,fallback,_,meta=synthesize(indexes,news,[],self.now,Mock())
        self.assertEqual(meta['mode'],'rules');self.assertEqual(fallback[:3],facts[:3])
    def test_sec_optional_contact(self):
        with patch.dict('os.environ',{'SEC_USER_AGENT':''}):
            self.assertEqual(collect_company_filings(self.now)[1]['status'],'not_configured')

    def test_official_feed_rejects_future_and_preserves_source(self):
        from pipeline.analysis.official import collect_official
        rss=b'<rss><channel><item><title>Policy statement</title><link>https://www.federalreserve.gov/news.htm</link><pubDate>Mon, 23 Nov 2026 03:00:00 GMT</pubDate><description>Confirmed release summary.</description></item><item><title>Future</title><link>https://www.federalreserve.gov/future.htm</link><pubDate>Tue, 24 Nov 2026 03:00:00 GMT</pubDate></item></channel></rss>'
        res=MagicMock();res.__enter__.return_value=res;res.status_code=200;res.iter_content.return_value=[rss]
        with patch('pipeline.analysis.official.FEEDS',{'Fed':('https://www.federalreserve.gov/feed.xml','www.federalreserve.gov')}),patch('pipeline.analysis.official.requests.get',return_value=res):
            rows,status=collect_official(self.now)
        self.assertEqual(len(rows),1);self.assertTrue(rows[0]['official_source']);self.assertEqual(status[0]['status'],'ok')
