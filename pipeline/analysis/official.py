"""Official releases, independently failure-isolated; no inferred publication times."""
from datetime import timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urljoin
from defusedxml import ElementTree as ET
from bs4 import BeautifulSoup
import requests
from pipeline.analysis.calendar import KST
from pipeline.safe_http import read_html

FEEDS={'Fed':('https://www.federalreserve.gov/feeds/press_monetary.xml','www.federalreserve.gov'), 'SEC':('https://www.sec.gov/News/Page/RSS/Page/1356125649507','www.sec.gov'), 'NVIDIA IR':('https://nvidianews.nvidia.com/cats/press_release.xml','nvidianews.nvidia.com'), 'AMD IR':('https://ir.amd.com/news-events/press-releases/rss','ir.amd.com')}


def collect_official(now, lookback=3):
    rows=[];status=[]
    for source,(url,host) in FEEDS.items():
        count=0
        try:
            import os
            agent=os.getenv('SEC_USER_AGENT','').strip() if source=='SEC' else ''
            headers={'User-Agent':agent or 'Market Research Desk public releases reader'}
            for hop in range(3):
                with requests.get(url,headers=headers,timeout=(5,10),stream=True,allow_redirects=False) as response:
                    if response.status_code in (301,302,303,307,308):
                        next_url=urljoin(url,response.headers.get('Location',''))
                        parsed=urlsplit(next_url)
                        if parsed.scheme!='https' or parsed.hostname!=host or parsed.username or parsed.password or parsed.port not in (None,443):raise ValueError('unapproved feed redirect')
                        url=next_url
                        continue
                    response.raise_for_status()
                    if response.status_code!=200:raise ValueError('unexpected status')
                    data=bytearray()
                    for chunk in response.iter_content(16384):
                        if len(data)+len(chunk)>2_000_000:raise ValueError('feed size')
                        data.extend(chunk)
                    break
            else:raise ValueError('feed redirects')
            root=ET.fromstring(bytes(data))
            if root.tag.lower().split('}')[-1]!='rss':raise ValueError('not RSS')
            for item in root.findall('.//item')[:40]:
                link=item.findtext('link','');title=item.findtext('title','');dt=item.findtext('pubDate','')
                try:
                    stamp=parsedate_to_datetime(dt)
                    if stamp.tzinfo is None:continue
                    stamp=stamp.astimezone(KST)
                    parsed=urlsplit(link)
                    if parsed.scheme!='https' or parsed.hostname not in ({host,'investor.nvidia.com'} if source=='NVIDIA IR' else {host}) or parsed.username or parsed.password or parsed.port not in (None,443):continue
                except (TypeError,ValueError):continue
                if not now-timedelta(days=lookback)<=stamp<=now or not title:continue
                date=stamp.strftime('%Y-%m-%d %H:%M:%S')
                summary=BeautifulSoup(item.findtext('description','') or '','html.parser').get_text(' ',strip=True)[:1000]
                rows.append({'title':title,'url':link,'link':link,'event_id':link,'source':source,'press':source,'published_at':date,'time':date,'listing_summary':summary,'description':summary,'official_source':True,'discovery_section':'공식 해외 발표'})
                count+=1
            status.append({'section':source,'status':'ok','accepted':count})
        except Exception as exc:
            status.append({'section':source,'status':'partial' if count else 'failed','accepted':count,'error':type(exc).__name__})
    return rows,status


def official_excerpt(url):
    host=urlsplit(url).hostname
    if host not in {host for _,host in FEEDS.values()}|{'investor.nvidia.com'}:return ''
    # Declare the SEC client on both submission and document requests.
    import os
    agent=os.getenv('SEC_USER_AGENT','').strip()
    if host=='www.sec.gov' and urlsplit(url).path.startswith('/Archives/') and '@' not in agent:return ''
    def getter(*args,**kwargs):
        if host=='www.sec.gov' and agent:kwargs['headers']={'User-Agent':agent}
        return requests.get(*args,**kwargs)
    html=read_html(url,{host},getter=getter)
    if not html:return ''
    soup=BeautifulSoup(html,'html.parser')
    node=soup.select_one('#article, .article__body, .field--name-body, .article-body, .news-release-content, .module-body, article')
    if not node and host=='www.sec.gov' and urlsplit(url).path.startswith('/Archives/'):node=soup.body
    if not node:return ''
    for x in node.select('script,style,nav,footer'):x.decompose()
    return node.get_text(' ',strip=True)[:1600]


def collect_company_filings(now, tickers=('NVDA','MSFT','AAPL','AMD','AAOI','AXTI')):
    """Optional SEC company submissions; identify the client per SEC fair-access policy."""
    import os,re,time
    from datetime import datetime
    agent=os.getenv('SEC_USER_AGENT','').strip()
    if not agent or '@' not in agent:
        return [],{'section':'SEC 기업 공시','status':'not_configured','accepted':0}
    def get_json(url):
        with requests.get(url,headers={'User-Agent':agent,'Accept-Encoding':'gzip, deflate'},timeout=(5,10),stream=True,allow_redirects=False) as r:
            r.raise_for_status()
            if r.status_code!=200:raise ValueError('unexpected status')
            data=bytearray()
            for chunk in r.iter_content(16384):
                if len(data)+len(chunk)>4_000_000:raise ValueError('size')
                data.extend(chunk)
        import json
        return json.loads(data)
    try:
        directory=get_json('https://www.sec.gov/files/company_tickers.json')
        lookup={x['ticker']:x for x in directory.values() if x.get('ticker') in tickers}
    except Exception:return [],{'section':'SEC 기업 공시','status':'failed','accepted':0}
    rows=[];failed=0
    for ticker in tickers:
        if ticker not in lookup:continue
        try:
            time.sleep(.2)
            info=lookup[ticker];cik=int(info['cik_str']);recent=get_json(f'https://data.sec.gov/submissions/CIK{cik:010d}.json')['filings']['recent']
            for form,acc,doc,accepted in zip(recent['form'][:20],recent['accessionNumber'][:20],recent['primaryDocument'][:20],recent['acceptanceDateTime'][:20]):
                if form not in ('8-K','10-Q','10-K','6-K','20-F','S-3','424B5'):continue
                if not re.fullmatch(r'[0-9-]+',acc) or not re.fullmatch(r'[A-Za-z0-9_.-]+',doc):continue
                stamp=datetime.fromisoformat(accepted.replace('Z','+00:00'))
                if stamp.tzinfo is None:continue
                stamp=stamp.astimezone(KST)
                if not now-timedelta(days=3)<=stamp<=now:continue
                url=f'https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace("-","")}/{doc}'
                title=f'{ticker} ({info["title"]}) SEC {form} 공시'
                date=stamp.strftime('%Y-%m-%d %H:%M:%S')
                rows.append({'title':title,'url':url,'link':url,'event_id':acc,'source':'SEC EDGAR','press':'SEC EDGAR','published_at':date,'time':date,'official_source':True,'official_filing':True,'category':'기업 사건','discovery_section':'공식 해외 발표'})
        except Exception:failed+=1
    return rows,{'section':'SEC 기업 공시','status':'partial' if failed else 'ok','accepted':len(rows),'failed_companies':failed}
