import Link from 'next/link';
import {liveStatus, quoteDelay} from '@/lib/freshness';
import { Research } from './Research';
import { NewsThumbnail } from './NewsThumbnail';
import { DailySession, EvidenceNotice } from './Session';
import { Briefing, Event, labels, Payload, Result, safeUrl, time } from '@/lib/data';

export function Empty({ state }: { state: Result['state'] }) {
  const message = state === 'error' ? '자료를 불러오지 못했습니다' : state === 'unconfigured' ? '리서치 서비스 준비 중' : '아직 발행된 자료가 없습니다';
  return <div className="empty"><span className="eyebrow">RESEARCH DESK</span><h2>{message}</h2><p>{state === 'error' ? '잠시 후 다시 확인해 주세요. 기존 자료가 삭제된 것은 아닙니다.' : '첫 브리핑 발행 후 시황과 분석이 표시됩니다.'}</p></div>;
}

function plain(value?: string) { return value?.replace(/\*\*/g, '').replace(/^\[.*?\]\s*/, '').trim() || ''; }

function takeaway(row: Briefing) {
  const payload = row.payload;
  return plain(payload.headline) || plain(payload.key_points?.find(item => !/^\[.*\]$/.test(item))) || plain(payload.summary_items?.find(item => !/^\[.*\]$/.test(item))) || payload.watchpoint || '핵심 내용을 정리하고 있습니다.';
}

export function ReportList({ rows }: { rows: Briefing[] }) {
  return <div className="report-list">{rows.map(row => <Link className="report-link" href={`/${row.kind}?id=${row.id}`} key={row.id}><span className="eyebrow">{labels[row.kind]}</span><h3>{row.title}</h3><p>{takeaway(row)}</p><span className="muted">{time(row.generated_at)}</span><span className="arrow">↗</span></Link>)}</div>;
}

export function Events({ items }: { items: Event[] }) {
  if (!items.length) return <p className="muted">새로 확인된 이벤트가 없습니다.</p>;
  return <div className="events">{items.map((event, index) => {
    const url = safeUrl(event.url || event.link);
    const related = event.related_sources?.filter(item=>safeUrl(item.url) && item.url!==url).slice(0,4) || [];
    return <article key={`${event.title}-${index}`}><span className="rank">{String(index + 1).padStart(2, '0')}</span><div className="event-content"><div className="event-heading"><h3>{url ? <a href={url} target="_blank" rel="noopener noreferrer">{event.corp_name} {event.title} ↗</a> : event.title}</h3><NewsThumbnail src={event.image_url} href={url} title={event.title}/></div><div className="event-tags">{event.event_freshness && <span className="tag">{event.event_freshness==='carry' ? '지속 관찰' : '신규'}</span>}{event.official_source && <span className="tag">공식 발표</span>}{event.body_reused && <span className="tag">기확보 원문</span>}{event.importance!==undefined && <span className="tag">중요도 {event.importance}</span>}{event.scope && <span className="tag">{event.scope}</span>}{event.research_insight && <span className="tag">{event.research_insight.impact}</span>}</div>{event.research_insight ? <><p><b>무슨 일인가요</b> {event.research_insight.fact}</p><p><b>시장에 미칠 수 있는 영향</b> {event.research_insight.interpretation}</p><p><b>다음 확인</b> {event.research_insight.watchpoint}</p><small>{event.research_insight.basis}</small></> : event.why_it_matters ? <p>{event.why_it_matters}</p> : <p className="muted">원문 확인 전 영향 판단 보류</p>}<small>{event.source || event.press || '원문 참고'} · 기사 시각 {event.published_at || event.time || '미제공'}{event.first_seen_at && ` · 최초 수집 ${time(event.first_seen_at)}`}</small>{related.length>0 && <details><summary>같은 사건의 추가 출처 {related.length}건</summary><ul>{related.map(item=><li key={item.url}><a href={safeUrl(item.url)} target="_blank" rel="noopener noreferrer">{item.title || item.source || '원문'}</a></li>)}</ul></details>}</div></article>;
  })}</div>;
}

