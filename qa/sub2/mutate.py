"""버그 넣어 보기(6단계): 앱 복사본(프로젝트 밖 %TEMP%/qa_mut_sub2)에 버그를 하나씩 넣고 테스트가 새로 실패하는지 본다.
앱 원본은 건드리지 않는다. 실행: python qa/run.py sub2 mutate  →  결과는 복사본 폴더의 result.json
"""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

SRC = Path(__file__).resolve().parents[2]   # 저장소 루트
SUB = 'sub2'
W = Path(os.environ.get('TEMP', '/tmp')) / 'qa_mut_sub2'   # 프로젝트 폴더 밖
SV, RP, SC, CM = 'backend/app/services/sub2.py', 'backend/app/repositories/sub2.py', 'backend/app/schemas/common.py', 'backend/app/common/chat.py'
M = [
    ('섬 지역을 관광객 비중에서 빼지 않는다', SV, 'tourist_share=None if excluded else _ratio(', 'tourist_share=None if False else _ratio('),
    ('제주 기준선에 섬을 넣는다', SV, "if row['adm_dong_code'] not in EXCLUDED_DONGS:\n            jeju", "if True:\n            jeju"),
    ('계절 변동폭 최소 도착 5만→4만 건', SV, 'SEASONALITY_MIN_ARRIVALS = 50_000', 'SEASONALITY_MIN_ARRIVALS = 40_000'),
    ('계절 변동폭 동점을 이름순으로 두지 않는다', SV, 'seasonality.sort(key=lambda s: (-s.ratio, s.dong))', 'seasonality.sort(key=lambda s: (-s.ratio, 0))'),
    ('업종 증감 최소 구성비 1%→0.5%', SV, 'MIN_SHARE_FOR_RANK = 0.01', 'MIN_SHARE_FOR_RANK = 0.005'),
    ('1건당 소비 순위 최소 이용건수 30→20건', SV, 'MIN_USE_COUNT = 30', 'MIN_USE_COUNT = 20'),
    ('차량 의존도 낮음을 기준값 미만으로(이하 아님)', SV, 'dep <= threshold', 'dep < threshold'),
    ('1건당 소비 순위에 이상치 칸을 넣는다', SV, 'rank_values[code] = clean / arrivals', 'rank_values[code] = total / arrivals'),
    ('음식점 1곳당 소비에 이상치 칸을 넣는다', SV, "per_store = round(card['amount_clean'] / n_stores, 1)", "per_store = round(card['amount'] / n_stores, 1)"),
    ('음식점 수에 음식이 아닌 점포를 넣는다', RP, ', Sub3Industry.lcls_code == FOOD_LCLS_CODE)', ')'),
    ('카드 소비에 외국인 관광객을 섞는다', RP, '.where(Card.visitor_type == visitor_type)', ".where(Card.visitor_type != 'zzz')"),
    ('결합 분석 기간을 sub1 마지막 달로 자르지 않는다', SV, 'months = [m for m in period if m in card_months and m in visitor_months]', 'months = list(period)'),
    ('삼겹살 환산 전을 비교에서 빼지 않는다', SV, 'if code not in EXCLUDED_MENUS]', ']'),
    ('다른 시도 평균에 제주를 넣는다', SV, 'others = [p for region, p in regions.items() if region != JEJU_REGION_CODE]', 'others = list(regions.values())'),
    ('같은 가격 시도를 순위에서 앞에 센다', SV, '1 + sum(1 for p in regions.values() if p > jeju)', '1 + sum(1 for p in regions.values() if p >= jeju)'),
    ('증감률 분모를 나중 값으로', SV, 'return (after - before) / before if before else None', 'return (after - before) / after if after else None'),
    ('데이터 기간 밖 월을 거절하지 않는다', SV, "if ym not in months:\n            raise", "if False:\n            raise"),
    ('시와 읍면동이 맞는지 보지 않는다', SV, 'codes = repo.find_dong_codes(session, sigungu=sigungu, dong=dong)', 'codes = repo.find_dong_codes(session, dong=dong)'),
    ('질문 이전 대화 10→30개', CM, 'MAX_HISTORY = 10', 'MAX_HISTORY = 30'),
    ('질문 최대 500→5000자', SC, 'max_length=500', 'max_length=5000'),
    ('조건 값의 앞뒤 공백을 지우지 않는다(팀 결정 C3)', SC, 'return value.strip() if isinstance(value, str) else value', 'return value'),
    ('대화 최대 21→50개', SC, 'max_length=21', 'max_length=50'),
    ('공백만 있는 질문을 거절하지 않는다', SC, 'if not content.strip():', 'if False:'),
    ('프롬프트 상한 3,800→4,500자', SV, 'PROMPT_MAX_CHARS = 3800', 'PROMPT_MAX_CHARS = 4500'),
    ('출력 상한 3,800→9,000자', SV, 'OUTPUT_MAX_CHARS = 3800', 'OUTPUT_MAX_CHARS = 9000'),
    ('끊긴 인사이트 JSON을 살리지 않는다(2026-12-23 공통 prompt.py로 옮김)', 'backend/app/common/prompt.py', "if result.get('parsed'):\n        return result", "if True:\n        return result"),
    ('끊긴 질문 답에 안내를 붙이지 않는다', SV, "return f'{text[:ends[-1]].rstrip()} {TRUNCATED_NOTE}'", 'return text'),
    ('AI 프롬프트에 공항 표시를 하지 않는다', SV, "return f'{name}(공항)' if name in AIRPORT_DONGS else name", 'return name'),
    ('관광객 비중 동점을 이름순으로 두지 않는다', SV, 'by_dong.sort(key=lambda d: (d.tourist_share is None, -(d.tourist_share or 0), d.dong))', 'by_dong.sort(key=lambda d: (d.tourist_share is None, -(d.tourist_share or 0), 0))'),
    ('전월 대비에 조회 기간 밖 전월을 쓰지 않는다', SV, 'tourist_kpi = _month_value(months, period[-1]', 'tourist_kpi = _month_value(period, period[-1]'),
]
CMD = [sys.executable, '-m', 'pytest', 'tests', '-p', 'qa_kit.record', '-q', '--deselect', 'tests/test_def.py::test_I1_board_steps']


