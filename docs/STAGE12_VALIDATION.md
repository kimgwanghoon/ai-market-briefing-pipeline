# 2026-11-23 운영 개선 1·2단계

- QStash: Asia/Seoul `30 9,11,13,15 * * MON-FRI`; watchdog runs 45 minutes after each slot.
- KRX/XNYS exchange sessions distinguish holiday, early close and DST. The KRX notice for 2026-11-19 is explicitly overridden because the pinned calendar's schedule still showed ordinary hours. A special-session close outside the configured four slots needs an additional calendar-aware dispatch.
- Live domestic prices must be same-session, recent and time-valid. At close, the source must mark the quotation closed and its timestamp must be at or within one minute before the official close (minute precision). Retry limited times; fail the run rather than present stale values as live.
- V3 market temperature uses current domestic price changes and evidence availability. Fixed zero-centred scales and weights (65% market, 20% news, 10% filings, 5% confirmed sector) describe current conditions only. Unavailable evidence is excluded and weights renormalized. Earlier-model temperature deltas are not directly compared.

## Historical direction replay

Read-only Supabase sample: 351 historical live reports available at the time of this review (2026-09-21 through 2026-11-23). 250 passed source-time/session filters; chronological final 30% of observed trading days (13 days, 79 observations) formed the holdout. Both KOSPI and KOSDAQ are required, with matching source times. The outcome is mean index-level percentage return, neutral inside ±0.15%; horizons matched within ±5 minutes without crossing sessions. No parameter selection or refitting uses this holdout. Historical legacy predictions are scored on the same samples; they are not the new V3 indicator.

| Horizon | Pairs | Legacy stored direction | Current index-direction baseline | Neutral baseline |
|---|---:|---:|---:|---:|
| 30 min | 3 | 66.7% | 33.3% | 66.7% |
| 60 min | 62 | 21.0% | 48.4% | 16.1% |
| 120 min | 49 | 10.2% | 51.0% | 8.2% |
| Session close | 16 | 12.5% | 18.8% | 12.5% |

These scores are not comparable to the previous pooled 20–120-minute hit rate. Small samples, class imbalance and the move to two-hour sampling preclude adopting a direction predictor. Keep the forecast restricted; accumulate prospective fixed-horizon observations and compare to baselines before adoption. The V3 descriptive score is not evaluated as a forecast.
