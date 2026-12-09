"""Additional observed market data, kept separate from the descriptive score."""
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from math import isfinite
from zoneinfo import ZoneInfo

import requests
from pipeline.analysis.calendar import KST, latest_completed_session, session_bounds, valid_live_quote, live_schedule
from pipeline.analysis.research import source_time
from pipeline.analysis.source_status import failure_code

ET = ZoneInfo('America/New_York')
ETFS = {'091160.KS': '반도체 ETF', '091170.KS': '은행 ETF',
        '117460.KS': '에너지화학 ETF', '305720.KS': '2차전지 ETF',
        'XLK': '미국 기술 ETF', 'XLF': '미국 금융 ETF', 'XLE': '미국 에너지 ETF',
        'XLI': '미국 산업재 ETF', 'XLV': '미국 헬스케어 ETF'}


def number(value):
    try:
        result = float(str(value).replace(',', ''))
        return result if isfinite(result) else None
    except (ValueError, TypeError):
        return None


def sector_prices(now, loader):
    def collect(pair):
        ticker, name = pair
        market = 'XKRX' if ticker.endswith('.KS') else 'XNYS'
        try:
            q = loader(ticker)
            stamp = source_time(q.get('source_timestamp'))
            if not stamp or number(q.get('price')) is None:
                return None
            at = datetime.fromisoformat(stamp)
            observed = datetime.now(KST)
            if at > observed or at > now + timedelta(minutes=5):
                return None
            bounds = session_bounds(now.date(), market) if market == 'XKRX' else None
            if bounds and bounds[0] <= now < bounds[1]:
                if not valid_live_quote(q, observed, bounds):
                    return None
                status = '장중'
            else:
                closed = latest_completed_session(now, market)
                if not closed or not closed[1]-timedelta(minutes=15) <= at <= closed[1]+timedelta(minutes=30):
                    return None
                status = '최근 종가'
            match = re.search(r'\(([+-]?\d+(?:\.\d+)?)%\)', q.get('change', ''))
            if not match:
                return None
            return {'ticker': ticker, 'name': name, 'change_pct': float(match[1]), 'price': q['price'],
                    'at': stamp, 'status': status, 'source': q.get('source','Yahoo Finance')}
        except Exception:
            return None
    with ThreadPoolExecutor(max_workers=4) as executor:
        rows = list(filter(None, executor.map(collect, ETFS.items())))
    return {'rows': rows, 'requested': len(ETFS), 'basis': '실제 ETF 가격 등락률 · 업종지수 수익률이나 수급을 대신하지 않습니다.'}


def investor_flows(now, session=None, industries=None):
    key, secret = os.getenv('KIS_APP_KEY'), os.getenv('KIS_APP_SECRET')
    if not key or not secret:
        return {'status': 'unconfigured', 'rows': [], 'basis': '한국투자증권 시장정보 API 키 미설정 · 투자자 수급 미조회'}
    http = session or requests
    base = 'https://openapi.koreainvestment.com:9443'
    try:
        response = http.post(base+'/oauth2/tokenP', json={'grant_type':'client_credentials','appkey':key,'appsecret':secret}, timeout=12, allow_redirects=False)
        response.raise_for_status()
        token = response.json()['access_token']
        if not token:
            raise ValueError('empty token')
        if industries is not None:
            industries.update(collect_industries(now,http,base,key,secret,token))
        closed = latest_completed_session(now, 'XKRX')
        day = closed[1].strftime('%Y%m%d')
        rows = []
        for code, market, name in [('0001','KSP','KOSPI'),('1001','KSQ','KOSDAQ')]:
            r = http.get(base+'/uapi/domestic-stock/v1/quotations/inquire-investor-daily-by-market',
                headers={'authorization': f'Bearer {token}', 'appkey':key,'appsecret':secret,'tr_id':'FHPTJ04040000','custtype':'P'},
                params={'FID_COND_MRKT_DIV_CODE':'U','FID_INPUT_ISCD':code,'FID_INPUT_DATE_1':day,
                        'FID_INPUT_ISCD_1':market,'FID_INPUT_DATE_2':day,'FID_INPUT_ISCD_2':code},
                timeout=12, allow_redirects=False)
            r.raise_for_status()
            data = r.json()
            if data.get('rt_cd') != '0':
                continue
            items = data.get('output') or data.get('output1') or []
            if isinstance(items, dict):
                items = [items]
            for item in items:
                if item.get('stck_bsop_date') != day:
                    continue
                values = {label:number(item.get(field)) for label,field in
                          [('foreign','frgn_ntby_qty'),('individual','prsn_ntby_qty'),('institution','orgn_ntby_qty')]}
                if all(v is not None for v in values.values()):
                    rows.append({'market':name,'date':closed[1].date().isoformat(),**values})
                break
        return {'status':'ok' if len(rows)==2 else 'partial' if rows else 'unavailable','rows':rows,
                'basis':'한국투자증권 · 최근 완료 거래일 투자자별 순매수 수량 (제공처 원단위), 장중 추정치 아님'}
    except Exception:
        return {'status':'unavailable','rows':[],'basis':'수급 제공처 조회 실패 · 추정값으로 대체하지 않습니다.'}


