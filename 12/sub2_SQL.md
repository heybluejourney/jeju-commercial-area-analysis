SQL을 어떤 용도로 쓰는지에 따라 위치가 세 군데로 나뉩니다.

**1. 테이블을 만들거나 바꾸는 SQL → [database/migrations/](database/migrations/)**
- 지금 있는 sub2 파일은 두 개입니다.
  - [202612101426__sub2__create_tables.sql](database/migrations/202612101426__sub2__create_tables.sql)
  - `202612101541__sub2__move_menu_industry_to...sql`
- 새 파일은 `python database/migrate.py new sub2 설명`으로 만들고, `python database/migrate.py up`으로 적용합니다.
- 이미 적용한 파일은 고치지 말고 새 파일을 추가해야 합니다.

**2. 데이터를 확인·분석하는 조회 SQL → [database/sub2/](database/sub2/)**
- 폴더는 있지만 안에는 `.gitkeep`만 있습니다. 아직 SQL을 하나도 넣지 않은 상태입니다(12/15 기준 그대로, 선택 사항).
- sub1, sub3, sub4, sub5도 같은 모양으로 폴더가 있어서, 주제별 작업 SQL을 두라고 만들어 둔 곳으로 보입니다. 다만 CLAUDE.md의 폴더 구조 설명에는 이 폴더가 적혀 있지 않습니다.

**3. API가 실행할 조회 쿼리 → `backend/app/repositories/sub2.py`**
- ✅ 12/11 작성 완료(1단계 조회 함수 + 2단계 sub1 조회 함수).
- 메모해 두신 대로, sub1과 결합하는 분석 4가지는 DB 적재가 끝난 뒤 services/repositories 쪽에서 구현하게 됩니다.

정리하면, 지금 SQL을 직접 짜면서 데이터를 살펴보는 작업은 `database/sub2/`에 `.sql` 파일로 두시면 됩니다. 쿼리가 확정되면 `repositories/sub2.py`로 옮기는 흐름이 자연스럽습니다.


## 작업할 곳
✅ **`backend/app/models/sub2.py`** 12/11 작성 완료. 아래는 작성 당시 안내입니다.

| 파일 | 하는 일 | sub2에서 할 일 |
| --- | --- | --- |
| [models/base.py](backend/app/models/base.py) | 모든 모델이 상속하는 `Base` | 가져다 쓰기만 함 |
| [models/common.py](backend/app/models/common.py) | 공통 읍면동 `CommonRegion` | 가져다 쓰기만 함 |
| [core/database.py](backend/app/core/database.py) | 요청마다 세션을 주는 `get_session()` | 라우터에서 가져다 씀 |
| [models/sub3.py](backend/app/models/sub3.py) | sub3가 만든 모델 | 이대로 따라 쓰면 되는 예시 |
| **`models/sub2.py`** | sub2 테이블 매핑 | **새로 작성** |

매핑할 테이블은 마이그레이션 두 파일을 모두 반영한 3개입니다.
- `sub2_nav_arrival_monthly`: 내비 도착. `adm_dong_code`로 `common_region`을 참조합니다.
- `sub2_dining_spend_monthly`: 음식점 세부업종 소비
- `sub2_dining_price_monthly`: 외식물가. `menu_name` 컬럼이 추가됐고, 연결표 테이블은 삭제됐습니다.

sub3 방식대로 쓰면 아래처럼 됩니다(첫 번째 테이블 예시).
```python
class Sub2NavArrivalMonthly(Base):
    __tablename__ = 'sub2_nav_arrival_monthly'

    year_month: Mapped[str] = mapped_column(CHAR(6), primary_key=True)
    adm_dong_code: Mapped[str] = mapped_column(ForeignKey('common_region.adm_dong_code'), primary_key=True)
    visitor_type: Mapped[str] = mapped_column(String(3), primary_key=True)   # 도민 / 관광객
    arrival_count: Mapped[int] = mapped_column(Integer)

    region: Mapped[CommonRegion] = relationship(lazy='raise')
```

작업은 이 순서로 이어집니다: `models/sub2.py`(테이블 매핑) → `repositories/sub2.py`(조회) → `services/sub2.py`(집계) → `routers/sub2.py`(`Depends(get_session)`).

