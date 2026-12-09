"""DB jobs reuse existing collectors/analysis, never read or write snapshot JSON."""
import argparse
import logging
import os
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from pipeline.storage.supabase import Store, iso
from pipeline.analysis.watchlist import build_watchlist
from pipeline.analysis.research import snapshot, enrich_events, retain_identical_close, exclude_invalid_observations
from pipeline.analysis.session import edition_context
from pipeline.analysis.crosscheck import crosscheck

KST = ZoneInfo('Asia/Seoul')


def display_events(items, limit=5):
    """Keep a compact, explainable event set in each published DB report.

    Collectors may inspect more items to form the market view, but the report
    payload should retain only the most material 3–5 per source.  This avoids
    making the reader sift through a raw feed while preserving the collection
    count as provenance.
    """
    def impact(item):
        try:
            return abs(float(item.get('impact_score', 0)))
        except (TypeError, ValueError):
            return 0
    return sorted(items, key=lambda item: (impact(item), item.get('published_at', item.get('time', ''))), reverse=True)[:limit]


def carry_forward_events(history, category, now, limit=5):
    """Keep today's already-seen news visible without scoring it twice."""
    carried, seen = [], set()
    for report in history:
        stamp = str(report.get('collection_cutoff') or report.get('timestamp') or '')[:10]
        if stamp != now.strftime('%Y-%m-%d'):
            continue
        for item in report.get('events', {}).get(category, []):
            identity = str(item.get('event_id') or item.get('url') or item.get('title') or '')
            if identity and identity not in seen:
                seen.add(identity)
                carried.append(item)
                if len(carried) >= limit:
                    return carried
    return carried


def short_market_trend(history, current, limit=8):
    """Compact observation history for the reader, not a price forecast."""
    points = []
    for report in list(reversed(history[:limit - 1])):
        markets = report.get('market_signals') or report.get('indexes') or {}
        points.append({'at': report.get('collection_cutoff') or report.get('timestamp') or report.get('generated_at'),
                       'kospi': markets.get('kospi', {}).get('price'),
                       'kosdaq': markets.get('kosdaq', {}).get('price'),
                       'temperature': report.get('sentiment', {}).get('score')})
    points.append({'at': datetime.now(KST).isoformat(), 'kospi': current.get('kospi', {}).get('price'),
                   'kosdaq': current.get('kosdaq', {}).get('price')})
    return [point for point in points if point.get('at')]


def market_participation(indexes):
    """Transparent cross-market participation proxy; not KRX advance/decline data."""
    import intraday as i
    changes = [i.parse_change_percent(indexes[key].get('change', '')) for key in
               ('kospi', 'kosdaq', 'sp500', 'dow', 'nasdaq') if key in indexes]
    valid = [change for change in changes if change == change]
    up, down = sum(change > 0 for change in valid), sum(change < 0 for change in valid)
    state = '상승 신호 우세' if up > down else '하락 신호 우세' if down > up else '혼조'
    return {'up': up, 'down': down, 'flat': len(valid) - up - down, 'state': state,
            'basis': f'국내·해외 주가지수 {len(valid)}개 방향 비교 · VIX·환율·금리 제외',
            'limitation': '상승·하락 종목 수와 투자자별 순매수 데이터는 별도 KRX 원천이 연결되기 전까지 표시하지 않습니다.'}


def target_time(kind, now):
    now = now.astimezone(KST)
    explicit = os.getenv('SCHEDULE_TARGET_KST', '').strip()
    if explicit:
        dt = datetime.fromisoformat(iso(explicit))
        if dt > now:
            raise ValueError('Cannot collect a future target')
        return dt
    if kind == 'daily':
        # Only the regular edition hours share a scheduled target. An off-hour
        # manual run must not reserve a future edition or collide with a past one.
        if now.hour in (8, 18):
            return now.replace(minute=0, second=0, microsecond=0)
        return now.replace(second=0, microsecond=0)
    if kind == 'weekly':
        from pipeline.analysis.weekly_close import completed_week
        return datetime.combine(completed_week(now), datetime.min.time(), KST)
    from pipeline.analysis.calendar import scheduled_slot
    return scheduled_slot(now) or now.replace(second=0, microsecond=0)


