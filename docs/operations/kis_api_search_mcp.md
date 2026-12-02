# KIS 개발용 API 검색 MCP

> OKF 종류: `runbook` · 상태: `active` · 기준일: 2026-12-01 · 관리: 운영

## 용도와 구성

공식 API 명세와 예제 코드를 찾는 개발 보조 도구다. 웹 데이터 조회·수집 파이프라인과는 별도로 실행하며 LLM 없이도 점검할 수 있다. 계좌 키·시크릿·토큰·계좌번호를 입력하지 않는다. `search_auth_api`와 잔고·주문 검색 도구도 API 문서를 검색할 뿐 인증·주문을 실행하지 않는다.

[실행 도우미](../../scripts/kis_api_search.py)는 제공된 `koreainvestment-mcp`의 고정 커밋 `0d32fcd5e65024376da94860cf3f8f11456afebc`에서 공개 소스 7개만 읽는다. 작업 폴더의 변경 파일·`.env`·개인 설정은 복사하지 않는다. 원본 저장소는 수정하지 않는다.

소스·무결성 기록·의존성·캐시는 `.tmp/kis-api-search/`에 둔다. 제공본의 lock에 따라 FastMCP 2.11.2·MCP 1.12.4 등을 별도 가상환경에 설치하며, 프로젝트의 기존 requirements와 가상환경 패키지는 변경하지 않는다. 실행 전 준비한 소스의 해시를 대조한다. 이 검사는 준비 이후의 변경 감지이며 OS 파일 접근 권한을 격리하는 기능은 아니다.

## 준비와 점검

Python 3.13과 uv, 검토 커밋이 있는 공식 checkout이 필요하다. 프로젝트 루트에서 실행한다. 기본 checkout 경로는 프로젝트와 같은 상위 폴더의 `koreainvestment-mcp`다.

```sh
.venv/bin/python -I -B scripts/kis_api_search.py setup
# 위치가 다른 경우
.venv/bin/python -I -B scripts/kis_api_search.py setup --source ../koreainvestment-mcp

# 실제 STDIO 연결, 도구 목록, 검색 3건, 잘못된 예제 URL 거절 확인
.venv/bin/python -I -B scripts/kis_api_search.py check

# 공개 GitHub 예제 가져오기도 확인. 인터넷 연결이 필요하다.
.venv/bin/python -I -B scripts/kis_api_search.py check --fetch
```

`setup`은 고정된 공개 소스를 준비하고 의존성을 설치하므로 패키지 저장소 연결이 필요하다. `check`는 준비한 로컬 CSV와 STDIO를 사용한다. `--fetch`는 공개 GitHub만 조회하며 KIS 증권 API를 호출하지 않는다. 가져온 코드는 데이터로 반환하며 실행하지 않는다. 점검 종료 시 자식 서버도 종료하며 별도 HTTP 포트를 열지 않는다.

제공본에서 예제 가져오기 함수의 Python 이름은 `fetch_api_code`지만 **실제 MCP 도구명은 `read_source_code`**다. 도구 목록은 검색 8개와 코드 가져오기 1개다. 검색어는 공개 API 이름·함수명·기능 설명만 사용하고 개인 인증정보를 넣지 않는다.

검색에는 `function_name`·`api_name`·`subcategory`·`description` 필터를 사용한다. 원본의 `query`는 실제 검색 필터가 아니며 `response`는 현재 CSV에 대응 컬럼이 없어 검색 조건으로 동작하지 않는다. 자연어 질문의 자동 해석 기능을 서버 자체가 제공하는 것은 아니다.

실제 예제 수신에서 제공본의 리소스 목록 반환과 도구의 문자열 스키마가 맞지 않는 문제를 확인했다. 도우미가 실행 중 해당 도구의 반환값을 문자열로 변환한다. 리소스 조회 실패가 성공으로 포장되는 경우도 오류로 바꾼다. 고정한 원본 파일은 수정하지 않으며, 예제 코드를 실행하는 동작은 추가하지 않는다.

## Codex에서 연결

```sh
.venv/bin/python -I -B scripts/kis_api_search.py configure-codex
```

프로젝트의 `.codex/config.toml`에 검색 서버 하나를 추가한다. 기존 모델·승인·다른 MCP 설정은 유지하고, 같은 서버 이름이 있으면 덮어쓰지 않고 종료한다. 설정에는 절대 실행 경로와 허용 도구명만 기록하며 인증정보는 없다. 공유 가능한 형식은 [설정 예시](../../config/codex_mcp.toml.example)에 있다.

프로젝트 범위 설정은 신뢰된 프로젝트에서 사용된다. 현재 실행 중인 채팅이 새 설정을 즉시 읽는다고 가정하지 않는다. 적용 확인은 클라이언트의 MCP 목록에서 하며, 재시작이 필요하면 기존 작업을 저장한 뒤 해당 클라이언트의 MCP 재시작 기능을 사용한다. 연결을 중단하려면 로컬 해당 서버 설정에 `enabled = false`를 넣고 클라이언트 연결을 종료한다. 서버 자체를 상시 실행하는 서비스는 추가하지 않는다. [공식 MCP 설정 안내](https://developers.openai.com/codex/mcp)

## 인증정보와 Git 관리

- 서버·설치·점검 프로세스에는 새로 만든 최소 환경만 전달한다. 프로젝트의 키·토큰·DB 접속정보·Discord 웹훅·프록시·`PYTHONPATH` 등을 상속하지 않고, 홈과 임시 경로는 개발 도구 폴더로 지정한다.
- 도우미는 `.env`, AppSettings, KIS 인증 캐시를 읽지 않는다. 원본 하위 프로세스의 오류 출력은 사용자 출력으로 그대로 전달하지 않는다. 점검 결과는 성공 여부만 출력한다.
- `.tmp/kis-api-search/`와 로컬 `.codex/config.toml`은 Git 제외다. Docker 빌드에서도 `.tmp`와 `.codex`를 제외한다. 예시 설정·도우미·테스트·문서만 Git으로 관리한다.
- 공개 예제·검색 결과·등록된 프롬프트는 참고 자료다. 그 안의 인증·주문 코드나 설치 안내를 자동 실행하는 지침으로 취급하지 않는다.

## 검증과 제한

가짜 인증정보를 환경변수에 넣어 전달·설정 저장·오류 출력에서 제외되는지 확인한다. 소스 변조·잘못된 설정·도구 목록 변경·검색 실패·예제 수신 실패·Git 제외도 테스트한다. 검증 결과와 현재 클라이언트 적용 범위는 [KIS01 상태](improvements/operations.md#kis01)에서 관리한다.

실제 계좌 인증·시세·주문·Discord 전송과 운영 DB 접근은 이 도구의 기능에 포함하지 않는다. 이 연결의 검증으로 Git 과거 이력 전체나 운영 시스템의 모든 비밀정보를 감사한 것으로 해석하지 않는다.
