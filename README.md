# 제주 소비 인사이트 대시보드

제주 카드 소비 데이터를 중심으로 공공데이터를 수집·가공하고, LLM API로 주제별 인사이트를 자동 생성해 대시보드로 보여주는 풀스택 서비스입니다.


## 서비스 흐름

```
데이터 수집 → DB 적재 → API 조회 → AI 인사이트 생성 → 대시보드 표시
```

1. 사용자가 대시보드에서 주제, 기간, 지역을 선택합니다.
2. 백엔드가 조건에 맞는 데이터를 집계합니다.
3. 집계값으로 프롬프트를 만들어 LLM API에 보냅니다.
4. 받은 인사이트(요약, 위험 요인, 실행 제안)를 차트와 함께 화면에 보여줍니다.

## 기술 스택

| 구분 | 기술 |
| --- | --- |
| 프론트엔드 | HTML, CSS, JavaScript, Chart.js (PC 화면 기준, 반응형 미적용) |
| 백엔드 | FastAPI (Python) |
| 데이터베이스 | PostgreSQL |
| AI | 팀 제공 LLM API 서버 (내부망) |

## 분석 주제

5명이 주제를 하나씩 맡아 데이터 수집부터 화면 표시까지 직접 구현합니다.

| 폴더 | 주제 | 상태 |
| --- | --- | --- |
| `sub1` | 지역별(읍/면/동 기준) 연간 소비 동향(도민·내국인 관광객·외국인 관광객) | 수집·적재·API·화면 완료 (실제 AI 응답은 팀 토큰 입력 후 확인) |
| `sub2` | 제주음식점 외식물가를 반영한 도민외식 업종분석, 유입대비 소비 지역패턴  | 내비게이션 도착·음식점 세부·외식물가 가공·적재 완료 |
| `sub3` | 점포·경쟁 강도 | 데이터 확인 중 |
| `sub4` | 시간대·요일·연령대별 소비 패턴 | 데이터 확인 중 |
| `sub5` |  제주지역 물가지수 동향 | 데이터 확인 중 |

### sub1 지역별 방문객 소비