## 왜 ORM을 짜야 하나
**1. 이제 팀 규칙이 ORM 기본입니다.**
방금 받은 main에서 CLAUDE.md 11번 항목이 바뀌었습니다. "백엔드 조회는 ORM이 기본: 라우터에서 `session = Depends(get_session)`으로 받아 repository에 넘긴다"로 정해졌습니다. 다섯 명이 같은 방식으로 쓰면 서로의 코드를 읽기 쉽고, 통합할 때도 덜 꼬입니다.

**2. DB 테이블을 파이썬 코드가 알아볼 수 있게 됩니다.**
SQL 마이그레이션은 DB 안에 테이블을 만들 뿐이고, 파이썬은 그 테이블이 어떻게 생겼는지 모릅니다. 모델 클래스는 "이 테이블에는 이런 컬럼이 있고 타입은 이렇다"를 파이썬에 알려 주는 번역표입니다. 그래서 테이블은 SQL이 만들고, 모델은 그 테이블을 읽는 용도로만 씁니다. `create_all()`은 쓰지 않습니다.

**3. 실수를 빨리 잡습니다.**
`'SELECT arival_count ...'`처럼 문자열 SQL에 오타가 있으면 API를 호출해 봐야 에러가 납니다. `Sub2NavArrivalMonthly.arival_count`처럼 속성 이름을 틀리면 에디터가 바로 표시해 주고 자동완성도 됩니다.

**4. 필터 조건을 붙이는 조회가 깔끔해집니다.**
대시보드에서는 기간, 읍면동, 도민/관광객이 선택될 때만 조건이 붙습니다. ORM에서는 `if region: stmt = stmt.where(...)`처럼 조건을 하나씩 붙이면 되고, 문자열을 이어 붙이지 않으니 SQL 인젝션 걱정도 없습니다.

**5. 다른 주제 테이블과 결합하기 쉽습니다.**
sub2는 sub1 BC카드와 결합하는 분석이 있고, 읍면동은 `common_region`을 함께 씁니다. 모두 같은 `Base` 위의 모델이라 `CommonRegion`이나 sub1 모델을 import해서 바로 join할 수 있습니다.

**주의할 점**: 마이그레이션으로 테이블 구조를 바꾸면 `models/sub2.py`도 직접 같이 고쳐야 합니다. 자동으로 맞춰지지 않습니다.


## 짧은 답
**반만 맞습니다.** ORM은 "DB에서 테이블을 불러와 조인하는" 부분을 맡습니다. 그 뒤에 데이터를 가공해 최종 분석 데이터를 만드는 일은 ORM이 아니라 `services/sub2.py`가 맡습니다.

## 해 오신 방식과 나란히 놓고 보면
| 지금까지 하신 작업(파이썬 분석) | 이 프로젝트에서 맡는 곳 | 쓰는 도구 |
| --- | --- | --- |
| DB 연결 | `core/database.py`의 `get_session()` | 이미 있음 |
| 테이블 구조 알기 | `models/sub2.py` | **ORM 모델** |
| 테이블 불러오기, 조인, 필터, groupby | `repositories/sub2.py` | **ORM 쿼리** (DB 안에서 실행) |
| 가공: 비율, 증감률, 순위, 최종 지표 | `services/sub2.py` (`calc_summary`) | 일반 파이썬 |
| 차트로 그리기 | `frontend/js/sub2/` + API 응답 | Chart.js |

즉 ORM은 `pd.read_sql('SELECT ... JOIN ...')`에 들어가던 **SQL 문자열을 파이썬 코드로 쓰는 방법**입니다. 분석 로직 자체를 대신해 주지는 않습니다.

## 가장 크게 달라지는 점: 언제, 얼마나 불러오느냐
- **분석 노트북**: 테이블 전체를 한 번 메모리에 올리고(`read_sql`), pandas로 merge·groupby를 해서 최종 DataFrame을 만듭니다. 한 번 돌리고 끝납니다.
- **대시보드 API**: 사용자가 필터를 바꿀 때마다 요청이 옵니다(예: 2026-03, 애월읍, 도민). 그때마다 테이블 전체를 불러오면 느리니까, **조인과 집계를 DB가 하게 하고 결과 몇 줄만** 받아 옵니다. ORM 쿼리가 바로 이 "DB에서 미리 줄여서 가져오기"를 파이썬으로 쓰는 방법입니다.

