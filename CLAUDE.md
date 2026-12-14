# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 현재 상태

폴더 구조는 아래 "프로젝트 폴더 구조"에 정한 대로 만들어 갑니다. **⚠️ 확인 필요**로 표시된 항목은 아직 확정되지 않았으니 사실로 가정하지 말고, 확정되면 이 문서를 갱신하세요. 전체 목록은 "확인 필요 목록"에 모아 두었습니다.

## 프로젝트 개요

- 서비스명: **제주 소비 인사이트 대시보드**
- 제주 카드 소비 데이터를 중심으로 공공데이터를 수집·가공합니다. 이를 바탕으로 주제 5개에 대한 인사이트를 LLM API로 자동 생성하고, 대시보드에 보여주는 풀스택 서비스입니다.
- 5명이 2주 동안 개발합니다. 가장 큰 목적은 데이터 수집과 가공을 직접 경험하는 것입니다.
- 기술 스택
  - 프론트엔드: HTML, CSS, JavaScript (PC 화면 기준, 반응형 미적용). TailwindCSS는 쓰지 않고 순수 CSS로 작성합니다. 차트는 Chart.js(CDN)를 쓰고, 필요하면 sub4에서만 ECharts를 추가합니다.
  - 백엔드: FastAPI (Python 3.13.x, ORM은 SQLAlchemy 2.1, 스키마 마이그레이션은 `database/migrate.py`)
  - 데이터베이스: PostgreSQL
- 벤치마크: https://bigdata.sbiz.or.kr/#/stat/dashboard/main3.do

## 주제 구성

프론트엔드와 백엔드로 나누지 않고 **주제 기준**으로 역할을 나눕니다. 담당자 한 명이 자기 주제를 수집부터 화면 표시까지 직접 구현합니다. 폴더는 `sub1`~`sub5`라는 이름을 쓰며, 주제가 확정되면 폴더 이름을 바꿀 수 있습니다.

| 폴더 | 주제 | 주요 분석 내용 | 사용 데이터 | 상태 |
| --- | --- | --- | --- | --- |
| `sub1` | 지역별(읍/면/동 기준) 도민·내국인 관광객·외국인 관광객 소비 동향 | 지역별(읍/면/동 기준), 방문객 유형별, 연간, 업종(테마)별 이용금액 추이 | 제주관광빅데이터플랫폼 BC카드 개인 소비(지역별 소비), SKT 방문객(읍면동) | 수집·가공·적재 완료(카드 48,598행·방문객 3,483행, 2020-01~2026-09, `common_region` 참조), API(`options`·`overview`·`summary`·`insight`·`chat`)와 화면 연동 완료(2026-12-11, 2026-12-14 화면을 분석 기간 전체 중심으로 개편: 완결된 해 2020~2025 / 진행 중인 해 2026년 1~9월, 조회 조건은 지역·기간(전체 또는 연간)·업종 칩, 상세는 접기). 실제 AI 응답은 팀 토큰 입력·AI 서버 가동 후 확인 필요. 메인 카드 수치(`js/sub1/card.js`)는 공통 `main.js` 협의 중. 테스트 `backend/tests/sub1/` 47개. 설계 `docs/01_서비스기획_아키텍처설계서/sub1.md`, 실행·검증 `docs/02_구축운영가이드/04_sub1_서버실행_검증가이드.md` |
| `sub2` | 제주음식점 외식물가를 반영한 도민외식 업종분석, 유입대비 소비 지역패턴 | 읍면동별 유입(내비게이션 도착) 규모와 월별 추이, 도민 외식 세부업종(19개)별 소비 구성과 월별 추이, 외식물가(9개 메뉴, 제주·다른 시도) 변동과 비교 | 내비게이션 도착, 제주 소비 음식점 세부, 행정안전부 외식물가 |  |
| `sub3` | 점포·경쟁 강도 | 지역·업종별 점포 수, 경쟁 강도(업종 쏠림 지수) | 상가(상권)정보 | 수집·가공 완료. DB 테이블 생성 완료(`202612110926__sub3__create_tables.sql`: `sub3_snapshot`, `sub3_industry`, `sub3_store_count`, 읍면동은 `common_region` 참조), 적재(`backend/collectors/sub3/load.py`) 완료(2026-12-11, 점포 수 합계 58,688 + 중복 412 = 원본 59,100 검증 통과), API(`options`·`summary`·`insight`·`chat`)와 화면 연동 완료(2026-12-11, 구분 선택 포함). 실제 AI 응답은 팀 토큰 설정 후 확인 필요, 테스트(`backend/tests/sub3/`) 미작성. 설계는 `docs/01_서비스기획_아키텍처설계서/sub3.md` |
| `sub4` | 시간대·연령대별 소비 패턴 | 월별 시간대(오전·점심·오후·저녁·밤)·연령대별 이용금액 분포, 공휴일 수와 비교 | 제주데이터허브 「시간대별 카드 이용금액 현황」(CSV), 한국천문연구원 특일 정보 API | ✅ 확인 완료 (2017.01~2026.09 월별, 요일 데이터 없음 → 제외) |
| `sub5` | 제주지역 물가지수 동향 | 카드 소비(매출 대용) 증감과 물가의 관계: 명목 증감을 물가 효과와 실질 증감으로 분해, 이용자·연령·시간대별 비교, 소비자심리와의 관계 | 제주특별자치도_제주지역물가지수동향(API), 소비자동향조사(한국은행, 지역별)(월), 제주데이터허브 「시간대별 카드 이용금액 현황」(sub4 적재분을 조회해 사용, sub5에서는 적재하지 않음) | 수집·가공 완료, DB 적재 전. 월별 제주 물가는 없어 연 단위(2020~2024)까지 분석 가능 (아래 "sub5 데이터 기준" 참고) |

