# 저장 데이터의 골든크로스·추세 필터 비교

> OKF 종류: `runbook` · 상태: `active` · 담당: 퀀트·QA · 기준: 2026-12-14

## 목적과 범위

기존에 저장한 실제 과거 가격으로 `golden-cross`와 `golden-cross-trend`를 동일 조건에서 다시 실행한다. 기본 설정 5/20과 5/20/60을 고정하며 새 전략·수치 자동 최적화·계좌 주문은 추가하지 않는다. 기존 저장 결과도 같은 자료·기간·비용일 때 재계산 결과와 대조한다. 시장 성과·추천 수치와 원본 시계열은 Git 제외 산출물에서 확인한다.

## 입력 확인

이번 실제 실행은 `data/rolling-backtests/2026-10-24/inputs_manifest.json`으로 확인한 16종목의 가격·지표 CSV를 사용한다. 각 입력 SHA-256을 대조한 뒤 원본 바이트를 별도 입력 폴더의 `{종목코드}_prices.csv`로 복사한다. 날짜와 종가로 계산하고 저장된 이동평균·신호는 새 비교의 입력으로 사용하지 않는다. 원본은 변경하지 않는다.

저장 자료는 2024-10-14~2026-10-23의 종목당494관측이다. 원래 스냅샷에 반영된 10월13일 가격 수정 내역도 출처 기록에 남긴다. 수집·수정 시점이 다른 이전 스냅샷을 섞지 않는다. 분석일과 가격 최종일을 구분하며 신규 수집·토큰 발급·계좌 조회 없이 실행한다.

CLI는 6자리 종목코드의 `_prices.csv`를 읽고 `date`/`close` 또는 KIS 일봉 날짜·종가 열을 해석한다. 날짜 오류·중복·서로 다른 관측 달력·0/음수/비유한 종가와 부족한 구간은 거절한다. 중복 제거·보간으로 입력을 조용히 바꾸지 않는다.

## 공통 계산 조건

| 항목 | 이번 비교의 조건 |
| --- | --- |
| 전략 | 골든크로스 5/20, 매수 추세 필터 5/20/60 |
| 지표 | 같은 전체 종가로 SMA 재계산. 미래 관측 사용 없음 |
| 공통 준비 | 초기59관측은 준비에만 사용. 60번째 관측부터 평가 |
| 평가 기간 | 2025-01-08~2026-10-23, 435관측 |
| 앞 구간 | 첫70%인304관측, 2025-01-08~2026-04-09 |
| 뒤 구간 | 나머지131관측, 2026-04-10~2026-10-23 |
| 초기 자금·체결 | 각 구간 현금100만원부터 독립 실행. 다음 관측일 종가 체결·구간 끝 청산 |
| 비용 | 편도 합산0%·0.1%·0.3%의 가정. 실제 브로커 수수료·세율이 아님 |
| 비교 기준 | 같은 기간·비용 가정의 매수 후 보유. 소수 수량·전액 재투자·배당/현금 이자 없음 |
| 종목 합산 | 종목마다 같은 초기 자금, 재배분 없이 일별 평가금액 평균. MDD도 이 평균곡선에서 계산 |

전체·앞·뒤 구간은 각각 현금에서 시작한다. 앞 구간 포지션이나 미체결 주문을 뒤 구간으로 넘기지 않으며, 이전 가격은 지표 준비에만 사용한다. 독립 구간 수익률을 더하거나 서로 이어진 한 계좌의 수익률로 읽지 않는다.

앞 구간의 편도0.1% 가정 순수익률이 높은 전략을 종목별로 고른다. 동률이면 낮은 MDD, 이어 전략 ID 순서로 결정한다. 뒤 구간 결과는 선택에 사용하지 않고 비용 시나리오가 바뀌어도 선택은 고정한다. 기본 두 설정 중 하나를 고르는 **과거 자료 내 시간 분할 검증**이며 진정한 미래 성과나 최적 수치의 발견을 뜻하지 않는다.

## 실행