sub2로 예를 들면 이렇습니다.
```python
# repositories/sub2.py: 읍면동별 도착 수 합계 (DB가 JOIN·GROUP BY 해서 43줄만 돌려줌)
stmt = (
    select(CommonRegion.emd_name, func.sum(Sub2NavArrivalMonthly.arrival_count))
    .join(CommonRegion)
    .where(Sub2NavArrivalMonthly.year_month == year_month)
    .group_by(CommonRegion.emd_name)
)
rows = session.execute(stmt).all()
```
```python
# services/sub2.py: 받은 몇 줄로 비율·증감률·상위 N 등 최종 지표 계산
```

## 정리
- **최종 분석 데이터를 만드는 흐름**은 해 오신 것과 같습니다: 불러오기 → 조인 → 가공.
- 이 흐름이 **세 파일로 나뉠 뿐**입니다: 불러오기·조인·집계는 repository(ORM), 가공은 service, 보여주기는 프론트.
- 노트북에서 만든 분석 로직(merge, groupby, 비율 계산)이 이미 있다면 그대로 옮기면 됩니다. 테이블에서 바로 계산되는 집계는 repository의 ORM 쿼리로, 그 결과로 만드는 지표 계산은 service로 나눠 담으면 됩니다.

=====================================================================================

# 내가 해야 할 일 (2026-12-11 기준 체크리스트)

작성 당시(main `5dc2c32`)에는 sub2 백엔드에 상수 두 개와 빈 라우터만 있었습니다. **12/15 현재 0~8단계 대부분 완료**, 남은 항목은 체크 안 된 것들입니다.

> **2026-12-11 결정: sub2 데이터만 쓰는 1단계 단독판을 먼저 완성한다.**
> - 1단계: 분석 5 유입 패턴 + 분석 3 세부업종 구성 + 분석 4 외식물가 대비 소비 (sub2 테이블 3개 + `common_region`, 2026-01~10)
> - 2단계: sub1 결합(분석 1·2, 분석 3 도민 음식점업 비중). 아래 **[2단계]** 표시 항목은 1단계가 끝난 뒤에 한다.
> - 3단계(12/15 추가, 완료): sub3 결합(분석 6 상권 분석). 아래 **[3단계]** 표시 항목. 도민 음식점업 비중 추이는 12/15 화면·AI에서 뺐다(API 계산은 남김).
> - 지표·참고 값·화면 구성: `docs/01_서비스기획_아키텍처설계서/sub2.md` 4.0·4.3·4.4·4.5·5.1·6.3절

## 0. 시작 전 확인
- [x] 공용 DB에 sub2 마이그레이션 두 개가 적용됐는지 확인 → 9개 모두 적용됨 (결과: `12/DB 확인 결과 (2026-12-11).md`)
- [x] 세 테이블 행 수가 load.py 검증 값과 같은지 확인 → 860 / 190 / 1,440행, 합계까지 CSV와 일치
- [x] 제주 시도 코드(`sub2_dining_price_monthly.region_code`) 실제 값 확인 → **`6490000`**: `SELECT DISTINCT region_code, region_name FROM sub2_dining_price_monthly;` → 분석 4에서 "제주 vs 나머지 15개 시도"를 나눌 때 상수로 씀
- [x] sub1 적재 기간 확인 → 카드·방문객 모두 `202001`~`202609`, 읍면동 43개 모두 겹침, 2026년 outlier 1개(202607 도민 동홍동 숙박업)
- [ ] 탐색용 SQL은 `database/sub2/`에 `.sql`로 저장해 두기 (분석 1~4 쿼리를 SQL로 먼저 짜 보고 참고 값과 맞는지 확인 → 그다음 ORM으로 옮김)

## 1. `backend/app/models/sub2.py` (새로 작성)
- [x] `Sub2NavArrivalMonthly`, `Sub2DiningSpendMonthly`, `Sub2DiningPriceMonthly` 3개 (2026-12-11 작성, DB와 컬럼·PK 일치, 행 수·합계 일치 확인) (`menu_name` 포함, 연결표 테이블은 만들지 않음)
- [x] `VISITOR_TYPES = ('도민', '관광객')`, `JEJU_REGION_CODE = '6490000'` 상수
- [x] **sub1 테이블은 매핑하지 않음** (같은 세션에서 sub1 모델과 함께 써도 충돌 없음 확인) → `from app.models.sub1 import Sub1CardConsumptionMonthly, Sub1VisitorsMonthly`로 가져다 씀 (같은 테이블을 두 번 매핑하면 충돌)

