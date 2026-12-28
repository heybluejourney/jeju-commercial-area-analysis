# pytest 정리 (sub2 기준)

작성 2026-12-15. 실제 실행 결과는 맨 아래 "실행 기록"에 있습니다.

## 1. pytest가 하는 일

`test_`로 시작하는 파일과 함수를 찾아서 실행하고, 안에 있는 `assert`가 모두 맞는지 확인합니다.

```python
# 설명용 예시 (실제 테스트를 짧게 줄임)
def test_vehicle_dependency_reference_values(session):
    c = service.calc_summary(session, Sub2Condition()).combined
    assert c.low_vehicle_threshold == pytest.approx(43.98, abs=0.01)
```

- `assert` 뒤의 식이 참이면 통과, 거짓이면 실패입니다. 실패하면 어떤 값이 왜 다른지 보여 줍니다.
- 분석할 때 노트북에서 "숫자가 맞나?"를 눈으로 확인하던 일을, 코드로 적어 두고 언제든 다시 돌리는 것입니다.
- 쓰는 이유: 코드를 고치거나(예: 차트 기준선 추가), main을 병합하거나, 데이터를 다시 적재했을 때 **이전에 맞던 숫자가 그대로인지** 1~2초 만에 확인할 수 있습니다.

## 2. 우리 프로젝트 설정

| 항목 | 상태 |
| --- | --- |
| 설치 | pytest 9.2.0 설치됨 (`python -m pytest --version`). `requirements.txt`에는 아직 없음 → 팀에 추가 제안 |
| `backend/tests/conftest.py` | `backend` 폴더를 import 경로에 넣어 줌 → 어디서 실행해도 `import app`이 됨 (팀 공통 파일, 수정하지 않음) |
| 테스트 폴더 | `backend/tests/common`, `sub1` ~ `sub5` |
| 파일 이름 | `test_sub2_orm.py`, `test_sub2_service.py`처럼 **주제 이름을 붙임**. 다른 주제에도 `test_orm.py`가 있으면 pytest가 같은 이름 모듈로 착각해 오류(import file mismatch)가 나기 때문 |
| DB | 실제 공용 DB(172.18.31.61)에 **읽기만** 해서 확인. 테스트용 DB는 따로 없음 |
| 실행 위치 | 저장소 루트(`AICommericalAreaAnalysis/`) |

> 예전에는 pytest가 없어서 테스트 함수를 직접 부르는 임시 실행기(scratchpad의 `run_sub2_tests.py`)로 돌렸습니다. 이제는 필요 없습니다.

## 3. 실행 명령 (저장소 루트에서)

| 하고 싶은 것 | 명령 |
| --- | --- |
| sub2 전체 | `python -m pytest backend/tests/sub2` |
| 테스트 이름까지 보기 | `python -m pytest backend/tests/sub2 -v` |
| 파일 하나 | `python -m pytest backend/tests/sub2/test_sub2_service.py -v` |
| 이름에 단어가 들어간 것만 | `python -m pytest backend/tests/sub2 -k vehicle -v` |
| 건너뛴 이유 보기 | `python -m pytest backend/tests/sub2 -rs` |
| 처음 실패에서 멈추기 | `python -m pytest backend/tests/sub2 -x` |
| 지난번 실패한 것만 다시 | `python -m pytest backend/tests/sub2 --lf` |
| 팀 전체 | `python -m pytest backend/tests` |

- `pytest` 대신 `python -m pytest`로 쓰면 지금 쓰는 파이썬(3.13)의 pytest가 확실히 실행됩니다.

## 4. 결과 읽는 법

```
backend/tests/sub2/test_sub2_service.py ......s..F
================ 30 passed, 1 skipped, 1 failed in 1.52s ================
```

