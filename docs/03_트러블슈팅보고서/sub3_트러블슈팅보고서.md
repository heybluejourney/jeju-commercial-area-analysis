# sub3 트러블슈팅 보고서

- 작성: sub3 점포·경쟁 강도 담당, 2026-12-15
- 번호(`S3-01` 등)는 문제 순서다. 같은 원인이 다른 주제 보고서에 있으면 그 번호를 적는다.

| 번호 | 문제 | 상태 |
| --- | --- | --- |
| S3-01 | `127.0.0.1:8000`으로 접속하면 "백엔드 연결 안 됨" 표시 | 해결(`api.js` 수정) |

## S3-01 `127.0.0.1:8000/pages/sub3.html` 접속 시 "백엔드 연결 안 됨" (12/15)

- **현상**: `http://127.0.0.1:8000/pages/sub3.html`로 열면 헤더에 "백엔드 연결 안 됨"이 표시되고, 선택 상자와 차트가 채워지지 않음. 같은 시점에 `curl http://127.0.0.1:8000/api/health`는 `{"status":"ok","database":"ok","aiServer":"ok"}`로 정상 응답함.
- **원인**: 서버 문제가 아니라 접속 주소와 API 호출 주소가 달라서 생긴 CORS 차단이었음.
  1. `frontend/js/common/api.js`의 API 주소가 `http://localhost:8000`으로 고정돼 있었음.
  2. 페이지는 `127.0.0.1:8000`으로 열었는데, 브라우저는 `localhost`와 `127.0.0.1`을 서로 다른 출처로 취급함. 그래서 API 호출이 교차 출처 요청이 됨.
  3. 허용 출처(`core/config.py`의 `CORS_ORIGINS` 기본값)는 `localhost:5500`, `127.0.0.1:5500`뿐이라 `127.0.0.1:8000`은 허용되지 않음. `Origin: http://127.0.0.1:8000`으로 요청해 보니 응답에 `access-control-allow-origin` 헤더가 없었음.
  4. 브라우저가 응답을 막으면 `fetch`가 예외를 던지고, `layout.js`가 이를 "백엔드 연결 안 됨"으로 표시함. `options` 호출도 같은 이유로 실패함.
- **해결**: `api.js`의 기본 API 주소를 고정값 대신 페이지를 연 주소(`location.origin`)로 바꿈. `localhost`와 `127.0.0.1` 어느 쪽으로 접속해도 같은 출처라 CORS 검사를 받지 않음. `window.API_BASE`를 지정하면 그 값이 우선하고, `file://`로 열었을 때만 기존 값(`http://localhost:8000`)으로 돌아감.

  ```js
  const API_BASE = window.API_BASE || (location.protocol.startsWith('http') ? location.origin : 'http://localhost:8000');
  ```
- **영향 범위**: `js/common/api.js`는 공통 파일이라 sub1~sub5 모든 페이지에 적용됨. FastAPI가 화면을 서빙하는 기본 방식(8000번 포트)에서는 동작이 달라지지 않음. 프론트를 다른 서버(예: Live Server 5500번)로 띄울 때는 기존처럼 `window.API_BASE`를 지정하거나 `.env`의 `CORS_ORIGINS`를 설정해야 함.
- **확인 결과**: 수정 직후에는 같은 증상이 계속 보였음. 서버가 내보내는 `api.js`는 이미 수정본이었으므로(`curl`로 확인) 브라우저가 이전 `api.js`를 캐시에서 쓰는 것이 원인이었음. `api.js`는 `main.js`가 import 하는 ES 모듈이라 일반 새로고침이나 Ctrl+F5로는 갱신되지 않았음. 개발자도구에서 Disable cache를 켜고 "캐시 비우기 및 강력 새로고침"을 한 뒤 `http://127.0.0.1:8000/pages/sub3.html`에서 헤더가 정상(DB·AI 상태 표시)으로 나오는 것을 확인함(12/15).
- **재발 방지**:
  - 접속은 `localhost:8000`과 `127.0.0.1:8000` 중 어느 쪽이든 되게 하고, API 주소를 코드에 고정하지 않는다.
  - 공통 JS(`js/common/`)를 고친 뒤에는 개발자도구에서 Disable cache를 켜고 캐시 비우기·강력 새로고침으로 확인한다. 수정이 안 먹은 것처럼 보여도 먼저 캐시를 의심한다(서버가 내보내는 파일은 `curl`로 확인할 수 있다).
  - "백엔드 연결 안 됨"이 보이면 먼저 `curl http://127.0.0.1:8000/api/health`로 서버 상태를 확인한다. 서버가 정상이면 주소·CORS 문제를 의심한다.
  - 같은 증상이 sub5 `S5-07`(Live Server 5500번에서 CORS 목록이 비어 있던 경우)에도 있었다. 출처가 다르면 CORS 검사를 받는다는 점이 공통 원인이다.