## 데이터 출처

| 데이터 | 제공처 | 형식 | 사용 주제 | 비고 |
| --- | --- | --- | --- | --- |
| [제주특별자치도\_관광객·도민 테마별 카드 소비](https://www.data.go.kr/data/15094859/openapi.do) | 공공데이터포털 | 오픈API, JSON | sub1 | 테마별(교통·소매·쇼핑·숙박·식음료 등) 월 단위 인당·건당 이용금액, 도민/관광객 구분 |
| [제주특별자치도\_단체/개별 관광객 소비 데이터](https://www.data.go.kr/data/15094888/openapi.do) | 공공데이터포털 | 오픈API, JSON | sub1 | 업종별 월 단위 인당·건당 이용금액 |
| [제주특별자치도\_월간 내국인관광객 카드 사용 정보](https://www.data.go.kr/data/15056636/openapi.do) | 공공데이터포털 | 오픈API, JSON | sub1 | 관광객 소비 추세 보조 |
| 제주 지역별 소비, 제주 지역별 방문객(읍면동), 월간 전체 소비 추이 | [제주관광빅데이터플랫폼](https://data.ijto.or.kr/bigdata/index.do) | CSV 다운로드 (로그인 필요) | sub1 | BC카드 개인 소비: 2020-01~2026-10, 월 × 읍면동 × 관광객구분(도민·내국인 관광객·외국인 관광객) × 업종 5개, 이용건수·소비금액. 방문객(읍면동): 2019-01~2026-09, 내국인·외국인 방문객 수. 갱신은 월간(매월 25일 이전)이며 과거 월 값이 정정될 수 있음. 원본은 `data/raw/sub1/` |
| [소상공인시장진흥공단\_상가(상권)정보](https://www.data.go.kr/data/15012005/openapi.do) | 공공데이터포털 | 오픈API, JSON | sub3 | 행정동별 업종 점포 수. **확인 완료(2026-12-08)**: 엔드포인트 `storeListInDong`(`divId=ctprvnCd`, `key=50`), 제주 59,100건(제주시 42,347 / 서귀포시 16,753), 읍면동 43개, 업종 대분류 10·중분류 74·소분류 245개. 기준월은 항상 최신(현재 `202609`) 단일 스냅샷이며 `stdrYm` 등으로 과거 시점을 지정할 수 없어 **월별 추이는 불가**(필요하면 매월 수집해 직접 누적). 보건의료는 381건뿐이라 해석에 주의. 수집: `backend/collectors/sub3/collect.py` |
| 제주데이터허브 카드 소비 데이터 | 제주데이터허브 | CSV 다운로드 (sub4: 「시간대별 카드 이용금액 현황」) | sub2, sub4 | 읍면동·연령대·성별 단위. **sub4 ✅ 확인 완료**: 「시간대별 카드 이용금액 현황」 2017.01~2026.09 월별, 시간대(오전·점심·오후·저녁·밤)·연령대별 이용금액. 요일 데이터 없음 → 제외. 유동인구 데이터 여부는 sub2에서 확인 |
| 내비게이션 도착 데이터 | [제주관광빅데이터플랫폼](https://data.ijto.or.kr/bigdata/index.do) | CSV 다운로드 | sub2 | 2026-01~10, 월 × 목적지(약 4.9만 곳) × 카테고리(540종). 읍면동(43) 코드, 도착건수, 관광객·도민 도착 수 |
| 제주 소비 음식점 세부 | [제주관광빅데이터플랫폼](https://data.ijto.or.kr/bigdata/index.do) | CSV 다운로드 | sub2 | 2026-01~10, 월 × 세부업종(19개) 소비금액. 도민·개인만, **지역 구분 없음** |
| [행정안전부 지방물가정보: 개인서비스(외식비)](https://www.mois.go.kr/frt/sub/a02/lpid020101/screen.do) | 행정안전부(하모니시스템), 원출처 국가데이터처 | 웹 조회 JSON(`hamoni.mois.go.kr/portal/lcpr/getIndvSrcvEatoutCstList.do`, POST) | sub2 (sub5와 겹침) |
| [제주특별자치도\_제주지역물가지수동향\_20250101](https://www.data.go.kr/data/15051469/fileData.do) | 공공데이터포털 (제주연구원) | 오픈API(odcloud), JSON | sub5 | **확인 완료(2026-12-09)**: 2014~2024 연 단위 11건. 소비자물가·생활물가·신선식품 지수(2020년=100), 지역 구분 없음(제주 전체). 연 1회 갱신. 수집: `backend/collectors/sub5/collect.py` |
| 소비자동향조사(한국은행, 지역별)(월) | [KOSIS](https://kosis.kr) | 통계표 다운로드(CSV, API 미사용) | sub5 | **확인 완료**: 제주, 2020.01~2026.09 월별(열 이름은 ~2026.11까지, 값이 있는 달 45개월), CSI 지표 16개 × 원자료·전기대비증감·전기대비증감률. 자료 안에 `-` 결측이 있음. 받은 파일이 `.csv` 확장자의 xlsx라서 CSV로 변환해 `data/raw/sub5/`에 둠 |
| 제주데이터허브 「시간대별 카드 이용금액 현황」 | 제주데이터허브 | CSV 다운로드 | sub4, sub5 | sub4와 **같은 원본**(sub4가 적재하고 sub5는 그 테이블을 조회, 원본은 `data/raw/sub4/`에만 둠). 2017.01~2026.09 월별, 단위 백만원, 제주 전체(지역·업종 구분 없음). 이용자 유형 7개(제주도민·내국인·법인·중국·일본·동남아·기타외국), 연령대 8개 |

- ⚠️ 모든 데이터는 제공 기간(몇 년도까지)과 집계 단위(월·연)가 서로 다를 수 있습니다. 실제 API를 호출해 확인한 뒤 이 표에 기록하세요.
- 여러 주제가 함께 쓰는 데이터는 `collectors/common/`에서 한 번만 수집합니다. 지역·업종·기간 코드는 공통 코드 테이블(`common_` 접두어)로 관리합니다. 읍면동은 `common_region`(확인 필요 18번)을 씁니다.


**sub5 데이터 기준**
- **분석 질문**: 카드 소비 증가가 실제 소비가 늘어서인지 물가가 올라서인지. 카드 이용금액(명목)을 소비자물가지수로 나눈 **실질 소비**로 비교한다(`실질 = 명목 ÷ 물가지수`).
  - 연도별 계산 예(제주 전체, 카드 합계 ÷ 소비자물가): 2020 -13.5%, 2021 +2.0%, 2022 +7.8%, 2023 -7.5%, 2024 -6.2% (명목은 -13.1, +4.6, +14.2, -4.8, -4.2%). 생활물가로 나눠도 결과가 비슷하다.
- **한계**
  - 물가지수가 **연 단위(2014~2024)** 라서 실질 소비 분해는 연 단위, 2020~2024년만 가능하다. 월별 제주 물가와 2025년 이후 물가는 없다(전국 월별 물가 파일은 있으나 제주가 아니므로 쓰지 않는다).
  - 물가·소비자동향 모두 제주 전체 값이라 읍면동·업종별 물가 차이는 설명하지 못한다. sub1 등 다른 주제와 합칠 때 제주 전체 물가를 모든 지역에 똑같이 적용한다.
  - 카드 이용금액은 업체 매출이 아니라 제주에서 결제된 카드 금액이다(현금·계좌이체·도외 결제 제외). 관광객·법인 소비가 섞여 있는데 소비자물가 하나로 나눈 근사치다.
  - 소비자동향조사는 값이 있는 달이 45개월뿐이다(결측은 행 없음). 월별 상관(카드 전년 동월 대비 증감률 vs 소비자심리지수 약 0.57, 소비지출전망 약 0.68)은 표본이 작고 코로나 구간의 영향이 있어 참고용으로만 쓴다.
  - 상관은 인과가 아니다. 인사이트 문장에서 원인으로 단정하지 않는다.
- **사용하지 않기로 한 자료**: 경기종합지수(제주). 카드 소비와 상관(2022년 이후 약 0.63)은 있었으나 구성지표에 소비자심리·소비자물가가 들어 있어 정보가 겹치고, 핵심 질문(실질 소비)에는 필요하지 않다.
- **카드 자료는 sub4와 같은 원본**이다. sub5는 카드 자료를 가공·적재하지 않고, 실질 소비를 계산할 때 sub4가 적재한 시간대별 카드 테이블을 조회한다(확인 필요 14번 해결). 마이그레이션 `202612091518__sub5__drop_card_amount_monthly.sql`로 `sub5_card_amount_monthly`를 없앴다. sub4 적재가 만들어질 때까지는 `data/raw/sub4/시간대별카드이용금액현황.csv`로 분석한다.
- 가공·적재: `backend/collectors/sub5/collect.py`(물가 API) → `preprocess.py` → `load.py`, 테이블 정의 `database/migrations/202612091117__sub5__create_tables.sql`
  - `sub5_price_index_yearly`(연 × 물가지수 3종), `sub5_consumer_survey_monthly`(월 × 지표 × 통계종류, 세로형)

## 아키텍처

```
데이터 수집 → DB 적재 → API 조회 → AI 인사이트 생성 → 대시보드 표시
```

1. 사용자가 대시보드에서 주제, 기간(월), 지역 같은 조건을 고릅니다.
2. 백엔드가 DB에서 조건에 맞는 데이터를 **집계**합니다 (`calc_summary`).
3. 집계값으로 주제별 템플릿 프롬프트를 만듭니다 (`build_prompt`).
4. 프롬프트를 LLM API로 보냅니다.
5. 받은 JSON(`summary`, `risks`, `actions`)을 파싱합니다 (`parse_ai_result`).
6. 차트 데이터와 인사이트를 함께 프론트엔드에 돌려줍니다.

- 브라우저는 AI 서버를 직접 호출하지 않습니다. 반드시 팀 백엔드를 거칩니다.
- **「AI에게 질문하기」는 전 주제 공통 기능입니다.** 프론트는 `js/common/chat.js`의 `initChat()`, 백엔드는 `POST /api/subN/chat`(요청은 `schemas/common.py`의 `ChatRequest` 상속, 응답은 `ChatResult`)에서 `common/chat.py`의 `create_chat_answer()`를 호출합니다. AI 서버는 대화를 기억하지 못하므로 매번 대화 전체를 보냅니다. 질문 답변도 인사이트처럼 저장하지 않습니다.
- **인사이트는 요청마다 매번 생성합니다.** 생성한 결과를 DB에 저장하거나 재사용하지 않으므로 `insights` 테이블은 만들지 않습니다. 같은 조건이어도 호출할 때마다 문구가 달라질 수 있고, 응답이 느릴 수 있으며, AI 서버 장애 시 인사이트 영역이 502 에러가 됩니다. 프론트엔드는 로딩 표시와 실패 시 안내 문구를 반드시 처리하고, 차트 데이터는 인사이트 실패와 상관없이 표시되도록 합니다.

## 프로젝트 폴더 구조

기본 계층형 구조(router → service → repository)를 따릅니다. 각 계층 안에서는 주제(`sub1`~`sub5`)별로 나눕니다. 모든 담당자가 함께 쓰는 코드는 `core/`, `common/`에 둡니다. 산출물과 문서는 모두 `docs/`에 넣습니다.

```
AICommericalAreaAnalysis/
├── CLAUDE.md
├── README.md                      # 프로젝트 소개, 실행 방법 (산출물 2)
├── .env.example                   # 환경변수 템플릿 (실제 .env는 이 위치에 하나만 두며 커밋 금지)
├── .gitignore                     # .env, data/raw 등 제외
├── requirements.txt               # Python 3.13.x 패키지 목록 (프로젝트 루트에 생성)
│
├── backend/                       # FastAPI 백엔드
│   ├── app/
│   │   ├── main.py                # FastAPI 앱 생성, 주제별 라우터 등록, frontend/ 정적 서빙
│   │   ├── core/                  # 공통 설정
│   │   │   ├── config.py          # 루트 .env 로드
│   │   │   └── database.py        # PostgreSQL 연결, 세션
│   │   ├── common/                # 공통 AI 연동 (팀 공통 규칙 구현)
│   │   │   ├── ai_client.py       # AI 서버 호출, X-Team-Token, 401/연결 실패를 502로 변환
│   │   │   ├── prompt.py          # build_prompt(), parse_ai_result()
│   │   │   ├── chat.py            # 「AI에게 질문하기」 프롬프트 생성과 호출 (create_chat_answer)
│   │   │   └── codes.py           # 공통 코드(지역·업종·기간) 조회
│   │   ├── routers/               # API 계층: 요청과 응답만 처리
│   │   │   └── sub1.py ... sub5.py
│   │   ├── services/              # 비즈니스 계층: 집계(calc_summary), 인사이트 생성
│   │   │   └── sub1.py ... sub5.py
│   │   ├── repositories/          # DB 접근 계층: 조회 쿼리
│   │   │   └── sub1.py ... sub5.py
│   │   ├── models/                # DB 테이블 매핑
│   │   │   └── sub1.py ... sub5.py
│   │   └── schemas/               # Pydantic 요청·응답 모델 (응답은 camelCase alias, Swagger 설명은 한국어)
│   │       └── sub1.py ... sub5.py
│   ├── collectors/                # 수집·가공·적재 스크립트 (API 서버와 따로 실행)
│   │   ├── common/                # 여러 주제가 함께 쓰는 데이터, 공통 코드 적재
│   │   └── sub1/ ... sub5/
│   │       ├── collect.py         # 공공데이터 수집 → data/raw/subN
│   │       ├── preprocess.py      # 정제·가공 → data/processed/subN
│   │       └── load.py            # DB 적재
│   └── tests/
│       └── sub1/ ... sub5/
│
├── database/                      # PostgreSQL 스키마 (마이그레이션)
│   ├── migrate.py                 # 마이그레이션 실행기 (up / status / new / mark)
│   └── migrations/                # {YYYYMMDDHHMM}__{common|subN}__{설명}.sql. 적용된 파일은 수정 금지
│
├── data/                          # 수집 원본과 가공 결과 (git 제외)
│   ├── raw/common/, sub1/ ... sub5/
│   └── processed/common/, sub1/ ... sub5/
│
├── frontend/                      # 정적 대시보드 (HTML + CSS + JS, Chart.js). FastAPI가 정적 파일로 서빙
│   ├── index.html                 # 메인 대시보드 (주제 요약 카드, 각 주제로 이동)
│   ├── pages/
│   │   └── sub1.html ... sub5.html  # 주제별 상세 대시보드
│   ├── css/
│   │   └── style.css              # 커스텀 스타일, CSS 변수 (테마)
│   └── js/
│       ├── common/
│       │   ├── api.js             # 백엔드 API 호출 공통 모듈 (AI 서버 직접 호출 금지)
│       │   ├── chat.js            # 「AI에게 질문하기」 공통 컴포넌트 (initChat)
│       │   └── utils.js           # 디바운스·쓰로틀, 포맷 유틸
│       └── sub1/ ... sub5/        # 주제별 차트, 화면 로직
│
└── docs/                          # 산출물과 문서
    ├── 프로젝트기획.md
    ├── 01_서비스기획_아키텍처설계서/  # 산출물 1 (공통 + 주제별 sub1.md ~ sub5.md)
    ├── 02_구축운영가이드/            # 산출물 4: 실행, 데이터 갱신, 점검 방법
    ├── 03_트러블슈팅보고서/          # 산출물 5: 문제별 원인, 해결, 재발 방지
    ├── 04_발표자료/                 # 산출물 6
    └── images/                     # 대시보드 화면 캡처 (산출물 3 증빙), 다이어그램
```

**주제 하나를 구현할 때 손대는 위치** (예: `sub1`)
1. `backend/collectors/sub1/`: 수집하고 가공한 뒤 DB에 적재합니다.
2. `database/migrations/`: `python database/migrate.py new sub1 create_tables`로 파일을 만들어 테이블을 정의하고, `python database/migrate.py up`으로 적용합니다. 적용된 파일은 수정하지 않고 새 파일을 추가합니다.
3. `backend/app/{models,schemas,repositories,services,routers}/sub1.py`: API 조회와 AI 인사이트를 만듭니다.
4. `backend/app/main.py`: 라우터를 등록합니다. 담당자들이 함께 고치는 파일이라 충돌이 나기 쉬우니 한 줄씩만 추가합니다.
5. `frontend/pages/sub1.html`, `frontend/js/sub1/`: 대시보드를 표시합니다.
6. `docs/01_서비스기획_아키텍처설계서/sub1.md`: 설계 내용을 기록합니다.

**폴더 이름을 바꿀 때**는 위 경로의 `sub1`을 모두 바꾸고, `main.py`의 라우터 등록과 프론트엔드 링크도 함께 고칩니다. 주제 이름은 라우터 등록부처럼 한 곳에서만 참조하세요. 마이그레이션 파일명의 `sub1`~`sub5`는 바꾸지 않습니다.

## 환경변수 (프로젝트 루트 `.env`)

환경변수 파일은 **프로젝트 루트의 `.env` 한 개**만 씁니다(`backend/` 등 하위 폴더에 따로 두지 않음). 백엔드(`core/config.py`), 수집·적재 스크립트, `database/migrate.py`가 모두 이 파일을 읽고, 이미 설정된 OS 환경변수는 덮어쓰지 않습니다. `.env`는 커밋하지 않고, 같은 키에 빈 값을 넣은 루트의 `.env.example`만 커밋합니다. 처음에는 `.env.example`을 `.env`로 복사해 값을 채웁니다.

```
# LLM AI 서버
AI_SERVER_URL=http://172.18.31.50:8001
AI_TEAM_TOKEN=                # 팀 토큰 (team1~team6 중 지급받은 값)
AI_TIMEOUT_SECONDS=30

# 데이터베이스
DATABASE_URL=postgresql+psycopg://<user>:<password>@<공용_DB_호스트>:5432/<db_name>   # 팀 공용 DB 서버, 값은 담당자에게 받기. SQLAlchemy 2.1 + psycopg 3 형식

# 공공데이터 API 키
DATA_GO_KR_API_KEY=           # 공공데이터포털 인증키, Encoding 키 (sub1, sub3, sub4)
KOSIS_API_KEY=                # KOSIS OpenAPI 인증키 (지금은 쓰는 주제가 없음. sub5도 통계표를 직접 내려받아 쓰므로 비워 둬도 됨)
JEJU_DATAHUB_API_KEY=         # ⚠️ 제주데이터허브 API 제공·인증 방식 확인 필요 (sub2, sub4)

# 웹
CORS_ORIGINS=                # 비워 둠. 프론트를 FastAPI가 같은 출처로 서빙하므로 CORS 설정이 필요 없음 (별도 서버로 띄울 때만 사용)
```

- 공공데이터포털 인증키는 **Encoding 키만 사용**합니다. `DATA_GO_KR_API_KEY`에는 포털에서 복사한 Encoding 키를 그대로 넣습니다. HTTP 라이브러리가 파라미터를 다시 인코딩하면 이중 인코딩되어 인증 오류가 나므로, 요청 직전에 `urllib.parse.unquote(key)`로 한 번 디코딩한 뒤 `urlencode` 등으로 인코딩합니다 (`collectors/sub3/collect.py` 참고). 새 수집 스크립트도 같은 방식으로 작성하세요.
- **DB 운영 방식**: 개발 중에도 팀이 **공용 PostgreSQL 서버 1대**를 함께 사용합니다. 접속 정보(`DATABASE_URL`)는 팀 공통 값을 담당자에게 받아 각자 루트 `.env`에만 넣고, 코드와 커밋에는 넣지 않습니다. 서버를 옮길 때도 `DATABASE_URL`만 바꾸면 되게 합니다. 스키마는 `database/migrations/`의 SQL 파일과 `database/migrate.py`로만 만들고 바꿉니다(적용된 파일은 수정하지 않고 새 파일을 추가). `load.py`는 테이블을 만들지 않고 **자기 주제 테이블만** 비운 뒤 다시 채웁니다. 공용 DB이므로 다른 주제와 `common_` 테이블은 건드리지 않고, 마이그레이션은 `git pull` 뒤 `migrate.py up`으로 먼저 적용하며, 같은 파일이 이미 적용돼 있으면 다시 만들지 않습니다. 공용 DB가 망가져도 마이그레이션과 적재 스크립트로 처음부터 다시 만들 수 있어야 합니다.

## LLM AI 서버 연동 규칙 (팀 공통)

| 항목 | 내용 |
| --- | --- |
| 서버 | `http://172.18.31.50:8001` (내부망 `172.18.31.0/24`에서만 접근 가능) |
| `GET /health` | 인증 없음 → `{"status": "ok"}` |
| `POST /ai/generate` | 헤더 `X-Team-Token`, Body `{"prompt": "..."}` → `{"result": "..."}` |
| 토큰 | 루트 `.env`의 `AI_TEAM_TOKEN`에만 보관하고 프론트 코드에 절대 넣지 않음 |
| 현재 상태 | 목업 응답: `[MOCK]` + 프롬프트 앞 50자. 개발 중에는 JSON 파싱 실패 경로(`parsed: false`)로 동작함 |

**프롬프트 작성 규칙**
1. 첫 줄에 AI의 역할을 지정합니다 (`너는 ○○ 데이터 분석가야`).
2. 원본 행 대신 **집계값**(평균, 증감률, 최고/최저, 그룹별 값)만 넣습니다.
3. 출력 형식을 강제합니다: `반드시 JSON 한 개로만 답해: {"summary": ..., "risks": [...], "actions": [...]}`
4. 응답이 JSON이 아니면 원문을 `summary`에 넣고 `parsed: false`로 표시합니다.

함수 위치: `build_prompt()`, `parse_ai_result()`는 `app/common/prompt.py`, `calc_summary()`는 주제별 `app/services/subN.py`, AI 호출은 `app/common/ai_client.py`에 둡니다.

**에러 처리 기준**
- `401`: AI 서버 토큰이 없거나 틀림. 헤더 이름과 `.env` 값을 확인합니다.
- `422`: 요청 형식 오류. Body가 JSON인지, `prompt` 키가 있는지 확인합니다.
- `404`: 백엔드에서 존재하지 않는 항목(지역, 업종 등)을 조회한 경우입니다.
- `502`: 백엔드가 AI 서버 호출에 실패한 경우입니다. 원인(예: 토큰 401)을 `detail`에 한국어로 담습니다.
- 연결 실패: PC IP가 `172.18.31.x` 대역인지, AI 서버가 켜져 있는지 확인합니다.

## 코딩 규칙

### 공통
- 따옴표는 작은따옴표를 씁니다.
- FastAPI Swagger 문서(summary, description, 필드 설명)는 한국어로 작성합니다.

### 이름·들여쓰기
| 대상 | 들여쓰기 | 이름 규칙 |
| --- | --- | --- |
| JavaScript | 2칸 | 카멜케이스 |
| Python | 4칸 | 스네이크케이스 (파일명 포함) |
| DB 테이블·컬럼 | - | 스네이크케이스 |
| API 응답 JSON | - | 카멜케이스 (Pydantic alias로 변환) |

### HTML
- 시맨틱 태그 사용 (header, nav, main, section, article, footer)
- BEM 방법론을 따른 클래스 네이밍
- 접근성을 위한 ARIA 레이블 포함

### CSS
- 반응형 웹은 적용하지 않음. 데스크톱 화면(너비 1280px 이상)을 기준으로 작성
- TailwindCSS는 사용하지 않고 순수 CSS로 작성 (BEM 클래스 기준)
- 공통 스타일은 `frontend/css/style.css`에 작성
- CSS 변수를 활용한 테마 관리

### JavaScript
- ES6+ 문법 사용
- 모듈 패턴으로 코드 구조화
- 이벤트 위임 활용
- 성능을 위한 디바운싱/쓰로틀링 적용

## 명령어

백엔드 실행과 테스트 명령은 공통 기반이 만들어지면 추가합니다(TBD). DB 스키마와 적재는 저장소 루트에서 아래 순서로 실행합니다. 자세한 절차는 `docs/02_구축운영가이드/`를 참고하세요.

```bash
python database/migrate.py up                  # 스키마 적용 (git pull 후에도 항상 먼저 실행)
python database/migrate.py status              # 적용 현황
python database/migrate.py new sub3 설명       # 새 마이그레이션 파일 (설명은 영문 소문자·밑줄)
python backend/collectors/sub2/preprocess.py   # 가공: data/raw → data/processed
python backend/collectors/sub2/load.py         # 적재: 테이블을 비우고 다시 채움 + 행 수·합계 검증
```

## 확인 필요 목록

| # | 항목 | 관련 | 확인 시점 |
| --- | --- | --- | --- |
| 1 | ✅ sub5 주제 결정: 카드 소비 증감과 물가의 관계(실질 소비 분해). sub5가 직접 수집·적재하는 자료는 물가지수 API와 소비자동향조사 CSV 2개이고, 카드 소비 자료는 sub4·sub1이 적재한 테이블을 조회해 결합(sub5에서 따로 적재하지 않음) | sub5 | 0단계 |
| 2 | ✅ 외국인 관광객 구분 데이터가 있는지: 제주관광빅데이터플랫폼 BC카드 소비 데이터에 `외국인 관광객` 구분 있음 (도민·내국인 관광객·외국인 관광객) | sub1 | 0단계 |
| 3 | 외식물가 메뉴 ↔ 음식점 세부업종 연결표 확정 (제안안 적용 중, 특히 삼계탕·김밥), 외식물가 사용 범위(sub5와 조율) | sub2 | 3단계 전 |
| 5 | ✅ 시간대·연령대 소비 데이터 제공 여부: 제주데이터허브 CSV로 확인 (요일은 없음) | sub4 | 0단계 |
| 6 | 제주데이터허브 제공 형식, 인증 방식 → sub4 ✅ CSV 파일 다운로드 사용 (API 키 사용 안 함) / sub2 확인 필요 | sub2, sub4 | 0단계 |
| 7 | 데이터별 제공 기간, 집계 단위 | 전체 | 0단계 |
| 10 | ✅ TailwindCSS 사용 안 함(순수 CSS), 차트는 Chart.js(CDN)로 확정, 필요하면 sub4만 ECharts 추가. 프론트 실행 방식은 FastAPI 정적 서빙으로 확정(`main.py`에서 `frontend/` 마운트, CORS 불필요). 반응형 웹은 적용하지 않음 | 프론트 | 1단계 전 |
| 11 | ✅ Python 3.13.x, SQLAlchemy 2.1(`sqlalchemy>=2.1.10,<2.2`)로 확정. 마이그레이션은 `database/migrate.py`(SQL 파일 방식)를 유지하고 Alembic은 도입하지 않음. 스키마는 SQL 파일이 기준이며 ORM 모델은 테이블 매핑용(모델로 테이블을 생성하지 않음). 백엔드 조회는 ORM이 기본: 라우터에서 `session = Depends(get_session)`(`core/database.py`)으로 ORM 세션을 받아 repository에 넘기고, 모델은 `app/models/`(공통 읍면동 `models/common.py`의 `CommonRegion` 포함). 기존 psycopg 직접 SQL(`get_conn`)도 그대로 쓸 수 있음. 둘 다 같은 `DATABASE_URL`을 읽으며 `.env`에는 `postgresql+psycopg://` 형식을 씀 | 백엔드 | 1단계 전 |
| 12 | 루트 폴더명 `AICommericalAreaAnalysis`의 오타(Commercial) 여부 | 저장소 | Git 저장소 생성 전 |
| 13 | 내비 2026-10 도민 도착 급증(약 97만 건, 다른 달 63만~85만 건) 원인: 연휴 영향인지 수집 방식 변경인지 | sub2 | 3단계 전 |
| 14 | ✅ 「시간대별 카드 이용금액 현황」 중복 처리: sub4만 적재하고 sub5는 sub4 테이블을 조회(sub5 카드 테이블 삭제). sub4 카드 적재(`load.py`)는 아직 없어 만들어지면 sub5 조회 쿼리를 연결 | sub4, sub5 | 3단계 전 |
| 15 | 월별 제주 소비자물가지수 확보 여부 (없으면 sub5는 연 단위 분석으로 유지, 있으면 월 단위 실질 소비로 확장) | sub5 | 3단계 전 |
| 16 | ✅ 공통 헤더·메인·sub1~sub3 Tailwind 제거(순수 CSS), 주제색 변수·`--color-down`은 `style.css`로 이동. ⚠️ `sub4.html`·`sub5.html` 전환 남음(담당자) | 프론트 | 4단계 전 |
| 17 | ✅ 「AI에게 질문하기」는 전 주제 공통 기능으로 확정. 공통 부분은 구현 완료, 각 주제는 `POST /api/subN/chat`과 페이지 연결 필요 | 전체 | 4단계 전 |
| 18 | ✅ 읍면동 코드 체계: 팀 공통 코드표 `common_region`(43행, 원본 `backend/collectors/common/region.csv`, 마이그레이션 `202612101123__common__create_region.sql`)으로 해결. 행정동 10자리 `adm_dong_code`가 기준, sub3는 `adm_dong_code8`, sub1 BC카드는 `ijto_code7`, sub2 내비는 `ijto_code8`로 연결. sub2가 내비 8자리 코드 43개와 `ijto_code8` 일치를 확인했고(2026-12-10), sub2(`sub2_dong_code` 대체)·sub3(`sub3_dong` 대신) 모두 `common_region`을 참조하기로 함 | sub1, sub2, sub3 | 3단계 전 |

## 순차 작업 계획 (2주)

| 단계 | 기간 | 작업 | 담당 | 완료 기준 |
| --- | --- | --- | --- | --- |
| **0. 확정·검증** | 1일차 | 확인 필요 목록 1~7 해결 (각 API를 실제로 호출해 필드·기간 확인)<br>API 키 발급 (공공데이터포털, KOSIS, 제주데이터허브)<br>8, 10, 11번 결정 | 전원 | 주제 표와 데이터 출처 표에서 ⚠️ 제거 |
| **1. 공통 기반** | 1~2일차 | Git 저장소, `.gitignore`, 폴더 골격 생성<br>`requirements.txt`, `.env.example`, `core/config.py`, `core/database.py`<br>`common/ai_client.py`, `common/prompt.py` (목업 서버로 확인)<br>공통 코드 테이블 DDL과 적재 (지역·업종·기간)<br>`main.py` 라우터 등록 구조, `frontend` 공통 레이아웃과 `api.js`<br>README 실행 방법 초안, 이 문서의 "명령어" 섹션 작성 | 1~2명 먼저 진행 후 공유 | 모두 같은 방법으로 서버 실행 성공, `/health` 확인 |
| **2. 수집·가공·적재** | 2~5일차 | 주제별: 원본 탐색 → 가공 규칙 정의 → DDL → `collect` → `preprocess` → `load`<br>공통 데이터는 `collectors/common/`에서 한 번만 수집<br>sub3 업종 매핑표 작성 | 주제별 병렬 | 주제별 테이블에 데이터 적재 완료 |
| **3. API·인사이트** | 5~8일차 | 조회 API, `calc_summary()` 집계<br>주제별 프롬프트 템플릿, 인사이트 API<br>Swagger 설명 한국어 작성 | 주제별 병렬 | Swagger에서 조회와 인사이트 API 호출 성공 |
| **4. 대시보드** | 7~10일차 | 필터(주제·기간·지역), 차트, 인사이트 카드(`summary`/`risks`/`actions`) | 주제별 병렬 | 주제별 상세 페이지 동작 |
| **5. 통합·점검** | 10~12일차 | 메인 대시보드(`index.html`) 통합<br>공통 에러 처리(401/404/502) 점검<br>실제 LLM 응답 형식 검증 (목업 해제 시)<br>데이터 갱신 절차 점검 | 전원 | 처음부터 끝까지 시연 가능 |
| **6. 산출물** | 12~14일차 | 설계서, 구축·운영 가이드, 트러블슈팅 보고서 정리<br>화면 캡처, 발표 자료 | 전원 | 산출물 6종 제출 |

- 2단계 시작 전에 0단계 검증을 끝내야 합니다. 데이터가 없으면 주제 자체를 바꿔야 하기 때문입니다.
- 1단계가 늦어지면 5명이 모두 막히므로 2일차 안에 끝냅니다.
- 개발하면서 생긴 문제는 그때그때 `docs/03_트러블슈팅보고서/`에 원인, 해결 과정, 재발 방지 방안을 기록합니다.

## 최종 산출물

1. 서비스 기획 및 아키텍처 설계서
2. 풀스택 서비스 코드 저장소 (백엔드, DB, 대시보드 코드, README 포함)
3. 인사이트 대시보드
4. 구축 및 운영 가이드 (서비스 실행, 데이터 갱신, 기본 점검 방법)
5. 트러블슈팅 보고서 (원인, 해결 과정, 재발 방지 방안)
6. 최종 발표 자료