## 2. `backend/app/repositories/sub2.py` (새로 작성)
ORM 쿼리만 쓰고, 비율·지수 계산은 하지 않습니다. 커밋도 하지 않습니다.
**1단계 (sub2 단독판)** ✅ 2026-12-11 작성 (sub1 repository 모양: dict 목록 반환, `_sum_int`)
- [x] `list_dongs(session)`, `find_dong_codes(session, sigungu, dong)`: 읍면동 선택지, 시·읍면동 조건 → 행정동 코드 목록
- [x] `sum_nav(session, by=..., year_months, dong_codes, visitor_types)`: 내비 도착 하나로 세 가지를 다 함 (`by`에 `adm_dong_code`가 있으면 `emd_name`, `sigungu_name`을 붙임)
  - 월 추이 `by=('year_month', 'visitor_type')`
  - 관광객 비중 `by=('adm_dong_code', 'visitor_type')` (2단계 분석 1·2도 이걸로)
  - 계절 변동폭 `by=('adm_dong_code', 'year_month')` + `visitor_types=['관광객']`
- [x] `sum_dining_spend(session, by_month=True/False, ...)`: 월 × 업종 / 기간 합계 업종별 (분석 3 지표 2, 분석 4)
- [x] `list_menus(session)`, `list_dining_prices(session, year_months, menu_codes, region_codes)`: 16개 시도 행 그대로 (제주 vs 다른 시도 평균·순위·지수는 service에서)
- [x] `list_year_months(session)`: 세 테이블에 모두 있는 월 (기간 선택지, 범위 밖 422 판단)
- 제외 규칙(추자·우도, 삼겹살 환산 전)은 repository에서 걸지 않음 → service가 `dong_codes`·`menu_codes`로 골라 넘김

**삼겹살 환산 전 제외 (2026-12-11 확정)**
- [x] `services/sub2.py`에 `EXCLUDED_MENUS = {'BD': (메뉴명, 화면에 보여 줄 사유)}` 추가 (`EXCLUDED_DONGS`와 같은 방식)
- [x] service: 가격 지수·제주 vs 다른 시도·순위·KPI 계산에서 `EXCLUDED_MENUS` 빼기
- [x] schema·`/options`: 비교 메뉴 8개와 별도로 `excludedMenus`(코드·이름·사유) 내려주기. 제외 메뉴를 `menu`로 요청하면 사유를 담은 422 (제안)
- [x] 화면: 메뉴 선택지에서 빼고, 외식물가 영역에 "삼겹살 환산 전은 비교에서 제외" + 사유 툴팁/하단 문구, 푸터에도 사유
- [x] AI 프롬프트 LIMITS에 "삼겹살은 200g 환산 가격으로만 비교" 한 줄

**[2단계] sub1 결합**
- [x] `card_by_dong(...)`: sub1 카드 읍면동 × 업종 합계 (분석 1은 `내국인 관광객`, 분석 3은 `도민`) → 실제 이름 `sum_card(by=..., visitor_type=...)` (2026-12-11)
- [x] `visitors_by_dong(...)`: sub1 SKT 내국인 방문객 합계 (분석 2 분모) → 실제 이름 `sum_visitors_by_dong` (2026-12-11)
- [x] `data_range(...)`에 sub1 최대 월 추가 → `list_card_months`·`list_visitor_months`로 따로 받아 service에서 교집합
- [x] ⏰ **리마인드: sub1 BC카드에 행이 없는 칸을 0으로 볼지, "자료 없음"으로 볼지 정하기** (2026-12-11 보류, 2단계 repository 만들 때 결정) → **자료 없음(null)으로 결정** (sub1 Q6·Q7 규칙, 2026-12-11)
  - 충돌: `note.md` 분석 1은 "BC카드에 없는 조합은 0으로 본다(LEFT JOIN + COALESCE)"인데, `models/sub1.py` 주석은 "원본에 없는 조합은 0으로 채우지 않고 화면에서 '자료 없음'"이다.
  - 읍면동 단위(업종 5개 합)는 2026-01~09에 43개 동이 모두 있어서 영향이 없다. **업종별로 나눌 때만** 생긴다.
  - 2026-01~09 빈 칸 수 (DB 확인, 43동 × 5업종 × 9개월 = 1,935칸 중)
    - 내국인 관광객: 16칸 (예술스포츠여가업 15, 숙박업 1 / 추자면 9, 이호동 5, 송산동·화북동 각 1)
    - 도민: 32칸 (숙박업 20, 예술스포츠여가업 12 / 추자면 9, 화북동 9, 효돈동 7, 서홍동 4, 송산동 3)
  - 추자면 9칸은 어차피 `EXCLUDED_DONGS`로 분석 1 지표에서 빠진다.
  - 정한 뒤 `note.md` 분석 1의 해당 줄도 맞춰 고친다.
