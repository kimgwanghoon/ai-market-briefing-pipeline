"""Bounded multi-section discovery and event-level editorial selection."""
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

SECTIONS = {'258':'국내 시장', '262':'해외 시장', '261':'기업·산업', '263':'경제·정책', '259':'금융'}


def normalized_title(item):
    title = re.sub(r'\[[^]]*\]', '', item.get('title', '')).lower()
    title = re.sub(r'\s+-\s+[^-]+$', '', title)
    return re.sub(r'[^a-z0-9가-힣]', '', title)


def has_listing_summary(item):
    text = normalized_title({'title': item.get('listing_summary') or item.get('description') or ''})
    title = normalized_title(item)
    # RSS descriptions frequently repeat only the headline and publisher.
    return bool(text and len(text.replace(title, '', 1)) >= 30)


def category(item):
    if item.get('official_filing'):return '기업 사건'
    if item.get('source')=='Fed':return '정책·금리'
    text = item.get('title', '').lower()
    for name, words in [('정책·금리', ('연준','fomc','monetary policy','금리','관세','정부','통화정책','재정정책','물가')),
                        ('기업 실적', ('실적','영업이익','매출','가이던스','financial results','earnings','revenue')),
                        ('기업 사건', ('계약','수주','인수','합병','증자','자사주','acquisition','partnership','offering')),
                        ('업종', ('반도체','광통신','배터리','바이오','자동차','방산'))]:
        if any(w in text for w in words):
            return name
    return '시장·거시'


def editorial_priority(item):
    """Prefer market-moving evidence over routine corporate promotion."""
    title = item.get('title', '').lower()
    if any(w in title for w in ('ci 공개', 'ci 변경', '로고', '메탈카드', '브랜드 캠페인', '프로모션')):
        return 0
    if any(w in title for w in ('코스피', '코스닥', '뉴욕증시', '뉴욕 증시', '나스닥', '연준', '금리', '환율', '사이드카', '서킷브레이커')):
        return 3
    return 2 if category(item) in ('기업 실적', '기업 사건', '업종') else 1


def event_key(item):
    title = item.get('title', '').lower()
    day = str(item.get('published_at') or item.get('time') or item.get('observed_at') or '')[:10]
    if len(day) != 10:
        return None
    if '사이드카' in title:
        market = '코스닥' if '코스닥' in title else '코스피' if '코스피' in title else None
        direction = '매도' if '매도' in title else '매수' if '매수' in title else None
        return (day, market, direction, '사이드카') if market and direction else None
    # Same company/date alone is not an event: require the same earnings period.
    company = next((w for w in ('애플', '엔비디아', '마이크로소프트', '테슬라', '삼성전자', '현대차') if w in title), None)
    period = re.search(r'[1-4]분기', title)
    if company and period and any(w in title for w in ('실적', '매출', '영업이익')):
        return (day, company, period.group(), '실적')
    return None


def recap_key(item):
    text = item.get('title', '').lower()
    day = str(item.get('published_at') or item.get('time') or item.get('observed_at') or '')[:10]
    if len(day) == 10 and not item.get('official_source'):
        us_broad = any(w in text for w in ('뉴욕증시','뉴욕 증시','미국증시','미국 증시','미 증시','미증시','뉴욕장','뉴욕 장'))
        separate = any(w in text for w in ('선물','장중','시간외','개장','프리뷰','전망','예상'))
        # A whole-market US recap can mention FOMC or an industry in its
        # headline without becoming an independent event.
        if us_broad and not separate and any(w in text for w in ('마감','일제','다우','3대 지수','나스닥','기술주')):
            main = re.split(r'…|\.\.\.|[;:]', text, maxsplit=1)[0]
            up = any(w in main for w in ('상승','급등','랠리','반등','강세'))
            down = any(w in main for w in ('하락','급락','약세'))
            if up != down:
                return (day,'미국 정규장 마감','상승' if up else '하락')
    if category(item) in ('기업 실적','기업 사건','정책·금리'):
        return None
    if not any(w in text for w in ('증시','나스닥','코스피','반도체주','랠리')):
        return None
    region = '국내' if any(w in text for w in ('코스피','코스닥','국내')) else '해외'
    direction = '상승' if any(w in text for w in ('상승','급등','랠리','반등')) else '하락' if any(w in text for w in ('하락','급락')) else None
    theme = 'ai' if any(w in text for w in ('ai','인공지능','반도체','앤트로픽')) else '일반'
    day = str(item.get('published_at') or item.get('time') or item.get('observed_at') or '')[:10]
    # Broad directional headlines are not proof of the same event. Only
    # group dated, thematic recaps from the same session.
    closing_recap = any(w in text for w in ('뉴욕증시', '뉴욕 증시')) and '마감' in text
    return (day, region, direction, '마감' if closing_recap else theme) if direction and (theme != '일반' or closing_recap) and len(day) == 10 else None