function MarketPulse({ payload }: { payload: Payload }) {
  const participation = payload.market_participation;
  const evidence = payload.evidence_quality;
  if (!participation && !evidence) return null;
  return <section className="market-pulse" aria-label="시장 참여와 근거 품질"><article><span className="eyebrow">MARKET PARTICIPATION</span><h3>{participation?.state || '집계 중'}</h3>{participation ? <><p>상승 {participation.up} · 하락 {participation.down} · 보합 {participation.flat}</p><small>{participation.basis}</small><small>{participation.limitation}</small></> : <p className="muted">시장 방향 자료를 집계 중입니다.</p>}</article><article><span className="eyebrow">EVIDENCE QUALITY</span><h3>근거 확인 현황</h3>{evidence ? <><p>뉴스 원문 {evidence.article_verified || 0} · 공시 원문 {evidence.filing_verified || 0} · 목록 요약 {evidence.listing_summary || 0} · 제목만 {evidence.title_only || 0}</p><small>원문이 없는 사건은 영향 방향을 단정하지 않습니다.</small></> : <p className="muted">이번 보고서의 근거 상태를 집계 중입니다.</p>}</article></section>;
}

function MarketContext({payload}: {payload:Payload}) {
  const sectors=payload.sector_prices, flows=payload.investor_flows, calendar=payload.economic_calendar, benchmark=payload.benchmark_results;
  if (!sectors && !flows && !calendar && !benchmark) return null;
  return <section><div className="section-heading"><span>MARKET DATA</span><h2>실제 가격·수급·경제 일정</h2></div>
    {sectors && <><h3>업종 대표 ETF 등락률</h3><p className="muted">{sectors.basis} · {sectors.rows.length}/{sectors.requested}개 확인</p><div className="table-wrap"><table><thead><tr><th>ETF</th><th>등락률</th><th>기준시각</th></tr></thead><tbody>{sectors.rows.map(x=><tr key={x.ticker}><td>{x.name} ({x.ticker})</td><td>{x.change_pct.toFixed(2)}%</td><td>{x.status} · {time(x.at)}</td></tr>)}</tbody></table></div></>}
    {sectors?.industry_indexes && <details><summary>실제 국내 업종지수</summary><p>{sectors.industry_indexes.basis}</p><div className="table-wrap"><table><thead><tr><th>업종</th><th>등락률</th><th>수집시각</th></tr></thead><tbody>{sectors.industry_indexes.rows.map(x=><tr key={x.ticker}><td>{x.name}</td><td>{x.change_pct.toFixed(2)}%</td><td>{time(x.at)}</td></tr>)}</tbody></table></div></details>}{flows && <><h3>투자자별 순매수 수량</h3><p className="muted">{flows.basis}</p>{flows.rows.length>0 && <div className="table-wrap"><table><thead><tr><th>시장·거래일</th><th>외국인</th><th>기관</th><th>개인</th></tr></thead><tbody>{flows.rows.map(x=><tr key={x.market}><td>{x.market} · {x.date}</td><td>{x.foreign.toLocaleString('ko-KR')}</td><td>{x.institution.toLocaleString('ko-KR')}</td><td>{x.individual.toLocaleString('ko-KR')}</td></tr>)}</tbody></table></div>}</>}
    {calendar && <><h3>향후 주요 경제지표 발표</h3><p className="muted">{calendar.basis}</p>{calendar.rows.length ? <ul>{calendar.rows.map(x=><li key={x.title+x.at}><a href={safeUrl(x.url)}>{x.title}</a> · {x.precision==='date'?x.at+' ET (시간 미제공)':time(x.at)}</li>)}</ul> : <p>확인된 일정 없음</p>}</>}
    {benchmark && <details><summary>발행 후 방향성 검증</summary><p>{benchmark.basis}</p>{Object.entries(benchmark.horizons).map(([h,x])=><p key={h}>{h==='close'?'당일 종가':h+'분 후'} · 검증 {x.evaluated}건 · 대기 {x.pending}건 · 실제 관측 누락 {x.missing}건 · 적중률 {x.hit_rate==null?'산출 대기':x.hit_rate+'%'} · 중립 기준 {x.neutral_rate==null?'산출 대기':x.neutral_rate+'%'}</p>)}</details>}
    </section>;
}