def daily(store):
    import main as m
    now = datetime.now(KST)
    m.CURRENT_TIME_STR = now.strftime('%Y-%m-%d %H:%M:%S')
    m.IS_MORNING = now.hour < 12
    m.EDITION_TITLE = '아침 시장 브리핑' if m.IS_MORNING else '마감 시장 브리핑'
    indexes = {'kospi': m.get_korean_index_data('KOSPI'), 'kosdaq': m.get_korean_index_data('KOSDAQ')}
    indexes.update({k: m.get_index_data(t) for k, t in
                    {'sp500': '^GSPC', 'dow': '^DJI', 'nasdaq': '^IXIC', 'ewy': 'EWY',
                     'vix': '^VIX', 'usdkrw': 'KRW=X', 'us10y': '^TNX', 'wti': 'CL=F'}.items()})
    from pipeline.analysis.calendar import session_bounds, mark_us_reference
    bounds = session_bounds(now.date())
    if not bounds or now < bounds[0]:
        for key in ('kospi', 'kosdaq'):
            indexes[key] = {**indexes[key], 'market_status': '전일 종가 · 개장 전'}
    history = store.history('daily', limit=7)
    observation_history = history + store.history('live', limit=16)
    indexes = retain_identical_close(indexes, observation_history)
    indexes = exclude_invalid_observations(indexes, observation_history)
    indexes = mark_us_reference(indexes, now)
    m.require_market_coverage(indexes, minimum=6, required=('kospi', 'kosdaq'))
    daily_overview = m.build_daily_overview(indexes, m.IS_MORNING)
    cross_source = crosscheck(indexes, m.get_index_data)
    if m.IS_MORNING:
        # Naver returns the last completed Korean session before the opening
        # auction.  Keep that value but never label it as today's live move.
        for key in ('kospi', 'kosdaq'):
            indexes[key] = {**indexes[key], 'market_status': daily_overview['korea_session_label']}
    observation = snapshot(indexes, observation_history)
    from pipeline.analysis.newsroom import collect_news, collection_quality
    from pipeline.analysis.editorial import ranked_news, ranked_filings, enrich_candidates, evidence_cache, classify_freshness
    from pipeline.analysis.official import collect_official, official_excerpt, collect_company_filings
    raw_news, source_status = collect_news(now, m.crawl_naver_news)
    official, statuses = collect_official(now)
    raw_news += official; source_status += statuses
    company, company_status=collect_company_filings(now if m.IS_MORNING else datetime.now(KST))
    raw_news += company; source_status.append(company_status)
    # Broaden daily evidence beyond the domestic stock section. Google RSS is
    # a discovery source, not an assertion that the article body was verified.
    from intraday import fetch_google_market_news
    lookback = '3d' if now.weekday() == 0 and m.IS_MORNING else '1d'
    us_news = fetch_google_market_news(10, f'미국 증시 OR AI 반도체 OR 광통신 when:{lookback}')
    seen = {item.get('link') or item.get('url') for item in raw_news}
    for item in us_news:
        try:
            published = datetime.fromisoformat(item.get('published_at', '')).replace(tzinfo=KST)
        except (TypeError, ValueError):
            continue
        if not now - timedelta(days=3 if lookback == '3d' else 1) <= published <= now:
            continue
        if item.get('url') in seen:
            continue
        seen.add(item.get('url'))
        raw_news.append({**item, 'link': item.get('url'), 'press': item.get('source'),
                         'time': item.get('published_at'), 'description': item.get('listing_summary', '')})
    cutoff = datetime.now(KST)
    for item in raw_news:
        item.pop('dt', None)
    # Select and read the actual articles before asking the editor to write.
    # This keeps the daily conclusion connected to the same evidence readers see.
    from pipeline.analysis.daily_desk import build_issue_desk
    cache = evidence_cache(observation_history, now)
    candidates=classify_freshness(raw_news, observation_history, cutoff)
    def fetch(url, media): return official_excerpt(url) or m.fetch_news_article_excerpt(url, media=media)
    news = ranked_news(classify_freshness(enrich_candidates(candidates, cutoff, fetch, cache), observation_history, cutoff),
                       cutoff, 8, morning=m.IS_MORNING)
    import intraday as intraday_collectors
    dart_status = {}
    darts = intraday_collectors.enrich_dart_document_excerpts(intraday_collectors.score_dart_events(intraday_collectors.fetch_dart_events(limit=50, diagnostics=dart_status, lookback_days=(3 if now.weekday() == 0 else 1) if m.IS_MORNING else 0)), cache=cache, diagnostics=dart_status)
    darts = ranked_filings(darts)
    dart_status.update(selected=len(darts), body_count=sum(x.get('content_status')=='filing_verified' for x in darts))
    session = edition_context(indexes, history, now)
    if not bounds:
        session['limits'] += ' 오늘 국내 정규장은 휴장입니다. 다음 국내 거래일에 확인하세요.'
    client = m.OpenAI(api_key=m.OPENAI_API_KEY, timeout=45, max_retries=1) if m.OPENAI_API_KEY else None
    issue_usage = {}
    session['issues'] = build_issue_desk(news, session['session'], m.get_index_data, client, strict_facts=True, usage_metadata=issue_usage)
    session['analysis_usage'] = issue_usage
    session['coverage'] = {'selected': len(news), 'us': sum(i['region'] == '미국' for i in session['issues']),
                           'analyzed': sum(i['analysis_mode'] == 'ai' for i in session['issues'])}
    from pipeline.analysis.synthesis import synthesize
    headline, points, watch, generation = synthesize(indexes,news,darts,now,client,session['session'])
    cover = ''
    research = build_watchlist(news, history[0].get('research') if history else None)
    from pipeline.analysis.market_context import collect_context
    context = collect_context(datetime.now(KST), m.get_index_data)
    return {**context, 'cross_source_checks': cross_source, 'market_snapshot': observation, 'timestamp': datetime.now(KST).strftime('%Y-%m-%d %H:%M:%S'), 'headline': headline,
            'edition_title': session['title'], 'daily_session': session, 'generation': generation, 'summary_items': points, 'indexes': indexes,
            'daily_overview': daily_overview, 'watchpoint': watch,
            # The selected set is both the on-screen evidence and the DB event
            # record.  Raw collection remains represented by the count.
            'news_items': news, 'events': {'news': news, 'dart': darts,
                                             'news_count': len(raw_news), 'dart_count': len(darts),
                                             'collection': collection_quality(raw_news, news, source_status), 'dart_collection':dart_status},
            'cover_image': cover, 'research': research, 'collection_cutoff': cutoff.isoformat(),
            'risk_trends': m.build_risk_trends(history, indexes), 'market_trend': short_market_trend(history, indexes),
            'run_source': 'supabase'}