- 화면: `frontend/pages/sub1.html` (백엔드 실행 후 http://localhost:8000/pages/sub1.html)
- 분석 기간: 2020.01~2026.09 (BC카드 개인 소비 81개월, 읍면동 43곳 × 방문객 유형 3개 × 업종 5개)
- 조회 조건: 제목 오른쪽 칩 3개
  - **지역**: 제주 전체 → 시 → 권역(6) → 읍면동(43), 읍면동 이름 찾기
  - **기간**: 전체 기간(2020.01~2026.09) 또는 연간(2020.01~12 … 2025.01~12, 2026.01~09)
  - **업종**: 모든 업종, 소매업·음식점업·숙박업·예술스포츠여가업·기타서비스업
- 화면 구성
  1. 방문객 유형(도민·내국인 관광객·외국인 관광객) 구성 띠
  2. 유형별 3칸: 금액, 연도별(연간을 고르면 월별) 막대, 업종 비중, 소비가 많은 읍면동 5곳
  3. 진행 중인 해(2026년 1~9월): 1년이 다 차지 않아 따로 두고 전년 같은 달(2025년 1~9월)과만 비교
  4. 제주도 소비 지도(해안 6 · 중산간 1 · 부속 섬 1 구역, 읍면동을 누르면 그 지역으로 이동)
  5. AI 인사이트 · AI에게 질문하기
  6. 자세히 보기(접기): 핵심 지표, 월별 소비 추이, 월별 방문객, 업종 구성, 지역 비교, 읍면동 표, 방문 대비 소비 지수
- API: `GET /api/sub1/options`, `GET /api/sub1/overview`(기간), `GET /api/sub1/summary`(연도 상세), `GET /api/sub1/insight`, `POST /api/sub1/chat`
- 백엔드가 꺼져 있으면 같은 계산을 하는 예시 데이터로 화면을 그립니다(`?data=sample`로 직접 볼 수 있음).
- 문서: 설계 `docs/01_서비스기획_아키텍처설계서/sub1.md`, 실행·검증 `docs/02_구축운영가이드/04_sub1_서버실행_검증가이드.md`

## 데이터 출처

- [공공데이터포털](https://www.data.go.kr) - 제주특별자치도 카드 소비 오픈API, 소상공인시장진흥공단 상가(상권)정보
- [KOSIS 국가통계포털](https://kosis.kr) - 소비자동향조사(한국은행, 지역별) (sub5)
- 제주데이터허브 - 읍면동·연령대별 카드 소비 (확인 중)
- [제주관광빅데이터플랫폼](https://data.ijto.or.kr/bigdata/index.do)
  - sub1: [제주 지역별 소비(BC카드 개인/업종별)](https://data.ijto.or.kr/prog/dataPick/bigdata/sub02/view.do?regSn=27#BC카드), 제주 지역별 방문객(읍면동), 월간 전체 소비 추이
  - sub2: 내비게이션 도착, 제주 소비 음식점 세부
- [행정안전부 지방물가정보](https://www.mois.go.kr/frt/sub/a02/lpid020101/screen.do) - 개인서비스(외식비) 시도별 9개 메뉴 가격 (원출처 국가데이터처)

데이터별 상세 정보는 [CLAUDE.md](CLAUDE.md#데이터-출처)를 참고하세요.

## 폴더 구조

```
AICommericalAreaAnalysis/
├── backend/      # FastAPI 백엔드 (app: API 서버, collectors: 데이터 수집·가공·적재)
├── database/     # PostgreSQL 스키마 (DDL)
├── data/         # 수집 원본·가공 데이터 (git 제외)
├── frontend/     # 대시보드 (HTML + CSS + JS, Chart.js)
└── docs/         # 설계서, 운영 가이드, 트러블슈팅 보고서, 발표 자료
```

자세한 구조와 계층별 역할은 [CLAUDE.md](CLAUDE.md#프로젝트-폴더-구조)에 있습니다.

## 시작하기

1. 저장소 클론
   ```bash
   git clone https://github.com/rudgns6490/AICommericalAreaAnalysis.git
   cd AICommericalAreaAnalysis
   ```
2. 가상환경과 의존성 설치 (`backend` 폴더에서)
   ```bash
   cd backend
   python -m venv .venv
   .venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. 환경변수 설정: 프로젝트 루트의 `.env.example`을 같은 위치의 `.env`로 복사하고 값을 채웁니다. 환경변수 파일은 루트의 `.env` 하나만 쓰며, 백엔드·수집·마이그레이션 스크립트가 모두 이 파일을 읽습니다.
   - `AI_TEAM_TOKEN`: 팀에 지급된 AI 서버 토큰
   - `DATABASE_URL`: PostgreSQL 접속 정보 (비워 두면 서버는 뜨지만 DB를 쓰는 API는 503)
   - `DATA_GO_KR_API_KEY`, `KOSIS_API_KEY` 등: 공공데이터 API 인증키
4. 백엔드 서버 실행 (`backend` 폴더에서)
   ```bash
   uvicorn app.main:app --reload
   ```
   - Swagger 문서: http://localhost:8000/docs
   - 상태 확인: http://localhost:8000/api/health → `{"status":"ok","database":"ok","aiServer":"ok"}`
5. 프론트엔드 실행: VS Code Live Server로 `frontend/index.html`을 엽니다 (`http://localhost:5500`).
   ES 모듈을 쓰므로 파일을 더블클릭(`file://`)해서 열면 동작하지 않습니다.
6. 테스트 (`backend` 폴더에서): `pytest tests`
7. 데이터 수집·적재: 주제별 `backend/collectors/subN/`의 안내를 따릅니다.

> ⚠️ AI 서버는 내부망(`172.18.31.0/24`)에서만 접근할 수 있습니다. 토큰과 API 키는 루트 `.env`에만 두고 커밋하지 마세요.

## 문서

| 문서 | 위치 |
| --- | --- |
| 프로젝트 가이드 (주제, 데이터, 규칙, 작업 계획) | [CLAUDE.md](CLAUDE.md) |
| 서비스 기획 및 아키텍처 설계서 | `docs/01_서비스기획_아키텍처설계서/` (작성 예정) |
| 구축 및 운영 가이드 | `docs/02_구축운영가이드/` (작성 예정) |
| 트러블슈팅 보고서 | `docs/03_트러블슈팅보고서/` (작성 예정) |
| 발표 자료 | `docs/04_발표자료/` (작성 예정) |