def sh(cwd, timeout):
    try:
        return subprocess.run(CMD, cwd=cwd, env={**os.environ, 'PYTHONPATH': str(W), 'PYTHONIOENCODING': 'utf-8'},
                              capture_output=True, text=True, timeout=timeout, encoding='utf8', errors='replace')
    except subprocess.TimeoutExpired:
        return None


def fails(p):
    return {line.split(' - ')[0].replace('FAILED ', '') for line in (p.stdout if p else '').splitlines() if line.startswith('FAILED')}


def main():
    if W.exists():
        shutil.rmtree(W)
    W.mkdir(parents=True)
    ignore = shutil.ignore_patterns('__pycache__', '.pytest_cache', 'qa_result')
    for d in ('backend', 'qa_kit', 'frontend'):
        shutil.copytree(SRC / d, W / d, ignore=ignore)
    shutil.copytree(SRC / 'qa' / SUB, W / 'qa' / SUB, ignore=ignore)
    shutil.copytree(SRC / 'qa' / 'common', W / 'qa' / 'common', ignore=ignore)   # 공통 입력 검증 테스트(test_common.py 가 불러옴)
    cwd = W / 'qa' / SUB
    base = fails(sh(cwd, 120))
    print('원래 앱에서 실패하는 테스트', len(base))
    res = []
    for i, (name, f, a, b) in enumerate(M, 1):
        path = W / f
        src = path.read_text(encoding='utf8')
        if a not in src:
            print(i, name, '→ 바꿀 곳을 못 찾음')
            res.append({'id': str(i), 'about': name, 'caught': None})
            continue
        path.write_text(src.replace(a, b, 1), encoding='utf8')
        t = time.time()
        p = sh(cwd, 120)
        new = None if p is None else fails(p) - base
        path.write_text(src, encoding='utf8')
        print(i, name, '→', '멈춤(2분 넘음)' if p is None else f'새 실패 {len(new)}: ' + ', '.join(sorted(new))[:160], f'{time.time() - t:.0f}s')
        res.append({'id': str(i), 'about': name, 'caught': bool(new) if new is not None else None})
    (W / 'result.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf8')
    print('잡음', sum(1 for r in res if r['caught']), '/', len(res), '결과:', W / 'result.json')


main()
