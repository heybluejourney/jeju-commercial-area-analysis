"""sub3 적재 데이터 정합성 테스트 (실제 DB 읽기 전용, AI 서버 불필요).

실행 (저장소 루트에서): python -m pytest backend/tests/sub3/test_sub3_integrity.py -v
DB 가 없으면 건너뛴다. 기댓값을 숫자로 적지 않고 관계식으로 확인하므로, 데이터를 다시 받아 적재해도 그대로 통과해야 한다.
"""

import pytest
from sqlalchemy import text

from app.repositories import sub3 as repo
from app.schemas.sub3 import MinStores, Sub3Condition
from app.services import sub3 as service


def test_store_count_plus_duplicates_equals_total(real_db):
    """SUM(store_count) + duplicate_count = total_count (원본 건수). load.py 가 적재 때 확인하는 식을 다시 확인한다."""
    total, duplicates, stores = real_db.execute(text(
        'SELECT s.total_count, s.duplicate_count, (SELECT SUM(store_count) FROM sub3_store_count) FROM sub3_snapshot s'
    )).one()
    assert stores + duplicates == total


def test_segment_sums_equal_total(real_db):
    """구분별 점포 수를 더하면 전체 점포 수와 같다(구분에 안 속하는 점포가 없다)."""
    rows = dict(real_db.execute(text(
        'SELECT i.segment, SUM(c.store_count) FROM sub3_store_count c JOIN sub3_industry i USING (scls_code) GROUP BY 1'
    )).all())
    total = real_db.execute(text('SELECT SUM(store_count) FROM sub3_store_count')).scalar()
    assert set(rows) == {'general', 'specialized'}
    assert sum(rows.values()) == total


def test_view_belongs_to_one_segment(real_db):
    """화면 업종 묶음(view_code) 하나는 분석 구분 하나에만 속한다(같은 묶음이 두 구분에 걸치면 비중 분모가 어긋난다)."""
    crossing = real_db.execute(text(
        'SELECT view_code FROM sub3_industry GROUP BY view_code HAVING COUNT(DISTINCT segment) > 1'
    )).all()
    assert crossing == []


def test_every_store_dong_is_in_common_region(real_db):
    """점포 수 행의 읍면동이 모두 공통 코드표에 있고(FK), 집계에 쓰인 읍면동 수가 코드표와 같다."""
    orphan = real_db.execute(text(
        'SELECT count(*) FROM sub3_store_count c LEFT JOIN common_region r USING (adm_dong_code) WHERE r.adm_dong_code IS NULL'
    )).scalar()
    used, regions = real_db.execute(text(
        'SELECT (SELECT count(DISTINCT adm_dong_code) FROM sub3_store_count), (SELECT count(*) FROM common_region)'
    )).one()
    assert orphan == 0 and used == regions


@pytest.fixture
def all_cells(monkeypatch):
    """쏠림 지수에서 최소 점포 기준과 개수 제한을 풀어 점포가 있는 모든 칸을 받는다(가중 평균 검증용)."""
    monkeypatch.setattr(service, 'min_stores_for', lambda seg: MinStores(applied=0, all_industries=0, selected_industry=0))
    monkeypatch.setattr(service, 'CONCENTRATION_TOP', 100000)


def test_concentration_weighted_average_is_one_for_every_segment_and_view(real_db, all_cells):
    """실제 데이터에서 구분 × 업종 묶음마다 쏠림 지수의 동네 점포 수 가중 평균이 1.0이다."""
    ym = repo.get_latest_snapshot(real_db).year_month
    checked = 0
    for segment in service.SEGMENT_NAMES:
        rows = repo.count_by_dong_view(real_db, ym, segment)
        dong_total, grand = {}, 0
        for row in rows:
            dong_total[row.emd_name] = dong_total.get(row.emd_name, 0) + row.store_count
            grand += row.store_count
        for view in sorted({row.view_name for row in rows}):
            cond = Sub3Condition(segment=segment, region=service.ALL, industry=view, dong=service.ALL)
            cells = service.calc_summary(real_db, cond).concentration
            weighted = sum(c.index * dong_total[c.dong] / grand for c in cells)
            assert weighted == pytest.approx(1.0), (segment, view, weighted)
            checked += 1
    assert checked > 0