def collect_industries(now,http,base,key,secret,token):
    """KIS actual sector index; provider does not include quote timestamps."""
    bounds=session_bounds(now.date())
    if not bounds or now<bounds[0]:
        return {'rows':[],'status':'unavailable','basis':'개장 전 업종지수 기준일 미확인'}
    rows=[]
    for code, market in [('0001','K'),('1001','Q')]:
        try:
            r=http.get(base+'/uapi/domestic-stock/v1/quotations/inquire-index-category-price',
                headers={'authorization':f'Bearer {token}','appkey':key,'appsecret':secret,'tr_id':'FHPUP02140000','custtype':'P'},
                params={'FID_COND_MRKT_DIV_CODE':'U','FID_INPUT_ISCD':code,'FID_COND_SCR_DIV_CODE':'20214',
                        'FID_MRKT_CLS_CODE':market,'FID_BLNG_CLS_CODE':'0'},timeout=12,allow_redirects=False)
            r.raise_for_status()
            data=r.json()
            if data.get('rt_cd')!='0':
                continue
            for item in data.get('output2') or []:
                pct=number(item.get('bstp_nmix_prdy_ctrt'))
                price=number(item.get('bstp_nmix_prpr'))
                if pct is not None and price and item.get('hts_kor_isnm') and item.get('bstp_cls_code'):
                    rows.append({'name':item['hts_kor_isnm'],'ticker':market+'-'+item['bstp_cls_code'],'change_pct':pct,
                                 'price':str(price),'at':datetime.now(KST).isoformat(),'status':'수집시각 (시세시각 미제공)',
                                 'source':'한국투자증권'})
        except Exception:
            continue
    return {'rows':rows,'status':'ok' if rows else 'unavailable',
            'basis':'한국투자증권 실제 업종지수 전일 대비율 · 제공처 시세기준시각 미제공 · 분석 점수에는 미반영'}


def parse_bls(text, now):
    events = []
    unfolded = re.sub(r'\r?\n[ \t]', '', text)
    for block in unfolded.split('BEGIN:VEVENT')[1:]:
        date = re.search(r'^DTSTART;TZID=US-Eastern:(\d{8}T\d{6})', block, re.M)
        title = re.search(r'^SUMMARY:([^\r\n]+)', block, re.M)
        if not date or not title:
            continue
        name = title[1]
        if not any(word.lower() in name.lower() for word in ('Consumer Price Index', 'Producer Price Index','Employment Situation','Job Openings','Employment Cost Index')):
            continue
        at = datetime.strptime(date[1], '%Y%m%dT%H%M%S').replace(tzinfo=ET).astimezone(KST)
        if now <= at <= now + timedelta(days=14):
            events.append({'title':name,'at':at.isoformat(),'precision':'time','source':'미국 노동통계국',
                           'url':'https://www.bls.gov/schedule/news_release/'})
    return sorted(events,key=lambda x:x['at'])


def parse_fomc(html,now):
    from bs4 import BeautifulSoup
    soup=BeautifulSoup(html,'html.parser')
    rows=[]
    for item in soup.select('.fomc-meeting'):
        try:
            heading=item.find_previous(['h3','h4']).get_text(' ',strip=True)
            year=int(re.search(r'\b20\d{2}\b',heading)[0])
            month=item.select_one('.fomc-meeting__month').get_text(strip=True)
            dates=item.select_one('.fomc-meeting__date').get_text(strip=True)
            # Cross-month entries and tentative dates are not inferred.
            day=int(re.fullmatch(r'\d{1,2}(?:-(\d{1,2}))?\*?',dates).group(1) or re.match(r'\d+',dates)[0])
            local=datetime.strptime(f'{year} {month} {day}','%Y %B %d').replace(tzinfo=ET)
            if now.astimezone(ET).date()<=local.date()<=(now+timedelta(days=14)).astimezone(ET).date():
                rows.append({'title':'FOMC 회의 마지막 날 (미 동부 날짜)','at':local.date().isoformat(),'precision':'date',
                             'source':'Federal Reserve','url':'https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm'})
        except (ValueError,AttributeError,TypeError):
            continue
    return rows


