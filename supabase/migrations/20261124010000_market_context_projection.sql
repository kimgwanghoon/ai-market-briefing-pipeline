create or replace function research_private.public_payload(value jsonb) returns jsonb
language sql immutable set search_path='' as $$
  select research_private.reader_json(coalesce(jsonb_object_agg(key,val),'{}'::jsonb))
  from jsonb_each(value) as e(key,val) where key = any(array[
    'headline','summary_items','key_points','watchpoint','daily_overview','daily_session','generation',
    'window_start','collection_cutoff','edition_title','indexes','market_signals','news_items','events',
    'sentiment','market_participation','market_trend','evidence_quality','evidence_assessment',
    'comparison','reliability','market_snapshot','cross_source_checks','risk_events','opportunity_events',
    'research','summary','daily_points','market_performance','weekly_timeline','weekly_highlights',
    'weekly_takeaway','next_week_outlook','weekly_basis','sector_prices','investor_flows','economic_calendar','benchmark_results','direction_benchmark'
  ]);
$$;
revoke all on function research_private.public_payload(jsonb) from public,anon,authenticated;
grant execute on function research_private.public_payload(jsonb) to service_role;


create index if not exists briefing_events_event_id_idx on public.briefing_events(event_id);