```bash
.venv/bin/python scripts/run_golden_trend_study.py \
  --prices-dir data/strategy-comparisons/검증한-입력-폴더 \
  --output-dir data/strategy-comparisons/새-결과-폴더 \
  --reference-results data/rolling-backtests/2026-10-24/results.json

.venv/bin/python scripts/render_golden_trend_study.py \
  data/strategy-comparisons/새-결과-폴더
```

출력은 새로운 폴더를 사용한다. 기존 결과를 덮어쓰지 않으며 입력 검증 실패를 성공으로 표시하지 않는다. 가격 입력 복사본·해시·실행 조건·코드 해시·수치 JSON/CSV와 보고서를 같은 결과 폴더에서 보존한다. `comparison.html`은 외부 리소스 없이 기간·비용·종목을 살펴볼 수 있는 비교 보고서다. 원본 데이터·산출물 폴더는 Git에서 제외한다.

12월12일 실행 결과는 `data/strategy-comparisons/2026-12-12-golden-trend/`에 있다. `comparison.html`에서 평가 구간과 비용 가정을 바꾸고 종목명·6자리 코드로 표를 찾는다. 처음에는 뒤30%·편도0.1% 결과를 표시한다. 전체와 앞 구간도 함께 읽어 특정 구간만으로 성과를 판단하지 않는다. 필터를 바꿔도 앞 구간에서 고른 전략이나 저장된 계산 결과는 바뀌지 않는다.

`manifest.json`은 입력·계산 코드와 핵심7개 산출물의 해시를 기록한다. 원본 스냅샷 연결·가격 수정 범위는 `source-provenance.json`, 이전 신호/성과의 사전 대조는 `reference-preflight.json`, HTML과 추가 증거의 해시는 `report-manifest.json`에서 확인한다. 이 보조 파일들은 핵심 실행 완료 표식인 `comparison.json`과 구분한다. HTML 생성은 핵심7개 파일의 해시가 다르거나 미완료 자료이면 거절한다.

## 저장 결과와 재현성

이전 rolling 연구의 `full / golden-cross` 결과를 새 전체 기간의 동일 비용 시나리오와 대조한다. 수익률·MDD는 수치 오차 허용 범위, 거래 수는 정확한 일치를 확인한다. 날짜·관측 수·입력 조건이 다르면 비교 불가로 표시한다. 신규 추세 필터에는 과거 동일 결과가 없으므로 기존 골든크로스의 재현 범위와 구분한다.

메인은 저장된 골든크로스의 일별 신호도 종목별 날짜·가격·신호와 대조하고, 원본/복사본 해시와 결과별 거래·평가곡선을 별도로 검산한다. 차이를 숨기거나 예전 수치를 새 실행의 결과로 옮기지 않는다.

## 여러 시점 반복 확인 (Q03)

Q02의 한 번뿐인70/30 분할과 별도로, 같은 두 기본 전략을 여러 과거 시점에서 비교한다. 공통 준비 이후 **이전120관측 선택 → 다음60관측 확인 → 60관측 이동**을 기본으로 한다. 선택 구간은 고정 길이로 이동하며 확인 구간은 서로 겹치지 않는다. 확인 자료를 이용해 같은 회차의 선택을 바꾸지 않지만, 시간이 지난 자료는 다음 회차의 선택에 사용할 수 있다.

공통435관측에서는5회·300관측을 확인한다. 첫120관측은 최초 선택에 쓰고 마지막15관측은 완전한 확인 구간을 만들지 못하므로 제외한다. 자료 최종일과 마지막 완성 확인일을 구분하고 제외 날짜/개수를 기록한다. 회차마다 선택·확인 구간은 각각 현금100만원에서 시작하고 포지션·미체결을 넘기지 않는다. 같은 종가의 과거 SMA, 다음 관측일 종가 체결·기말 청산·양쪽 비용·종목별 동일 초기 자본 곡선을 사용한다.

