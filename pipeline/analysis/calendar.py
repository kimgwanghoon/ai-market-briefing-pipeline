"""Exchange sessions and freshness; times are always timezone-aware."""
from datetime import datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

KST = ZoneInfo('Asia/Seoul')
LIVE_HOURS = (9, 11, 13, 15)

@lru_cache(maxsize=2)
def exchange(name):
    import exchange_calendars as xc
    return xc.get_calendar(name)


def session_bounds(day, name='XKRX'):
    calendar = exchange(name)
    label = day.isoformat()
    if not calendar.is_session(label):
        return None
    start = calendar.session_open(label).to_pydatetime().astimezone(KST)
    end = calendar.session_close(label).to_pydatetime().astimezone(KST)
    # KRX official notice for the 2026 CSAT, not yet present in the calendar.
    if name == 'XKRX' and label == '2026-11-19':
        start += timedelta(hours=1)
        end += timedelta(hours=1)
    return start, end


def scheduled_slot(now):
    now = now.astimezone(KST)
    slots = [now.replace(hour=h, minute=30, second=0, microsecond=0) for h in LIVE_HOURS]
    prior = [slot for slot in slots if slot <= now and now-slot <= timedelta(minutes=45)]
    return max(prior) if prior else None


def resolve_dispatch_slot(now, explicit=''):
    if not explicit:
        return scheduled_slot(now)
    slot = datetime.strptime(explicit, '%Y-%m-%d %H:%M:%S').replace(tzinfo=KST)
    if slot.hour not in LIVE_HOURS or slot.minute != 30 or slot.second or not timedelta(0) <= now-slot <= timedelta(minutes=45):
        raise ValueError('Explicit target must be a recent configured slot')
    return slot


def valid_live_quote(quote, now, bounds):
    from pipeline.analysis.research import source_time
    stamp = source_time(quote.get('source_timestamp'))
    if not stamp or quote.get('price') in (None, '', 'N/A') or not bounds:
        return False
    at = datetime.fromisoformat(stamp)
    start, end = bounds
    if not start <= at <= now or at.date() != now.date():
        return False
    if now >= end:
        return at >= end-timedelta(minutes=1) and quote.get('market_status') in ('최근 종가', '장후')
    return quote.get('market_status') == '장중' and now-at <= timedelta(minutes=15)


def latest_completed_session(now, name):
    """Find the latest closed exchange session, including US DST and holidays."""
    local_day = now.astimezone(ZoneInfo('America/New_York') if name == 'XNYS' else KST).date()
    for offset in range(15):
        bounds = session_bounds(local_day-timedelta(days=offset),name)
        if bounds and bounds[1] <= now:
            return bounds
    return None


def mark_us_reference(markets, now):
    """Exclude stale US index reference prices, retain provenance for diagnosis."""
    from pipeline.analysis.research import source_time
    last = latest_completed_session(now,'XNYS')
    if not last:
        return markets
    for key in ('sp500','dow','nasdaq','ewy','vix'):
        if key not in markets:
            continue
        q = markets[key]
        stamp = source_time(q.get('source_timestamp'))
        at = datetime.fromisoformat(stamp) if stamp else None
        # Daily-bar timestamps can identify a date, but not a final quote.
        if not at or not last[1]-timedelta(minutes=15) <= at <= now:
            markets[key] = {**q, 'price':'N/A','change':'-', 'market_status':'검증 제외',
                            'source_warning':'미국 최근 완료 세션의 기준시각과 맞지 않아 이번 분석에서 제외했습니다.',
                            'rejected_observation': {'quote':dict(q)}}
    return markets


def live_schedule(now, days=14):
    """Expose only planned KRX slots which lie inside the regular session."""
    start = now.astimezone(KST).date()
    slots = []
    for offset in range(days+1):
        day = start+timedelta(days=offset)
        bounds = session_bounds(day)
        if not bounds:
            continue
        for hour in LIVE_HOURS:
            slot = datetime.combine(day, datetime.min.time(), KST).replace(hour=hour,minute=30)
            if bounds[0] <= slot <= bounds[1]:
                slots.append(slot.isoformat())
    return {'from':start.isoformat(),'through':(start+timedelta(days=days)).isoformat(),'slots':slots}
