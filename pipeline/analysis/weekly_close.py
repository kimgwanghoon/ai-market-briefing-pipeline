"""Completed calendar week and exact close-to-close comparisons."""
from datetime import datetime, timedelta
from math import isfinite

from pipeline.analysis.calendar import KST, session_bounds, valid_live_quote
from pipeline.analysis.research import source_time


def completed_week(now):
    monday = now.astimezone(KST).date()-timedelta(days=now.astimezone(KST).weekday())
    return monday if now.astimezone(KST).weekday()>=5 else monday-timedelta(days=7)


def sessions(monday, market='XKRX'):
    return [(day,bounds) for i in range(5)
            if (bounds:=session_bounds(day:=monday+timedelta(days=i),market))]


def close_metrics(history, monday):
    current=sessions(monday)
    prior=sessions(monday-timedelta(days=7))
    prices={}
    for report in history:
        markets=report.get('market_signals') or report.get('indexes') or {}
        for key in ('kospi','kosdaq'):
            q=markets.get(key,{})
            stamp=source_time(q.get('source_timestamp'))
            collected=source_time(q.get('collected_at'))
            if not stamp or not collected:
                continue
            at=datetime.fromisoformat(stamp)
            observed=datetime.fromisoformat(collected)
            bounds=session_bounds(at.date())
            if not bounds or not valid_live_quote(q, observed, bounds) or observed<bounds[1]:
                continue
            try:
                value=float(str(q['price']).replace(',',''))
                if not isfinite(value) or value<=0:
                    continue
            except (ValueError,TypeError):
                continue
            identity=(at.date(),key)
            if identity not in prices or at>prices[identity][0]:
                prices[identity]=(at,value)
    def price(day,key):
        return prices.get((day,key),(None,None))[1]
    metrics=[]
    timeline=[]
    baseline=prior[-1][0] if prior else None
    end=current[-1][0] if current else None
    for key in ('kospi','kosdaq'):
        start,finish=price(baseline,key),price(end,key)
        pct=round((finish/start-1)*100,2) if start and finish else None
        metrics.append({'key':key,'label':key.upper(),'start':f'{start:,.2f}' if start else 'N/A',
                        'end':f'{finish:,.2f}' if finish else 'N/A','change_pct':pct,
                        'change_text':f'{pct:+.2f}%' if pct is not None else 'N/A',
                        'change_class':'positive' if pct and pct>0 else 'negative' if pct and pct<0 else 'flat',
                        'start_date':str(baseline),'end_date':str(end)})
    for day,_ in current:
        point={'day':day.strftime('%m-%d')}
        for key in ('kospi','kosdaq'):
            base,value=price(baseline,key),price(day,key)
            point[key+'_return']=round((value/base-1)*100,2) if base and value else None
        timeline.append(point)
    return metrics,timeline,len(current)


def sample_refs(snapshots):
    return [{'id':s.get('id'),'timestamp':s.get('timestamp'),'sentiment':{'score':s.get('sentiment',{}).get('score')},
             'market_signals':{k:{'price':v.get('price')} for k,v in s.get('market_signals',{}).items() if k in ('kospi','kosdaq')}}
            for s in snapshots]


def foreign_close_metrics(monday, session=None):
    """Use unadjusted completed-session daily closes, not Friday-KST US references."""
    import requests
    from concurrent.futures import ThreadPoolExecutor
    from zoneinfo import ZoneInfo
    http=session or requests
    eastern=ZoneInfo('America/New_York')
    prior,current=sessions(monday-timedelta(days=7),'XNYS'),sessions(monday,'XNYS')
    first,last=prior[-1][0] if prior else None,current[-1][0] if current else None
    def collect(pair):
        key,ticker,label=pair
        values={}
        if first and last:
            try:
                start=datetime.combine(first, datetime.min.time(),eastern)
                end=datetime.combine(last+timedelta(days=1),datetime.min.time(),eastern)
                response=http.get(f'https://query1.finance.yahoo.com/v8/finance/chart/{ticker}',
                    params={'period1':int(start.timestamp()),'period2':int(end.timestamp()),'interval':'1d'},
                    headers={'User-Agent':'Mozilla/5.0'},timeout=10)
                response.raise_for_status()
                data=response.json()['chart']['result'][0]
                for stamp,price in zip(data['timestamp'],data['indicators']['quote'][0]['close']):
                    when=datetime.fromtimestamp(stamp,eastern).date()
                    if when in (first,last) and isinstance(price,(int,float)) and isfinite(price) and price>0:
                        values[when]=price
            except Exception:
                pass
        a,b=values.get(first),values.get(last)
        pct=round((b/a-1)*100,2) if a and b else None
        return {'key':key,'label':label,'start':f'{a:,.2f}' if a else 'N/A','end':f'{b:,.2f}' if b else 'N/A',
                'change_pct':pct,'change_text':f'{pct:+.2f}%' if pct is not None else 'N/A',
                'change_class':'positive' if pct and pct>0 else 'negative' if pct and pct<0 else 'flat',
                'start_date':str(first),'end_date':str(last),'source':'Yahoo Finance · 미국 거래일 일봉'}
    with ThreadPoolExecutor(max_workers=3) as pool:
        return list(pool.map(collect,[('sp500','^GSPC','S&P 500'),('nasdaq','^IXIC','NASDAQ'),('vix','^VIX','VIX')]))