function MarketTrend({ points }: { points?: Payload['market_trend'] }) {
  if (!points || points.length < 2) return null;
  const values = points.map(point => Number(String(point.kospi ?? 'NaN').replace(/,/g, ''))).filter(Number.isFinite);
  if (values.length < 2) return null;
  const lo = Math.min(...values), hi = Math.max(...values), span = Math.max(0.1, hi - lo);
  const path = points.map((point, index) => {
    const value = Number(String(point.kospi || '').replace(/,/g, ''));
    if (!Number.isFinite(value)) return '';
    const x = 12 + index * (296 / Math.max(1, points.length - 1));
    const y = 110 - ((value - lo) / span) * 90;
    return `${index ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`;
  }).filter(Boolean).join(' ');
  return <section><div className="section-heading"><span>RECENT OBSERVATIONS</span><h2>최근 관측 흐름</h2></div><div className="mini-trend"><div><h3>KOSPI 관측 추이</h3><svg viewBox="0 0 320 122" role="img" aria-label="최근 KOSPI 관측값 추이"><path d={path} className="chart-line kospi"/></svg><div>{points.map(point => <small key={point.at}>{trendTime(point.at)}</small>)}</div></div><p>보고서가 수집한 시점의 값입니다. 장중 가격 예측이나 연속 시세 차트가 아닙니다.</p></div></section>;
}

function trendTime(value: string) {
  const normalized = /^\d{4}-\d{2}-\d{2} \d{2}:/.test(value) ? value.replace(' ', 'T') + '+09:00' : value;
  const dt = new Date(normalized);
  if (Number.isNaN(dt.getTime())) return '시각 미제공';
  return new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).format(dt).replace(/\.\s*/g, '/').replace(/\/$/, '');
}

function EventGroup({ label, items, collected }: { label: string; items: Event[]; collected?: number }) {
  const first = items.slice(0, 2), rest = items.slice(2);
  return <div className="event-group"><div className="event-group-title"><h3>{label}</h3><span>수집 {collected ?? items.length}건 · 대표 {first.length}건 표시</span></div><Events items={first}/>{rest.length > 0 && <details className="event-more"><summary>{label} {rest.length}건 더보기</summary><Events items={rest}/></details>}</div>;
}

function Text({ value }: { value: string }) { return <>{value.split(/(\*\*.*?\*\*)/g).map((part, index) => part.startsWith('**') ? <strong key={index}>{part.slice(2, -2)}</strong> : part)}</>; }

function legacyDailyOverview(row: Briefing) {
  if (row.kind !== 'daily') return undefined;
  const markets = row.payload.indexes || {};
  const morning = /아침|장전/.test(row.payload.edition_title || '');
  const us = ['sp500', 'dow', 'nasdaq'].map(key => markets[key]?.change || '');
  const down = us.filter(change => /[▼-]\s*\d/.test(change)).length;
  if (morning) return {
    label: '개장 전 점검',
    interpretation: down >= 2 ? '미국 주요 지수의 약세 마감이 국내 개장 초반에도 이어지는지 확인할 구간입니다.' : '미국 지수 방향을 참고하되, 국내 개장 직후의 실제 움직임을 확인할 구간입니다.',
    watchpoint: '개장 뒤 KOSPI·KOSDAQ이 전일 종가에서 어느 방향으로 움직이는지와 USD/KRW 흐름을 함께 보세요.',
    korea_session_label: '전일 종가 · 개장 전',
    data_note: '이 보고서의 국내 지수는 장전 기준 전일 종가일 수 있습니다.',
  };
  return undefined;
}

