# AI Market Briefing Pipeline

운영 화면: https://ai-market-research-desk.vercel.app

## 운영 구조

- Python 수집·분석 → Supabase 원본 보관 → 공개 전용 published_briefings → Next.js / Vercel
- GitHub Actions 기본 STORAGE_BACKEND는 supabase입니다. json은 기존 Pages 호환 경로입니다.
- AI 이미지 생성·표시는 폐기했습니다. 과거 Storage 파일은 삭제하지 않습니다.
- AI_API_KEY는 텍스트 분석에만 사용합니다. 이미지 모델·이미지 활성화 설정은 필요 없습니다.

## 데일리 편집

- 아침 08:00 KST: 미국장 결과, 확인된 뉴스, 국내장 상방·하방 확인 조건.
- 저녁 18:00 KST: 국내장 결과, 동일 날짜 아침 관점과 실제 관측 비교, 미국장 확인 조건.
- 개별주 시간외·선물·공식 경제일정·컨센서스는 미수집입니다. 없는 값은 생성하지 않습니다.
- 뉴스는 최대 5건, 원문 확보/목록 요약/제목만 구분. 본문 확보는 독립 사실 검증과 다릅니다.
- 시장 온도는 보조 지표이며 상승 확률·수익률이 아닙니다.

## 외부 스케줄 (QStash, Asia/Seoul)

데일리: `0 8,18 * * MON-FRI`
POST `https://api.github.com/repos/kimgwanghoon/ai-market-briefing-pipeline/actions/workflows/main.yml/dispatches`
Body: `{"ref":"master"}`

장중: `30 9,11,13,15 * * MON-FRI` (09:30·11:30·13:30·15:30 KST)
Body: `{"ref":"master","inputs":{"align_to_target":"true","target_minute":"30"}}`

장중 URL: `https://api.github.com/repos/kimgwanghoon/ai-market-briefing-pipeline/actions/workflows/intraday.yml/dispatches`
Authorization은 `Bearer <PAT>`이며 토큰은 QStash 비밀 헤더에만 저장합니다.
주간은 토요일 09:00 KST GitHub cron을 유지합니다.

## 설정

GitHub Secrets: AI_API_KEY, DART_API_KEY, DISCORD_WEBHOOK_URL, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY.
GitHub Variables: SITE_URL (기본 운영 URL), STORAGE_BACKEND (기본 supabase).
Vercel Root Directory: apps/web. 환경변수: SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY.
브라우저·웹 조회에는 service-role 키를 사용하지 않습니다.

## 운영 감시와 복구

publication-health.yml은 QStash와 독립적으로 예약분 발행·Discord 상태를 점검합니다.
평일 데일리 08:45/18:45, 장중 10:15·12:15·14:15·16:15 KST에 확인합니다.
주간 보고서는 토요일 10:00 KST에 해당 주 발행을 확인합니다.
GitHub cron 자체 지연·중단 및 Discord 장애까지 보장하는 감시가 아니며, 거래소 휴일은 장중 예약을 제외하며 임시 거래시간 변경은 캘린더 갱신 또는 별도 예약이 필요합니다.
실패 알림은 Actions 실행 링크만 전달하며 비밀 값·API 오류 본문을 기록하지 않습니다.
미발행: QStash 전달 → Actions 로그 → pipeline_runs 상태 순서로 확인합니다.
DB GET은 일시 오류만 제한적으로 재시도합니다. 발행·알림 POST는 자동 재생성하지 않습니다.
동일 목표의 완료된 발행은 재실행해도 중복 생성하지 않습니다. 실패한 목표는 원인 해결 후 수동 재실행합니다.

## 공개 데이터 전환

1. briefing_public_projection 마이그레이션으로 화면 전용 테이블·동기화 트리거·기존 보고서 복사.
2. 프런트가 published_briefings를 조회하는 배포 확인.
3. restrict_briefing_sources 적용으로 원본 테이블의 anon/authenticated SELECT 회수.
원본 분석·과거 파일은 삭제하지 않습니다. 로또 테이블은 이 프로젝트 변경 대상이 아닙니다.

## 검증

### 데일리 뉴스 브리핑

