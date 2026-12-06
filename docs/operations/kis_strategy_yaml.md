# KIS 전략 YAML 검사와 오프라인 백테스트

> OKF 종류: `runbook` · 상태: `active` · 기준일: 2026-12-02 · 관리 역할: 퀀트

## 용도와 인증정보 구분

KIS02는 인증정보가 없는 `.kis.yaml` 전략 정의를 기존 `golden-cross` 전략과 이동평균 기간으로 변환한다. 저장된 가격 CSV를 명시하면 기존 adapter와 runner로 신호·거래·요약을 계산한다. KIS API 호출·인증·수집·주문·운영 DB 저장·외부 Python 생성/실행은 이 경로에 없다. 추가 패키지는 필요하지 않다.

API로 수집한 자료를 사용할 수 있지만 자료 수집과 백테스트는 별도 단계다. 이번 구현은 로컬 파일용 CLI이며 웹 YAML 업로드나 Lean 연결을 추가한 것은 아니다.

| 파일 | 내용과 관리 |
| --- | --- |
| [`config/strategies/golden_cross.kis.yaml`](../../config/strategies/golden_cross.kis.yaml) | 공유 가능한 전략 예제. 이동평균 기간·교차 조건·비활성화한 리스크만 포함 |
| `kis.yaml`, `kis_devlp.yaml` 및 yml 변형 | 키·시크릿·계좌정보가 들어갈 수 있는 개인 인증 설정. Git과 Docker 빌드 입력에서 제외 |
| `.env`, `config/kis_credentials*.yaml` | 기존 인증 설정. 계속 Git 제외 |

파일 이름만으로 내용의 안전성을 보장할 수 없다. 전략 예제에 키·토큰·계좌번호를 추가하지 않는다. 인증 필드 등 미지원 필드는 거절하며, 원본 YAML·자유 서술 메타데이터·입력 경로를 결과에 복사하지 않는다. 해시와 검증된 전략 ID·기간만 기록한다. `.gitignore`는 이미 추적된 파일을 자동 제거하지 않는다.

## 실행

프로젝트 루트에서 실행한다. 기본은 **검사만** 하며 가격 파일·계좌·DB를 읽거나 결과 폴더를 만들지 않는다.

```bash
.venv/bin/python scripts/run_kis_backtest.py config/strategies/golden_cross.kis.yaml
```

출력은 `mode: validate`, 변환 버전, 원본 SHA-256, `strategy_id: golden-cross`, `short_window: 5`, `long_window: 20`이다. 기간은 예제의 `params.*.default`를 수정한다. 최적화나 명령행 기간 덮어쓰기는 지원하지 않는다.

실제 계산은 세 옵션을 모두 명시해야 한다. `prices.csv`는 사용자가 준비한 기존 파일 경로이며 이 명령이 수집하지 않는다. 출력 폴더는 아직 존재하지 않아야 한다.

```bash
.venv/bin/python scripts/run_kis_backtest.py config/strategies/golden_cross.kis.yaml \
  --prices-csv prices.csv --symbol 005930 \
  --output-dir data/backtests/kis02-first-run
```

가격 입력에는 `date`와 `close`가 필요하다. 날짜는 `YYYY-MM-DD`, 종가는 유한한 양수, 한 종목의 거래일은 고유해야 한다. 빈 입력·무효 값·중복 날짜는 실패하며 행을 임의로 버리지 않는다. CSV에 여러 종목을 섞지 않는다. `--symbol`은 결과 식별자이며 입력 종목을 외부 조회로 인증하지 않는다. 수정주가 여부도 입력 자료에서 확인한다.

날짜순으로 정렬하고 CSV의 기존 이동평균·저장 신호는 사용하지 않는다. 종가에서 SMA를 다시 계산하며 기간 전체가 쌓이기 전에는 관망한다.

| 출력 파일 | 의미 |
| --- | --- |
| `signals.csv` | 기존 adapter가 생성한 관망·매수·매도 신호 |
| `trades.csv` | 기존 runner의 거래 내역 |
| `summary.csv` | 기존 runner의 요약 |
| `manifest.json` | YAML·가격 원본 SHA-256, 변환 버전, 실제 기간, 입력 범위, 엔진·계산 가정 |

네 파일을 함께 보존해야 입력·설정을 추적할 수 있다. 기존 결과 폴더는 덮어쓰지 않는다. 권장 경로 `data/backtests/`는 기존 Git 제외 대상이며 다른 출력 경로는 별도로 확인한다. 대시보드의 기존 실행 이력 DB에는 자동 등록되지 않는다.

