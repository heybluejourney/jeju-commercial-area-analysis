# 제주 소비 인사이트 대시보드

제주 카드 소비 데이터를 중심으로 공공데이터를 수집·가공하고, LLM API로 주제별 인사이트를 자동 생성해 대시보드로 보여주는 풀스택 서비스입니다.


## 서비스 흐름

```
데이터 수집 → DB 적재 → API 조회 → AI 인사이트 생성 → 대시보드 표시
```

1. 사용자가 대시보드에서 주제, 기간, 지역을 선택합니다.
2. 백엔드가 조건에 맞는 데이터를 집계합니다.
3. 집계값으로 프롬프트를 만들어 LLM API에 보냅니다.
4. 받은 인사이트(요약, 위험 요인, 실행 제안)를 차트와 함께 화면에 보여줍니다. 인사이트는 「AI 인사이트 만들기」 버튼을 누를 때만 만들고(팀 토큰 호출 한도 때문), 「AI에게 질문하기」는 전 주제 공통입니다.
   - 예외: sub5의 인사이트는 AI를 쓰지 않는 조건별 고정 요약이라 버튼 없이 화면에 이미 떠 있습니다(2026-12-22).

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
| `sub1` | 지역별(읍/면/동 기준) 연간 소비 동향(도민·내국인 관광객·외국인 관광객) | 수집·적재·API·화면 완료, 실제 AI 응답 확인(2026-12-16), QA 점검 완료(2026-12-22) |
| `sub2` | 제주음식점 외식물가를 반영한 도민외식 업종분석, 유입대비 소비 지역패턴  | 수집·적재·API·화면 완료(sub1·sub3 결합 분석 포함), 실제 AI 응답 확인(2026-12-17) |
| `sub3` | 점포·경쟁 강도 | 수집·적재·API·화면 완료, 실제 AI 응답 확인(2026-12-17), QA 점검 완료(2026-12-22) |
| `sub4` | 시간대·연령대별 소비 패턴 | 수집·가공·적재·API·화면·AI 인사이트 완료, 실제 AI 응답 확인(2026-12-17), QA 점검 진행(팀 결정 대기) |
| `sub5` | 제주지역 물가지수 동향 (카드 소비 증감과 물가의 관계) | 수집·가공·적재·API·화면 완료, 인사이트는 AI 없는 고정 요약으로 변경(2026-12-22), 질문하기 실제 AI 응답 확인, QA 점검 완료 |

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
  5. AI 인사이트(「AI 인사이트 만들기」 버튼을 눌러 생성, AI 서버가 안 될 때는 규칙 기반 요약) · AI에게 질문하기(입력·출력 3,800자 이내)
  6. 자세히 보기(접기): 핵심 지표, 월별 소비 추이, 월별 방문객, 업종 구성, 지역 비교, 읍면동 표, 방문 대비 소비 지수
- API: `GET /api/sub1/options`, `GET /api/sub1/overview`(기간), `GET /api/sub1/summary`(연도 상세), `GET /api/sub1/insight`, `POST /api/sub1/chat`
- 백엔드가 꺼져 있으면 같은 계산을 하는 예시 데이터로 화면을 그립니다(`?data=sample`로 직접 볼 수 있음).
- 문서: 설계 `docs/01_서비스기획_아키텍처설계서/sub1.md`, 실행·검증 `docs/02_구축운영가이드/04_sub1_서버실행_검증가이드.md`

### sub5 제주지역 물가지수 동향

