# 문서 등록부

이 등록부는 [OKF](../../OKF.md)의 문서 ID·역할·상태를 관리하는 단일 목록이다. 날짜가 있는 보고서를 수정일만 보고 현재 규칙으로 승격하지 않는다. 관리 역할은 책임 분야이며 별도 에이전트 실행을 요구하지 않는다.

## 진입점과 규약

| ID | 문서 | 종류 | 상태 | 관리 역할 · 담당 주제 |
| --- | --- | --- | --- | --- |
| D-OKF | [OKF](../../OKF.md) | policy | active | 통합 · 지식 관리 규약 |
| D-HOME | [지식 홈](../README.md) | index | active | 통합 · 질문별 탐색 |
| D-GUIDE | [프로젝트·OKF HTML 안내서](../project-guide.html) | index | active | 통합 · 전체 구조·설치/화면 사용법·최근 개선·설정/로그·OKF 검색 · 2026-11-22 T06d 검토 작업본 · 12페이지 |
| D-CATALOG | [문서 등록부](catalog.md) | index | active | 통합 · 문서 역할과 상태 |
| D-CONCEPTS | [개념 지도](concepts.md) | concept | active | 통합 · 수집 범위·분석 준비·오프라인 주문·핵심 개념·보충 수집·비교·슬라이딩 연구의 구현/검증 근거 |
| D-TEMPLATE | [작성 양식](template.md) | policy | active | 통합 · 새 문서 작성 |
| D-ARCHIVE | [기록 보관 안내](../archive/README.md) | index | active | 통합 · 과거 기록 읽기 |
| D-DECISION-0001 | [OKF 도입 결정](../decisions/0001-local-okf.md) | decision | active | 통합 · 이번 구조를 선택한 이유 |
| D-DECISION-0002 | [일봉 범위·분석 준비 결정](../decisions/0002-collection-coverage-and-analysis.md) | decision | active | 데이터·통합 · API 구간 완료·거래일 증거·분석 준비 분리 이유 |
| D-README | [프로젝트 README](../../README.md) | runbook | active | 통합 · 실행·설정 안내; 날짜별 업데이트는 과거 기록 |
| D-AGENT | [agent 가이드](../../agent.md) | policy | active | 통합 · 순차 작업·명시적 요청 전 commit/push 금지 |
| D-DESIGN | [DESIGN](../../DESIGN.md) | reference | active | 대시보드 · 의도한 제품 UX |

## 현재 기능과 작업 상태