function ReaderSummary({ row }: { row: Briefing }) {
  const payload = row.payload;
  const daily = payload.daily_overview || legacyDailyOverview(row);
  const outlook = daily?.label || payload.sentiment?.label || payload.next_week_outlook?.bias || '근거를 확인하며 관망';
  const interpretation = daily?.interpretation || payload.sentiment?.interpretation || '시장 신호와 주요 이벤트를 함께 반영한 관점입니다.';
  const basis = daily?.data_note || (payload.collection_cutoff ? `수집 마감 ${time(payload.collection_cutoff)}` : '지표별 기준시각을 함께 확인하세요.');
  return <section className="reader-summary" aria-label="한눈에 보는 브리핑"><div className="reader-summary-heading"><span className="eyebrow">START HERE</span><h2>한눈에 보는 {labels[row.kind]}</h2><p>숫자와 전문 용어보다, 지금 시장이 어떤 상황인지부터 읽어보세요.</p></div><div className="quick-grid"><article><span>지금 분위기</span><strong>{outlook}</strong><p>{interpretation}</p></article><article><span>시장 온도 · 보조 지표</span><strong>{payload.sentiment ? `${payload.sentiment.score} / 100` : '지표와 근거 함께 확인'}</strong><p>가격 전망이나 매수·매도 점수가 아닙니다.</p></article><article><span>데이터 기준</span><strong>{daily?.korea_session_label || '관측시각 확인'}</strong><p>{basis}</p></article></div></section>;
}

function DailySections({ payload }: { payload: Payload }) {
  const research = payload.research;
  return <><section><div className="section-heading"><span>02 / SECTOR FOCUS</span><h2>주목 업종</h2></div><p className="muted">뉴스·이벤트 기준 관찰입니다. 업종 수익률 순위는 아닙니다.</p><div className="sector-grid">{research?.sectors?.length ? research.sectors.map(sector => <article key={sector.name}><span className="tag">{sector.stance}</span><h3>{sector.name}</h3><Events items={sector.evidence.slice(0, 1)}/></article>) : <p>업종별 근거를 확보 중입니다.</p>}</div></section><section><div className="section-heading"><span>03 / STOCK WATCH</span><h2>관심 종목</h2></div>{research?.screening && <p className="muted">후보 {research.screening.universe} · 긍정 근거 {research.screening.evidence} · 가격 조회 {research.screening.quote_requested} · 조건 통과 {research.screening.qualified} · 최종 {research.stocks.length}</p>}<p className="muted">{research?.method || '자료가 충분한 종목만 선별합니다.'}</p>{research?.stocks?.length ? research.stocks.map(stock => <article className="stock" key={stock.ticker}><div className="stock-header"><div><span className="eyebrow">{stock.sector} · {stock.status}</span><h3>{stock.name} <small>{stock.ticker}</small></h3></div><div><strong>{stock.quote.price.toLocaleString('ko-KR')}원</strong><small>{time(stock.quote.as_of)}</small></div></div><p><b>선정 근거</b> {stock.reason}</p>{stock.catalyst && <p><b>확인할 계기</b> {stock.catalyst}</p>}<p><b>주요 위험</b> {stock.risk}</p><p><b>재검토 조건</b> {stock.invalidation}</p><details><summary>원문 근거 확인</summary><Events items={stock.evidence}/></details></article>) : <div className="quiet-box">{research?.empty_reason || '선정 기준을 충족하는 자료가 없습니다.'}</div>}</section></>;
}

type TimelinePoint = NonNullable<Payload['weekly_timeline']>[number];

function asNumber(value?: string | number) {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  if (!value) return null;
  const parsed = Number(String(value).replace(/[^0-9.-]/g, ''));
  return Number.isFinite(parsed) ? parsed : null;
}