def cluster_news(items):
    clusters = []
    for item in items:
        title = normalized_title(item)
        if not title:
            continue
        url = item.get('url') or item.get('link')
        grams = {title[i:i+3] for i in range(max(1,len(title)-2))}
        match = None
        for group in clusters:
            base = group[0]
            a = normalized_title(base)
            other = {a[i:i+3] for i in range(max(1,len(a)-2))}
            similarity = len(grams & other) / max(1, len(grams | other))
            day = str(item.get('published_at') or item.get('time') or item.get('observed_at') or '')[:10]
            base_day = str(base.get('published_at') or base.get('time') or base.get('observed_at') or '')[:10]
            same_session = not day or not base_day or day == base_day
            existing_id = item.get('event_group_id')
            if (existing_id and existing_id == base.get('event_group_id')) or (event_key(item) and event_key(item) == event_key(base)) or (url and url == (base.get('url') or base.get('link'))) or (same_session and (title == a or similarity >= .58)) or (recap_key(item) and recap_key(item) == recap_key(base)):
                match = group
                break
        if match is None:
            clusters.append([item])
        else:
            match.append(item)
    result = []
    for group in clusters:
        # A directly readable article is preferable to a discovery redirect.
        group.sort(key=lambda x: (bool(x.get('article_excerpt')), bool(x.get('official_source')), 'news.naver.com' in (x.get('url') or x.get('link') or ''), len(x.get('description') or x.get('listing_summary') or '')), reverse=True)
        item = dict(group[0])
        item['category'] = category(item)
        # Preserve the classification when an alternate becomes representative.
        from hashlib import sha256
        key = event_key(item) or recap_key(item)
        item['event_group_id'] = item.get('event_group_id') or (sha256(repr(key).encode()).hexdigest()[:20] if key else None)
        related = [source for x in group for source in x.get('related_sources', [])]
        related += [{'title': x.get('title'), 'url': x.get('url') or x.get('link'), 'source': x.get('source') or x.get('press'), 'published_at':x.get('published_at') or x.get('time'), 'official_source':bool(x.get('official_source')), 'official_filing':bool(x.get('official_filing'))} for x in group[1:]]
        seen = {item.get('url') or item.get('link')}
        item['related_sources'] = []
        for source in related:
            if source.get('url') and source['url'] not in seen:
                item['related_sources'].append(source)
                seen.add(source['url'])
        item['related_sources'] = item['related_sources'][:4]
        item['cluster_size'] = max(len(seen), max(x.get('cluster_size', 1) for x in group))
        result.append(item)
    return result


def diverse_news(items, limit=8):
    selected, overflow, counts = [], [], {}
    for item in sorted(cluster_news(items), key=lambda x: editorial_priority(x) > 0, reverse=True):
        key = item['category']
        if counts.get(key,0) < 2:
            selected.append(item)
            counts[key] = counts.get(key,0)+1
        else:
            overflow.append(item)
    return sorted(selected + overflow, key=lambda x: editorial_priority(x) > 0, reverse=True)[:limit]


def collect_news(now, crawler):
    def read(section):
        status = {}
        try:
            rows = crawler(now, max_articles=25, section=section, diagnostics=status)
        except Exception:
            # A failed section must not erase evidence from other sources.
            return [], {'section': SECTIONS[section], 'status': 'failed', 'accepted': 0}
        events = []
        for row in rows:
            stamp = row.get('dt')
            if not isinstance(stamp, datetime) or stamp > now:
                continue
            events.append({**row, 'url':row.get('link'), 'event_id':row.get('link'),
                           'source':row.get('press'), 'published_at':stamp.strftime('%Y-%m-%d %H:%M:%S'),
                           'listing_summary':row.get('description',''), 'discovery_section':SECTIONS[section]})
            events[-1].pop('dt',None)
        return events, {'section':SECTIONS[section], **status, 'accepted':len(events)}
    with ThreadPoolExecutor(max_workers=5) as pool:
        batches = list(pool.map(read, SECTIONS))
    rows = [row for batch,_ in batches for row in batch]
    return rows, [status for _,status in batches]


def collection_quality(raw, selected, sources):
    unique = cluster_news(raw)
    verified = sum(x.get('content_status') == 'article_verified' for x in selected)
    return {'candidate_count':len(raw), 'distinct_events':len(unique), 'selected':len(selected),
            'duplicate_ratio':round(1-len(unique)/len(raw),3) if raw else 0,
            'body_count':verified, 'body_ratio':round(verified/len(selected),3) if selected else 0,
            'sources':sources, 'official_count':sum(bool(x.get('official_source')) for x in selected), 'new_count':sum(x.get('event_freshness')!='carry' for x in selected), 'carry_count':sum(x.get('event_freshness')=='carry' for x in selected), 'reused_body_count':sum(bool(x.get('body_reused')) for x in selected)}