| ID | 문서 | 종류 | 상태 | 관리 역할 · 담당 주제 |
| --- | --- | --- | --- | --- |
| D-STATUS | [task 요약](../tasks/00_summary.md) | status | active | 통합 · 최근 기능별 커밋·완료/대기·날짜별 검증 범위 |
| D-ENV | [환경](../tasks/01_environment.md) | status | active | 운영 · 환경 작업 |
| D-DATA | [수집](../tasks/02_data_collection.md) | status | active | 데이터 · 일반 일봉 범위/분석 준비·snapshot 날짜 표현/원본 보존 계약·명시적 기간 보충 수집 검증 |
| D-ANALYSIS | [분석](../tasks/03_analysis.md) | status | active | 퀀트 · 지표 작업 |
| D-DASHBOARD | [대시보드](../tasks/04_dashboard.md) | status | active | 대시보드 · 현재 UI·G05a 수급·G05b 날짜·G06a 실행 안내·G06b 가독성·QA02 독립 검증과 고립 관측점·G08b 입력 범위/실제 모바일·G08c 명시 저장/이력·G06c 카드/필터·G08d 자동 반응형 차트/글자 하한; 날짜별 증거 구분 |
| D-BACKTEST | [전략·백테스트](../tasks/05_strategy_backtest.md) | status | active | 퀀트 · 구현된 전략·G08b 입력 범위·G08c 구성 설정/출처/명시 저장/호환 계약·매수 후 보유 비교·슬라이딩 혼합 연구 |
| D-TRADING | [주문·리스크](../tasks/06_trading_risk.md) | status | active | 통합·퀀트·QA · KIS 모의 주문·조회 어댑터, SQLite 원장, 읽기 전용 점검 · 실제 모의 조회 대기 |
| D-OPS | [운영](../tasks/07_operations_docs.md) | runbook | active | 운영 · 시작·재시작 사전검증·유한 준비 확인, 공개/내부 포트, 스케줄러 실패 대기·시도 상한, 설정 타입·초기화·로그·Git 관리 경계 |
| D-SESSIONS | [개선 작업 추적](../operations/improvement_sessions_2026-09-13.md) | status | active | 통합 · 역할별 단일 작업·순차 실행 |
| D-IMPROVEMENTS | [개선 작업 색인](../operations/improvements/README.md) | index | active | 통합 · 다음 작업·우선순위·역할별 상태의 진입점 |
| D-INDICATORS | [지표 가이드](../analysis/indicator_guide.md) | reference | active | 퀀트 · 지표 의미 |
| D-REPORT | [리포트 가이드](../analysis/market_report_guide.md) | reference | active | 퀀트 · 기준일·출력 필드·해석 |
| D-KIS-TOOLS | [한국투자증권 공식 도구 활용 검토](../analysis/kis_official_tools_review.md) | reference | active | 운영·통합 · 세 제공본의 역할·버전·현재 코드와의 차이·개발 계획 연결·검증 범위 |
| D-GOLDEN-STUDY | [저장 데이터의 골든크로스·추세 비교](../operations/golden_trend_study.md) | runbook | active | 퀀트·QA · 공통 준비·비용·시간 분할·매수 후 보유·재현/보고서·Q03 비중복 확인 구간의 반복 선택/회차 통계 |
| D-LEAN-COMPARE | [Lean 백테스트 비교](../operations/lean_backtest_comparison.md) | runbook | active | 퀀트·QA · 고정 엔진·오프라인 비교·수량 차이·실행/보고 완료 경계 |
| D-KIS-YAML | [KIS 전략 YAML](../operations/kis_strategy_yaml.md) | runbook | active | 퀀트 · 지원 파일 계약·오프라인 실행·입력 해시·계산 가정·인증 파일 구분 |
| D-KIS-SEARCH | [KIS 개발용 API 검색 MCP](../operations/kis_api_search_mcp.md) | runbook | active | 운영 · 고정 버전·별도 환경·키 없는 STDIO 실행·검색/예제 점검·로컬 Codex 설정·Git 제외 |
| D-RUNTIME | [Python·테스트](../operations/python_runtime_and_test_guide.md) | runbook | active | QA · 검증 실행법; 옛 수치는 해당 시점 기록 |
| D-PROMPTS | [세션 프롬프트](../operations/codex_session_prompts.md) | runbook | active | 통합 · 담당 작업 시작법 |

## 구조 문서와 제안