- [x] [2단계] sub1 카드 조회 시 금액과 함께 `use_count`, 이상치 칸 수(`func.count().filter(quality_flag == 'outlier')`)도 가져오기 → service에서 순위 계산할 때 이상치·30건 미만 제외 (sub1 규칙 그대로, 2026-12-11 결정)
- [x] `SUM`은 `cast(func.sum(...), BigInteger)`로 감싸기 → 안 하면 Decimal이 와서 JSON·계산에서 문제 (sub1 `_sum_int` 참고)

## 3. 테스트 `backend/tests/sub2/test_sub2_orm.py`, `test_sub2_service.py` (12/15 이름 변경, 원래 `test_orm.py`·`test_service.py`)
- [x] 2026-12-11 작성, 공용 DB에서 14개 모두 통과 (모델 컬럼·PK = DB, lazy='raise', 상수(MENU_INDUSTRY·EXCLUDED_MENUS·EXCLUDED_DONGS·JEJU_REGION_CODE) = DB 값, 조회 함수, 참고 값)
- [x] pytest 설치 (12/15, `python -m pip install pytest`). `requirements.txt`에는 여전히 없음 → 다른 조원도 각자 설치해서 쓰는 중, 추가 여부는 팀 논의
- [x] 팀 규칙에 맞춰 파일 이름 변경: `test_sub2_orm.py`, `test_sub2_service.py` (같은 이름이면 pytest 수집이 멈춤, sub1 트러블슈팅 S1-03). sub2.md 268~269줄의 파일 이름도 같이 고침
- [x] 행 수·합계가 load.py 검증 값과 같은지
- [x] 1단계 참고 값이 나오는지 (sub2.md 9절, 기간 2026-01~10 전체 지역)
  - 분석 5: 애월읍 관광객 도착 723,958건, 화북동 관광객 비중 14.6%, 남원읍 계절 변동폭 2.58배
  - 분석 3: 외식 월 총액 5월 861.1억 원(최고), 한식 일반 구성비 30.1%
  - 분석 4: 2026-10 삼계탕 가격 지수 106.2, 칼국수 제주/다른 시도 평균 115.0%(1위), 제주 메뉴 평균 지수 101.0(16개 시도 중 최저)
- [x] [2단계] 결합 참고 값 (분석 2 일도1동 약 110 등) → 화북동 73.8만·일도1동 109.9·삼도1동 32.4·음식점업 비중 2026-09 34.9%, sub2 vs sub1 음식점 23원 이내 (test_service 17개 통과)
- [x] 실행: `python -m pytest backend/tests/sub2 -v` → 12/15 시도했으나 **공용 DB(172.18.31.61) 연결 시간 초과로 32개 모두 건너뜀**. DB가 살아나면 다시 돌리기 (건너뛰기 처리는 이미 들어가 있음) → **12/15 DB 다시 켜진 뒤 32 passed** (1.39초)
- [x] [3단계] 상권 분석 테스트 4개 추가(기준월·기준선·유형 개수·조건 무관·유형 규칙·업종 칩) → **12/15 36 passed**

