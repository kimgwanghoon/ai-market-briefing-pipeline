export type Kind = 'live' | 'daily' | 'weekly';
export const labels: Record<Kind, string> = { live: '장중 브리핑', daily: '데일리 리서치', weekly: '주간 전략' };
export type Event = { title: string; image_url?: string; url?: string; link?: string; source?: string; press?: string; published_at?: string; time?: string; why_it_matters?: string; corp_name?: string; impact_score?: number; importance?: number; event_freshness?: 'new'|'carry'; first_seen_at?:string; related_sources?:{title?:string;url?:string;source?:string}[]; official_source?: boolean; body_reused?: boolean; scope?: string; content_status?: string; research_insight?: {impact: string; fact: string; interpretation: string; watchpoint: string; basis: string} };
export type Market = { price: string; change: string; as_of?: string; market_status?: string; source?: string; source_timestamp?: string; collected_at?: string; price_basis?: string; source_warning?:string; received_source_timestamp?:string };
export type DailyIssue = {id: string; title: string; url: string; image_url?: string; source: string; published_at: string; region: string; content_status: string; fact: string; korea_impact: string; next_check: string; invalidation: string; analysis_mode: string; analysis_note: string; observations: (Market & {ticker: string})[]};
type Stock = { catalyst?: string; name: string; ticker: string; sector: string; status: string; reason: string; risk: string; invalidation: string; basis: string; quote: { price: number; as_of: string }; evidence: Event[] };
export type Payload = {
  generation?: {mode: string; reason: string; model?:string; fact_count?:number; errors?:string[]; usage?:{total_tokens?:number}};
  cross_source_checks?: Record<string, {status: string; reason: string; deviation_pct?: number; secondary_at?: string}>;
  daily_session?: {session: string; title: string; facts: string[]; upside: string; downside: string; limits: string; review: string[]; morning_report_id?: string; issues?: DailyIssue[]; coverage?: {selected:number;us:number;analyzed:number}};
  evidence_assessment?: {status: string; guidance: string; total: number; verified: number};
  weekly_basis?: string;
  sector_prices?: {rows:{ticker:string;name:string;price:string;change_pct:number;at:string;status:string;source:string}[];requested:number;basis:string;industry_indexes?:{status:string;basis:string;rows:{ticker:string;name:string;price:string;change_pct:number;at:string;status:string;source:string}[]}};
  investor_flows?: {status:string;basis:string;rows:{market:string;date:string;foreign:number;individual:number;institution:number}[]};
  economic_calendar?: {status:string;basis:string;live_schedule?:import("./freshness").LiveSchedule;rows:{title:string;at:string;precision:string;source:string;url:string}[]};
  benchmark_results?: {basis:string;horizons:Record<string,{evaluated:number;missing:number;pending:number;hit_rate:number|null;neutral_rate:number|null}>};
  headline?: string; summary_items?: string[]; key_points?: string[]; watchpoint?: string;
  daily_overview?: { label: string; interpretation: string; watchpoint: string; korea_session_label: string; data_note: string };
  window_start?: string; collection_cutoff?: string; edition_title?: string; cover_image?: string;
  indexes?: Record<string, Market>; market_signals?: Record<string, Market>;
  news_items?: Event[]; events?: { news?: Event[]; dart?: Event[]; news_count?: number; dart_count?: number; dart_collection?:{status:string; selected?:number; body_count?:number; original_attempts?:number; original_api_results?:Record<string,number>; viewer_results?:Record<string,number>; total_pages?:number; pages_read?:number}; collection?:{candidate_count:number;distinct_events:number;selected:number;body_count:number;official_count?:number;new_count?:number;carry_count?:number;reused_body_count?:number;sources?:{section:string;status:string;accepted:number;error?:string;company_errors?:Record<string,string>}[]} };
  sentiment?: { score: number; label: string; interpretation?: string; data_completeness?: number; normalized_components?: Record<string,number>; weights?: Record<string,number>; score_breakdown?: Record<string,number>; model_version?: string };
  market_participation?: { up: number; down: number; flat: number; state: string; basis: string; limitation: string };
  market_trend?: { at: string; kospi?: string | number; kosdaq?: string | number; temperature?: number }[];
  evidence_quality?: { article_verified?: number; filing_verified?: number; listing_summary?: number; title_only?: number };
  comparison?: { delta?: number }; reliability?: { mode?: string; horizons?: Record<string, {samples: number; momentum: {hit_rate: number | null}; neutral: {hit_rate: number | null}; legacy: {samples: number; hit_rate: number | null}}>; status?: string; guidance?: string; evaluated?: number; hit_rate?: string; false_alarm_rate?: string; basis?: string };
  market_snapshot?: {id: string; schema: string; cross_source_validation: string};
  risk_events?: Event[]; opportunity_events?: Event[];
  research?: { screening?: {universe:number; evidence:number; quote_requested:number; qualified:number}; method: string; empty_reason: string; sectors: { name: string; stance: string; basis: string; evidence: Event[] }[]; stocks: Stock[] };
  summary?: { count: number; trading_days: number; top_watchpoint?: string; score_avg?: number; weekly_takeaway?: string };
  daily_points?: { day: string; score_avg: number; count: number }[];
  market_performance?: { label: string; start: string; end: string; change_text: string; start_date?:string;end_date?:string;source?:string }[];
  weekly_timeline?: { day: string; sentiment: number | null; kospi_return?: number | null; kosdaq_return?: number | null }[];
  weekly_highlights?: Event[];
  weekly_takeaway?: string;
  source_samples?: { timestamp?: string; generated_at?: string; sentiment?: { score?: number }; market_signals?: { kospi?: { price?: string | number }; kosdaq?: { price?: string | number } } }[];
  next_week_outlook?: { bias: string; expected_range: string; confidence: string; rationale: string[]; upside_conditions: string[]; downside_conditions: string[] };
};
export type Briefing = { id: string; kind: Kind; title: string; generated_at: string; observation_end?: string; payload: Payload };
export type Query = { kind?: string; date?: string; q?: string; page?: string; id?: string; before?: string };
export type Result = { rows: Briefing[]; state: 'ready' | 'unconfigured' | 'error'; hasMore: boolean };