function timelineFromSamples(samples: NonNullable<Payload['source_samples']>): TimelinePoint[] {
  const days = new Map<string, { day: string; sentiment: number; kospi: number | null; kosdaq: number | null }>();
  for (const sample of samples) {
    const sourceTime = sample.timestamp || sample.generated_at;
    if (!sourceTime) continue;
    const date = new Date(sourceTime);
    if (Number.isNaN(date.getTime())) continue;
    const day = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', month: '2-digit', day: '2-digit' }).format(date);
    const sentiment = sample.sentiment?.score;
    if (!Number.isFinite(sentiment)) continue;
    days.set(day, { day, sentiment: sentiment as number, kospi: asNumber(sample.market_signals?.kospi?.price), kosdaq: asNumber(sample.market_signals?.kosdaq?.price) });
  }
  const points = [...days.values()];
  const firstKospi = points.find(point => point.kospi != null)?.kospi;
  const firstKosdaq = points.find(point => point.kosdaq != null)?.kosdaq;
  return points.map(point => ({ day: point.day, sentiment: point.sentiment, kospi_return: point.kospi != null && firstKospi ? (point.kospi / firstKospi - 1) * 100 : null, kosdaq_return: point.kosdaq != null && firstKosdaq ? (point.kosdaq / firstKosdaq - 1) * 100 : null }));
}

function linePath(points: TimelinePoint[], value: (point: TimelinePoint) => number | null | undefined, min: number, max: number) {
  const width = 520, height = 180, pad = 18;
  return points.map((point, index) => {
    const raw = value(point);
    if (raw == null || !Number.isFinite(raw)) return '';
    const x = pad + (points.length < 2 ? width / 2 : index * ((width - pad * 2) / (points.length - 1)));
    const y = height - pad - ((raw - min) / Math.max(1, max - min)) * (height - pad * 2);
    return `${index && value(points[index-1]) != null ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`;
  }).filter(Boolean).join(' ');
}

function WeeklyChart({ timeline, closeBasis }: { timeline: TimelinePoint[]; closeBasis?: boolean }) {
  const returns = timeline.flatMap(point => [point.kospi_return, point.kosdaq_return]).filter((value): value is number => typeof value === 'number');
  const temperatures = timeline.map(point => point.sentiment).filter((value): value is number => typeof value === 'number' && Number.isFinite(value));
  if (timeline.length < 2 || !returns.length || !temperatures.length) return <div className="quiet-box">그래프로 보여줄 주간 관측값을 축적 중입니다.</div>;
  const returnMin = Math.min(-0.5, ...returns), returnMax = Math.max(0.5, ...returns);
  const tempMin = Math.min(40, ...temperatures), tempMax = Math.max(60, ...temperatures);
  return <div className="weekly-charts"><article><div className="chart-title"><div><span className="eyebrow">MARKET RETURN</span><h3>KOSPI·KOSDAQ 주간 변화</h3></div><p><i className="chart-key kospi"/>KOSPI <i className="chart-key kosdaq"/>KOSDAQ</p></div><svg viewBox="0 0 520 180" role="img" aria-label="KOSPI와 KOSDAQ의 주간 누적 등락률"><line x1="18" x2="502" y1="90" y2="90" className="chart-zero"/><path d={linePath(timeline, point => point.kospi_return, returnMin, returnMax)} className="chart-line kospi"/><path d={linePath(timeline, point => point.kosdaq_return, returnMin, returnMax)} className="chart-line kosdaq"/></svg><div className="chart-axis">{timeline.map(point => <span key={point.day}>{point.day}</span>)}</div><p className="muted">{closeBasis ? "직전 주 마지막 거래일 종가 대비 누적 변화입니다. 검증 불가한 날짜는 제외합니다." : "첫 관측 시점을 0%로 둔 누적 변화입니다."}</p></article><article><div className="chart-title"><div><span className="eyebrow">MARKET TEMPERATURE</span><h3>시장 분위기 변화</h3></div><p>0~100점 보조 지표</p></div><svg viewBox="0 0 520 180" role="img" aria-label="주간 시장 온도 추이"><path d={linePath(timeline, point => point.sentiment, tempMin, tempMax)} className="chart-line temperature"/></svg><div className="chart-axis">{timeline.map(point => <span key={point.day}>{point.day}</span>)}</div><p className="muted">점수가 오르면 긍정 재료가 늘었음을, 내리면 경계 재료가 늘었음을 뜻합니다.</p></article></div>;
}