def live(store):
    import intraday as i
    history = store.history('live', limit=400)
    stats = {}
    result = {'weights': {'market': .65, 'news': .2, 'dart': .1, 'sector': .05}, 'mode': 'descriptive_fixed'}
    calibration = {'stats': stats, 'weights': result.get('weights', {'market': .35, 'news': .2, 'dart': .25, 'sector': .2}),
                   'metric': result.get('metric', 0), 'samples': result.get('samples', 0),
                   'model_version': 'v3.0-descriptive', 'mode': result.get('mode', 'default')}
    indexes = i.fetch_market_signals()
    observation_history = history[:16] + store.history('daily', limit=7)
    indexes = retain_identical_close(indexes, observation_history)
    checked = exclude_invalid_observations(indexes, observation_history)
    # Require same-session, time-valid Korean quotes; retry pending final close.
    from pipeline.analysis.calendar import session_bounds, valid_live_quote, mark_us_reference
    import time
    for attempt in range(4):
        observed = datetime.now(KST)
        bounds = session_bounds(observed.date())
        checked = exclude_invalid_observations(indexes, observation_history)
        invalid = [key for key in ('kospi','kosdaq') if not valid_live_quote(checked[key], observed, bounds)]
        if not invalid:
            indexes = checked
            break
        if attempt == 3:
            raise ValueError('Required market data missing: fresh Korean session quotes')
        time.sleep(15)
        for key in invalid:
            indexes[key] = i.get_korean_index_data(key.upper())
    indexes = mark_us_reference(indexes, datetime.now(KST))
    i.require_market_coverage(indexes, minimum=5, required=('kospi', 'kosdaq'))
    observation = snapshot(indexes, observation_history)
    from pipeline.analysis.newsroom import collect_news, collection_quality
    from pipeline.analysis.editorial import ranked_news, ranked_filings, enrich_candidates, evidence_cache, classify_freshness, scoring_events
    from pipeline.analysis.official import collect_official, official_excerpt, collect_company_filings
    import main as m
    raw_news, source_status = collect_news(datetime.now(KST), m.crawl_naver_news)
    if not raw_news:
        raw_news = i.fetch_naver_news(limit=30)
        source_status.append({'section':'보조 수집', 'status':'ok' if raw_news else 'empty', 'accepted':len(raw_news)})
    official, statuses = collect_official(datetime.now(KST))
    raw_news += official; source_status += statuses
    company, company_status=collect_company_filings(datetime.now(KST))
    raw_news += company; source_status.append(company_status)
    news = raw_news
    dart_status = {}
    darts = i.fetch_dart_events(limit=50, diagnostics=dart_status)
    cutoff = datetime.now(i.KST)
    start, end = i.observation_window(history, cutoff)
    candidates = classify_freshness(i.filter_unseen_events(news, history, 'news', cutoff),observation_history,cutoff)
    news = i.score_news_events(candidates)
    cache = evidence_cache(observation_history,cutoff)
    def fetch(url, media): return official_excerpt(url) or i.fetch_news_article_excerpt(url,media=media)
    news = ranked_news(i.score_news_events(classify_freshness(enrich_candidates(news,cutoff,fetch,cache),observation_history,cutoff)),cutoff,8)
    darts = i.score_dart_events(i.filter_unseen_events(darts, history, 'dart', cutoff))
    darts = i.enrich_dart_document_excerpts(darts,cache=cache,diagnostics=dart_status)
    scored_news, scored_darts = scoring_events(news), scoring_events(darts)
    sectors = i.detect_sector_rotation(scored_news, scored_darts)
    sentiment = i.build_sentiment(indexes, scored_news, scored_darts, sectors, calibration)
    from pipeline.analysis.synthesis import synthesize
    client = i.OpenAI(api_key=i.OPENAI_API_KEY,timeout=30,max_retries=1) if i.OPENAI_API_KEY else None
    _, points, watchpoint, generation = synthesize(indexes,news,darts,cutoff,client,sentiment=sentiment)
    display_news = ranked_news(news + [{**x,'event_freshness':'carry'} for x in carry_forward_events(history,'news',cutoff)],cutoff,8)
    display_darts = ranked_filings(darts + [{**x,'event_freshness':'carry'} for x in carry_forward_events(history,'dart',cutoff)])
    dart_status.update(selected=len(display_darts), body_count=sum(x.get('content_status')=='filing_verified' for x in display_darts))
    from pipeline.analysis.market_context import collect_context
    market_context = collect_context(datetime.now(KST), m.get_index_data)
    payload = {**market_context, 'market_snapshot': observation, 'timestamp': datetime.now(KST).strftime('%Y-%m-%d %H:%M:%S'),
               'window_start': start.strftime('%Y-%m-%d %H:%M:%S'), 'window_end': end.strftime('%Y-%m-%d %H:%M:%S'),
               'collection_cutoff': end.strftime('%Y-%m-%d %H:%M:%S'), 'market_signals': indexes,
               'events': {'news': display_news, 'dart': display_darts,
                          'news_count': len(display_news), 'dart_count': len(display_darts),
                          'new_news_count': len(news), 'new_dart_count': len(darts), 'scored_news_count':len(scored_news), 'scored_dart_count':len(scored_darts),
                          'collection':collection_quality(raw_news, display_news, source_status), 'dart_collection':dart_status},
               'sentiment': sentiment, 'generation':generation, 'key_points': points, 'watchpoint': watchpoint,
               'sector_rotation': sectors, 'market_participation': market_participation(indexes),
               'market_trend': short_market_trend(history, indexes), 'calibration': calibration,
               'execution': {'scheduled_target_kst': os.getenv('SCHEDULE_TARGET_KST', '')}}
    comparable = [r for r in history if r.get('sentiment', {}).get('model_version') == sentiment['model_version']]
    payload['day_over_day'] = i.build_day_over_day_comments(payload, comparable)
    payload['comparison'] = i.build_score_comparison(payload, comparable)
    from pipeline.analysis.direction import evaluate_history
    payload['reliability'] = evaluate_history(history)
    from pipeline.analysis.direction import prospective_record, prospective_results
    payload['direction_benchmark'] = prospective_record(payload)
    payload['benchmark_results'] = prospective_results(history, payload)
    return payload


