"""QA용 가짜 데이터베이스: 메모리 SQLite 에 작은 표본 데이터를 넣는다. 공용 PostgreSQL 은 부르지 않는다.

앱 코드(repository ORM 쿼리 포함)는 그대로 두고 연결만 바꾼다. 기대값은 exp.py 가 명세의 공식으로 따로 계산한다.

표본(최신 기준월 202609)
  일반 상권형(general): 업종 묶음 음식·소매·숙박
               음식  소매  숙박  합계
    연동       200   100    30   330   (제주시)
    노형동     250    99    51   400   (제주시)  ← 애월읍과 합계 동점
    애월읍     100   150   150   400   (제주시)  ← 소매·숙박 동점
    남원읍      30    29    41   100   (서귀포시)
    성산읍      60    20   120   200   (서귀포시)
    한림읍 7, 구좌읍 5, 조천읍 5, 일도1동 4, 삼도1동 3, 이도1동 3, 용담1동 1 (모두 제주시, 음식만)
      → 읍면동 12개: 상위 10개 경계에서 삼도1동·이도1동이 동점(이름순으로 삼도1동이 10위)
  전문·사무서비스형(specialized): 업종 묶음 부동산·보건의료
    연동 40/10, 노형동 30/9, 애월읍 29/11, 성산읍 10/0, 남원읍은 점포 없음
  추자면: 코드표에만 있고 점포가 없다(없는 읍면동)
  옛 기준월 202606: 연동 음식(한식) 999 한 줄. 최신 기준월만 써야 하므로 합계에 들어가면 안 된다.
  최소 점포 기준 경계: 연동 소매 100(포함)·노형동 소매 99(제외), 남원읍 음식 30(포함)·소매 29(제외),
                       노형동 부동산 30(포함)·애월읍 부동산 29(제외), 보건의료 10(포함)·9(제외)
"""

import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'backend'))

from app.models.base import Base  # noqa: E402
from app.models.common import CommonRegion  # noqa: E402
from app.models.sub3 import Sub3Industry, Sub3Snapshot, Sub3StoreCount  # noqa: E402

YM, OLD_YM = '202609', '202606'

# (행정동 코드, 시·군, 읍면동)
REGIONS = [
    ('5011066000', '제주시', '연동'), ('5011068000', '제주시', '노형동'), ('5011025000', '제주시', '애월읍'),
    ('5013031000', '서귀포시', '남원읍'), ('5013032000', '서귀포시', '성산읍'),
    ('5011026000', '제주시', '한림읍'), ('5011032000', '제주시', '구좌읍'), ('5011031000', '제주시', '조천읍'),
    ('5011051000', '제주시', '일도1동'), ('5011054000', '제주시', '삼도1동'), ('5011052000', '제주시', '이도1동'),
    ('5011058000', '제주시', '용담1동'), ('5011036000', '제주시', '추자면'),
]
CODE = {name: code for code, _, name in REGIONS}

# 업종 코드표: (소분류 코드, 세부 업종(중분류), 업종 묶음, 구분)
INDUSTRIES = [
    ('I20101', '한식', '음식', 'general'), ('I20201', '중식', '음식', 'general'), ('I20301', '일식', '음식', 'general'),
    ('I20401', '서양식', '음식', 'general'), ('I21201', '카페', '음식', 'general'), ('I21001', '분식', '음식', 'general'),
    ('I21101', '주점', '음식', 'general'), ('I21002', '제과', '음식', 'general'), ('I21003', '패스트푸드', '음식', 'general'),
    ('G20401', '슈퍼마켓', '소매', 'general'), ('G20402', '편의점', '소매', 'general'),
    ('I10101', '호텔', '숙박', 'general'), ('I10201', '펜션', '숙박', 'general'),
    ('L10201', '부동산 중개', '부동산', 'specialized'), ('Q10101', '의원', '보건의료', 'specialized'),
    ('S20101', '미용실', '수리·개인', 'general'),   # 점포가 없는 업종: 선택지·합계에 나오면 안 된다
]
SCLS = {mcls: code for code, mcls, _, _ in INDUSTRIES}

