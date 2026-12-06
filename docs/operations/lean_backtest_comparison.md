# Lean과 기존 백테스트 비교

> OKF 종류: `runbook` · 상태: `active` · 기준일: 2026-12-06 · 관리 역할: 퀀트·QA

## 용도

KIS03은 같은 골든크로스 전략과 저장 가격을 기존 엔진과 QuantConnect Lean에서 계산하고 신호·거래·날짜별 평가금액을 비교한다. 공식 KIS 예제의 Docker 실행 방식을 참고하되, 현재 프로젝트의 계산 조건을 명시한 정적 Lean 알고리즘을 사용한다. 공식 빌더의 모든 프리셋이나 주문 기능을 도입한 것은 아니다.

기본 명령은 입력과 기존 엔진 결과만 준비한다. `--run-lean`을 붙여야 별도의 Lean 컨테이너를 실행한다. KIS 키·토큰·계좌번호, 가격 수집, 운영 DB, 웹 실행 이력은 사용하지 않는다. `.kis.yaml`에는 [KIS02 지원 범위](kis_strategy_yaml.md)를 적용하며 YAML에서 Python을 생성하지 않는다.

## 실행 환경

최초 지원 환경은 Docker의 **Linux arm64**, Lean `2.5.0.0`이다. 공식 이미지는 아래 digest로 고정한다. 일반 Python requirements에 Lean이나 새 패키지를 추가하지 않는다. 이미지 준비에는 공개 레지스트리 접속과 디스크 공간이 필요하며 실제 백테스트 컨테이너는 네트워크를 차단한다.

```bash
docker pull quantconnect/lean@sha256:4971ad9b2d46a9c3871b459b52b6f5ca18bb4c7f9cd1fa4dad802ccca4965a05
```

실행은 `--pull=never`, 네트워크 없음, 읽기 전용 루트 파일시스템, 추가 권한 없음, 프로세스·메모리·CPU 제한을 사용한다. 새 실험 폴더의 검증된 네 입력 파일과 별도 결과 폴더만 연결한다. 프로젝트 전체·사용자 홈·개인 설정·Docker 소켓은 컨테이너에 연결하지 않는다. Docker 클라이언트도 새 빈 설정 폴더와 로컬 소켓을 사용하고 인증·DB·프록시 환경변수를 상속하지 않는다. 기존 서비스나 시작·종료 스크립트와 분리된 선택 실행이다.

## 가상 자료로 실행하기

프로젝트 루트에서 실행한다. [예제 전략](../../config/strategies/golden_cross.kis.yaml)은 이동평균 5일·20일이며, [가상 가격 120행](../../tests/fixtures/kis03_synthetic_prices.csv)은 실제 종목 시세가 아니다. `--symbol`은 결과 식별자이며 자료의 실제 종목을 외부 조회로 확인하지 않는다.

준비만 수행하는 예제:

```bash
.venv/bin/python scripts/compare_lean_backtest.py config/strategies/golden_cross.kis.yaml \
  --prices-csv tests/fixtures/kis03_synthetic_prices.csv --symbol 005930 \
  --initial-cash 2100 --output-dir data/backtests/kis03-prepared
```

실제 Lean 비교는 새 폴더를 지정한다:

```bash
.venv/bin/python scripts/compare_lean_backtest.py config/strategies/golden_cross.kis.yaml \
  --prices-csv tests/fixtures/kis03_synthetic_prices.csv --symbol 005930 \
  --initial-cash 2100 --output-dir data/backtests/kis03-run --run-lean --timeout 120
```

기존 폴더를 덮어쓰거나 실패한 실행의 결과를 재사용하지 않는다. 재실행은 새로운 출력 폴더를 사용한다. `--timeout`은 실제 실행에 적용되는 1~600초 한도다. 기본 백테스트 테스트와 이 명령은 Docker 검증을 자동 시작하지 않는다.

## 결과 읽기

| 파일·폴더 | 의미 |
| --- | --- |
| `algorithm/` | 정적 `main.py`, 정규화 가격, 검증된 기간·현금·날짜 설정, Lean 설정. 추가 파일·하위 폴더·링크가 있으면 실행 거절 |
| `invest_bot_signals.csv`, `invest_bot_trades.csv`, `invest_bot_equity.csv` | 기존 adapter·runner의 고정 참조 결과 |
| `lean/`, `lean.log` | Lean 자체 결과·주문 이벤트·로그와 비교용 관측 자료 |
| `comparison.html` | 신호·거래·평가 일치 여부, 두 평가곡선, 계산 가정·차이 상세 |
| `comparison.json`, `equity_comparison.csv` | 비교 요약과 모든 날짜의 두 평가금액·차이 |
| `manifest.json` | 입력·전략·로컬 코드·알고리즘 SHA, 고정 이미지/실제 image ID·런타임 버전, 실행 상태 |
| `comparison.complete` | 마지막에 게시하는 완료 표식. manifest·JSON·HTML·평가 CSV 4파일의 SHA-256 |

**`manifest.status`가 `completed`이고 완료 표식의 네 해시가 모두 맞을 때만 완료본으로 읽는다.** `prepared`는 Lean 미실행이며, `failed`·`interrupted`는 미완료다. 결과 불일치가 있어도 비교 실행 자체는 `completed`일 수 있다. 각 일치 항목을 함께 확인한다.

실행 시도는 `lean_execution_attempted`, 실제 결과를 검증한 실행은 `lean_executed=true`로 구분한다. 시간 초과나 잘못된 결과로 실행 여부를 확정할 수 없으면 `lean_executed=null`이다. 시간 초과·사용자 중단에는 자체 생성 컨테이너 이름만 정리하며 이름과 정리 상태·반환 코드를 보존한다. 정리 확인이 실패하면 별도 오류를 반환한다. 기존 컨테이너를 일괄 중지하지 않는다.