```bash
.venv/bin/python scripts/run_golden_trend_walk_forward.py \
  --prices-dir data/strategy-comparisons/2026-12-12-golden-trend/inputs \
  --output-dir data/strategy-comparisons/새-반복확인-폴더

.venv/bin/python scripts/render_golden_trend_walk_forward.py \
  data/strategy-comparisons/새-반복확인-폴더
```

`--train-observations`와 `--validation-observations`로 관측 수를 명시할 수 있다. 이동 폭은 확인 길이와 같으며 완전한 회차가 없으면 실행을 거절한다. 이 옵션은 실험 조건이지 권장 투자 수치나 자동 최적화가 아니다.

각 회차는 두 고정 전략·매수 후 보유·앞 구간에서 고른 종목별 전략의 포트폴리오를 같은 비용으로 비교한다. `stability.csv`에는 회차 수익률의 평균·중앙값·최저/최고, 최악 회차 MDD, 수익 회차·기본 골든 초과 회차 수·거래 수를 기록한다. **회차 수익률을 합산하거나 복리 연결한 계좌 성과를 만들지 않으며**, 최악 회차 MDD도 전 기간 MDD가 아니다. 학습 창과 확인 창은 같은 데이터의 반복 사용이므로 독립 표본의 통계적 유의성을 보증하지 않는다.

출력은 Q02와 다른 새 폴더다. 원본 복사본·신호 전체와 회차별 거래·평가곡선·선택·성과, 실행 조건/코드 해시를 보존한다. 핵심8개 파일의 해시를 `manifest.json`에 적고 `comparison.json`을 마지막 완료 표식으로 게시한다. HTML의 회차·비용·종목 필터는 저장 수치만 표시한다. Q02의 이전 결과 대조와 Q03의 반복 검증을 구분한다. 현재 구현·검증 상태는 [Q03](improvements/quant.md#q03)을 따른다.

12월14일 실제 실행은 `data/strategy-comparisons/2026-12-14-golden-trend-walk-forward/`에 보존했다. 완성 확인 구간은2025-07-09~2026-09-30이고 이후15관측은 제외했다. `comparison.html`에서 회차·비용·종목을 선택하며, 처음에는 마지막 완성 회차·편도0.1%를 표시한다. `stability.csv`의 회차 통계와 `portfolios.csv`의 회차별 수치를 함께 읽는다. 현재 시장의 최신 자료나 연속 계좌 실적이 아니다.

- [Q03 계산·CLI](../../src/invest_bot/jobs/golden_trend_walk_forward.py) · [실행 스크립트](../../scripts/run_golden_trend_walk_forward.py) · [보고서 생성](../../scripts/render_golden_trend_walk_forward.py)
- [계산 회귀](../../tests/test_golden_trend_walk_forward.py) · [보고서 회귀](../../tests/test_golden_trend_walk_forward_report.py) · [독립 QA](../../tests/test_q03_independent_qa.py)

## 근거와 제약

- [실행·비교 도구](../../src/invest_bot/jobs/golden_trend_study.py) · [CLI](../../scripts/run_golden_trend_study.py) · [HTML 생성](../../scripts/render_golden_trend_study.py)
- [기존 비교·현금 시작](../../src/invest_bot/jobs/backtest_comparison.py) · [기존 비용·평가 함수](../../src/invest_bot/jobs/rolling_backtest_research.py)
- [계산 회귀](../../tests/test_golden_trend_study.py) · [보고서 회귀](../../tests/test_golden_trend_report.py) · [독립 QA](../../tests/test_q02_independent_qa.py) · 최신 상태: [Q02](improvements/quant.md#q02)

실제 시장 성과 수치는 Git 제외 보고서에서 확인한다. 고른16종목의 과거 표본이며 시장 전체 대표성·생존자 편향·배당·실제 체결 수량/호가·실제 비용·수정주가의 당시 공개 가능성을 보증하지 않는다. 신규 수집·KIS 실계좌/모의 주문·운영 DB 쓰기·웹 추천 기능·배포는 이번 범위 밖이다.