- 화면: `frontend/pages/sub5.html` (백엔드 실행 후 http://localhost:8000/pages/sub5.html)
- 질문: 카드 소비가 늘어난 것이 실제 소비가 늘어서인지 물가가 올라서인지. 카드 이용금액(명목)을 소비자물가지수로 나눈 **실질 소비**로 비교합니다(`실질 = 명목 ÷ 물가지수`).
- 분석 기간: 물가지수 2020~2024(연 단위), 카드 소비 2020.01~2026.09(sub1이 적재한 BC카드 개인 소비를 읽기만 함). 전년 대비 실질 증감은 **2021~2024년**만 계산합니다.
- 조회 조건: 시작·끝 연도, 방문객 유형(도민·내국인 관광객·외국인 관광객), 업종, 시·군, 읍면동
- 화면 구성
  1. 한 줄 결론(예: 2024년 명목 +0.7% → 물가를 빼면 실질 -1.5%)과 KPI 3개(명목·물가·실질)
  2. 연도별 명목·물가·실질 증감 막대
  3. 방문객 유형·업종·읍면동별 실질 증감(끝 연도에 물가지수가 없으면 명목 증감으로 대신 표시)
  4. 소비자동향과 도민 카드 소비(월별, 왼쪽 0%와 오른쪽 100을 같은 줄에 맞춘 2축, 자료가 없는 달 안내) + 상관표
  5. 조건별 요약(AI를 쓰지 않는 고정 문장, 같은 조건이면 같은 문장, 화면을 열면 이미 표시) · AI에게 질문하기
- API: `GET /api/sub5/options`, `GET /api/sub5/summary`, `GET /api/sub5/survey`, `GET /api/sub5/insight`(AI 미사용), `POST /api/sub5/chat`
- DB 테이블: `sub5_price_index_yearly`, `sub5_consumer_survey_monthly` (카드 소비는 `sub1_card_consumption_monthly`를 읽기만 함)
- 해석할 때 주의: 물가지수가 제주 전체 연 단위 하나뿐이라 읍면동·업종·방문객 유형 사이의 실질 증감 순위는 명목 순위와 같습니다. 이상치(outlier) 행은 제외한 값이고, 소비자동향조사(제주)는 값이 있는 달이 45개월뿐이라 상관은 참고용입니다.
- 데이터 수집·가공·적재: [backend/collectors/sub5/README.md](backend/collectors/sub5/README.md)
- 문서: 설계 `docs/01_서비스기획_아키텍처설계서/sub5.md`, 실행·검증 `docs/02_구축운영가이드/05_sub5_서버실행_검증가이드.md`, 명세 `docs/SPEC_sub5.md`, QA `qa/sub5/`, 문제 기록 `docs/03_트러블슈팅보고서/sub5_트러블슈팅보고서.md`

## 데이터 출처

- [공공데이터포털](https://www.data.go.kr) - 제주특별자치도 카드 소비 오픈API, 소상공인시장진흥공단 상가(상권)정보, 제주지역 물가지수 동향(제주연구원, sub5)
- [KOSIS 국가통계포털](https://kosis.kr) - 소비자동향조사(한국은행, 지역별) (sub5)
- 제주데이터허브 - 시간대별 카드 이용금액 현황 (2017-01 ~ 2026-09, 제주 전체, 시간대·연령대·이용자 구분) (sub4)
- 한국천문연구원 특일 정보 (공공데이터포털 오픈API) - 월별 공휴일 수 (2017 ~ 2026년) (sub4)
- [제주관광빅데이터플랫폼](https://data.ijto.or.kr/bigdata/index.do)
  - sub1: [제주 지역별 소비(BC카드 개인/업종별)](https://data.ijto.or.kr/prog/dataPick/bigdata/sub02/view.do?regSn=27#BC카드), 제주 지역별 방문객(읍면동), 월간 전체 소비 추이 (sub5도 BC카드 소비를 읽기만 하고 사용)
  - sub2: 내비게이션 도착, 제주 소비 음식점 세부
- [행정안전부 지방물가정보](https://www.mois.go.kr/frt/sub/a02/lpid020101/screen.do) - 개인서비스(외식비) 시도별 9개 메뉴 가격 (원출처 국가데이터처)

데이터별 상세 정보는 [CLAUDE.md](CLAUDE.md#데이터-출처)를 참고하세요.

## 폴더 구조

```
AICommericalAreaAnalysis/
├── backend/      # FastAPI 백엔드 (app: API 서버, collectors: 데이터 수집·가공·적재)
├── database/     # PostgreSQL 스키마 (마이그레이션 SQL, migrate.py)
├── data/         # 수집 원본·가공 데이터 (git 제외)
├── frontend/     # 대시보드 (HTML + CSS + JS, Chart.js)
├── qa_kit/       # 팀 공용 QA 점검 도구 (수정 금지)
├── qa/           # 주제별 QA 테스트·결과 (qa/subN/, 실행기 run.py)
└── docs/         # 설계서, 운영 가이드, 트러블슈팅 보고서, 발표 자료
```

자세한 구조와 계층별 역할은 [CLAUDE.md](CLAUDE.md#프로젝트-폴더-구조)에 있습니다.

## 시작하기

1. 저장소 클론
   ```bash
   git clone https://github.com/rudgns6490/AICommericalAreaAnalysis.git
   cd AICommericalAreaAnalysis
   ```
2. 가상환경과 의존성 설치 (저장소 루트에서, `requirements.txt`는 루트에 하나만 있습니다)
   ```bash
   python -m venv .venv
   .venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. 환경변수 설정: 프로젝트 루트의 `.env.example`을 같은 위치의 `.env`로 복사하고 값을 채웁니다. 환경변수 파일은 루트의 `.env` 하나만 쓰며, 백엔드·수집·마이그레이션 스크립트가 모두 이 파일을 읽습니다.
   - `AI_TEAM_TOKEN`: 팀에 지급된 AI 서버 토큰
   - `DATABASE_URL`: PostgreSQL 접속 정보 (비워 두면 서버는 뜨지만 DB를 쓰는 API는 503)
   - `DATA_GO_KR_API_KEY`, `KOSIS_API_KEY` 등: 공공데이터 API 인증키
4. 백엔드 서버 실행 (저장소 루트에서)
   ```bash
   python -m uvicorn app.main:app --app-dir backend --port 8000
   ```
   - Swagger 문서: http://localhost:8000/docs
   - 상태 확인: http://localhost:8000/api/health → `{"status":"ok","database":"ok","aiServer":"ok"}`
5. 프론트엔드: 4번 서버가 `frontend/`를 함께 서빙하므로 http://localhost:8000/ (메인), http://localhost:8000/pages/sub1.html ~ `sub5.html`(주제별)로 엽니다. 별도 프론트 서버나 CORS 설정은 필요 없습니다.
   ES 모듈을 쓰므로 파일을 더블클릭(`file://`)해서 열면 동작하지 않습니다. 화면 스타일은 `css/style.css`(공통) + `css/subN.css`(주제) + `css/glass.css`(주제별 배경 틴트·리퀴드 글래스)입니다.
6. 테스트 (저장소 루트에서): `python -m pytest backend/tests` (AI는 가짜 응답, 공용 DB가 꺼져 있으면 DB 테스트는 건너뜀). QA 점검은 `python qa/run.py sub5 test` ([qa/README.md](qa/README.md))
   - 스키마는 `git pull` 뒤 항상 먼저 `python database/migrate.py up`으로 적용합니다.
7. 데이터 수집·적재: 주제별 `backend/collectors/subN/`의 안내를 따릅니다.

> ⚠️ AI 서버는 내부망(`172.18.31.0/24`)에서만 접근할 수 있습니다. 토큰과 API 키는 루트 `.env`에만 두고 커밋하지 마세요.

## 문서

| 문서 | 위치 |
| --- | --- |
| 프로젝트 가이드 (주제, 데이터, 규칙, 작업 계획) | [CLAUDE.md](CLAUDE.md) |
| 주제별 명세 (QA 기준 규칙) | `docs/SPEC_sub1.md` ~ `SPEC_sub5.md`, 주제별 QA는 `qa/subN/` |
| 서비스 기획 및 아키텍처 설계서 | `docs/01_서비스기획_아키텍처설계서/` (공통 + 주제별) |
| 구축 및 운영 가이드 | `docs/02_구축운영가이드/` (주제별 서버 실행·검증) |
| 트러블슈팅 보고서 | [통합 보고서](docs/03_트러블슈팅보고서/00_통합_트러블슈팅보고서.md), 주제별 원본은 `docs/03_트러블슈팅보고서/` |
| 발표 자료 | `docs/04_발표자료/` (작성 예정) |