# 읍면동 × 세부 업종 점포 수 (최신 기준월)
STORES = {
    '연동':   {'한식': 100, '카페': 40, '중식': 20, '일식': 10, '서양식': 10, '분식': 8, '주점': 6, '제과': 4, '패스트푸드': 2,
               '슈퍼마켓': 60, '편의점': 40, '호텔': 30, '부동산 중개': 40, '의원': 10},
    '노형동': {'한식': 120, '카페': 50, '중식': 30, '일식': 15, '서양식': 15, '분식': 10, '주점': 5, '제과': 3, '패스트푸드': 2,
               '슈퍼마켓': 50, '편의점': 49, '호텔': 31, '펜션': 20, '부동산 중개': 30, '의원': 9},
    '애월읍': {'한식': 40, '카페': 30, '중식': 10, '일식': 5, '서양식': 5, '분식': 4, '주점': 3, '제과': 2, '패스트푸드': 1,
               '슈퍼마켓': 75, '편의점': 75, '호텔': 50, '펜션': 100, '부동산 중개': 29, '의원': 11},
    '남원읍': {'한식': 20, '카페': 10, '슈퍼마켓': 29, '호텔': 1, '펜션': 40},
    '성산읍': {'한식': 30, '카페': 20, '중식': 10, '슈퍼마켓': 10, '편의점': 10, '호텔': 20, '펜션': 100, '부동산 중개': 10},
    '한림읍': {'한식': 7}, '구좌읍': {'한식': 5}, '조천읍': {'한식': 5}, '일도1동': {'한식': 4},
    '삼도1동': {'한식': 3}, '이도1동': {'한식': 3}, '용담1동': {'한식': 1},
}


def build(stores=None, old=True, snapshot=True):
    """시드를 넣은 메모리 DB 엔진을 만든다. stores 로 점포 수 표를 바꿀 수 있고, snapshot=False 면 빈 DB(적재 전)다."""
    stores = STORES if stores is None else stores
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine, tables=[CommonRegion.__table__, Sub3Snapshot.__table__, Sub3Industry.__table__, Sub3StoreCount.__table__])
    with Session(engine) as s:
        for code, sigungu, name in REGIONS:
            s.add(CommonRegion(adm_dong_code=code, adm_dong_code8=code[:8], ijto_code7=code[:7], ijto_code8=code[:8],
                               sigungu_code='50110' if sigungu == '제주시' else '50130', sigungu_name=sigungu, emd_name=name,
                               emd_type=name[-1], area_name=sigungu))
        for code, mcls, view, segment in INDUSTRIES:
            s.add(Sub3Industry(scls_code=code, scls_name=mcls, mcls_code='M' + code, mcls_name=mcls, lcls_code=code[0],
                               lcls_name=view, view_code='V' + code[0], view_name=view, segment=segment))
        if snapshot:
            s.add(Sub3Snapshot(year_month=YM, collected_at=datetime(2026, 12, 8), total_count=0, duplicate_count=0, source_endpoint='storeListInDong'))
            for dong, by_mcls in stores.items():
                for mcls, count in by_mcls.items():
                    s.add(Sub3StoreCount(year_month=YM, adm_dong_code=CODE[dong], scls_code=SCLS[mcls], store_count=count))
            if old:
                s.add(Sub3Snapshot(year_month=OLD_YM, collected_at=datetime(2026, 9, 8), total_count=0, duplicate_count=0, source_endpoint='storeListInDong'))
                s.add(Sub3StoreCount(year_month=OLD_YM, adm_dong_code=CODE['연동'], scls_code=SCLS['한식'], store_count=999))
                s.add(Sub3StoreCount(year_month=OLD_YM, adm_dong_code=CODE['추자면'], scls_code=SCLS['한식'], store_count=999))
        s.commit()
    return engine


def snapshot_of(engine):
    """데이터 전체를 글로 만든다(거절된 요청 뒤 데이터가 그대로인지 비교하는 데 쓴다)."""
    with Session(engine) as s:
        rows = s.query(Sub3StoreCount.year_month, Sub3StoreCount.adm_dong_code, Sub3StoreCount.scls_code, Sub3StoreCount.store_count).order_by(
            Sub3StoreCount.year_month, Sub3StoreCount.adm_dong_code, Sub3StoreCount.scls_code).all()
        snaps = s.query(Sub3Snapshot.year_month).order_by(Sub3Snapshot.year_month).all()
    return repr((rows, snaps))
