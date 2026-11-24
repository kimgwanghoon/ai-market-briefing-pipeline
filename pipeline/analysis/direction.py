"""Independent, chronological replay; market temperature is not a forecast."""
from collections import Counter
from datetime import datetime, timedelta
from math import isfinite
import re
from pipeline.analysis.calendar import KST, session_bounds, valid_live_quote

THRESHOLD = .15


def label(value):
    return 'bullish' if value >= THRESHOLD else 'bearish' if value <= -THRESHOLD else 'neutral'


def observation(report):
    try:
        stamp = datetime.fromisoformat(report['timestamp'])
        at = stamp.replace(tzinfo=KST) if stamp.tzinfo is None else stamp.astimezone(KST)
        bounds = session_bounds(at.date())
        if not bounds or at < bounds[0]+timedelta(minutes=5) or at > bounds[1]+timedelta(minutes=10):
            return None
        markets = report['market_signals']
        quotes = [markets[k] for k in ('kospi','kosdaq')]
        if not all(valid_live_quote(q, at, bounds) for q in quotes):
            return None
        times = [datetime.fromisoformat(q['source_timestamp']).astimezone(KST) for q in quotes]
        if abs(times[0]-times[1]) > timedelta(minutes=2):
            return None
        prices = [float(q['price'].replace(',','')) for q in quotes]
        changes = [float(re.search(r'\(([+-]?\d+(?:\.\d+)?)%\)',q['change']).group(1)) for q in quotes]
        if not all(isfinite(v) and v>0 for v in prices) or not all(isfinite(v) for v in changes):
            return None
        return {'at': at,'quote_at':min(times),'end':bounds[1],'prices':prices,'momentum':label(sum(changes)/2),
                'legacy':report.get('sentiment',{}).get('raw_label'), 'version':report.get('sentiment',{}).get('model_version')}
    except (KeyError, ValueError, TypeError, AttributeError):
        return None


def evaluate_history(history):
    """Fixed predictions, tested on chronological final 30% of days.

    No tuning or look-ahead and no substitution for missing horizon quotes.
    The legacy label is only scored for legacy reports, not v3 descriptive ones.
    """
    observations = sorted(filter(None,map(observation, history)),key=lambda x:x['at'])
    days=sorted({x['at'].date() for x in observations})
    holdout=set(days[max(1,int(len(days)*.7)):])
    rows = [x for x in observations if x['at'].date() in holdout]
    metrics={}
    for horizon in (30,60,120,'close'):
        samples=[]
        for current in rows:
            if current['at']>=current['end']:
                continue
            target=current['quote_at']+timedelta(minutes=horizon) if isinstance(horizon,int) else current['end']
            if target>current['end']:
                continue
            matches=[x for x in rows if x['at']>current['at'] and x['at'].date()==current['at'].date() and abs(x['quote_at']-target)<=timedelta(minutes=5) and (horizon!='close' or x['at']>=current['end'])]
            if not matches:
                continue
            later=min(matches,key=lambda x:abs(x['quote_at']-target))
            move=sum((b/a-1)*100 for a,b in zip(current['prices'],later['prices']))/2
            samples.append((current,label(move)))
        def score(pairs):
            counts=Counter(actual for _,actual in pairs)
            hit=sum(pred==actual for pred,actual in pairs)
            return {'samples':len(pairs),'hit_rate':round(hit/len(pairs)*100,1) if pairs else None,'actual_counts':dict(counts)}
        legacy=[(x['legacy'],actual) for x,actual in samples if x['legacy'] in ('bullish','bearish','neutral') and not str(x['version']).startswith('v3')]
        metrics[str(horizon)]={'samples':len(samples),'momentum':score([(x['momentum'],actual) for x,actual in samples]),'neutral':score([('neutral',actual) for _,actual in samples]),'legacy':score(legacy)}
        # Matched cohort for a fair comparison with legacy predictions.
        paired=[(x,actual) for x,actual in samples if x['legacy'] in ('bullish','bearish','neutral') and not str(x['version']).startswith('v3')]
        metrics[str(horizon)]['matched_momentum']=score([(x['momentum'],actual) for x,actual in paired])
        metrics[str(horizon)]['matched_neutral']=score([('neutral',actual) for _,actual in paired])
    return {'mode':'holdout-v1','evaluated':len(rows),'hit_rate':'미산출','false_alarm_rate':'미산출','status':'방향성 참고 제한','reference_limited':True,'status_class':'limited',
            'basis':'최근 30% 거래일 홀드아웃 · 동일 세션 실제 지수 가격 · ±5분 허용 · ±0.15% 기준',
            'guidance':'시장 온도는 현재 상태를 설명합니다. 방향성 예측 모델은 검증 후 채택하며 표본 부족 구간은 예측하지 않습니다.',
            'horizons':metrics,'eligible_observations':len(observations),'holdout_days':len(holdout)}


def prospective_record(report):
    """Freeze a simple benchmark before future prices exist; never backfill."""
    obs = observation(report)
    if not obs or obs['at'] >= obs['end']:
        return None
    targets = {'close':obs['end'].isoformat()}
    later = obs['quote_at'] + timedelta(minutes=120)
    if later <= obs['end']:
        targets['120'] = later.isoformat()
    return {'version':'momentum-benchmark-v1','issued_at':obs['at'].isoformat(),
            'quote_at':obs['quote_at'].isoformat(),'prices':obs['prices'],
            'direction':obs['momentum'],'targets':targets}


def prospective_results(history, current):
    """Assess only stored forecasts with later valid exact-session observations."""
    now = observation(current)
    records = [r.get('direction_benchmark') for r in history]
    observations = sorted(filter(None, map(observation, [*history,current])),key=lambda x:x['at'])
    results = {}
    for horizon in ('120','close'):
        counts = Counter()
        hit = neutral = 0
        for record in records:
            if not record or record.get('version') != 'momentum-benchmark-v1' or horizon not in record.get('targets',{}):
                continue
            try:
                target = datetime.fromisoformat(record['targets'][horizon])
                issued = datetime.fromisoformat(record['issued_at'])
                prices = record['prices']
                if len(prices)!=2 or not all(isfinite(x) and x>0 for x in prices):
                    continue
            except (ValueError,TypeError,KeyError):
                continue
            matched = [x for x in observations if x['at'] > issued and x['at'].date()==issued.date()
                       and abs(x['quote_at']-target)<=timedelta(minutes=5)
                       and (horizon!='close' or x['at']>=x['end'])]
            if matched:
                actual = min(matched,key=lambda x:abs(x['quote_at']-target))
                move = sum((b/a-1)*100 for a,b in zip(prices,actual['prices']))/2
                direction = label(move)
                counts['evaluated'] += 1
                hit += record['direction']==direction
                neutral += direction=='neutral'
            elif now and now['at'] > target+timedelta(minutes=5):
                counts['missing'] += 1
            else:
                counts['pending'] += 1
        n=counts['evaluated']
        results[horizon]={'evaluated':n,'missing':counts['missing'],'pending':counts['pending'],
                          'hit_rate':round(hit/n*100,1) if n else None,
                          'neutral_rate':round(neutral/n*100,1) if n else None}
    return {'basis':'발행 당시 저장된 단순 모멘텀 기준선 · ±0.15% · 120분/종가 실제 관측 · 투자 예측 모델 아님','horizons':results}
