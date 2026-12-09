"""Evidence-first selection and bounded article enrichment for production editions."""
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from pipeline.analysis.calendar import KST
from pipeline.analysis.newsroom import cluster_news, category, editorial_priority, event_key, recap_key, normalized_title, has_listing_summary


def published(item):
    try:
        dt=datetime.fromisoformat(str(item.get('published_at') or item.get('time')))
        return dt.replace(tzinfo=KST) if dt.tzinfo is None else dt.astimezone(KST)
    except (ValueError, TypeError):
        return None


def rank(item, now):
    title=item.get('title','').lower()
    material=editorial_priority(item)
    if item.get('official_source'):
        material=3
    if material == 0:
        return -100
    broad=any(w in title for w in ('코스피','코스닥','뉴욕증시','뉴욕 증시','연준','fomc','환율','금리','관세','사이드카','서킷브레이커','federal reserve','monetary policy'))
    stamp=published(item)
    freshness=max(0, 3-(now-stamp).total_seconds()/14400) if stamp and stamp<=now else 0
    body=5 if item.get('content_status') in ('article_verified','filing_verified') else 0
    return round(material*4+4*broad+freshness+body+min(3,abs(float(item.get('impact_score') or 0)))+2*bool(item.get('official_source')),2)


def classify_freshness(items, history, now):
    """Share identities between editions; preserve publication and discovery clocks."""
    def keys(item):
        url = item.get('url') or item.get('link')
        day = published(item)
        title = normalized_title(item)
        candidates = [('url', url) if url else None, ('title',day.date(),title) if day and title else None,
                      item.get('event_group_id'),event_key(item),recap_key(item)]
        for alternate in item.get('related_sources', []):
            if alternate.get('url'):
                candidates.append(('url',alternate['url']))
        return [k for k in candidates if k]

    prior = {}
    for report in history:
        ref = published({'time':report.get('timestamp') or report.get('generated_at')})
        for item in report.get('events', {}).get('news', []):
            seen = published({'time':item.get('first_seen_at')}) or ref
            if seen and seen > now:
                continue
            for key in keys(item):
                if key not in prior or (seen and (not prior[key] or seen < prior[key])):
                    prior[key] = seen
    result=[]
    for item in items:
        stamp = published(item)
        if not stamp or stamp > now:
            continue
        keys_seen = [prior[k] for k in keys(item) if k in prior]
        known = [val for val in keys_seen if val]
        # Old official material may still provide context; it must not be
        # presented as newly announced or counted as a new scoring input.
        carry = bool(keys_seen) or now-stamp > timedelta(hours=24) or item.get('event_freshness')=='carry'
        result.append({**item,'event_freshness':'carry' if carry else 'new',
                       'first_seen_at':(min(known) if known else now).isoformat()})
    return result


def new_events(items, history, now):
    return [x for x in classify_freshness(items,history,now) if x['event_freshness']=='new']


def evidence_cache(history, now):
    result={}
    for r in history:
        for kind in ('news','dart'):
            for item in r.get('events',{}).get(kind,[]):
                url=item.get('url') or item.get('link')
                stamp=published(item)
                if url and stamp and timedelta(0)<=now-stamp<=timedelta(days=3) and item.get('article_excerpt') and item.get('content_status') in ('article_verified','filing_verified'):
                    result.setdefault(url,{k:item[k] for k in ('article_excerpt','content_status','image_url') if k in item})
    return result


def ranked_news(items, now, limit=8, morning=None):
    ranked=sorted(cluster_news(items),key=lambda x:(x.get('event_freshness')!='carry',rank(x,now)),reverse=True)
    ranked=[x for x in ranked if rank(x,now)>=0]
    from pipeline.analysis.daily_desk import is_us_issue
    chosen=[]; counts={}; sources={}
    # Reserve market-wide policy coverage and regional morning/evening mix.
    def add(x):
        if x in chosen or len(chosen)>=limit:return False
        c=category(x); source=x.get('source') or x.get('press') or ''
        if counts.get(c,0)>=2 or (source and sources.get(source,0)>=2):return False
        chosen.append(x);counts[c]=counts.get(c,0)+1;sources[source]=sources.get(source,0)+1;return True
    if morning is not None:
        preferred=[x for x in ranked if is_us_issue(x)==morning]
        for x in preferred:
            add(x)
            if len(chosen)>=min(4,limit):break
    for x in ranked:add(x)
    chosen += [x for x in ranked if x not in chosen][:max(0,limit-len(chosen))]
    return [{**x,'importance':rank(x,now),'event_freshness':x.get('event_freshness','new')} for x in sorted(chosen,key=lambda x:(x.get('event_freshness')!='carry',rank(x,now)),reverse=True)]


def enrich_candidates(items, now, fetcher, cache, limit=16):
    # Read a larger, bounded shortlist before final selection. Keep representative
    # titles and bodies from the same source even when an alternate is readable.
    shortlist=ranked_news(items,now,limit)
    def safe_fetch(url, media):
        try:return fetcher(url,media=media)
        except Exception:return ''
    def enrich(item):
        item=dict(item); url=item.get('url') or item.get('link')
        if url in cache:
            return {**item,**cache[url],'body_reused':True}
        if item.get('article_excerpt') and item.get('content_status')=='article_verified':return item
        excerpt=safe_fetch(url or '',item)
        if excerpt and len(excerpt.strip())>=45:
            return {**item,'article_excerpt':excerpt,'content_status':'article_verified'}
        for alternate in item.get('related_sources',[])[:2]:
            alt_url=alternate.get('url')
            if not alt_url or alt_url==url:continue
            alt={'title':alternate.get('title') or '', 'source':alternate.get('source') or '', 'press':alternate.get('source') or '', 'url':alt_url,'link':alt_url,'event_id':alt_url,'official_source':bool(alternate.get('official_source')),'official_filing':bool(alternate.get('official_filing'))}
            if not alt['title']:continue
            body=cache.get(alt_url,{}).get('article_excerpt') or safe_fetch(alt_url,alt)
            if body and len(body.strip())>=45:
                # Alternate discovery time is not the representative's publication time.
                stamp=alternate.get('published_at')
                alt['published_at']=stamp
                if published(alt) and published(alt)<=now:
                    return {**item,**alt,'category':category(alt),'published_at':stamp,'time':stamp,'article_excerpt':body,'content_status':'article_verified','body_reused':alt_url in cache,'listing_summary':'','description':'','related_sources':([{'title':item.get('title'),'url':url,'source':item.get('source'),'published_at':item.get('published_at')}] + [x for x in item.get('related_sources',[]) if x.get('url')!=alt_url])[:4]}
        return {**item,'content_status':'listing_summary' if has_listing_summary(item) else 'headline_only'}
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(enrich,shortlist))


def scoring_events(items):
    """Only current, verified body evidence influences market temperature."""
    return [x for x in items if x.get('event_freshness')!='carry' and x.get('content_status') in ('article_verified','filing_verified') and x.get('article_excerpt')]


def ranked_filings(items, limit=5):
    return sorted(items,key=lambda x:(x.get('event_freshness')!='carry',x.get('content_status')=='filing_verified',abs(float(x.get('impact_score') or 0)),str(x.get('published_at',''))),reverse=True)[:limit]