| ID | 문서 | 종류 | 상태 | 관리 역할 · 담당 주제 |
| --- | --- | --- | --- | --- |
| D-DB-SCHEMA | [DB schema](../architecture/db_schema.md) | reference | review-required | 데이터 · 종목 placeholder·관심종목·기준일 반영, 세부 스키마는 코드와 대조 |
| D-DB-ERD | [DB ERD](../architecture/db_migration_erd.md) | reference | review-required | 데이터 · 주요 테이블과 관심종목 관계 요약 |
| D-REPOSITORIES | [repository 계약](../architecture/repository_interfaces.md) | reference | review-required | 데이터 · 종목 placeholder·관심종목·snapshot 계약 반영 |
| D-DB-PLAN | [DB 구현 계획](../architecture/db_migration_plan.md) | plan | proposed | 데이터 · 미완료 구조 개편 제안 |
| D-IMPROVEMENT-PLAN-1005 | [개선 우선순위와 실행 계획](../operations/improvement_plan_2026-10-05.md) | plan | proposed | 통합 · 역할별 순차 검토와 개선 완료 조건 |
| D-IMPROVEMENT-DATA | [데이터 작업](../operations/improvements/data.md) | plan | proposed | 데이터 · G01a·G01b·G08a 상태·근거·완료 조건 |
| D-IMPROVEMENT-QUANT | [퀀트 작업](../operations/improvements/quant.md) | plan | proposed | 퀀트 · G03·G04·G08c 상태·근거·완료 조건 |
| D-IMPROVEMENT-DASHBOARD | [대시보드 작업](../operations/improvements/dashboard.md) | plan | proposed | 대시보드 · 수급·상태·안내·디자인·입력 범위 |
| D-IMPROVEMENT-OPERATIONS | [운영 작업](../operations/improvements/operations.md) | plan | proposed | 운영 · G02·G07a·G07b 상태·근거·완료 조건 |
| D-IMPROVEMENT-QA | [QA 작업](../operations/improvements/qa.md) | plan | proposed | QA · QA01·QA02·QA03·QA04 독립 검증·CI/OS/SQL 계측 호환성 조건 |
| D-DB-OPS-PLAN | [DB 운영 계획](../operations/db_migration_plan.md) | plan | proposed | 운영 · 구조 개편의 운영 관점, 현재 구현 명세 아님 |
| D-DB-OPS-ERD | [운영 ERD](../operations/db_erd.md) | reference | review-required | 운영 · 수집·snapshot·관심종목 쓰기 경계 요약 |
| D-BACKTEST-GUIDE | [백테스트 설정 가이드·프리셋](../strategies/backtest_guide.md) | reference | active | 대시보드 · 기본값·조합 설명·예제5종·명시 적용·실행/저장 경계 |
| D-GOLDEN-TREND | [골든크로스 매수 추세 필터](../strategies/golden_cross_trend.md) | reference | active | 퀀트 · 신호·기간·종가 재계산·웹 비교·입력 가정·지원 경계 |
| D-STRATEGY-REFERENCE | [전략 후보 설명](../strategies/01_reference_strategies.md) | reference | review-required | 퀀트 · 원본 reference 미포함; 아이디어 설명 재검토, 구현 여부는 D-BACKTEST |
| D-PROJECT-SKILL | [프로젝트 참조 skill](../../skills/invest-bot-reference-reader/SKILL.md) | policy | review-required | 통합 · 옛 절대 경로·외부 reference 디렉터리 가정 재검토 |
| D-PROJECT-RULES | [프로젝트 참조 규칙](../../skills/invest-bot-reference-reader/references/project-rules.md) | policy | review-required | 통합 · 참조 skill의 기존 보조 지침 |