| 표시 | 뜻 | 할 일 |
| --- | --- | --- |
| `.` / PASSED | 통과 | 없음 |
| `F` / FAILED | `assert`가 틀림 (숫자가 바뀜, 코드 버그) | 아래 출력에서 기대값과 실제값 비교 |
| `E` / ERROR | 테스트 준비(fixture) 중 오류 | import 오류, 연결 설정 확인 |
| `s` / SKIPPED | 일부러 건너뜀 (예: DB 연결 안 됨) | **검증이 안 된 것.** 통과로 착각하지 않기 |

**주의: DB가 꺼져 있으면 sub2 DB 테스트는 실패가 아니라 `skipped`로 나옵니다.** 끝줄이 `36 passed`인지, `36 skipped`인지 반드시 확인합니다. DB 연결을 기다리느라 몇십 초 걸린 뒤 skipped가 나오면 DB가 꺼진 것입니다.

## 5. sub2 테스트 구성 (36개)

### `test_sub2_orm.py` (14개): 모델·조회 함수가 DB와 맞는지

| 테스트 | 확인 내용 |
| --- | --- |
| `test_model_columns_match_db` (3개) | 모델 컬럼이 실제 테이블 컬럼과 같은지 (마이그레이션과 모델이 어긋나면 실패) |
| `test_relationship_is_lazy_raise` | 관계를 몰래 추가로 조회하지 않게 막아 두었는지 |
| `test_constants_match_db` | `EXCLUDED_DONGS`·`MENU_INDUSTRY` 코드가 DB 값에 있는지 |
| `test_dongs_and_dong_codes`, `test_year_months` | 읍면동 43개, 월 10개 |
| `test_sum_nav_*` (5개) | 내비 합계 15,849,557, 관광객 8,234,628, 읍면동·계절 변동폭 참고 값, 잘못된 묶음 기준 거절 |
| `test_sum_dining_spend`, `test_list_dining_prices` | 외식 소비 합계 778,890,278,807원, 외식물가 1,440행 |

### `test_sub2_service.py` (22개): 화면에 나가는 계산 결과

| 묶음 | 테스트 | 확인 내용 |
| --- | --- | --- |
| 1단계 | `test_options_exclude_menu_with_reason` | 메뉴 8개, 삼겹살 환산 전 제외와 사유 |
| | `test_summary_default_period_and_kpi` | 기본 기간 2026-01~10, KPI 값 |
| | `test_inflow_/dining_/price_reference_values` | 유입·외식 구성·외식물가 참고 값 |
| | `test_region_filter_applies_to_inflow_only` | 시·읍면동 조건이 유입에만 걸리는지 |
| | `test_invalid_conditions` (5개) | 잘못된 조건 → 422 / 404 |
| 2단계 (sub1 결합) | `test_combined_period_cut_to_sub1` | 결합 기간이 2026-09에서 잘리고 안내가 나오는지 |
| | `test_spend_per_arrival_reference_values` | 1건당 소비 1위 화북동 약 738,439원, 섬 제외 |
| | `test_vehicle_dependency_reference_values` | 일도1동 109.9, 삼도1동 32.4, 낮음 기준 |
| | `test_vehicle_threshold_ignores_region_filter` | 차량 의존도 기준이 지역 조건과 상관없이 같은지 |
| | `test_restaurant_share_reference_values` | 도민 음식점업 비중 28.3% → 36.2% → 34.9% (화면·AI에서는 2026-12-15 뺐지만 API 계산은 남아 있어 유지) |
| | `test_sub2_dining_matches_sub1_restaurant` | sub2 음식점 세부 합계 = sub1 도민 음식점업 (월별 23원 이내) |
| 차트 기준선 | `test_baselines_for_diverging_charts` | 제주 전체 관광객 비중, 외식 소비 월평균 기준선 |
| 3단계 (sub3 결합, 상권 분석) | `test_supply_snapshot_reference_values` | 기준월 202609, 기준선 51.1%·134.3곳, 음식점 수 합계 19,232, 유형별 14·7·7·13·2 |
| | `test_supply_ignores_conditions` | 기간·지역 조건을 바꿔도 상권 분석 값이 같은지 (항상 2026-09 제주 전체) |
| | `test_supply_type_rule` | 관광객 비중·음식점 밀도가 기준선보다 높은지에 따라 유형이 정해지는지 |
| | `test_supply_store_groups` | 업종 칩 '전체' = 기존 값, 칩별 점포 수 합 = 전체, 카페 2,958곳·20.56곳, 용담2동 1위 |

