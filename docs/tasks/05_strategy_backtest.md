# Task 05. Strategy And Backtest

## 목표

수집 및 분석 데이터를 바탕으로 전략 신호를 만들고, 그 신호를 과거 데이터로 검증할 수 있는 구조를 만든다.

2026-10-17 확인 기준으로 비교 리포트는 `8cadb87`, 슬라이딩 창·혼합 전략 연구와 HTML 탐색은 `310a8bb`로 main에 반영됐다. 두 연구 경로의 가정·검증은 아래 workflow에서 구분한다. 대시보드 조합 설정의 artifact 저장·재로드 [G08c](../operations/improvements/quant.md#g08c)는 별도 작업이며 최신 상태는 아래11월8일 절을 따른다.

## 저장 연구 결과 웹 조회 (2026-12-16)

저장된 Q02/Q03 연구의 조회 연결은 [G10](../operations/improvements/dashboard.md#g10)에서 로컬 구현·검증 완료했다. 실행·구간/회차·비용·종목별 표와 곡선을 함께 조회하며 실제 저장 자료와 일치함을 확인했다. 전체2,723개와 이후 독립7개는 별도 실행으로 통과했고 PC/모바일은 합성 화면으로 검증했다. 기존 전략 계산·실행·저장 계약을 보존하며 웹 새 연구 실행·배포·commit/push는 수행하지 않았다. [조회 사용법](../operations/golden_trend_study.md#웹에서-저장-연구-보기-g10)

## 여러 시점의 전략 반복 검증 (2026-12-14)

[Q03](../operations/improvements/quant.md#q03) 로컬 구현·실제 반복 계산·독립 검증 완료. 12월16일 코드 `3816643`·문서 `37e4efe` 반영을 확인했다. 같은16종목의 이전120관측 선택·다음60관측 확인·60관측 이동으로5회·비중복300관측을 비교했고 마지막15관측은 제외했다. 각 구간은 독립 현금에서 시작하며 회차 수익률을 합산/복리 연결하지 않는다. 실제 신호·거래·평가곡선·통계와 HTML을 독립 검산했다. 전체2,677개와 이후 추가한 독립7개는 별도 실행으로 통과했고 기존 테스트의 시계 간섭도 테스트에서 보완했다. 실제 브라우저는 미검증이다. [조건·실행법·한계](../operations/golden_trend_study.md#여러-시점-반복-확인-q03)

## 실제 저장 데이터의 전략 비교 (2026-12-12)

[Q02](../operations/improvements/quant.md#q02) 로컬 계산·재현 검증 완료. 코드 `178bcde`·문서 `3b6271a` 반영을12월14일 확인했다. 16종목494관측의2026-10-24 스냅샷으로 두 기본 전략의 동일 종가·준비 구간·비용·매수 후 보유·시간 분할 선택/검증과 기존 결과16종목 재현을 수행했다. 실제 신호·거래·일별 평가곡선도 독립 검산과 일치했다. 전체2,651개·이후 독립8개는 별도 실행이며 실제 브라우저는 정책상 미검증이다. 기존7전략 연구·운영 DB는 변경하지 않는다. [실행법·조건·한계](../operations/golden_trend_study.md)

## 웹 설정 가이드·비교 프리셋 (2026-12-10)

[G09](../operations/improvements/dashboard.md#g09) 로컬 구현·검증 완료. 12월12일 코드 `e0cf63a`·문서 `8c3c4f7` 반영을 확인했으며 배포는 확인하지 않았다. 기본 실험값과 신호/조합 규칙을 설명하고 비교 예제5종의 설정을 명시적으로 적용한다. 신규 가이드12개·독립8개를 포함한 기본2,630개를 통과했다. 기존 파라미터·조합·실행·저장 계약을 사용하며 수집·계산·저장은 별도 버튼에서 수행한다. [사용법·미검증 범위](../strategies/backtest_guide.md)

## 매수 추세 필터 전략 (2026-12-08)

[Q01](../operations/improvements/quant.md#q01) 12월8일 로컬 구현·검증을 마쳤고 12월10일 코드 `eed0ceb`·문서 `706777b` 반영을 확인했다. 배포는 별도 검증이다. 기존 골든크로스에 매수 전용 장기 추세 조건을 추가하고 같은 입력의 웹 비교·설정 기록을 검증했다. 신규 전략76개·웹6개·독립14개를 포함한 기본2,610개가 통과했다. AI 확장보다 우선 진행했으며 [전략 계약·사용법](../strategies/golden_cross_trend.md)을 기준으로 한다. 고정 7전략 연구와 YAML/Lean 비교의 지원 범위는 유지한다. 실제 시장 성과·비용/표본 외 비교는 후속 연구다.

## 공식 도구 연동 개발 계획 (2026-11-29)

- [x] **KIS02 / P2:** 2026-12-02 골든크로스 YAML을 기존 전략·기간으로 변환하고 오프라인 CSV 실행 구현. 동일 신호·미지원 조건 거절 검증. [지원 범위·사용법](../operations/kis_strategy_yaml.md)
- [x] **KIS03 / P3:** 2026-12-06 고정 Linux arm64 Lean 이미지에서 골든크로스 8가상 사례·거래/평가 비교·독립 QA 완료. [사용법·수량 차이](../operations/lean_backtest_comparison.md)

KIS02는 최초 범위의 메인 검증, KIS03은 별도 Lean 실제 실행과 독립 QA를 완료했다. 실제 계좌·다른 엔진 버전/플랫폼·공식 프리셋 전체는 미검증이다. 세부 구현·완료 기준은 [퀀트 작업 문서](../operations/improvements/quant.md#공식-도구-연동-개발-계획-2026-11-29), 전체 순서는 [개발 계획](../operations/improvements/README.md#공식-도구-활용을-포함한-개발-계획-2026-11-29)을 따른다.

## 완료된 항목

- [x] 전략 공통 인터페이스 구현
- [x] 샘플 전략 구현
- [x] 골든크로스 전략 구현
- [x] 골든크로스 매수 추세 필터 전략 구현 (Q01의 최신 검증 상태 참조)
- [x] RSI 전략 구현
- [x] Trend Filter 전략 구현
- [x] Mean Reversion 전략 구현
- [x] Disparity 전략 구현
- [x] Momentum 전략 구현
- [x] Investor-flow custom 전략 구현
- [x] 골든크로스 신호 생성 잡 구현
- [x] 백테스트 전략 adapter/registry 8종 구현
- [x] 전략별 readiness gate 구현
- [x] 전용 `백테스트` 대시보드 탭 연동
- [x] 비교표/누적 수익률 차트/거래 로그 결과 표시
- [x] symbol-first 백테스트 persistence identity 정리
- [x] 전략별 가격 매수 후 보유 비교와 CSV·HTML 리포트
- [x] 슬라이딩 창·신호 혼합·독립 자금배분·시간순 선택 연구와 HTML 검색·정렬

## 조합 설정 저장·재로드 (2026-11-08)

[G08c](../operations/improvements/quant.md#g08c)의 퀀트 구현·메인 UI·실제 가상 화면·[독립 QA03](../operations/improvements/qa.md#qa03)·최종 검증을 순차 완료했으며 커밋 전이다. 실행 당시 설정을 이력에서 다시 확인하는 기능이며 현재 입력 양식의 자동 복원/재실행은 하지 않는다.

### 조합 metadata와 호환 계약

기존 `combination_settings_json`의 mode/weights/component_strategy_ids를 유지하고 다음 v1 기록을 추가한다. 단일 전략의 flat `strategy_parameters_json`과 기존 run ID·파일명·수식은 유지한다.

| 필드 | 기록하는 내용 |
| --- | --- |
| `metadata_version` | 구성 기록 계약 버전1 |
| `components.<strategy_id>.strategy_parameters` | 실제 adapter에 전달한 완전한 유효 매개변수. 예: RSI 매수40·매도60 |
| `components.<strategy_id>.input_sources` | indicator/signal/investor/price 각각의 dataset·filename 쌍. 미사용/이름 미기록은 두 값 모두 None |
| `components.<strategy_id>.uses_saved_signal` | 기본5/20 골든크로스에서 실제 사용한 저장 신호 출처 여부 |

구성별 context는 실제 adapter/runner 실행 직후 같은 종목·실행 그룹에서 고정한다. RSI 등의 실제 가격은 지표 frame의 close이므로 사용하지 않은 raw 가격·수급 파일을 구성 출처로 표시하지 않는다. 조합 자체의 signal 출처는 구성 골든크로스 신호와 구분한다. 이후 위젯 변경·최신 파일 조회로 출처나 설정을 덮어쓰지 않는다.

[metadata API](../../src/invest_bot/backtest/persistence.py)의 reader는 recorded/legacy/malformed/unsupported를 구분한다. 옛 무버전 기록은 구성 설정·출처 기록 없음으로 표시하고 현재 기본값·원본으로 보완하지 않는다. 잘못된 형식과 미지원 버전도 명시하며 새 기록처럼 저장하지 않는다. 기록 읽기는 현재 매개변수 기본값/범위를 다시 적용하지 않는다.

### 명시 저장과 이력 재조회

백테스트 실행 후 **이번 실행 결과 저장 → 실행 결과 저장**을 눌렀을 때만 [저장 함수](../../src/invest_bot/backtest/artifacts.py)가 기존 CSV/DB 저장소의 backtest_summaries/backtest_trades에 run별 요약·거래를 저장한다. 단일/조합·다종목 배치를 함께 보존하며 G08b의9개 입력/준비 범위 필드도 유지한다. 거래0건은 summary의0건과 header-only 거래 파일로 남기며 가짜 거래를 만들지 않는다. 조회·선택·실행·import만으로 저장하지 않는다.

전체 배치의 ID/JSON/거래 수/요약·거래 설정 일치와 모든 목적 파일 충돌을 쓰기 전에 확인한다. 같은 파일이 있으면 덮어쓰지 않으며 저장 실패를 성공으로 표시하지 않는다. 도중 I/O 실패는 확인된 저장 개수와 일부 결과가 남을 수 있음을 안내한다. 기존 storage에 배치 transaction/exclusive-create가 없으므로 전체 원자성·동시 외부 writer와의 경쟁 방지·자동 rollback/재시도는 보장하지 않는다. 일부 저장 후 재시도는 기존 파일 거절에 걸릴 수 있다.

새 DashboardDataService의 이력 조회에서 설정·출처·거래·최종자산·MDD를 확인한다. CSV 백테스트 이력은 symbol을 문자열로 읽어005930의 앞자리0을 보존하고, 대표 출처는 저장 신호/가격이 없으면 기록된 지표 파일로 표시한다. 새 DB 스키마·equity dataset·원본 영구 snapshot은 추가하지 않는다. 조합 일별 평가곡선은 현재 세션에만 있고 저장된 구성 신호만으로 새 곡선을 추정하지 않는다. 과거 summary의 자산/MDD와 저장 거래는 기존 저장 표현대로 읽는다.

SQLite 수치 성과는 기존 table JSON codec의 double_precision=10 표현으로 저장한다. 새 경로는 기존 codec 직접 왕복과 exact 일치하며 원본 float의 bit 일치나1e-12 정확도를 보장하는 것은 아니다. 독립 표본6개 요약·3필드18비교에서 최종 정규화 자산의 최대 절대/상대 오차는3.333345e-11/3.636376e-11, 총수익률은3.333689e-11%p/4.000427e-12, MDD는0이었다. 최종자산0.9166666666666666은 기존 codec과 새 service에서 모두0.9166666667000001로 읽혔다. 이 표본에서 기존 codec 외 추가 손실은 없었으며 임의의 큰 금액에 대한 보편적 오차 한계가 아니다. ID·JSON·설정·날짜·출처/범위는 exact, CSV 성과 비교는1e-12 tolerance를 유지했다. codec 자체는 수정하지 않았다.

### 구현 검증과 남은 범위

퀀트 baseline14개 → 신규 핵심12RED → 확장19GREEN·관련371 passed/32warnings다. 메인 신규 화면11RED 후 CSV 종목코드 손실과 기존3-key JSON 기대값을 보완했다. 숫자1ULP의 CSV roundtrip을 정확 일치로 보던 신규 테스트는 세 성과값만1e-12 tolerance로 고쳤다. 실제 브라우저에서 발견한 이력의 지표 출처 누락도1개RED 후 보완했다. 최종 메인 관련412 passed /33warnings다. 실패/보완은 별도 XML/log로 보존했고 제품 수식·기존 차단 assertions를 바꾸거나 실패를 제외하지 않았다.

메인 AppTest는0예외로 자동 저장0·실행만으로 쓰기0·명시 저장6파일·새 세션 이력을 확인했다. 실제 CUA1280×720·390×844에서 실행 후 runner3/save0/files0, 명시 저장 후3/6/6과 이력 선택의 추가 실행/저장0을 관찰했다. 출처 표시 보완 후 서버/페이지를 새로 열어 현재 RSI30/70과 과거 이력40/60의 구분·종목005930·출처를 확인했다. 모바일 설정·출처 caption3개의 clientWidth/scrollWidth349/349px와 저장 버튼347/347px, rect15..364px를 확인했다. 임시 서버/탭은 종료하고 viewport를 복원했다. 알려진 G06c 기존 카드 HTML과 G08d 차트 범례는 별도 대기다.

[기능 계약 회귀](../../tests/test_g08c_persistence.py)·[화면 연결 회귀](../../tests/test_g08c_dashboard.py)와 [독립 QA 회귀](../../tests/test_g08c_independent_qa.py)를 따른다. QA03 첫412GREEN 뒤 독립3pass/2fail은 구형 []/null·조합 요약 누락에서 전체 renderer가 중단되는 하나의 제품 결함(QA03-01)이었다. 제품 수정 없이 RED를 보존한 QA가 종료한 뒤, 메인이 기존 metadata reader를 규칙 표시에도 재사용했다. unchanged 독립5개+기존412개가417GREEN이며 최종 모바일에서 정상·손상 이력 표시/실행0/저장0을 확인하고 같은 QA를 재개했다. QA 재개 시 run_id를 인덱스로 옮기면서 비교 열을 없앤 두 실패는 QA 작성 오류였고, 기존 SQLite codec의10자리 정밀도에 원본 float1e-12 일치를 요구했던 한 실패도 직접 codec 기준과 수치 audit으로 바로잡았다. 실패/진단 기록을 보존하고 ID/JSON/설정/날짜 exact 비교와 CSV1e-12 기준은 유지했다. 최종 독립19개·관련431개 승인과279입력 후보 기본 **1921 passed / 2 deselected / 47 warnings, 91.49초**를 통과했다. 각 수치는 포함 관계여서 합산하지 않는다. pandas 날짜/혼합 시간대·빈 frame concat 경고는 숨기지 않았고 신규 synthetic 사례의 경고를 기존 경고로 부르지 않는다.

실행은 추적 파일 격리 cwd·정리한 환경과 원본 venv Python을 사용했다. 관련 명령은 `.venv/bin/python -B -m pytest tests/test_g08c_independent_qa.py tests/test_g08c_dashboard.py tests/test_streamlit_backtest.py tests/test_dashboard_service.py tests/test_g08c_persistence.py tests/test_backtest_persistence.py tests/test_backtest_combination.py tests/test_backtest_parameters.py tests/test_backtest_adapters_runner.py tests/test_backtest_generator.py tests/test_backtest_dates.py tests/test_backtest_saved_signals.py tests/test_g03_independent_qa.py tests/test_g04_independent_qa.py tests/test_g08b_input_ranges.py tests/test_g08b_independent_qa.py -q --tb=short`다. 기본 명령은 `.venv/bin/python -B scripts/run_tests.py --suite default -q --tb=short`다. 임시 작업 폴더에 QUANT-report/manifest, MAIN-ui-red/green/XML, INITIAL-QA03-report/manifest와 RED, QA03-final-report/manifest, MAIN-browser-report/캡처·기하 JSON, MAIN-default.xml, verification-final.json을 보존한다. 형식 검사는 별도로 기록하며 실제 브라우저 검증은 백테스트 가상 앱에 한정한다. HTML 안내서의 실제 브라우저 배치는 이전 로컬 파일 접근 정책으로 미확인이다. 실제 API/KIS/토큰·운영 DB/PG·전송·배포·원격 CI·대용량 성능은 실행/검증하지 않는다. commit/push는 하지 않는다.

최종 정적 검사는 Python9파일의 AST·메모리 컴파일과 공백 검사를 통과했다. Markdown58개·로컬 링크828개·등록부 ID58개·개념14개/관계18개에 누락·중복이 없었다. HTML은12페이지·문서58개·로컬 링크/앵커104개·고유ID43개·기존7앵커·외부 자원0개와 구조를 확인했고 Node 모의 DOM19항목을 통과했다. 기능/독립/최종 기본 검증의 소스 해시·모드는 일치하고279입력 최종 후보와 원본이 일치한다. 실제 설정·백업·Git index/HEAD·관련 없는 파일을 보존했으며 stage/commit/push는 하지 않았다. 별도 lint/typecheck 결과나 HTML 실제 브라우저 배치의 통과를 주장하지 않는다.

## 백테스트 입력 범위 (2026-11-05)

[G08b](../operations/improvements/dashboard.md#g08b)의 구현·UI 보완·독립 QA·메인 기본 검증을 완료했고 코드 `6dccdca`·문서 `7c6dfe5`로 main에 반영됐다. 다음 내용은11월5일 계약/검증이다. 준비용 선택 기간·조회 옵션과 실제 runner에 전달한 최종 신호행의 범위를 구분한다. 준비 선택은 입력 기간 필터나 실제 수집/API 요청 이력이 아니다. 결과의 기존 평가곡선 기간과 체결 날짜 역시 입력 범위와 다르다.

준비 범위는 이미 로드한 메모리 frame에 현재 유효 매개변수의 실제 adapter를 적용하고, 조합은 combine 후 계산한다. 실행은 실제로 전달한 같은 종류의 signal_rows에서 범위를 고정한다. 날짜/종가가 유효한 고유 일봉의 min/max·개수를 표시하며 지표 결측으로 관망한 가격 일봉도 포함한다. 무효 날짜/종가 제외 행수와 기존 source_rows(전체 행수)는 별개이고, 중복 날짜를 임의 제거하거나 엔진 입력을 새로 필터하지 않는다.

| 추가 summary 필드 | 의미 |
| --- | --- |
| `input_range_status`, `input_range_reason` | known/empty/unavailable와 확인 불가의 사유. 필드가 없는 과거 기록은 기록 없음 |
| `input_start_date`, `input_end_date` | 실행 당시 최종 입력의 유효한 local 거래일 최소/최대 ISO 날짜, 없으면 None |
| `input_row_count`, `input_excluded_rows` | 유효 고유 일봉 수와 날짜/종가 무효 제외 행수; 확인 불가는 None |
| `prepare_selection_start_date`, `prepare_selection_end_date` | 실행 당시 준비용 선택 기간. 실제 수집 시작/종료의 인증이 아님 |
| `prepare_lookback_days` | 기존 collection_days_from_period로 산출한 조회 옵션. 실제 호출 횟수나 실행 필터가 아님 |

새 값은 문자열·정수·None인 additive metadata이며 이후 UI 선택으로 덮어쓰지 않는다. metadata가 없거나 불완전한 과거 이력을 현재 파일·체결·평가곡선으로 인증하지 않는다. 구형/미기록은 기록 없음, 차단·실패·중복·유효 일봉0은 사유와 확인 불가를 표시한다.

대시보드 실행 함수에 summary 자동 저장을 추가하지 않았다. 새 summary를 기존 저장 소비자가 보존하면 CSV/DB 저장도 이 필드를 보존하지만, 변경하지 않은 CLI/jobs 출력에 자동으로 새 필드가 생기지는 않는다. 기존 이력·G08c 조합 artifact 영구저장과 구분한다. [표시용 계산](../../src/invest_bot/dashboard/backtest_input_ranges.py)·[UI 연결](../../src/invest_bot/dashboard/streamlit_backtest.py)·[기능 회귀](../../tests/test_g08b_input_ranges.py)를 따른다. [독립 QA 회귀](../../tests/test_g08b_independent_qa.py)와 아래 검증 범위를 따른다.

### G08b 검증과 남은 범위

- 기능 소유자의33개와 독립20개를 포함한 첫 독립 승인 관련286 passed / 기존15 warnings, 2.11초다. 임시 SQLite 실제4원본의 기존 조회는8SELECT이며, 로드 이후 범위 미리보기의 추가 SQL·쓰기·runner 실행은0회다. 전체 화면 조회가0회라는 뜻은 아니다.
- 단일·조합·다종목의 실제 adapter/runner 입력을 대조했다. 조합의 실제 공통 기간, 지표 결측 관망 일봉, 무효/중복/빈 자료, 로컬 시간대, 기존 readiness·기본 매개변수·옛 callback 호환과 stale 결과 제거를 확인했다. 기존 CSV/SQLite 소비자에 명시 저장한 summary의9필드가 실제 history 재조회·표시까지 보존됐다. 자동 저장이나 G08c artifact 구현 증거가 아니다.
- 처음 모바일390×844에서 표의 일봉 수·준비 조건이 잘렸다(MAIN-G08b-UI-01). 같은 소유자의6개 RED 후 모든 단일·조합에 줄바꿈 안내를 추가하고266개를 통과했다. 메인 실제1920×958·390×844 재검사에서 준비/결과6개 안내를 확인했다. 모바일 안내의 clientWidth/scrollWidth는328/328px·358/358px였고, 현재 선택을2024년으로 바꿔도 결과의2025년 선택·실제3일봉과 runner3회는 유지됐다. 구형 기록 없음도 확인하고 임시 서버·탭·viewport를 정리했다. 선택 비교표 자체는 좁은 화면에서 가로 스크롤을 유지한다.
- QA는 메인의 준비/조합 캡처2장을 직접 검토했으며 직접 브라우저를 실행한 판정과 구분한다. 초기15pass/1fail(필수 인자 누락), 284pass/1fail(지원되는 빈 매개변수 오판), 285pass/1fail(assertion 배치)은 QA 작성 오류였다. 제품 수정·실패 제외 없이 QA만 바로잡고 조합 공통 시작일을 강화한 최종286GREEN을 보존했다.
- 첫 전체 기본 검증은 기존 G03 모의 화면에 caption이 없어1 failed /1871 passed /2 deselected /36 warnings, 92.01초였다. QA가 해당1개 RED를 재현하고 기존 fake에 caption no-op 한 줄만 추가했다. 기존 차단 assertions·기능 소유3파일·독립20개는 유지했다. G03 전체63개를 포함한 새 관련349 passed / 기존21 warnings로 호환성을 확인한 뒤 전체를 다시 실행했다. 최초 실패와 보완은 별도 로그/XML로 보존했다.
- 메인 최종275입력 소스 격리본 기본 **1872 passed / 2 deselected / 36 warnings, 92.20초**다. 기능·독립·관련·기본 수치는 포함 관계여서 합산하지 않는다. 경고는 기존 pandas 날짜 추론/혼합 시간대 경고이며 숨기지 않았다.

관련 명령은 `.venv/bin/python -B -m pytest tests/test_g03_independent_qa.py tests/test_g08b_independent_qa.py tests/test_g08b_input_ranges.py tests/test_streamlit_backtest.py tests/test_backtest_adapters_runner.py tests/test_backtest_dates.py tests/test_backtest_combination.py tests/test_backtest_parameters.py tests/test_backtest_saved_signals.py tests/test_dashboard_snapshot_frame_loader.py tests/test_watchlist_snapshot_queries.py tests/test_collection_coverage_consumers.py -q --tb=short`다. 메인 기본 명령은 `.venv/bin/python -B scripts/run_tests.py --suite default -q --tb=short`다. 실제 실행은 추적 파일 격리 cwd·정리한 환경·별도 cache/basetemp에서 원본 venv의 Python만 사용했다. 증거는 임시 작업 폴더의 `QA-confirmed-final.xml`, `QA-G03-followup.green.xml`, `QA-G03-followup.report.md`, `QA-report.md`, `QA-output-manifest.json`, `MAIN-default.xml`, `MAIN-browser-final.md`와 캡처/기하 JSON에 남겼다.

최종 정적 검사는 변경 Python5파일의 AST·메모리 컴파일과 공백 검사를 통과했다. Markdown58개·로컬 링크810개·등록부 ID58개·개념14개/관계18개에 누락·중복·미등록이 없었다. HTML은12페이지·문서58개·로컬 링크/앵커102개·기존7앵커·외부 자원0개와 구조를 확인했고, Node 모의 DOM의 페이지/이력·검색·복사·전체 인쇄/복원19항목을 통과했다. 이 HTML의 실제 브라우저 배치는 기존 로컬 파일 접근 정책으로 미확인이다. 백테스트 가상 앱의 실제 브라우저 검증과 구분한다.

실제 KIS/API·토큰 발급·운영 DB/PG·원격 CI·배포·대용량/다전략 CPU 지연은 미검증이다. 준비 미리보기는 adapter 계산을 추가로 수행하므로 별도 대규모 성능 측정이 필요하다. 기존 G06c 준비/결과 카드의 두 번째 이후 HTML 노출과 G08d 차트 배치는 남는다. 실제 설정·백업·Git index/HEAD·관련 없는 파일은 보존하고 stage/commit/push는 하지 않았다.

## 현재 백테스트 workflow

### 2026-10-13 슬라이딩 창·혼합 연구

- [x] 준비 이후427관측일에서20/60/120/240행 창을20행 간격으로 이동(21/19/16/10개), 전체와 최근5일 별도 점검.
- [x] 단일7개·신호 혼합7개·자금배분3개, 16종목×17모델×68기간=18,496평가.
- [x] 매수·매도 각각0.10% 비용 시나리오, 종목별·동일 초기 배분 포트폴리오·KODEX200 기준 비교.
- [x] 훈련120행/테스트20행의15블록 시간순 선택 실험, 고정 모델과 블록별 동일 조건 비교.
- [x] HTML의66창×17모델1,122행 상세표·길이/모델 필터·분포·국면·종목 상세·CSV 근거 생성.

[연구 잡](../../src/invest_bot/jobs/rolling_backtest_research.py)·[HTML 생성기](../../scripts/render_rolling_backtest_report.py)는 로컬 CSV를 입력으로 사용합니다. 중복 수급12일의 핵심 수량을 대조하고 새10/13 관측일을 추가했습니다. 신호는 전체 과거 이력에서 계산한 뒤 창을 잘라 현금으로 실행하며, AND/OR/투표와 독립 자금배분을 구분합니다. 거래비용·슬리브·선택 정책·상세 검증은 [증거](#슬라이딩-연구-검증-범위)를 따릅니다. 당시 연구는 운영 DB·일반 엔진·대시보드 조합 persistence를 변경하지 않았습니다. 당시 별도 대기였던 G08c의 최신 상태는 위11월8일 절을 따릅니다.

### 슬라이딩 연구 검증 범위

- 2026-10-17 기능별 커밋 검증: main `8cadb87`의 추적 파일과 이번 연구 코드·테스트5개·문서4개만 담은 격리본에서 전용24 passed, 기본893 passed / 2 deselected / 32 warnings를 새로 확인했다. Python5파일 구문 검사와 두 CLI의 `--help`를 통과했다. 실제 로컬 CSV의 `--validate-inputs-only`는 16종목·원본486행·준비 이후427관측일을 확인했고, 기존 결과로 HTML을 생성해 내부 앵커·근거 파일 링크15개·외부 자원0개를 확인했다. 실제 DB/API·18,496개 전체 연구 계산·브라우저·ZIP 패키징은 다시 실행하지 않았으며 위 10월13~14일 검증 기록과 구분한다. 원본 데이터와 생성 HTML·검증 보고서·실제 설정·백업·Git 제외 변경은 커밋 범위에서 제외했다.

- 2026-10-13 계산과 10월14일 화면 검증은 당시 로컬 CSV snapshot을 사용한 기록이다. 66개 슬라이딩 창·전체·최근5일에서 18,496개 종목·모델·기간 평가를 수행했고, 비용·자금배분·시간순 선택·거래/평가금액 검산과 HTML 탐색을 확인했다. 자세한 로컬 기록은 `docs/operations/session_reports/2026-10-13_rolling_mixed_backtest.md`에 보관하며 Git 관리 대상에서 제외한다.
- 검증 경로는 [연구 계산 회귀](../../tests/test_rolling_backtest_research.py)와 [HTML 회귀](../../tests/test_rolling_report_renderer.py)다. 입력 날짜·가격 정합성, 중복 수급, 미래 입력 변경의 과거 신호 불변성, 비용·자금배분, 훈련/테스트 분리와 탐색 데이터·이스케이프를 확인한다.
- 겹치는 슬라이딩 창을 하나의 연속 수익률로 연결하지 않는다. 시간순 선택은 훈련120행으로 다음20행의 모델을 선택하고, 비교 모델 모두 테스트 블록마다 현금으로 다시 시작하는 실험이다. 매매 비용은 편도0.10%의 고정 가정이며 배당·실제 체결·당시 수급 공개시각·운영 배포·G08c 저장/재로드를 검증하지 않는다.

### 2026-10-13 수집 데이터 비교 리포트

- [x] 고정16종목의 7종 기본 전략을 전체485거래일과 지표 준비 이후426거래일에 각각 실행(112+112회).
- [x] 같은 기간 수정종가 매수 후 보유 대비 수익률 차이·일별 MDD·승률·거래 내역·평가곡선 비교.
- [x] 기존 배포 DB에224개 요약·224개 거래 프레임 저장 후 재조회, CSV·HTML 생성 및 기존2년/개별 분석 리포트에 연결.
- [x] 동일 초기 배분·재배분 없는16종목 포트폴리오의 합산 곡선과 최대낙폭 계산.

전용 [실행 잡](../../src/invest_bot/jobs/backtest_comparison.py)·[HTML 생성기](../../scripts/render_backtest_comparison.py)는 현재 저장된 특정 history 파일을 사용합니다. 일반 대시보드 백테스트 엔진이나 배포 이미지는 변경하지 않았습니다. 비교 배치는 `backtest_comparison_<UTC timestamp>`이고, run ID와 파일명에는 평가기간을 추가해 두 기간을 구분합니다. 가격 출처는 실제 사용한 `daily_prices_indicators`이며 수급은 `investor_daily_summary`입니다.

기본 설정에서 평균회귀·이격도는 동일 결과입니다. 비용·배당·현금 이자0, 소수점 주식·전액 매수, 다음 종가 체결 및 종료일 청산 가정입니다. 삼성바이오로직스의 준비 이후 RSI4일 결측은 기존 관망 처리를 유지했습니다. 수급 공개시각·당시 정정 전 값, 별도 구간 성능·거래비용·현재 표본의 선택 편향은 미검증입니다. [검증 범위](#비교-리포트-검증-범위)를 따르며 당시 G08c 조합 설정은 대기였으며 최신 상태는 위11월8일 절을 따릅니다.

### 비교 리포트 검증 범위

[전용 회귀](../../tests/test_backtest_comparison.py)는 같은 기간 정렬·가격 보유 곡선·일별 MDD, 현금 시작·다음 종가 체결·최종 청산, 구간 전 신호의 포지션 미승계, 배치/기간 식별자와 실제 입력 출처, 수급 관측일 정규화, 포트폴리오 합산 곡선의 낙폭, 무효 비교 가격 차단을 메모리 입력으로 확인합니다.

2026-10-16 코드·회귀·관련 문서를 기능 단위로 main에 반영했다. 다른 미커밋 기능을 제외한 커밋 후보의 새 검증은 전용11 passed, 기본869 passed / 2 deselected / 32 warnings다. 두 실제 CLI help가0으로 종료했고 기존 로컬 결과의 HTML 생성·CSV 링크 대상898개를 정적으로 확인했다. 실제 DB/API·비교 배치·브라우저는 다시 실행하지 않았다.

2026-10-13의 224회 운영 실행·DB 재조회·CSV 검산·실제 HTML 관측은 당시의 증거이며 새 커밋의 테스트 결과와 구분합니다. 상세 기록은 로컬 제외 파일 `docs/operations/session_reports/2026-10-13_backtest_comparison.md`에 보관합니다.

### 공통 실행 흐름

- 준비 확인
  - 대시보드 `백테스트` 탭에서 종목/전략 조합별 readiness를 먼저 확인
  - 준비 상태 panel이 미준비 전략을 차단 사유와 함께 표시
- 준비 실행
  - 버튼을 눌렀을 때만 `데이터 수집 -> 지표 계산 -> 골든크로스 신호 생성`을 수행
  - 자동 background 실행은 하지 않음
- 백테스트 실행
  - 준비 완료 조합만 실행
  - 결과는 현재 세션 기준으로 `백테스트` 탭에 유지
- 결과 확인
  - 전략 요약 카드
  - 전략 비교표
  - 거래 순서 누적 수익률 차트
  - 일별 평가금액 곡선
  - 거래 로그
  - 저장 이력 재불러오기

## 현재 포함 전략

- `golden-cross`
- `rsi`
- `trend-filter`
- `mean-reversion`
- `disparity`
- `momentum`
- `investor-flow-custom`

## 현재 체결/청산 규칙

- [x] `buy` 신호 발생 시 다음 거래일 종가 진입
- [x] `sell` 신호 발생 시 다음 거래일 종가 청산
- [x] 종료 신호 없이 포지션이 남으면 마지막 거래일 종가로 강제 종료

## 일별 입력의 날짜 유일성 (2026-10-11)

[G03](../operations/improvements/quant.md#g03)의 날짜 유일성 차단을 원본에 통합했고 독립 QA와 원본 테스트를 통과했습니다. 사용자 요청으로 소스·회귀·검증 문서를 이번 main 커밋에 포함합니다. 운영 배포는 별도입니다.

- 한 종목의 가격·지표·정규화된 수급·전략 신호 입력에서 같은 유효 달력 날짜가 반복되면 계산 전에 차단합니다. 같은 값의 중복도 허용하지 않습니다.
- 날짜 문자열·Timestamp가 같은 날을 가리키거나 같은 날의 시각만 다르면 중복입니다. 검사에 UTC 변환을 적용하지 않고 각 입력 값의 달력 날짜를 비교합니다.
- 준비 확인은 데이터셋·중복 날짜·거래일당 한 행 요구를 차단 사유로 제공합니다. adapter의 저장 신호 전용 경로, 직접 runner, 직접 평가곡선, 각 전략 조합 입력도 같은 판정을 사용합니다.
- 가격이 무효여서 행을 제거할 경우에도 날짜 중복 검사를 먼저 합니다. 곡선·조합에서 `keep='last'`로 임의 선택하던 처리는 제거했습니다.
- 입력을 변경하거나 자동 보정하지 않습니다. 서로 다른 종목의 개별 실행과 서로 다른 전략별 한 행은 같은 날짜여도 허용됩니다. 여러 종목을 한 입력 프레임에 섞는 기능을 추가한 것은 아닙니다.
- `investor_daily`는 기존 백테스트 계약인 순매수 수량 컬럼과 `date`/`trade_date`를 갖춘 정규화된 입력에 적용합니다. 날짜 컬럼은 기존과 같이 `date`를 우선하며 원본 수급 상세 행을 이 검사로 변환하지 않습니다.
- 빈 입력·NaT·기존 정렬·다음 종가 체결·마지막 종가 청산·일별 MDD 계산은 유지합니다. 일반 날짜/가격 유효성 검사, 숫자형 YYYYMMDD 표준화, 입력 간 시간대 통일과 G04 저장 신호의 날짜·가격 비교는 G03 완료 범위에 포함하지 않습니다.

날짜 판정은 [공통 판정 코드](../../src/invest_bot/backtest/dates.py), 회귀는 [날짜 계약 테스트](../../tests/test_backtest_dates.py)와 [독립 경계 테스트](../../tests/test_g03_independent_qa.py), 대상 변경·실행 결과·제약은 [검증 기록](../operations/session_reports/2026-10-10_backtest_duplicate_dates.md)을 따릅니다.

## 저장 신호의 날짜·가격 정합성 (2026-10-12)

[G04](../operations/improvements/quant.md#g04)는 기존 퀀트→QA 순차 구현·독립 검증과 원본 통합을 완료했습니다. 2026-10-12 원본 main `a22254a` + 미커밋 G04에서 관련339개·기본780개를 통과했으며 커밋 전 검토 상태입니다. 아래는 현재 구현 계약이며 상태와 검증 증거는 역할 문서와 [검증 기록](../operations/session_reports/2026-10-12_saved_signal_alignment.md)을 따릅니다.

- 기본 5/20 골든크로스에서 `date/close/signal` 컬럼이 있는 저장 신호를 실제 선택하고 현재 지표도 제공하면, 두 입력의 전체 로컬 거래일 집합과 날짜별 종가를 대조합니다. 최신 거래일 누락·기간 밖 날짜·중간 날짜 누락/추가·같은 날짜의 종가 불일치는 명시적으로 차단합니다. 행 삭제·교집합 선택·자동 재계산으로 불일치를 숨기지 않습니다.
- 날짜 중복 검사는 대조보다 먼저 적용합니다. NaT·해석할 수 없는 날짜가 있으면 정합성을 확인할 수 없으므로 차단합니다. G03의 로컬 달력 판정을 공유하고 반복 인덱스 라벨과 무관하게 원래 행의 날짜·가격 대응을 유지합니다.
- 종가는 양수·유한 실수형 숫자 또는 숫자 문자열이어야 하며 숫자로 변환한 값이 정확히 같아야 합니다. 허용 오차·반올림을 적용하지 않습니다. 무효값끼리의 일치, bool·complex·날짜 객체 가격은 허용하지 않습니다. 이 유효성 계약은 현재 지표와 대조하는 저장 신호 경로에 적용합니다.
- 날짜 대조를 통과했는데 기존 정규화에서 혼합 문자열·Timestamp·offset이 NaT·오류·object 시간대가 되면 검증된 로컬 거래일의 자정으로 정규화합니다. UTC로 날짜를 이동하거나 신호·종가 행을 빠뜨리지 않습니다. 기존 정상 날짜 처리와 지표 없는 단독 경로의 소비자 처리는 유지합니다.
- 사용자 지정 MA 설정은 현재 지표에서 신호를 계산합니다. 사용하지 않는 저장 신호의 날짜·가격·중복·컬럼 오류가 이 경로를 차단하지 않습니다. adapter에서 저장 신호가 없거나 필수 컬럼이 없어 선택하지 않을 때도 기존 지표 계산을 유지합니다.
- 생성기/CLI는 명시한 지표 파일 또는 해당 종목의 최신 지표를 실제로 읽어 같은 검사를 수행하고, 사용한 지표 파일명을 출처에 기록합니다. 명시/선택한 지표 파일의 누락·빈 값·컬럼 오류와 선언한 신호 파일의 필수 컬럼 오류는 저장 전에 차단합니다. 지표가 아예 없고 명시 파일도 없는 기존 저장 신호 단독·빈/zero-byte 신호 입력은 유지하며 지표 출처는 `None`입니다. 이 경우 현재 지표와의 정합성을 검증한 것은 아닙니다.
- 대시보드 준비표는 지표·수급 준비 조건을 판정하며 저장 신호 정합성은 실제 실행 경계에서 검사합니다. 실패하면 이전 결과 bundle을 지우고 차단 사유를 표시하며, `준비 실행`으로 신호를 다시 생성하도록 안내합니다. 저장 신호 출처는 실제 adapter 선택 조건과 일치할 때만 기록합니다.

직접 runner에 주는 수동 프레임의 현재 지표 대조, 신호 계산 자체의 정확성·미래 정보 누출, 수급/raw 가격 파일 검증, 숫자 YYYYMMDD 변환과 소비자 전반 시간대 통일은 별도 범위입니다. 구현은 [adapter](../../src/invest_bot/backtest/adapters.py)·[공통 날짜 판정](../../src/invest_bot/backtest/dates.py)·[생성기](../../src/invest_bot/jobs/generate_backtest.py), 회귀는 [저장 신호 계약](../../tests/test_backtest_saved_signals.py)·[대시보드 실행](../../tests/test_streamlit_backtest.py)에서 확인합니다.

## 결과 정확성 개선 (2026-09-15)

- 요약의 `max_drawdown_pct`, `final_equity`, `total_return_pct`를 일별 mark-to-market 곡선에서 계산합니다.
- 초기자산을 최초 peak로 포함하며 보유 중 `100 → 50 → 100` 사례도 최대 낙폭 50%로 보고합니다.
- 체결·강제 청산 규칙과 거래비용 미반영 가정은 유지합니다.
- 시장 리포트는 지표·신호·수급의 공통 기준일 이하 입력만 사용합니다. 상세 날짜·누락 처리 계약은 [리포트 가이드](../analysis/market_report_guide.md)를 따릅니다.

## 현재 persistence 규칙

- [x] 거래 로그와 요약 결과에 `run_group_id`, `run_id`, `symbol`, `strategy_id`, `strategy_name`, `output_type` 부여
- [x] output filename은 `symbol` 우선 규칙 사용
  - `<symbol>_<strategy_id>_<UTC timestamp>_backtest_trades.csv`
  - `<symbol>_<strategy_id>_<UTC timestamp>_backtest_summary.csv`
- [x] summary에는 provenance 필드 저장
  - `indicator_source_*`
  - `signal_source_*`
  - `investor_source_*`
  - `price_source_*`
  - `input_sources_json`
- [x] generic Data tab은 종목별 최신 artifact 1건만 보일 수 있으므로, in-session 비교 기준은 `백테스트` 탭 결과를 우선 사용

## 확장 완료 항목

- [x] 전략 조합 구조(AND / OR / 가중치)와 개별·조합 결과 비교
- [x] 일별 mark-to-market equity curve
- [x] 백테스트 artifact history / reload
- [x] 조합 구성 설정·출처 기록과 명시 저장·새 세션 이력 재조회 (G08c·QA03)
- [x] 전략별 제한된 실험 설정 UX와 기본값 복원
- [x] 포트폴리오 / multi-symbol aggregation

## 남은 항목

- [ ] 고급 전략 파라미터 튜닝(자동 탐색·최적값 추천 등)은 별도 검증 기준을 정한 뒤 진행

## 이번 범위의 비목표

- 실거래 / 주문 / 리스크 관리 추가
- 새 DB schema 추가
- 새 dependency 추가

## 관련 파일

- [`base.py`](../../src/invest_bot/strategy/base.py)
- [`golden_cross.py`](../../src/invest_bot/strategy/golden_cross.py)
- [`strategy_registry.py`](../../src/invest_bot/backtest/strategy_registry.py)
- [`adapters.py`](../../src/invest_bot/backtest/adapters.py)
- [`persistence.py`](../../src/invest_bot/backtest/persistence.py)
- [`generate_golden_cross_signals.py`](../../src/invest_bot/jobs/generate_golden_cross_signals.py)
- [`generate_backtest.py`](../../src/invest_bot/jobs/generate_backtest.py)
- [`run_backtest.py`](../../src/invest_bot/jobs/run_backtest.py)
- [`run_backtest.py`](../../scripts/run_backtest.py)
- [`streamlit_backtest.py`](../../src/invest_bot/dashboard/streamlit_backtest.py)


## 연구 HTML 탐색 개선 (2026-10-14 완료)

슬라이딩·다중 전략 보고서의 모든 표는 헤더 클릭/Enter로 열 정렬을 지원한다. 기간 길이·평가 날짜·전략을 선택하면16종목의 같은 조건 결과와 보유/ETF 대비 수익률 차이를 비교하고 종목명·코드로 검색할 수 있다. 기본은 최신20거래일·모멘텀 단독이며 종목 상세로 이동/자동 펼침과 상세 목록 검색도 지원한다. 원본18,496개 평가값을 보존한 표시 기능으로 백테스트 규칙과10/13 데이터 기준일은 유지한다.

[생성기](../../scripts/render_rolling_backtest_report.py), [회귀](../../tests/test_rolling_report_renderer.py)를 보완했다. 신규3개/관련24개·기본893 passed / 2 deselected / 32 warnings, 실제 브라우저 전체1,156개 기간/전략 전환·음수/결측 정렬·검색/기존 필터 병용·모바일·ZIP 상대경로를 확인했다. 상세는 [연구 검증 기록](#슬라이딩-연구-검증-범위)을 따른다. G08c 조합 설정 재로드와 운영 배포는 별도 범위다.


## 실적 발표·미국 시장 영향 연구 (2026-10-19)

사용자 요청으로 [별도 연구 잡](../../src/invest_bot/jobs/earnings_us_research.py), [CLI](../../scripts/run_earnings_us_research.py), [HTML 생성기](../../scripts/render_earnings_us_report.py)를 추가했다. 조사일은10/19이며 국내 가격/기존 백테스트는10/13까지다. 15기업(현대차 보통주·우선주 공통 실적)의 분기 실적·잠정 여부·매출/영업이익 YoY와 실제 공개일을 표시한다. 금융주는 그룹 분기 순이익으로 분리하고 컨센서스·EPS 조정 미수집을 명시한다. 발행사/공시 원문을 확인한 발표일51건은 불완전한 표본(`calendar_complete:false`)이다.

FRED 5시리즈의 원자료 종료일은10/15~10/16이고,10/13 한국장 분석에 실제 연결한 미국 관측은 지수/VIX10/12·10년금리10/9다. 미국17:00 ET를 종가 관측 가능 시각으로 가정하며 한국09:00 이전 값만 사용한다. 한국 휴장 사이 미국 변동은 누적, 미국 휴장으로 새 종가가 없으면 구간 변화0,4일 초과 오래된 자료는 결측으로 처리한다. 실제 과거 FRED 게시/정정 시각을 검증한 것은 아니다. 단순 상관·β·R²와 당일 KODEX200 통제 후 잔여 상관은 설명 통계로만 읽는다.

4개 원전략(모멘텀·추세 필터·모멘텀/추세 AND·모멘텀/추세/수급 진입합의·청산우선)에 기존/미국/실적/결합4조건을 적용했다. 미국 개장간 누적 S&P500−1% 이하 또는 결측은 해당일 매수신호를 보류한다. 실적은 발표 날짜를 완전히 지난 뒤3개 국내 거래일의 매수신호를 보류한다. 매도 신호·다음 종가 체결·편도0.10% 비용·종료 청산은 유지하고, 이전 신호로 이미 결정된 주문은 취소하지 않는다. 최신 실적 성장률을 과거 전체 구간에 소급 적용하지 않았다.

68개 기간×16종목×4전략×4조건17,408개 결과, 포트폴리오1,088개를 생성했다. 원본4전략은 모든 종목/기간의 수익률·MDD·거래 수·보유 비중이 이전 결과와 일치했다. 별도 cash/share ledger로17,408종목·1,088포트폴리오의 종료자산/MDD/거래/보유와34,165개 거래를 검산했다. 원전략 AND 전체비용후83.76%→결합83.06%, MDD19.63%→19.58%로 추가 조건이 수익을 일관되게 높이지 않았다.

[분석 회귀](../../tests/test_earnings_us_research.py)13개와 [렌더러 회귀](../../tests/test_earnings_us_renderer.py)2개를 추가했다. 관련18 passed(기존 렌더러3개 포함), 공유 작업트리 기본953 passed / 2 deselected / 32 warnings,27.87초(2026-10-19)를 확인했다. 브라우저에서272개 기간/전략 선택과4,352개 종목 비교행의4조건17,408개 수치,6개 요인 비교 기간·검색·정렬·상세 펼침·390px 넘침 없음·JS오류0을 검증했다.

HTML/ZIP/근거 데이터는 `data/`에 저장하며 기존 Git 제외를 유지한다. 원문·수집 원자료·시간 정렬/상관·발표 전후·종목/포트폴리오 결과·독립 거래 원장을 보존한다. 모형의 미래 검증·전체 과거 실적 캘린더·발표 전 컨센서스·실제 최초 공개시각·전체 EPS/지원금 조정은 남은 범위다. G08c 및 운영 배포와 분리한다.

## 연구 보고서 최신 입력 갱신 (2026-10-24)

사용자 요청으로 국내16종목과 KODEX200의 가격을2024-10-14~2026-10-23 전체 구간에서 재조회하고, 기존 수급 이력과9/21~10/23의 새 수급을 중복 수량 대조 후 연결했다. CSV만 저장했으며 DB·주문·전송·운영 배포는 수행하지 않았다. 원시494개 거래일·공통 준비 이후435개를 사용한다. 이전 저장본과 중복 날짜10/13에서33셀(17증권의 종가·고가·거래량 중 일부)이 달라 최신 API 값으로 다시 계산했고 HTML과 `price_revisions.csv`에 공개했다. 변경 원인은 확인하지 않았다. 이전 성과와의 차이를 순수한 추가8거래일 효과로 해석하지 않는다.

연구 잡의486/427 고정 행 수를 제거하고, 종목 간 및 가격·수급 캘린더 일치, 날짜 정렬·유일성, 양의 유한 종가와 최소240개 공통 준비 거래일을 검증한다. 실적 분석의 공통 기간도 rolling 메타데이터와 현재 가격 캘린더를 대조한다. 두 HTML 생성기는 `--report-date`와 실제 입력 기준일을 구분하고 링크·관측 수·표본 수를 입력에서 계산한다. [주간 생성기](../../scripts/render_weekly_trend_report.py)는 달력 주의 시작 이전 마지막 종가를 기준으로 비교하고 수급 누락을0으로 채우지 않는다.

공식 발표 경로15기업을 재확인해 삼성바이오로직스10월21일3분기 실적을 추가했다. 확인된 발표일은52건이며 여전히 불완전한 표본이다. HD현대중공업10월19일 공시는9월 누적 수주로, 분기 손익을 대체하거나 실적 보류 이벤트에 넣지 않았다. FRED 원자료 종료일은 S&P50010/21, 나스닥·SOX10/23, VIX·10년금리10/22다. 10/23 한국 개장에 실제 연결한 관측은 S&P50010/21·나머지10/22이며, 미래 미국10/23 종가는 과거 한국장에 넣지 않았다. 컨센서스·과거 최초 게시 시각·EPS 조정·미래 독립 검증은 미완료다.

17모델×68기간×16종목18,496개 결과·포트폴리오1,156개를 생성했다. 별도 검산으로67,125거래의 다음 종가 체결/수익 복리, 선택 구간239,360개 평가행의 현금·주식 수량, 자금 분할·MDD·시간순 선택300거래일을 확인했다. 실적·미국4조건17,408종목·1,088포트폴리오도88입력 해시 및 별도33,775거래 원장과 대조했다. 전체 비용 후 모멘텀·추세 AND79.83%→결합79.29%, MDD21.35%→21.23%로 추가 보류가 수익을 일관되게 높이지 않았다.

날짜·캘린더·휴장 주간 기준가·수급 누락·동적 렌더링 관련49개를 통과했다. 공유용 경로 검사에서 탐색 UI의 `stock-` ID가 종목으로 잘못 연결되는 문제를 발견해6자리 종목 상세만 연결하도록 보완하고 회귀로 재현·검증했다. 실제 브라우저에서 rolling1,156개 선택과18,496개 원본 수치, 실적272개 선택·4,352비교행의4조건, 주간16종목의 검색·정렬·상세·390px 넘침 없음·JS오류0을 확인했다. 최종 공유 작업트리 기본 suite는2026-10-24에1,011 passed /2 deselected/32 warnings,39.46초다. 동시 대시보드 변경이 있는 작업트리의 결과이며 그 변경의 별도 QA를 대신하지 않는다.

산출물은 `data/reports/`의 `rolling-mixed-backtest-2026-10-24.html`, `earnings-us-impact-2026-10-24.html`, `weekly-trend-2026-10-24.html` 및 통합 ZIP 두 이름이다. ZIP397파일·HTML4개·내부 링크/앵커159개·CRC 검증을 통과했다. 보고서와 원천/검산 자료의 Git 제외, 기존10/13·10/19 산출물 보존, G08c 및 개선 순서는 유지한다.