- 국내 증권·국제경제 기사와 미국 기술주 RSS를 함께 수집합니다. 아침은 최근 24시간(월요일은 72시간), 저녁은 당일 국내장 이후 범위를 사용합니다.
- 아침은 미국 관련 최대 5건, 저녁은 최대 2건을 우선 배정합니다. 관련 기사가 있으면 기술주 이슈를 아침 3건·저녁 2건 먼저 선별하며 전체는 최대 5건입니다. 국내 지수·기업이 주제인 기사는 본문에 미국이 언급되더라도 국내로 분류합니다.
- `daily_session.issues`에 사건 요약·국내 영향·다음 확인·해석 무효화 조건·출처와 기사 시각을 보관합니다. 기존 공개 데이터 투영에 포함되므로 별도 테이블은 필요 없습니다.
- 기사에 등장한 주요 미국 종목의 최근 정규장 관측값을 최대 8종목 수집합니다. 기사 이후 반응이나 시간외 주가로 단정하지 않습니다.
- AI 이슈 요약은 원문 연속 인용과 숫자를 검증하고 1회 교정합니다. 실패한 이슈만 출처 요약으로 대체합니다. 시장 요약도 문장 단위로 검증·교정하며 전체를 폐기하지 않습니다.
- 과거 발행본은 변경하지 않습니다. 새로운 구성은 다음 발행 또는 수동 실행으로 생성됩니다.
- 제공처의 종가 기준시각만 후퇴하고 같은 날짜·출처의 가격과 등락률이 완전히 같으면 기존 관측값과 기존 수집시각을 유지하고 화면에 표시합니다. 가격 변경·장중 데이터·이전 날짜 값은 재사용하지 않으며 시각 역행 검사를 그대로 적용합니다.

```sh
python -m unittest discover -s tests -v
cd apps/web
npm ci
npm run build
npm run typecheck
npm run test:research
npm run test:db
npm run test:ui
```

DB 계약 테스트는 로컬 임시 PGlite를 사용하며 운영 DB에 테스트 데이터를 쓰지 않습니다.
화면은 데스크톱/모바일·과거 보고서·빈 데이터·조회 실패 상태를 검증합니다.

시장 온도 v3는 현재 국내 지수와 가용 뉴스·공시·업종 근거의 상태 지표입니다. 방향성은 별도 30/60/120분·마감 검증을 통해 확인하며, 모델은 아직 미채택입니다. [검증 결과](docs/STAGE12_VALIDATION.md).

3·4단계: 공식 뉴스 및 공시 원문, 중요도와 최신성 기반 선정, AI 근거 선택 검증. [검증 결과](docs/STAGE34_VALIDATION.md). 선택 설정 `SEC_USER_AGENT`에는 SEC가 요구하는 연락 이메일이 포함된 클라이언트 이름을, `OPENAI_TEXT_MODEL`에는 비교할 모델명을 GitHub repository variable로 지정합니다.

### Market context and weekly aggregation (stage 5–6)

Live and daily reports retain timestamp-validated sector representative ETF prices (not sector indices) and official BLS and Federal Reserve release/meeting schedules. Optional repository secrets `KIS_APP_KEY` and `KIS_APP_SECRET` enable the Korea Investment market-information API for actual domestic sector indexes and latest completed-session investor net purchase quantities. No order endpoints are used. Missing or stale data is omitted; the additional observations do not affect market temperature. Check API data redistribution terms before enabling the keys.

New live reports freeze a simple momentum benchmark at generation time and score it only against later actual observations at 120 minutes and the close (±5 minutes). This is a research baseline, not a forecast or investment recommendation.

Weekly reports use the last completed Monday–Friday week, compare verified Korean and US closes with the prior week's last close, and preserve source IDs and compact observation references instead of copying full reports. Missing closes remain N/A. Existing weekly reports retain their original calculation. The internal Saturday schedule is unchanged.

### 운영 점검과 공식 출처 설정

- QStash 장중 예약은 한국시간 평일 09:30·11:30·13:30·15:30만 유지합니다. 이전 15:20 예약은 중지합니다. 슬롯 외 자동 호출은 발행 작업 없이 종료되며, 정규 슬롯 미발행은 기존 감시 작업이 따로 확인합니다.
- SEC 공개 EDGAR는 API 키가 없습니다. GitHub Actions **Variables**의 `SEC_USER_AGENT`에 예: `Market Briefing 운영 연락처 <실제 업무용 이메일>`을 설정하면 기업별 submissions를 사용합니다. SEC 접수시각과 조회 실패 코드는 구분해서 저장합니다.
- OpenDART 공시 목록과 원문은 같은 Actions **Secret** `DART_API_KEY`를 사용합니다. 경제 일정은 BLS 공식 ICS와 공식 월간표, Fed는 공식 일정표를 사용하며 별도 키가 없습니다.
- KIS 실제 업종지수·수급은 별도 Actions **Secrets** `KIS_APP_KEY`, `KIS_APP_SECRET`이 필요합니다. 주간 전략은 현 GitHub Actions 예약을 유지합니다.