function WeeklySections({ payload }: { payload: Payload }) {
  const timeline = payload.weekly_timeline?.length ? payload.weekly_timeline : timelineFromSamples(payload.source_samples || []);
  const takeaway = payload.weekly_takeaway || payload.summary?.weekly_takeaway || '이번 주 자료를 바탕으로 시장 변화를 정리하고 있습니다.';
  const highlights = payload.weekly_highlights || [...(payload.opportunity_events || []), ...(payload.risk_events || [])].sort((a, b) => Math.abs(b.impact_score || 0) - Math.abs(a.impact_score || 0)).slice(0, 5);
  return <><section className="weekly-conclusion"><span className="eyebrow">WEEK IN REVIEW</span><h2>이번 주 결론</h2><p>{takeaway}</p></section><section><div className="section-heading"><span>WEEKLY MOVEMENT</span><h2>그래프로 보는 한 주</h2></div><WeeklyChart timeline={timeline} closeBasis={!!payload.weekly_basis}/></section><section><div className="section-heading"><span>KEY ISSUES</span><h2>이번 주 주요 이슈</h2></div><p className="muted">시장에 영향을 줄 수 있었던 뉴스·공시를 영향도와 시점 기준으로 정리했습니다.</p><Events items={highlights}/></section><section><div className="section-heading"><span>MARKET RECAP</span><h2>주간 수치 정리</h2></div><div className="table-wrap"><table><thead><tr><th>지표</th><th>{payload.weekly_basis?"직전 주 종가":"첫 관측"}</th><th>{payload.weekly_basis?"이번 주 종가":"마지막 관측"}</th><th>변화</th></tr></thead><tbody>{payload.market_performance?.map(item => <tr key={item.label}><td>{item.label}</td><td>{item.start}{item.start_date && <small> · {item.start_date}</small>}</td><td>{item.end}{item.end_date && <small> · {item.end_date}</small>}</td><td>{item.change_text}</td></tr>)}</tbody></table></div></section><section><div className="section-heading"><span>NEXT WEEK SCENARIOS</span><h2>다음 주, 이렇게 보면 됩니다</h2></div><div className="scenario"><h3>기본 관점</h3><p>{payload.next_week_outlook?.bias || '자료 축적 중'}</p><h3>좋아질 조건</h3>{payload.next_week_outlook?.upside_conditions?.map((item, index) => <p key={index}>{item}</p>)}<h3>나빠질 조건</h3>{payload.next_week_outlook?.downside_conditions?.map((item, index) => <p key={index}>{item}</p>)}<p className="muted">참고 범위 {payload.next_week_outlook?.expected_range} · 표본 신뢰도 {payload.next_week_outlook?.confidence}</p></div></section></>;
}