def weekly(store):
    import weekly_report as w
    from pipeline.analysis.weekly_close import completed_week, close_metrics, sample_refs, foreign_close_metrics
    now = datetime.now(KST)
    monday = completed_week(now)
    start = datetime.combine(monday, datetime.min.time(), KST)
    end = start + timedelta(days=7)
    history = store.history('live', limit=200, since=start-timedelta(days=7))
    snapshots = sorted((p for p in history if start <= w.parse_snapshot_dt(p) < end), key=w.parse_snapshot_dt)
    summary = w.build_week_summary(snapshots)
    metrics,timeline,expected = close_metrics(history + store.history('daily',limit=40,since=start-timedelta(days=7)),monday)
    temp = {p['day']:p['score_avg'] for p in summary['daily_points']}
    for point in timeline:
        point['sentiment'] = temp.get(point['day'])
    summary['market_performance'] = metrics + (foreign_close_metrics(monday) if snapshots else [])
    summary['weekly_timeline'] = timeline
    summary['weekly_takeaway'] = w.build_week_takeaway(summary,metrics) if snapshots else summary['weekly_takeaway']
    days = summary.get('trading_days', 0)
    if not expected or days < expected or any(m['change_pct'] is None for m in metrics):
        summary['next_week_outlook'] = {'bias': '데이터 축적 중', 'expected_range': '산출 보류',
            'confidence': '자료 부족', 'rationale': [f'관측 {days}/{expected}거래일, {len(snapshots)}건 · 종가 검증 필요'],
            'upside_conditions': [], 'downside_conditions': []}
    evidence = []
    for report in snapshots:
        evidence.extend(report.get('events',{}).get('news',[]))
        evidence.extend(report.get('events',{}).get('dart',[]))
    from pipeline.analysis.research import evidence_counts
    quality, assessment = evidence_counts([evidence])
    return {'generated_at': now.strftime('%Y-%m-%d %H:%M:%S'),
            'title': f"주간 전략 · {monday} ~ {monday+timedelta(days=4)}",
            'summary': {k:v for k,v in summary.items() if k not in ('daily_points','market_performance','weekly_timeline','weekly_highlights','risk_events','opportunity_events','next_week_outlook')},
            'source_samples': sample_refs(snapshots), 'weekly_basis':'close-to-close-v1',
            'evidence_quality':quality,'evidence_assessment':assessment,
            **{k: summary.get(k, []) for k in ('daily_points','market_performance','weekly_timeline','weekly_highlights','risk_events','opportunity_events')},
            'weekly_takeaway': summary.get('weekly_takeaway', ''),
            'next_week_outlook': summary['next_week_outlook']}