보고서들은 임시 영역에서 모두 완성한 뒤 게시한다. 실패 시 부분 보고서와 완료 표식을 제거하고 실패 상태를 남긴다. 전원 단절이나 저장장치 자체 장애의 완전한 내구성 보장은 검증하지 않았다. 권장 출력 경로 `data/backtests/`는 Git 제외 대상이다. 다른 출력 경로는 별도로 Git 관리 범위를 확인한다.

## 계산 가정과 차이

| 항목 | 비교 조건 |
| --- | --- |
| 전략 | SMA 전체 기간 준비 후 이전·현재 값 모두 엄격한 부등호로 교차 판단. 동률은 교차 아님 |
| 체결 | 신호 다음 **제공 가격 행**의 종가. 마지막 새 매수 신호는 미체결, 마지막 보유분은 최종 종가 청산 |
| 날짜 | 입력의 고유한 날짜를 그대로 사용. 커스텀 증권은 항상 개장, 빈 날짜 채우기 없음 |
| 가격 | 제공한 종가 그대로. 기업행동·수정주가·배당·환율 처리는 추가하지 않음 |
| 비용 | 수수료·세금·슬리피지 0 |
| 기존 수량 | 소수 수량으로 전액 재투자 |
| Lean 수량 | 십진 값으로 `floor(현금/종가)` 정수 수량 매수, 남은 현금 보존 |
| 허용 오차 | 거래 가격·거래 수익률 차이 `1e-8`, 평가금액 차이 `1e-6` 이하 |

따라서 같은 신호·체결 가격이어도 정수 수량의 잔액 때문에 평가금액이 다를 수 있다. 이 차이를 숨기거나 기존 엔진을 변경해 억지로 맞추지 않는다. 보고서와 Lean의 실제 수량·현금 관측값, 주문 이벤트로 원인을 확인한다. 양쪽 모든 입력 날짜를 순서대로 요구하며 공통 날짜만 잘라 비교하지 않는다.

## 검증 기록

2026-12-06 메인이 테스트를 먼저 작성해 모듈 미구현 실패를 확인했다. 기존 `퀀트·백테스트·리포트 개선` 세션이 후보를 읽기 전용 검토해 F1~F5를 재현했고, 메인은 대응 12개 RED 후 보완해 기능 36개를 통과했다. 기존 `QA·독립 검증 체계 개선` 세션을 그다음 순차 실행해 독립 24개·합산 60개를 통과하고 지정 범위를 승인했다. 두 역할의 고정 입력 322파일 SHA·권한은 보존됐다. 새 역할 세션을 만들거나 전문 작업을 병렬로 진행하지 않았다.

메인의 실제 Lean 8건과 QA의 저장 증거 182개 정합성 검사를 구분한다. QA가 Docker를 별도로 실행한 것은 아니다.

| 실제 실행 사례 | 신호·거래 | 평가 |
| --- | --- | --- |
| 기간 2/3·초기 2100 | 일치 | 최대 차이 0 |
| 같은 가격·초기 2101 | 일치 | 정수 잔액에 따른 최대 차이 0.98 |
| 현금 0.3·종가 0.1 매수·0.2 청산 | 일치 | 정확히 3주, 최종 0.6·차이 0 |
| 불규칙 날짜 | 일치 | 차이 0 |
| 동률 뒤 상승 | 일치·무거래 | 차이 0 |
| 준비 기간 미달 | 일치·무거래 | 차이 0 |
| 마지막 날 새 매수 신호 | 일치·무거래 | 차이 0 |
| 예제 기간 5/20·가상 가격 120행 | 일치 | 정수 수량에 따른 최대 차이 61.74193548387075 |

실제 계좌·주문·운영 시세, 공식 백테스터 전체 프리셋, 다른 아키텍처·이미지 버전은 검증하지 않았다. 고정 가상 사례의 계산 검증이며 모든 입력에서 두 엔진이 항상 같다는 보증은 아니다. 전체 회귀와 최종 CLI 결과는 [담당 작업 기록](improvements/quant.md#kis03)을 따른다.

메인의 최종 통합 검증은 325입력 격리본 기본 2,514개 통과·2개 제외·기존 경고 51개다. 위 제공 CSV로 실제 CLI의 준비 전용·Lean 실행·완료 해시·덮어쓰기 거절을 확인했고 검증용 컨테이너는 남지 않았다. 기본 회귀는 Docker를 자동 실행하지 않는다. 신규 회귀는 `python -m pytest -q tests/test_lean_comparison.py tests/test_kis03_independent_qa.py`로 재현한다.

[비교 구현](../../src/invest_bot/backtest/lean_comparison.py) · [정적 Lean 알고리즘](../../src/invest_bot/backtest/lean_algorithm.py) · [기능 회귀](../../tests/test_lean_comparison.py) · [독립 QA](../../tests/test_kis03_independent_qa.py)

공식 근거: [KIS Docker 실행 예제](https://github.com/koreainvestment/open-trading-api/blob/b0a0d33b7e5f863a8f3c6790f50adb840829c806/backtester/kis_backtest/lean/executor.py), [Lean Docker 구성](https://github.com/QuantConnect/Lean/blob/master/Dockerfile), [커스텀 증권의 시간·시장 모델](https://www.quantconnect.com/docs/v2/writing-algorithms/importing-data/streaming-data/custom-securities/key-concepts), [체결 모델](https://www.quantconnect.com/docs/v2/writing-algorithms/reality-modeling/trade-fills/key-concepts).