## 4. `backend/app/schemas/sub2.py` (새로 작성)
✅ 2026-12-11 작성. 임시 FastAPI 앱으로 확인: 쿼리 `ymFrom`·`ymTo` 카멜케이스로 받음, 시작 > 끝·월 형식·메뉴 코드 형식 틀리면 422
- [x] `Sub2Condition`: `ym_from`, `ym_to`(비우면 데이터 첫·끝 달), `sigungu`, `dong`, `menu`(메뉴 코드 BA~BI, 비우면 가격 변동이 가장 큰 메뉴). 시작 > 끝이면 422 (`model_validator`)
- [x] `Sub2ChatRequest(ChatRequest, Sub2Condition)`
- [x] `OptionsResult`: `yearMonths`, `sigungus`, `dongs`, `menus`(비교 8개, 연결 업종 포함), **`excludedMenus`·`excludedDongs`(코드·이름·사유)**
- [x] `SummaryResult` = 조건 + `kpi` + `inflow`(분석 5) + `dining`(분석 3) + `price`(분석 4) + `notes`(푸터 데이터 한계)
  - `Kpi`: `touristArrivals`·`diningSpend`(끝 월 값 + 전월 대비, `MonthValue`), `topTouristShareDong`, `priciestMenu`
  - `inflow`: `monthly`(2026-10 `note`), `byDong`(제외 동은 `touristShare` null + `excludedReason`), `seasonality`, `seasonalityMinArrivals`
  - `dining`: `scopeNote`(제주 전체 기준), `monthly`, `composition`, `increases`·`decreases`, `minShareForRank`
  - `price`: `scopeNote`, `menu`, `trend`, `compare`(16개 시도 중 순위), **`excludedMenus`(사유 표시용)**
- [x] 값 표기: 비중·증감률은 0~1 비율(sub3와 같음), 지수는 시작 월 = 100, `priceRatio`는 제주 ÷ 다른 시도 평균
- [x] `Field(description=...)` 한국어
- [x] service에서 할 것: `menu=BD`(제외 메뉴)는 형식은 맞아 스키마를 통과하므로 service가 사유를 담아 422
- [x] [2단계] 분석 1·2, 도민 음식점업 비중 → `SummaryResult`에 필드 추가 (1단계 필드는 바꾸지 않음)
- [x] [3단계] `SummaryResult.supply`(`SupplySection`·`SupplyDongItem`·`SupplyGroup`·`SupplyGroupDong`). 필드 이름에 숫자를 넣으면 카멜케이스 변환이 `storesPer10K`처럼 바뀌어 프론트가 못 읽음 → `store_density`로 이름 변경

## 5. `backend/app/services/sub2.py` (기존 상수 아래에 추가)
✅ 2026-12-11 1단계 작성. `tests/sub2/test_service.py`(현 `test_sub2_service.py`) 11개 + `test_orm.py` 14개 공용 DB에서 통과, 인사이트 프롬프트는 AI 서버 호출 없이 생성만 확인
- 파일 구조: 분석 규칙 상수(`EXCLUDED_DONGS`, `MENU_INDUSTRY`, `EXCLUDED_MENUS`, `NAV_MONTH_NOTES`, 순위 기준) → options → summary(`_calc_inflow`, `_calc_dining`, `_calc_price`) → insight·chat → 조건 확인 → 도우미
- 전월 대비는 조회 기간 밖이라도 데이터에 전월이 있으면 비교 (첫 달 202601만 null)
- 메뉴를 안 고르면 기간 중 제주 가격 변동이 가장 큰 메뉴 (전체 기간이면 삼계탕)
- [x] `get_options(session)`
- [x] `calc_summary(session, cond)`: 1단계는 분석 5·3(지표 2)·4 계산, 2단계에서 분석 1·2·3(지표 1·3) 추가
- [x] [3단계] `_calc_supply(session)`: sub3 최근 스냅샷(202609) 월에 내비·sub1 카드가 있는지 확인 → 기준선(섬 제외 관광객 비중 51.14%, 도착 1만 건당 음식점 134.31곳) → 유형 4개 + 섬 제외. 조건과 상관없이 제주 전체. 업종 칩은 `STORE_GROUPS`(sub3 중분류 묶음)로 `_supply_group`
  - 분석 5: 관광객 비중, 전월 대비 증감, 계절 변동폭 (순위에서 추자·우도 제외, 변동폭은 관광객 도착 5만 건 이상만)
  - 분석 3: 월 총액·전월 대비, 구성비, 기준월 대비 증감과 구성비 변화(%p) (증감 순위는 구성비 1% 이상 업종만)
  - 분석 4: 메뉴별 가격 지수·연결 업종 소비 지수(시작 월 = 100), 제주/다른 시도 15개 평균, 16개 시도 중 순위
  - KPI: 관광객 도착 수(전월 대비) / 관광객 비중 1위 읍면동 / 도민 외식 소비(전월 대비) / 제주가 가장 비싼 메뉴