def notify(kind, payload, site_url):
    from discord_notifications import build_daily_embed, build_intraday_embed, build_weekly_embed, post_discord_webhook
    webhook = os.getenv('DISCORD_WEBHOOK_URL', '')
    if not webhook:
        return 'skipped'
    if kind == 'daily':
        embed = build_daily_embed(payload['edition_title'], payload['timestamp'], payload['headline'], payload['summary_items'], payload['indexes'],
                                  payload['news_items'], site_url)
    elif kind == 'live':
        embed = build_intraday_embed(payload, site_url)
    else:
        embed = build_weekly_embed(payload, site_url)
    embed['url'] = f"{site_url.rstrip('/')}/{kind}?id={payload['id']}"
    return 'sent' if post_discord_webhook(webhook, embed) else 'failed'


def run(kind):
    site_url = os.environ.get('SITE_URL', '').strip()
    if not site_url.startswith('https://'):
        raise ValueError('Set SITE_URL to the deployed HTTPS frontend URL before cutover')
    store, token = Store(), str(uuid.uuid4())
    target = target_time(kind, datetime.now(KST))
    if kind == 'live' and os.getenv('SCHEDULE_TARGET_KST'):
        from pipeline.analysis.calendar import session_bounds
        bounds = session_bounds(target.date())
        if not bounds or not bounds[0] <= target <= bounds[1]:
            print('Outside regular KRX session; live publication skipped')
            return
    claim = store.claim(kind, target.isoformat(), token)
    if not claim:
        print('Target already claimed or completed; skipped')
        return
    run_id = claim['id']
    try:
        payload = {'daily': daily, 'live': live, 'weekly': weekly}[kind](store)
        enrich_events(payload)
        payload['id'] = run_id
        store.publish(run_id, token, kind, payload)
    except Exception as exc:
        # A response timeout may occur after DB commit: confirm before treating it as failure.
        rows = store.request('GET', '/rest/v1/pipeline_runs', params={'id': f'eq.{run_id}', 'select': 'status'})
        if rows and rows[0]['status'] == 'complete':
            print('Publication confirmed after interrupted response')
        else:
            # Persist only known non-sensitive diagnostics, never arbitrary HTTP errors.
            reason = str(exc)
            safe_prefixes = ('Regressing source timestamp:', 'Conflicting source observation:', 'Future source timestamp:', 'Required market data missing:', 'Market data coverage below threshold:')
            code = f'{type(exc).__name__}: {reason}'[:200] if reason.startswith(safe_prefixes) else type(exc).__name__
            store.update_run(run_id, token, status='failed', error_code=code, finished_at=datetime.now(KST).isoformat())
            raise
    store.update_run(run_id, token, notification_status='sending')
    try:
        status = notify(kind, payload, site_url)
    except Exception:
        status = 'unknown'
    store.update_run(run_id, token, notification_status=status)
    print(f'Published {kind}: {run_id}; notification: {status}')
    sources = payload.get('events', {}).get('collection', {}).get('sources', [])
    degraded = [f"{s['section']}={s['status']}" for s in sources if s.get('status') in ('failed','partial','not_configured')]
    if payload.get('economic_calendar', {}).get('status') == 'partial':
        degraded.append('경제 일정=partial')
    if degraded:
        print('::warning::발행 완료 · 일부 출처 미확보: ' + ', '.join(degraded))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('kind', choices=['live','daily','weekly'])
    run(parser.parse_args().kind)
