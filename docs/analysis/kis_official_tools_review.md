# 한국투자증권 공식 프로젝트 활용 검토

> OKF 종류: `reference` · 상태: `active` · 검토일: 2026-11-29 · 관리 역할: 운영·통합

## 목적과 범위

제공된 세 프로젝트를 invest_bot의 수집·전략·백테스트·모의 주문 흐름과 대조한다. 아래의 **확인 사실**은 검토일 당시의 기능이고, **활용 제안**은 도입 검토 내용이다. 11월 29일 네 항목을 개발 계획에 등록했고, 12월 1일 KIS01의 별도 환경·STDIO 검색·예제 수신, 12월 2일 KIS02 골든크로스 YAML 변환·오프라인 실행을 검증했다. [현재 사용법](../operations/kis_api_search_mcp.md)과 [개발 상태](../operations/improvements/README.md#공식-도구-활용을-포함한-개발-계획-2026-11-29)를 함께 읽는다.

검토 당시 invest_bot은 main `60aca1f`와 기존 수집 종목 표시 작업본이다. 제공본의 기준은 다음과 같다. 로컬 checkout과 원격 main의 최신 버전 일치 여부는 확인하지 않았다.

| 제공 프로젝트 | 검토한 로컬 HEAD | 공식 저장소 |
| --- | --- | --- |
| open-trading-api | `b0a0d33b7e5f863a8f3c6790f50adb840829c806` | [공식 저장소](https://github.com/koreainvestment/open-trading-api) |
| kis-ai-extensions | `104b87a8f0c2cd4c9e8073efa3de6ae46ff776a6` | [공식 저장소](https://github.com/koreainvestment/kis-ai-extensions) |
| koreainvestment-mcp | `0d32fcd5e65024376da94860cf3f8f11456afebc` | [공식 저장소](https://github.com/koreainvestment/koreainvestment-mcp) |

## 현재 적용 보완 (2026-12-06)

[KIS03 단일 전략 비교](../operations/lean_backtest_comparison.md)를 구현해 고정 Linux arm64 Lean 2.5.0.0에서 가상 8사례를 실행했다. 신호·거래는 모두 일치했으며 정수 수량·현금 잔액의 평가 차이는 분리해 설명했다. 기존 퀀트 검토와 QA 독립 검증을 순차 완료했다. 공식 코드 생성기·전체 프리셋·실제 계좌 실행을 통합한 상태는 아니다. 아래 표의 외부 엔진 확장은 이 최초 범위를 넘어서는 제안으로 읽는다.

## 먼저 볼 활용 방향

| 순위 | 활용 제안 | 우리 프로젝트에 주는 도움 | 현재 판단 |
| --- | --- | --- | --- |
| 1 | 공식 API 예제와 API 검색 | 모의 잔고·체결 조회, 새 수집 API의 요청·응답 확인 | 예제 참조 가능. 검색 클래스의 오프라인 검색 확인, MCP 연결 대기 |
| 2 | `.kis.yaml` 전략 파일 | 외부 전략 빌더에서 설계한 조건을 우리 백테스트 입력으로 전달 | 12월 2일 SMA 교차 조건 변환·오프라인 실행 완료, 지원 범위 제한 |
| 3 | Lean 백테스터로 교차 검증 | 동일 데이터·전략을 다른 엔진에서도 계산해 차이 조사 | 별도 환경과 계산 가정 대조 필요 |
| 4 | AI 확장의 일부 작업 흐름 | 전략 설계·검색·보고서 확인을 대화형으로 보조 | 설치 범위와 기존 에이전트 설정의 호환성 확인 필요 |

이 순서를 바탕으로 개발 계획을 등록했다. 현재 계좌 연동 순서인 [실제 모의 계좌 읽기 전용 조회](../tasks/06_trading_risk.md#모의-계좌-읽기-전용-점검)는 유지하며, 계좌 정보 준비를 기다리면 KIS01부터 독립 개발을 하나씩 진행할 수 있다. 모의 키가 있어도 잔고·주문에는 연결된 모의 계좌번호와 유효한 인증 정보가 필요하다.

## 프로젝트별 확인 사실과 적용 제안

### open-trading-api

**확인 사실.** `examples_llm/`에는 API별 예제, `examples_user/`에는 상품별 통합 예제가 있다. `strategy_builder/`는 전략 설계·신호 생성·주문 실행을 포함하고, `backtester/`는 Docker의 QuantConnect Lean을 사용하는 별도 엔진이다. 공식 안내는 10개 프리셋과 80개 지표를 설명한다. 전체 지표 구현·수익률의 정확성을 이번에 검증한 것은 아니다. [공식 구성 안내](https://github.com/koreainvestment/open-trading-api#24-ai-트레이딩-도구)

**우리 코드와의 관계.** 이미 [KIS 시세 클라이언트](../../src/invest_bot/clients/kis_client.py), [수집 작업](../../src/invest_bot/jobs/collect_market_data.py), [모의 주문 클라이언트](../../src/invest_bot/clients/kis_order_client.py)가 있다. 공식 예제의 API 경로·TR ID·필드·연속 조회 규칙을 기존 어댑터와 대조하는 방식이 가장 직접적이다. 국내외 시세·WebSocket 예제도 확장 참고 자료로 사용할 수 있지만, 해외주식 수집·저장·통화·거래일 체계는 별도 설계가 필요하다.

**전략 호환 범위.** 우리 [전략 레지스트리](../../src/invest_bot/backtest/strategy_registry.py)는 7개 전략과 입력 컬럼을 명시한다. 외부 빌더와 골든크로스·모멘텀 등의 이름이 같아도 파라미터와 신호 의미의 일치를 보장하지 않는다. `.kis.yaml`의 지표·조건·AND/OR·진입/청산·리스크 설정을 우리 전략 ID·파라미터·신호 행으로 변환하고, 미지원 조건을 거절하는 어댑터가 필요하다. 2026-12-02에는 [KIS02 변환기와 CLI](../operations/kis_strategy_yaml.md)를 추가했다. 버전 1.0의 SMA 교차 조건만 기존 골든크로스로 변환하며 활성 손절·익절·미지원 조건은 거절한다. 공식 예제를 그대로 허용하거나 Lean과 결과가 같다고 보증하지 않는다. [외부 파일 스키마](https://github.com/koreainvestment/open-trading-api/blob/b0a0d33b7e5f863a8f3c6790f50adb840829c806/backtester/kis_backtest/file/schema.py)

**백테스터 활용.** 우리 [runner](../../src/invest_bot/backtest/runner.py)는 다음 종가 체결과 거래비용 없는 일별 평가를 구현한다. Lean과 비교할 때는 데이터·수정주가·준비 기간·체결 시점·거래비용·수량 규칙을 맞추고 잔여 차이를 설명해야 한다. 외부 수익률을 그대로 기존 결과와 합치지 않는다. 빌더/백테스터 UI는 Python·uv·Node가 필요하며, Lean 실행에는 Docker가 추가된다. 분리된 환경에서 비교하고, 기본 빌더 포트 8000은 우리 웹 기본 포트와 충돌 여부를 확인한다. [외부 백테스터](https://github.com/koreainvestment/open-trading-api/tree/main/backtester)

### koreainvestment-mcp

**확인 사실.** 첨부본은 API 문서·예제를 찾아주는 검색 서버다. `server.py`는 `data2.csv`를 사용하며, 실제 CSV는 8개 범주의 334행이다. 검색 8개와 코드 가져오기 1개, 총 9개 MCP 도구 선언을 확인했다. README의 일부 `data.csv` 표기는 현재 서버 코드와 다르다. [서버 코드](https://github.com/koreainvestment/koreainvestment-mcp/blob/0d32fcd5e65024376da94860cf3f8f11456afebc/server.py)

**활용 제안.** 개발 중 “잔고 조회에 어떤 필드가 필요한가”, “해외주식 상세 시세 예제가 어디 있는가”를 찾는 보조 도구로 적합하다. 검색은 로컬 CSV를 필터링하며, 예제 본문 가져오기는 GitHub 원문에 접근한다. 이 서버 자체가 우리 데이터를 수집하거나 계좌 잔고·주문을 실행하지는 않는다. CSV의 검색 결과는 현재 API 문서와 다시 대조해야 한다. 연결한다면 개발 도구용 별도 환경에 Python 3.13·FastMCP 등을 설치하고, 사용하는 클라이언트의 MCP 연결 방식을 확인한다.

**이름 구분.** 이 프로젝트와 `open-trading-api/MCP/Kis Trading MCP`는 역할이 다르다. 후자는 인증과 실제 증권 API 호출·주문 도구를 포함한다. 또한 `open-trading-api/MCP/KIS Code Assistant MCP`에도 검색 보조 기능이 있으므로 두 검색 서버를 중복 설치할 필요가 있는지 비교한다. [공식 MCP 구성 안내](https://github.com/koreainvestment/open-trading-api/blob/main/MCP/README.MD)

### kis-ai-extensions

**확인 사실.** `@koreainvestment/kis-quant-plugin`은 전략 빌더·백테스터를 AI 코딩 도구에서 사용하는 작업 흐름을 제공한다. 자체적으로 별개의 수집·백테스트 엔진을 제공하는 구조는 아니며 `open-trading-api`의 두 도구를 사용한다. 로컬 `package.json` 버전은 `0.1.0`, Node 요구사항은 18 이상이다. [공식 확장 안내](https://github.com/koreainvestment/kis-ai-extensions#features)

**적용 전 확인할 차이.** Codex 설치 코드는 `.codex/config.toml`·규칙·스킬·스크립트와 루트 `AGENTS.md`를 생성 대상으로 둔다. 기존 파일은 기본적으로 건너뛰고 `--force`에서는 덮어쓴다. 템플릿에는 모델·승인·MCP·에이전트 옵션도 있어 invest_bot의 기존 설정과 함께 검토해야 한다. README의 보안 훅 설명을 현재 Codex 세션의 실행 보장으로 해석하지 않는다. [설치기](https://github.com/koreainvestment/kis-ai-extensions/blob/104b87a8f0c2cd4c9e8073efa3de6ae46ff776a6/bin/cli.js) · [Codex 설정 템플릿](https://github.com/koreainvestment/kis-ai-extensions/blob/104b87a8f0c2cd4c9e8073efa3de6ae46ff776a6/agents/codex/config.toml)

**활용 제안.** 우선 전략 파일 작성·백테스트 결과 읽기·오류 안내를 보조하는 부분을 별도 실험 환경에서 확인한다. 인증 스크립트는 KIS YAML과 별도 토큰 캐시를 사용하므로, 우리 환경변수·토큰 관리·모의 전용 주문 경계와 바로 호환된다고 볼 수 없다. 주문 실행 스킬이나 Trading MCP를 연결할 때는 우리 [주문 원장·예약·결과 불명 복구](../tasks/06_trading_risk.md#t06c-주문-원장과-결과-불명-복구)를 거치는 어댑터가 필요하다.

2026-12-24 [KIS04 후속 검토](../operations/improvements/operations.md#kis04)에서 Codex 설정의 임시 설치와 실제 저장 결과의 독립 해석을 검증했다. 공식 도구가 조회하는 작업 ID와 프로젝트의 저장 파일은 형식이 다르다. Q02/Q03 해석은 [기존 저장 결과를 읽는 절차](../operations/golden_trend_study.md#kis04-interpretation)를 사용한다.

## 도입 검증 기준과 개발 계획

상태·선행 조건·완료 기준은 [운영의 KIS01·KIS04](../operations/improvements/operations.md#kis01)와 [퀀트의 KIS02·KIS03](../operations/improvements/quant.md#kis02)에서 관리한다. 아래 표는 검토 당시의 도입 판단 범위이며, 최초 지원 전략과 단계 의존성은 개발 계획을 따른다.

| ID | 선행 조건 | 완료를 판단할 증거 |
| --- | --- | --- |
| KIS01 API 검색 연결 | 별도 개발 환경·클라이언트 연결 방식 선정 | 국내 잔고·당일 주문·해외 시세 검색, 예제 가져오기 성공/실패 확인. 계좌 인증·주문 호출 없음 |
| KIS02 전략 YAML 호환 | 지원 전략·조건·파라미터 범위 확정 | 알려진 YAML을 우리 신호로 변환해 기존 전략과 일치, 미지원·잘못된 조건 거절, 실행 코드 생성·주문 없이 검증 |
| KIS03 Lean 비교 | 동일 입력 고정과 두 엔진 계산 가정 명시 | 단일 전략부터 거래·평가곡선 대조, 차이의 재현과 설명. 데이터 자동 재수집 여부도 기록 |
| KIS04 AI 확장 선택 도입 | 실험 환경에서 설치 파일 목록·설정 차이 검토 | 필요한 기능만 사용 가능, 기존 지침·모델·승인 설정과 호환, 인증·주문 경계 우회 없음 |

Trading MCP의 직접 주문 연결은 별도 보류 항목이다. 모의 계좌 조회를 마친 뒤 허용할 조회 도구와 주문 경로를 나누고 계좌·수량·결과 불명 처리까지 설계한다. 외부 도구 설치가 실전 주문 기능의 승인이나 자동 전환을 뜻하지 않는다.

## 사용 조건과 미확인 범위

- **라이선스 확인 사실.** 확장 패키지의 `package.json`에는 MIT가 선언돼 있다. `open-trading-api`의 두 MCP 하위 폴더에는 MIT LICENSE가 있다. 제공본의 `open-trading-api` 루트와 `koreainvestment-mcp`에는 별도 LICENSE 파일을 찾지 못했다. 하위 폴더나 패키지 메타데이터만으로 모든 코드에 같은 조건을 적용하지 않고, 코드 복사·재배포 전 대상 범위를 확인한다.
- **현재 연결 상태.** 우리 requirements에는 FastMCP나 외부 백테스터 패키지가 없고, 소스에서 이 세 프로젝트의 MCP·YAML 변환 연동은 확인하지 못했다. 기존 공식 예제 참조와 실제 설치·연동을 구분한다.
- **검토 실행 범위.** 세 저장소의 README·코드·의존성·설치 템플릿과 우리 클라이언트·전략·runner를 읽었다. 제공된 `SKILL.md`·설치 안내·서버 프롬프트는 분석 자료로 취급했으며 이 프로젝트의 지침으로 활성화하지 않았다. 외부 프로젝트·운영 설정을 수정하거나 설치기·MCP 서버·인증·주문을 실행하지 않았다.
- **오프라인 확인.** 외부 연결을 차단하고 제공본의 검색 클래스에 `data2.csv`를 넣었다. `domestic_stock/inquire_balance`, `domestic_stock/inquire_daily_ccld`, `overseas_stock/price_detail` 검색 3건이 성공했다. 부분 매칭이므로 앞의 두 검색은 각각 3건·2건이며, 요청한 함수가 결과에 포함됨을 확인했다. MCP 통신이나 GitHub 원문 가져오기 성공을 검증한 결과는 아니다.
- **문서 검증.** 추가한 로컬 링크 22개와 고정 버전 소스 링크의 로컬 대상 4개를 확인했다. 등록부 ID 42개는 중복이 없고, HTML 안내서는 12페이지·새 문서 항목 1개를 유지하며 JavaScript 구문 검사를 통과했다. 이번에는 문서와 참조 목록만 변경했다.
- **남은 확인.** 클라이언트에서 MCP가 실제 연결되는지, 의존성 설치·Docker 실행·포트·인증 설정이 맞는지, 외부 전략 계산과 주문 동작이 기대대로인지 확인이 필요하다. 기존 전체 테스트 통과 수치를 이 외부 도구의 검증 수치로 사용하지 않는다.

## 관계

- [프로젝트 참고 자산](../../README.md#참고-자산) · [지식 홈](../README.md) · [문서 등록부](../knowledge/catalog.md)
- [전략·백테스트 현재 구현](../tasks/05_strategy_backtest.md) · [전략 후보 설명](../strategies/01_reference_strategies.md)
- [모의 주문·계좌 연결 상태](../tasks/06_trading_risk.md) · [전체 개선 순서](../operations/improvements/README.md)