- [x] `get_insight(session, cond)` → `create_insight(ROLE, TOPIC, _ai_summary(...), conditions, focus)` (이름은 sub3와 같게 `_ai_summary`)
- [x] `get_chat(session, req)` → `create_chat_answer(...)`
- [x] `_ai_summary(s)`: AI에 보낼 요약(상위·하위 5, 합계, 증감, 데이터 한계). **원본 행 금지** (약 3,800자)
- [x] `ROLE`, `TOPIC`, `LIMITS` 상수 (LIMITS 9줄, 삼겹살 200g 환산 줄 포함. `notes`로 푸터에도 그대로 나감)
- [x] 검증: 없는 시·읍면동·메뉴 → 404, 범위 밖 기간·제외 메뉴(BD) → 422 (BD는 사유 문장을 detail에)
- [ ] 실제 AI 서버로 `/insight` 한 번 호출해 보기 (router 만든 뒤, 목업이면 `parsed: false`)

**계산할 때 놓치기 쉬운 것**
- [x] [2단계] 방문객 구분 이름이 표마다 다름: 내비 `'관광객'` ↔ sub1 카드 `'내국인 관광객'` → `NAV_TO_CARD_VISITOR` 상수로 짝짓기
- [x] [2단계] 기간이 다름: sub2 2026-01~10, sub1 ~2026-09 → 분석 1·2·3은 `min(ym_to, sub1 최대 월)`로 자르고, 잘랐다는 사실을 응답에 표시
- [x] `EXCLUDED_DONGS`(추자·우도): 도착 수 자체는 보여 주고, 도착이 분모인 지표만 `None`(화면에서 `-`). 1단계에서는 관광객 비중·변동폭 **순위**에서 뺌 (추자면은 10개월 도착 1,001건뿐이라 비중이 75%로 튐)
- [x] [2단계] sub1 `quality_flag = 'outlier'` 셀: 합계에는 포함, 순위·지수에서는 제외 (sub1 규칙)
- [x] 금액이 작은 업종(무도 유흥주점 1월 → 10월 +596%)은 증감률이 튐 → 구성비 1% 미만 업종은 증감 순위에서 제외
- [x] 삼겹살은 메뉴끼리 비교할 때 환산 후(BE)만 (환산 전 BD는 시도마다 판매 단위가 100~250g으로 달라, 제주가 다른 시도 평균의 120.5%로 보여도 비교가 맞지 않음. 환산 후는 99.5%) → `EXCLUDED_MENUS`로 빼고 사유를 화면에 표시 (위 "삼겹살 환산 전 제외")
- [x] `MENU_INDUSTRY`: 한 업종에 메뉴가 여러 개 연결되므로 업종 소비를 메뉴별로 **합산하지 않기** (삼계탕·삼겹살 환산 후의 소비 지수가 같은 값인지 테스트로 확인)
- [x] 분석 4 지수 기준월은 **조회 시작 월** = 100 (기본 2026-01), 다른 시도 평균은 제주를 뺀 15개 단순 평균
- [x] 2026-10 도민 도착 급증(확인 필요 13번)은 원인 미확인 → LIMITS와 월 추이 `note`(화면 툴팁용)에 표시

## 6. `backend/app/routers/sub2.py` (기존 빈 틀 채우기)
✅ 2026-12-11 작성 (예시 주석만 있던 빈 틀을 교체, 태그 이름 `sub2 도민 외식·유입 패턴`)
- [x] `GET /options`, `GET /summary`, `GET /insight`, `POST /chat` (routers/sub3.py 모양 그대로)
- [x] `session: Session = Depends(get_session)`
- [x] `summary=`, `description=`, `responses={404, 422, 502}` 한국어로 (422에 "제외 메뉴는 사유를 detail에" 명시)
- [x] `main.py`는 고치지 않음 (sub2 라우터는 이미 등록돼 있음)

## 7. 실행해서 확인
2026-12-11 `app.main`을 테스트 클라이언트로 띄워 확인 (uvicorn 대신)
- [x] `/api/health` → `database: ok`, `aiServer: error`
- [x] Swagger 쿼리 이름이 `ymFrom`, `ymTo`, `sigungu`, `dong`, `menu`로 나옴, sub2 경로 4개
- [x] `/options`, `/summary`(기본·조건 지정) 200, 오류 5종(BD·범위 밖·시작 > 끝·없는 동·메뉴 형식) 404/422 + 한국어 detail
- [x] insight·chat → 502 "AI_TEAM_TOKEN 이 설정되지 않았습니다" (루트 `.env`에 토큰이 비어 있음. 요청은 AI 서버로 나가지 않음)
- [ ] ⚠️ 루트 `.env`에 `AI_TEAM_TOKEN`(팀 토큰) 채우고 insight 다시 호출 → 목업이면 `parsed: false`가 정상
- [ ] 직접 `cd backend` → `uvicorn app.main:app --reload` → `http://localhost:8000/docs`에서 눈으로 한 번 확인