export function Report({ row, previous, peer, comparisonError, historical = false }: { row: Briefing; previous?: Briefing; peer?: Briefing; comparisonError?: boolean; historical?: boolean }) {
  const payload = row.payload, markets = payload.market_signals || payload.indexes || {};
  const names: Record<string, string> = { kospi: 'KOSPI', kosdaq: 'KOSDAQ', sp500: 'S&P 500', nasdaq: 'NASDAQ', dow: 'DOW', ewy: 'EWY', usdkrw: 'USD / KRW', vix: 'VIX', us10y: '미국 10년물', wti: 'WTI' };
  const points = payload.key_points || payload.summary_items || payload.next_week_outlook?.rationale || [];
  const age = Date.now() - new Date(row.generated_at).getTime();
  const old = !historical && row.kind !== 'live' && age > (row.kind === 'daily' ? 14 : 192) * 3600000;
  const schedule = !historical && row.kind==='live' ? liveStatus(Date.now(),row.observation_end,payload.economic_calendar?.live_schedule) : null;
  return <><section className="hero report-header"><div><span className="eyebrow">{labels[row.kind]} · {payload.edition_title || 'MARKET PERSPECTIVE'}</span><h1>{row.title}</h1><p className="meta">발행 {time(row.generated_at)}{historical && ' · 과거 보고서'}</p>{row.observation_end && <p className="meta">관측 종료 {time(row.observation_end)}</p>}{schedule && <p className={schedule.warning?"notice":"meta"}>{schedule.message}</p>}{old && <p className="notice">최신성 주의: 최근 발행 후 시간이 경과했습니다. 최신 시황으로 해석하지 마세요. 휴장·예약 미실행 여부는 확인되지 않았습니다.</p>}</div></section><nav className="report-nav" aria-label="보고서 바로가기"><a href="#report-summary">핵심 요약</a><a href="#report-market">시장 변화</a><a href="#report-evidence">뉴스·분석 근거</a><a href="#report-next">다음 확인</a></nav><div id="report-summary"><ReaderSummary row={row}/></div><EvidenceNotice payload={payload}/><div id="report-market"/>{Object.keys(markets).length > 0 && <section className="market-strip" aria-label="주요 시장 지표">{Object.entries(markets).map(([key, market]) => <div key={key}><span>{names[key] || key}</span><strong>{market.price}</strong><em className={/[▲+]/.test(market.change) ? 'up' : /[▼−-]/.test(market.change) ? 'down' : ''}>{market.change}</em><small>{market.market_status} · {market.as_of || '기준시각 미제공'}{quoteDelay(key,market.source_timestamp,row.observation_end) && <><br/>{quoteDelay(key,market.source_timestamp,row.observation_end)}</>}</small></div>)}</section>}{row.kind !== 'weekly' && <MarketPulse payload={payload}/>}<div className="reading-layout"><div className="main-column"><div id="report-evidence"/>{row.kind !== 'weekly' && <><MarketTrend points={payload.market_trend}/><MarketContext payload={payload}/></>}{row.kind === 'daily' && <DailySession payload={payload}/>}<details className="story-details"><summary>시장 판단의 상세 설명</summary><section><div className="section-heading"><span>MARKET STORY</span><h2>왜 이렇게 판단했나요?</h2></div><div className="analysis">{points.length ? points.map((point, index) => /^\[.*\]$/.test(point) ? <h3 key={index}>{point.slice(1, -1)}</h3> : <p key={index}><Text value={point}/></p>) : <p>분석에 필요한 데이터가 축적 중입니다.</p>}</div></section></details> {row.kind === 'daily' && <DailySections payload={payload}/>} {row.kind === 'weekly' ? <WeeklySections payload={payload}/> : <section><div className="section-heading"><span>MARKET DRIVERS</span><h2>뉴스와 공시, 따로 확인하세요</h2></div><p className="muted">뉴스는 최대 8건, 공시는 최대 5건의 핵심 근거를 보관하고, 먼저 중요한 2건씩 보여드립니다.</p><div className="event-groups"><EventGroup label="뉴스" items={payload.news_items || payload.events?.news || []} collected={payload.events?.news_count}/><EventGroup label="공시 (DART)" items={payload.events?.dart || []} collected={payload.events?.dart_count}/></div></section>}<details className="analyst-details"><summary>분석 근거·전회 변화·데이터 기준 자세히 보기</summary><Research row={row} previous={previous} peer={peer} comparisonError={comparisonError}/></details></div><aside className="sidebar"><section id="report-next"><span className="eyebrow">CHECK NEXT</span><h2>다음 확인 사항</h2><p><Text value={payload.watchpoint || payload.summary?.top_watchpoint || '후속 뉴스와 시장 지표의 변화가 현재 판단을 뒷받침하는지 확인하세요.'}/></p></section><section><span className="eyebrow">HOW TO READ</span><h3>이 리포트 읽는 법</h3><p>먼저 한눈에 보는 요약을 읽고, 필요한 경우 뉴스·공시와 상세 지표를 확인하세요.</p>{payload.collection_cutoff && <p>수집 마감<br/>{time(payload.collection_cutoff)}</p>}<details><summary>데이터 안내</summary><p>발행시각과 시장 지표의 기준시각은 다를 수 있습니다. AI 분석 및 규칙 기반 계산 결과는 투자 판단을 대신하지 않습니다.</p><p>{payload.reliability?.guidance}</p></details></section><Link href="/archive">이전 보고서 찾아보기 →</Link></aside></div></>;
}