## 최초 지원 범위

공식 `open-trading-api` 커밋 `b0a0d33b7e5f863a8f3c6790f50adb840829c806`의 [파일 스키마](https://github.com/koreainvestment/open-trading-api/blob/b0a0d33b7e5f863a8f3c6790f50adb840829c806/backtester/kis_backtest/file/schema.py)와 [SMA 예제](https://github.com/koreainvestment/open-trading-api/blob/b0a0d33b7e5f863a8f3c6790f50adb840829c806/backtester/kis_backtest/file/templates/sma_crossover.kis.yaml)를 기준으로 일부만 지원한다.

| 항목 | 허용 범위 |
| --- | --- |
| 루트 | 문자열 `version: "1.0"`, `metadata`, `strategy` 필수. `risk` 선택 |
| 메타데이터 | `name` 필수, `description`·`author`·`tags`·`created_at`·`updated_at` 선택. 설명용으로만 검사하며 결과에 복사하지 않음 |
| 전략 | `id: sma_crossover`, category는 생략 또는 `trend` |
| 지표 | `sma` 두 개, 별칭 `fast`·`slow`, 출력은 생략 또는 `value`. `name`은 설명용 선택 필드 |
| 기간 | 정수 리터럴 또는 `$fast_period`·`$slow_period` 참조. 정의는 `type: int`·`default` 필수, `min`·`max`·`description` 선택. 선언한 변수는 모두 사용해야 함 |
| 유효 기간 | 기존 엔진의 `2≤fast≤30`, `3≤slow≤120`, `fast<slow`. 선언의 min/max는 default 유효성 검사에 사용하며 탐색 실행은 하지 않음 |
| 진입·청산 | 각각 하나의 조건. fast `cross_above` slow로 진입, fast `cross_below` slow로 청산. 한 조건에 대한 `AND`·`OR` 모두 허용 |
| 리스크 | 생략·null·빈 객체 또는 `stop_loss`·`take_profit`·`trailing_stop`의 `{enabled: false}`만 허용 |
| YAML | UTF-8 최대 64 KiB, 중첩 최대 16단계. 중복 키·anchor/alias·다중 문서·실행용 태그 거절 |

지원하지 않는 지표·필드·조건·계산식·포지션 크기·활성 손절/익절/트레일링은 이유와 함께 실패한다. 기본값으로 바꾸거나 조용히 무시하지 않는다. 공식 SMA 예제는 손절·익절이 활성화되어 원본 그대로는 거절된다. 공유 예제는 그 차이를 명시하고 비활성화한 전략이다.

## 계산 가정과 검증

교차는 기존 `GoldenCrossStrategy`의 엄격한 부등호를 따른다. 이전 평균이 같았거나 현재 평균이 같은 경우 교차로 보지 않는다. 매매는 다음 행의 종가, 마지막 보유분은 최종 종가로 청산하며 비용·세금·슬리피지·배당은 반영하지 않는다. 2026-12-06 [KIS03](lean_backtest_comparison.md)에서 고정 Lean 이미지의 8가상 사례를 비교했다. 신호·거래는 일치했고 정수 수량의 잔액에 따른 평가 차이는 따로 설명했다. 모든 입력·외부 프리셋의 동일성을 보장하지 않는다.

[변환기](../../src/invest_bot/backtest/kis_strategy.py) · [실행 작업](../../src/invest_bot/jobs/run_kis_backtest.py) · [회귀 테스트](../../tests/test_kis_strategy_file.py)

2026-12-02 구현 전 모듈 미구현 실패를 확인한 뒤 신규 66개, 기존 adapter·기간·저장 신호·날짜·generator·registry를 포함한 관련 225개가 통과했다. 고정 가격의 기대 신호·다음 종가 체결, 미지원/위험 입력 거절, 원문 비공개, 해시 추적·덮어쓰기 차단을 확인했다. 메인의 오프라인 검증이며 독립 QA·실제 계좌·외부 Lean 실행을 뜻하지 않는다. 전체 회귀 결과는 [담당 작업 기록](improvements/quant.md#kis02)을 따른다.

개인 설정·운영 자료를 제외한 격리본에서 기본 2,454개 통과·2개 제외·기존 경고 51개를 확인했다. 실제 CLI 검사·가상 가격 120행 실행과 4파일 출력도 통과했다. 신규 회귀만 재현하려면 `python -m pytest -q tests/test_kis_strategy_file.py`를 사용한다.