## 8. 화면 연결
✅ 2026-12-11 작성. uvicorn으로 띄우고 Edge 헤드리스 스크린샷으로 화면 확인 (sub3 화면 모양을 따름)
- [x] `frontend/pages/sub2.html`: 빈 골격을 교체. 필터(시작·끝 월, 시, 읍면동) → KPI 4 → 유입 패턴(월 추이, 관광객 비중 높은/낮은 곳, 계절 변동폭) + 월 외식 소비 → 도민 외식 구성(구성비, 증감 표) → 외식물가(제외 메뉴 안내, 메뉴 선택 + 지수 추이, 제주 vs 다른 시도) → 인사이트·질문하기 → 푸터(`notes`)
- [x] `frontend/css/sub2.css` (새로): 영역 제목·범위 표시, 막대 목록, 증감 표, 제외 메뉴 안내 박스
- [x] `frontend/js/sub2/main.js`: `/summary`와 `/insight`를 **따로** 호출 (인사이트 502여도 차트는 그대로, 실패 안내에 서버 detail 표시)
- [x] `initChat()`으로 질문하기 연결 (`POST /api/sub2/chat`), 조건 바뀌면 대화 초기화
- [x] 시·읍면동 필터 옆 "(유입 패턴에만 적용)", 외식·외식물가 영역 제목 옆에 `scopeNote`("제주 전체 기준")
- [x] 삼겹살 환산 전: 메뉴 선택지에서 빼고, 외식물가 영역 위 안내 박스에 사유 표시 + 푸터에도 표시
- [x] 2026-10 도민 도착: 차트에 감귤색 큰 점 + 툴팁·캡션에 원인 미확인 문구
- [x] 증감은 ▲(빨강)·▼(파랑) 기호와 색을 함께 (style.css `tone--up/down`)
- [ ] 메뉴 탭 이름: 공통 `js/common/layout.js`의 TOPICS가 아직 "도민 외식·유입 소비"(페이지 제목은 "도민 외식·유입 패턴", 12/15 main에서도 그대로). 공통 파일이라 팀에 바꿀지 물어보기
- [ ] AI 토큰 넣은 뒤 화면에서 인사이트·질문하기 실제 응답 확인

## 9. 문서·소통
- [x] sub2.md에 1단계 단독판 반영 (2026-12-11: 4.0 단계 구분, 4.3·4.4 1단계 지표와 참고 값, 4.5 분석 5 신규, 5.1 단독판 화면, 6.1·6.3, 9절 참고 값, 10절 7·8번)
- [x] `docs/01_서비스기획_아키텍처설계서/sub2.md` 5.4(구현 상태)·6절(API) 실제 구현에 맞게 갱신
- [ ] `docs/팀원별 기능구현 현황.md`의 송지영 행은 이미 API 경로가 적혀 있음 → 구현 후 맞는지만 확인
- [ ] `docs/prompt_retro/송지영.md` 회고 누적 (마지막 갱신 12/10, "다음 작업"이 아직 API·화면 구현으로 적혀 있음)
- [ ] [2단계] main 반영 (지금은 gina 작업 폴더에만 있음)
- [x] [2단계] `LIMITS`에 "내비 관광객은 내·외국인 구분이 없어 내국인 관광객으로 간주함" 한 줄 추가 (12/15, LIMITS 13줄 → 화면 푸터·AI 프롬프트에 자동 반영)
- [ ] sub2 실행·검증 가이드(`docs/02_구축운영가이드/`), 트러블슈팅 보고서(`docs/03_트러블슈팅보고서/`) — sub1·sub3·sub5는 있음
- [ ] [2단계] 윤보라 님(sub1)께 "sub2가 `models/sub1.py`의 BC카드·SKT 모델을 읽어 쓴다"고 알리기 (컬럼 이름이 바뀌면 sub2가 깨짐)
- [ ] 확인 필요 3번(메뉴-업종 연결표 확정) 팀 확정되면 `MENU_INDUSTRY`만 고치기