DB 문서의 구체적인 차이와 현재 확인 경로는 [개념 지도](concepts.md#저장-경계와-알려진-문서-차이)에 있다. 등록부의 분류로 제품 정책을 새로 승인하거나 구현을 바꾸지는 않는다.

## 과거 기록

| ID | 문서 | 종류 | 상태 | 관리 역할 · 담당 주제 |
| --- | --- | --- | --- | --- |
| H-DB-0606 | [DB 변경 보고](../operations/db_migration_change_report_2026-06-06.md) | evidence | historical | 데이터 · 6월 migration 작업 |
| H-WRITE-0607 | [write path 보고](../operations/db_write_path_change_report_2026-06-07.md) | evidence | historical | 데이터 · 6월 저장 경로 작업 |
| H-HANDOFF-0607 | [OMX 인계](../operations/next_steps_omx_handoff_2026-06-07.md) | plan | historical | 통합 · 과거 권장 작업과 런타임 명령 |
| H-QA-0615 | [QA 보고](../ultraqa-report-2026-06-15.md) | evidence | historical | QA · 당시 검증 |
| H-DASHBOARD-REFACTOR | [대시보드 리팩터링](../operations/streamlit_dashboard_refactor.md) | evidence | historical | 대시보드 · 날짜별 작업 이력 |
| H-DASHBOARD-PLAN | [완료된 0~7단계](../tasks/06_dashboard_execution_plan.md) | plan | historical | 대시보드 · 완료 단계의 배경과 검증 |
| H-STRATEGY-CANDIDATES | [전략 후보 요약](../strategies/00_summary.md) | plan | historical | 퀀트 · 초기 구현 후보·가능성 |
| H-STRATEGY-FOLLOWUP | [이전 후속 전략](../strategies/02_deferred_strategies.md) | plan | historical | 퀀트 · 6월 당시 구현·후속 목록 |
| H-DATA-0913 | [데이터 개선 보고](../operations/session_reports/2026-09-13_data.md) | evidence | historical | 데이터 · 담당 브랜치와 후속 검증 |
| H-QUANT-0913 | [퀀트 개선 보고](../operations/session_reports/2026-09-13_quant.md) | evidence | historical | 퀀트 · 담당 브랜치와 9월 16일 통합 검증 |
| H-OPS-0913 | [운영 개선 보고](../operations/session_reports/2026-09-13_operations.md) | evidence | historical | 운영 · 담당 브랜치 검증 |
| H-QA-0913 | [QA 개선 보고](../operations/session_reports/2026-09-13_qa.md) | evidence | historical | QA · 담당 브랜치 검증과 당시 환경 제약 |
| H-DASHBOARD-0919 | [대시보드 검증 기록](../operations/session_reports/2026-09-19_dashboard.md) | evidence | historical | 대시보드 · 9월 19~30일 변경·측정·검증의 날짜별 기록 |
| H-SNAPSHOT-1009 | [최신 snapshot 정렬 검증](../operations/session_reports/2026-10-09_latest_snapshot_ordering.md) | evidence | historical | 데이터·QA · G01a·QA01 구현·DB 회귀·CI 연결; 원격 CI 미실행 |
| H-PREFLIGHT-1010 | [시작·재시작 사전검증](../operations/session_reports/2026-10-10_start_restart_preflight.md) | evidence | historical | 운영·QA · G02 실패 중단·설정 검사·fake Docker 회귀; 실제 Docker 미검증 |
| H-BACKTEST-DATES-1010 | [백테스트 중복 거래일 검증](../operations/session_reports/2026-10-10_backtest_duplicate_dates.md) | evidence | historical | 퀀트·QA · G03 중복 차단·혼합 Timestamp 보완; 관련152·기본635 통과 |
| H-BACKTEST-SIGNALS-1012 | [저장 신호 정합성 검증](../operations/session_reports/2026-10-12_saved_signal_alignment.md) | evidence | historical | 퀀트·QA · G04 날짜·가격 대조·지표 실제 연결·UI 차단; 관련339·기본780 통과 |

## 대체 관계와 유지 규칙

- H-STRATEGY-CANDIDATES와 H-STRATEGY-FOLLOWUP의 현재 구현 상태는 D-BACKTEST가 대체한다(`superseded-by`). 후보 아이디어 자체를 삭제한 것은 아니다.
- H-HANDOFF-0607의 다음 작업 순서는 D-SESSIONS가 대체한다.
- H-DASHBOARD-PLAN의 완료 이력과 현재 대시보드 후속 작업은 서로 다른 작업이다. 현재 상태는 D-DASHBOARD와 D-SESSIONS에서 확인한다.
- 새 관리 문서는 이 목록에 한 번만 등록한다. 현재 관리 대상은 루트의 README·agent·DESIGN·OKF, `docs/**/*.md`, `docs/project-guide.html`, 프로젝트 참조 skill의 Markdown이다. 외부 의존성 문서와 임시 산출물은 포함하지 않는다.