def parse_bls_month(html, now, year, month, url):
    from bs4 import BeautifulSoup
    cal = BeautifulSoup(html, 'html.parser').select_one('table.release-calendar')
    cells = cal.select('td[id^="d"]:not(.other-month)') if cal else []
    if not cells:
        raise ValueError('BLS calendar table missing')
    rows = []
    for cell in cells:
        ident = cell.get('id', '')
        if not re.fullmatch(r'd[0-9]{4}', ident) or int(ident[1:3]) != month:
            continue
        for release in cell.select('p'):
            title = release.find('strong')
            name = title.get_text(' ',strip=True) if title else ''
            if not re.match(r'Consumer Price Index|Producer Price Index|Employment Situation|Job Openings|Employment Cost Index',name,re.I):
                continue
            clock = re.search(r'\b(\d{1,2}:\d{2}\s*[AP]M)\b',release.get_text(' ',strip=True),re.I)
            if not clock:
                continue
            stamp = datetime.strptime(f'{year}-{month:02d}-{ident[3:]} {clock[1]}','%Y-%m-%d %I:%M %p').replace(tzinfo=ET).astimezone(KST)
            if now <= stamp <= now + timedelta(days=14):
                rows.append({'title':name,'at':stamp.isoformat(),'precision':'time','source':'미국 노동통계국','url':url})
    return rows


def economic_calendar(now, session=None):
    http = session or requests
    rows,statuses,diagnostics=[],[],{}
    def get(url):
        r=http.get(url,timeout=12,headers={'User-Agent':'Market Research Desk calendar reader'})
        r.raise_for_status()
        if len(r.content)>1_000_000:
            raise ValueError('calendar too large')
        return r.text
    try:
        body=get('https://www.bls.gov/schedule/news_release/bls.ics')
        if 'BEGIN:VCALENDAR' not in body or 'BEGIN:VEVENT' not in body:
            raise ValueError('invalid ICS')
        rows.extend(parse_bls(body,now))
        statuses.append('BLS 확인')
    except Exception as exc:
        diagnostics['bls_ics']=failure_code(exc)
        months=sorted({(dt.year,dt.month) for dt in (now.astimezone(ET),(now+timedelta(days=14)).astimezone(ET))})
        errors=0
        for year,month in months:
            url=f'https://www.bls.gov/schedule/{year}/{month:02d}_sched.htm'
            try:
                rows.extend(parse_bls_month(get(url),now,year,month,url))
            except Exception as exc:
                diagnostics[f'bls_{year}_{month:02d}']=failure_code(exc)
                errors+=1
        statuses.append('BLS 공식 월간표 확인' if not errors else 'BLS 일부 조회 실패' if errors<len(months) else 'BLS 조회 실패')
    try:
        body=get('https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm')
        if 'fomc-meeting__month' not in body:
            raise ValueError('invalid FOMC calendar')
        rows.extend(parse_fomc(body,now))
        statuses.append('FOMC 확인')
    except Exception as exc:
        diagnostics['fomc']=failure_code(exc)
        statuses.append('FOMC 조회 실패')
    return {'status':'partial' if any('실패' in status for status in statuses) else 'ok','diagnostics':diagnostics,
            'rows':sorted(rows,key=lambda r:r['at']),'basis':' · '.join(statuses)+' · 향후 14일 · 날짜만 제공된 일정은 미국 동부 날짜'}


def collect_context(now, loader):
    industries={'status':'unconfigured','rows':[],'basis':'한국투자증권 API 키 미설정'}
    flows=investor_flows(now,industries=industries)
    return {'sector_prices':{**sector_prices(now,loader),'industry_indexes':industries},'investor_flows':flows,
            'economic_calendar':{**economic_calendar(now),'live_schedule':live_schedule(now)}}