export function time(value?: string) {
  if (!value) return '기준시각 미제공';
  const normalized = /^\d{4}-\d{2}-\d{2} \d{2}:/.test(value) ? value.replace(' ', 'T') + '+09:00' : value;
  const dt = new Date(normalized);
  if (Number.isNaN(dt.getTime())) return value;
  return new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).format(dt) + ' KST';
}
export function dateValue(value?: string) {
  if (!value) return '';
  const normalized = /^\d{4}-\d{2}-\d{2} \d{2}:/.test(value) ? value.replace(' ', 'T') + '+09:00' : value;
  const dt = new Date(normalized);
  if (Number.isNaN(dt.getTime())) return /^\d{4}-\d{2}-\d{2}/.test(value) ? value.slice(0, 10) : '';
  const parts = new Intl.DateTimeFormat('en-US', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(dt);
  const get = (type: string) => parts.find(part => part.type === type)?.value || '';
  return `${get('year')}-${get('month')}-${get('day')}`;
}
export function safeUrl(value?: string) { return value && /^https?:\/\//i.test(value) ? value : undefined; }

export async function getBriefings(query: Query = {}, size = 12, compact = false): Promise<Result> {
  if (query.id && !/^[\da-f]{8}-[\da-f]{4}-[\da-f]{4}-[\da-f]{4}-[\da-f]{12}$/i.test(query.id))
    return { rows: [], state: 'ready', hasMore: false };
  const url = process.env.SUPABASE_URL, key = process.env.SUPABASE_PUBLISHABLE_KEY;
  if (!url || !key) return { rows: [], state: 'unconfigured', hasMore: false };
  // A server route must still use a least-privilege public key, never a batch key.
  if (key.startsWith('sb_secret_')) return { rows: [], state: 'error', hasMore: false };
  try {
    if (key.startsWith('ey')) {
      const claims = JSON.parse(Buffer.from(key.split('.')[1], 'base64url').toString());
      if (claims.role !== 'anon') throw new Error('Expected anon key');
    }
    const params = new URLSearchParams({ select: compact ? 'id,kind,title,generated_at,observation_end,headline:payload->>headline,key_points:payload->key_points,summary_items:payload->summary_items,watchpoint:payload->>watchpoint' : 'id,kind,title,generated_at,observation_end,payload',
      published: 'eq.true', order: 'generated_at.desc', limit: String(size + 1) });
    if (query.kind && query.kind in labels) params.set('kind', `eq.${query.kind}`);
    if (query.before && Number.isFinite(Date.parse(query.before))) params.append('generated_at', `lt.${new Date(query.before).toISOString()}`);
    if (query.id && /^[\da-f-]{36}$/i.test(query.id)) params.set('id', `eq.${query.id}`);
    if (query.date && /^\d{4}-\d{2}-\d{2}$/.test(query.date)) {
      const start = new Date(query.date + 'T00:00:00+09:00');
      params.append('generated_at', `gte.${start.toISOString()}`);
      params.append('generated_at', `lt.${new Date(start.getTime() + 86400000).toISOString()}`);
    }
    if (query.q) params.set('search_text', `ilike.*${query.q.replace(/[%_*]/g, '').slice(0, 80)}*`);
    const page = Math.max(0, Math.min(10000, Number(query.page) || 0));
    params.set('offset', String(Math.floor(page) * size));
    const headers: Record<string, string> = { apikey: key };
    if (!key.startsWith('sb_publishable_')) headers.Authorization = `Bearer ${key}`;
    const response = await fetch(`${url.replace(/\/$/, '')}/rest/v1/published_briefings?${params}`, {
      headers, cache: 'no-store', signal: AbortSignal.timeout(10000),
    });
    if (!response.ok) throw new Error('Read failed');
    const rows: (Briefing & Payload)[] = await response.json();
    if (!Array.isArray(rows)) throw new Error('Invalid response');
    return { rows: rows.slice(0, size).map(row => ({...row,payload: row.payload || {headline:row.headline,key_points:row.key_points,summary_items:row.summary_items,watchpoint:row.watchpoint}})), state: 'ready', hasMore: rows.length > size };
  } catch { return { rows: [], state: 'error', hasMore: false }; }
}
