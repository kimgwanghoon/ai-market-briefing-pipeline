"""Regressions observed in the Oct 30–Nov 3 published reports."""
import unittest
from unittest.mock import Mock, patch
from intraday import domestic_market_condition, fetch_dart_document_excerpt
from pipeline.analysis.daily_desk import issue_region, validate_issue
from pipeline.analysis.newsroom import cluster_news, diverse_news
from pipeline.analysis.research import compact_fact, enrich_events


class OperationalRegressions(unittest.TestCase):
    def test_zero_quotes_are_not_divergent(self):
        result = domestic_market_condition({'kospi': {'change': '0 (0.00%)'}, 'kosdaq': {'change': '0 (0.00%)'}})
        self.assertEqual(result['state'], 'flat')
        self.assertNotIn('혼조', result['description'])
        self.assertEqual(domestic_market_condition({'kospi': {'change': '-10 (-1.0%)'}, 'kosdaq': {'change': '0 (0.00%)'}})['state'], 'one_flat')

    def test_dynamic_dart_node_and_no_cross_node_assembly(self):
        fields = dict(rcpNo='20261029000001', dcmNo='123', eleId='1', offset='0', length='200', dtd='dart3.xsd')
        markup = ';'.join(f'node1["{k}"] = "{v}"' for k, v in fields.items())
        doc = Mock(text='<p>' + '공급계약의 주요 내용입니다. ' * 20 + '</p>')
        with patch('intraday.requests.get', side_effect=[Mock(text=markup), doc]) as request:
            self.assertTrue(fetch_dart_document_excerpt(fields['rcpNo']))
            self.assertEqual(request.call_args.kwargs['params'], fields)
        with patch('intraday.requests.get', return_value=Mock(text=markup.replace('node1["length"]', 'node2["length"]'))) as request:
            self.assertEqual(fetch_dart_document_excerpt(fields['rcpNo']), '')
            self.assertEqual(request.call_count, 1)

    def test_target_price_actor_and_index_name(self):
        source = '하나증권은 현대차 목표주가를 낮췄다. 미국 대표 지수와 기업 실적을 함께 점검했다.'
        value = dict(fact='현대차가 목표주가를 낮췄습니다.', support_quote=source,
                     korea_impact='국내 업종 영향은 아직 미확인입니다.', next_check='관련 업종의 실적을 확인합니다.', invalidation='기업 실적의 추가 근거가 필요합니다.')
        self.assertIn('주체', validate_issue(value, source))
        value['fact'] = '하나증권이 현대차 목표주가를 낮췄습니다.'
        value['next_check'] = 'S&P 500 지수와 관련 업종 반응을 확인합니다.'
        self.assertEqual(validate_issue(value, source), '')
        value['fact'] += ' 목표가는 123원입니다.'
        self.assertIn('숫자', validate_issue(value, source))

    def test_foreign_subject_is_not_assumed_domestic(self):
        self.assertEqual(issue_region({'title': '마벨 루멘텀 인수 검토'}), '미국')
        self.assertEqual(issue_region({'title': 'BOJ 금리 동결'}), '해외')
        self.assertEqual(issue_region({'title': '새 기업 소식'}), '지역 미확인')

    def test_market_event_precedes_card_promotion(self):
        rows = [{'title': '코나아이 메탈카드 수주', 'url': 'a'}, {'title': '코스피 급락에 사이드카 발동', 'url': 'b'}]
        self.assertEqual(diverse_news(rows, 1)[0]['url'], 'b')

    def test_sidecar_dedup_keeps_different_days(self):
        rows = [{'title': t, 'url': str(i), 'observed_at': d} for i, (t, d) in enumerate([
            ('코스피 매도 사이드카 발동', '2026-10-27'), ('급락장 코스피 매도 사이드카', '2026-10-27'),
            ('코스피 매도 사이드카 발동', '2026-10-28')])]
        self.assertEqual(len(cluster_news(rows)), 2)

    def test_excerpt_uses_complete_sentences(self):
        sentence = '기업은 신규 공급계약을 발표했고 계약의 상세 조건을 공개했다.'
        self.assertEqual(compact_fact('[서울=연합뉴스 기자] ' + sentence + ' ' + '추가 설명입니다 ' * 40, 80), sentence)
        self.assertLessEqual(len(compact_fact('매출액은 123,456,789원으로 집계됐으며 ' * 30, 60)), 60)

    def test_distinct_urls_survive_reused_source_ids(self):
        data = {'news_items': [{'event_id': '1', 'url': url, 'title': title, 'content_status': 'headline_only'} for url, title in [('a','첫 기사'), ('b','다른 기사')]]}
        self.assertEqual(enrich_events(data)['evidence_assessment']['total'], 2)

    def test_dart_partial_page_preserves_earlier_results(self):
        import requests
        from intraday import fetch_dart_events
        first = Mock()
        first.json.return_value = {'status': '000', 'total_page': 2, 'list': [
            {'rcept_no': '20261103000001', 'report_nm': '단일판매ㆍ공급계약체결', 'corp_name': '검증기업', 'rcept_dt': '20261103'}]}
        status = {}
        with patch('intraday.DART_API_KEY', 'test'), patch('intraday.requests.get', side_effect=[first, requests.Timeout()]):
            rows = fetch_dart_events(diagnostics=status, lookback_days=1)
        self.assertEqual(status['status'], 'partial')
        self.assertEqual(status['pages_read'], 1)
        self.assertEqual(len(rows), 1)

    def test_same_session_closing_recaps_merge(self):
        rows = [{'title': t, 'url': str(i), 'published_at': '2026-11-03'} for i,t in enumerate([
            '뉴욕증시 상승 마감, 매수세 유입', '뉴욕증시 상승 마감, 투자심리 개선'])]
        self.assertEqual(len(cluster_news(rows)), 1)