## 6. 테스트에 쓰는 문법

### fixture: 테스트에 필요한 준비물

```python
@pytest.fixture(scope='module')        # 파일 하나에서 한 번만 만든다
def engine():
    ...
    try:
        with eng.connect():
            pass
    except OperationalError:
        pytest.skip('DB 에 연결할 수 없어 DB 테스트를 건너뜁니다.')   # 실패가 아니라 건너뜀
    yield eng                          # 테스트들이 이걸 받아 씀
    eng.dispose()                      # 다 끝나면 정리

@pytest.fixture
def session(engine):                   # 테스트마다 새 세션
    with Session(engine) as s:
        yield s
        s.rollback()                   # 읽기만 하지만 혹시 모를 변경도 되돌림
```

- 테스트 함수 인자에 `session`이라고 쓰면 pytest가 위 fixture를 찾아 넣어 줍니다.

### parametrize: 같은 테스트를 입력만 바꿔 여러 번

```python
# 설명용 예시 (실제 test_invalid_conditions 를 짧게 줄임)
@pytest.mark.parametrize('cond, status', [
    ({'menu': 'BD'}, 422),             # 삼겹살 환산 전
    ({'dong': '없는동'}, 404),
])
def test_invalid_conditions(session, cond, status):
    with pytest.raises(HTTPException) as err:      # 이 오류가 나야 통과
        service.calc_summary(session, Sub2Condition(**cond))
    assert err.value.status_code == status
```

### approx: 소수 비교

```python
assert trend['202101'] == pytest.approx(0.283, abs=0.001)   # 0.282 ~ 0.284면 통과
```

- 비율·평균은 반올림 때문에 딱 맞지 않으므로 `==` 대신 `approx`로 허용 오차를 줍니다.

## 7. 언제 고쳐야 하나

| 상황 | 할 일 |
| --- | --- |
| 데이터를 다시 받아 적재함 (값 정정) | 참고 값이 바뀌므로 테스트 기대값과 `sub2.md` 참고 값을 같이 고침 |
| sub3이 상가정보를 새 달로 다시 받음 | 3단계 테스트(기준월·점포 수·유형 개수)가 바뀜 → 새 기준월 값으로 기대값 갱신 |
| sub1이 카드·방문객 데이터를 갱신함 | 2단계 테스트(1건당 소비, 차량 의존도, 음식점업 비중)가 실패할 수 있음 → 바뀐 값인지 버그인지 확인 |
| sub1 모델 컬럼 이름이 바뀜 | sub2 2단계 조회가 깨짐 → sub1 담당자와 확인 |
| main 병합 후 | `python -m pytest backend/tests/sub2`로 한 번 확인 |
| 새 분석·차트를 추가함 | 그 계산의 참고 값 테스트를 한 개 이상 추가 |

## 실행 기록

| 날짜 | 명령 | 결과 |
| --- | --- | --- |
| 2026-12-15 | `python -m pytest backend/tests/sub2 -v` | **32 passed** (1.39초). 공용 DB 다시 켜진 뒤 실제 데이터로 확인 |
| 2026-12-15 | `python -m pytest backend/tests/sub2 backend/tests/common -q` | 43 passed, 경고 1개(starlette TestClient 관련, 동작과 무관) |
| 2026-12-15 | `python -m pytest backend/tests/sub2 -q` | **36 passed**. 3단계 상권 분석 테스트 4개 추가 후 확인 |
