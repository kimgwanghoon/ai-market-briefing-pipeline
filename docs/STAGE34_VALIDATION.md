# 2026-11-23 개선 3·4단계

## 뉴스 및 공시

- 시장 전체 관련성, 최신성, 원문 확보, 공식 발표, 이벤트 중요도를 구분해 점수화. 기업 홍보성 기사 제외. 카테고리와 언론사 집중을 완화. 후보 최대 16개에서 본문 확보 후 8개를 선정. 신규/재등장 구분, 반복 이슈는 다시 점수화하지 않음. 같은 사건의 다른 출처를 재시도할 때 해당 기사의 제목·URL·시각·본문을 함께 사용. 성공한 본문을 URL 단위로 최근 3일간 재사용.
- Fed 통화정책 RSS, SEC 보도자료, NVIDIA/AMD 공식 IR RSS 추가. SEC 기업공시 API(대상 NVDA, MSFT, AAPL, AMD, AAOI, AXTI)는 SEC 공정 이용정책에 맞춰 실제 연락 이메일이 포함된 `SEC_USER_AGENT` GitHub repository variable이 있을 때 활성화. 수집 실패/미설정은 다른 출처를 중단하지 않음.
- DART 목록 최대 12페이지(기존 3), 수집 범위 전체에서 중요 공시 선별. OpenDART 원본 ZIP XML을 크기 제한 및 안전한 XML 파서로 읽고, 기존 공개 뷰어를 보조 경로로 사용. 대체 경로도 실패하면 제목만 표시. 다른 날짜 동일 유형 공시는 새 사건으로 처리. 시장 온도에는 실제 본문 확보한 신규 사건만 반영.
- 공식 API: https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019003 ; https://www.sec.gov/search-filings/edgar-application-programming-interfaces ; https://www.federalreserve.gov/feeds/feeds.htm ; https://investor.nvidia.com/investor-resources/rss/default.aspx ; https://ir.amd.com/sitemap

## 분석

시장 지표의 수치와 상태는 코드에서 직접 렌더링. AI는 확인된 본문 중 핵심 사건과 허용된 영향 경로를 선택; ID와 경로 일치 여부 검증 및 한 차례 재시도. 원문과 조건부 해석은 분리. 개별 뉴스에서는 선택 인용문을 사실로 표시하고 검증 실패 시 출처 요약으로 대체. 모델명·실패 유형·토큰 사용량 저장. 기존 모델 기본값 유지, `OPENAI_TEXT_MODEL` repository variable로 후보 비교 가능. 별도 모델 호출 비용을 발생시키지 않았으므로 상위 모델의 실제 품질·비용 우위 결론은 유보.

## 과거 자료 재평가

Supabase 최신 40개 장중/데일리 보고서(11/17~11/23), 기존 표시 기사 320개를 동일 후보군으로 재정렬. 새로운 기사 수집이나 AI 생성은 실행하지 않음.

| 관측 | 기존 | 변경 |
|---|---:|---:|
| 첫 기사 시장 핵심 키워드 포함 (기존 priority=3) | 5/40 | 35/40 |
| 첫 기사 본문 확보 | 32/40 | 33/40 |
| 표시 기사 수 | 320 | 320 |

위 지표는 선별 순서의 개선만 측정하고 기사 내용의 진실성이나 향후 예측 성능을 증명하지 않는다. 본문 확보율, 새 출처 성공률, AI 검증 실패율·토큰 비용은 이후 예약 발행 데이터로 확인해야 한다.
