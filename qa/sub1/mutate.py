"""변이 테스트(6단계 3번): 앱 사본(프로젝트 밖 임시 폴더)에 버그를 하나씩 넣고, 테스트가 새로 실패하는지 본다.

실행 (저장소 루트): python qa/run.py sub1 mutate
- 앱 원본(backend/)은 건드리지 않는다. 사본은 %TEMP%/qa_mut_sub1 에 만든다.
- 원래 앱에서 실패하는 테스트는 없다(2026-12-22 P1·P2 수정 후). 새로 실패한 테스트가 있어야 잡은 것으로 센다.
- 보드 단계 테스트(test_I1_board_steps)는 빼고 센다. 버그 하나마다 120초 안에 끝나지 않으면 「멈춤」이다.
"""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

SRC = Path(__file__).resolve().parents[2]   # 저장소 루트
SUB = 'sub1'
W = Path(os.environ.get('TEMP', '/tmp')) / 'qa_mut_sub1'   # 프로젝트 폴더 밖
SVC, REPO, SCH, COMMON_SCH, CHAT = ('backend/app/services/sub1.py', 'backend/app/repositories/sub1.py', 'backend/app/schemas/sub1.py',
                                    'backend/app/schemas/common.py', 'backend/app/common/chat.py')
M = [
    ('이상치 셀을 순위·지수에서 빼지 않는다', REPO, 'stmt = stmt.where(Card.quality_flag.is_(None))', 'stmt = stmt'),
    ('순위 최소 이용건수 30→20', SVC, 'MIN_COUNT = 30', 'MIN_COUNT = 20'),
    ('증감률 최소 이용건수 10→5', SVC, 'VERY_SMALL_COUNT = 10', 'VERY_SMALL_COUNT = 5'),
    ('증감률을 현재 값 기준으로 계산한다', SVC, 'return (now / before - 1) * 100', 'return (now - before) / now * 100'),
    ('외국인 지수를 2022년부터 계산한다', SVC, "INDEX_FOREIGN_FROM = '2023'", "INDEX_FOREIGN_FROM = '2022'"),
    ('외국인 지수에서 숙박업을 빼지 않는다', SVC, "if not (kind == 'foreign' and name == LODGING)", 'if True'),
    ('순위를 작은 순서로 매긴다', SVC, 'return sorted(ranked, key=lambda item: (-item[1], name_of(item[0])))', 'return sorted(ranked, key=lambda item: (item[1], name_of(item[0])))'),
    ('읍면동 표를 작은 순서로 정렬한다', SVC, 'table.sort(key=lambda row: (-(row.cells[-1].amount or 0), row.dong))', 'table.sort(key=lambda row: ((row.cells[-1].amount or 0), row.dong))'),
    ('진행 중인 해를 전년 12개월 전체와 비교한다', SVC, "prev_months = [f'{prev_year}{m[4:]}' for m in year_months if f'{prev_year}{m[4:]}' in ctx.months]",
     'prev_months = [m for m in ctx.months if m.startswith(prev_year)]'),
    ('읍면동을 골라도 권역·시를 맞추지 않는다', SVC, 'area, sigungu = region.area_name, region.sigungu_name', 'area, sigungu = area, sigungu'),
    ('조건 값의 앞뒤 공백을 지우지 않는다', SCH, 'return value.strip() or ALL', 'return value or ALL'),
    ('없는 업종이어도 404를 내지 않는다', SVC, 'if cond.industry != ALL and cond.industry not in INDUSTRIES:', 'if False:'),
    ('자료가 없는 연도여도 404를 내지 않는다', SVC, 'if year not in ctx.years:', 'if False:'),
    ('자료가 없으면 null 대신 0을 준다', SVC, 'return sum(present) if present else None', 'return sum(present)'),
    ('관광객 비중에 도민을 넣는다', SVC, 'tourist = (by_type[1].amount or 0) + (by_type[2].amount or 0)', 'tourist = (by_type[0].amount or 0) + (by_type[2].amount or 0)'),
    ('지수 상위 10곳을 3곳으로 줄인다', SVC, 'TOP_N = 10', 'TOP_N = 3'),
    ('지도를 고른 지역으로만 그린다', SVC, "session, by=('adm_dong_code', 'visitor_type'), year_months=ym, industries=r.industries)}\n    dong_count",
     "session, by=('adm_dong_code', 'visitor_type'), year_months=ym, dong_codes=r.scope_codes, industries=r.industries)}\n    dong_count"),
    ('연도 형식을 2~5자리로 넓힌다', SCH, "pattern=r'^\\d{4}$', description='연도(YYYY). 비우면 가장 최근", "pattern=r'^\\d{2,5}$', description='연도(YYYY). 비우면 가장 최근"),
    ('질문하기 프롬프트 상한 3800→4500', SVC, 'PROMPT_MAX_CHARS = 3800', 'PROMPT_MAX_CHARS = 4500'),
    ('출력(답변) 상한 3800→9000', SVC, 'OUTPUT_MAX_CHARS = 3800', 'OUTPUT_MAX_CHARS = 9000'),
    ('질문 이전 대화 10→30', CHAT, 'MAX_HISTORY = 10', 'MAX_HISTORY = 30'),
    ('질문 최대 500→5000자', COMMON_SCH, 'max_length=500', 'max_length=5000'),
    ('질문 최대 21개→50개', COMMON_SCH, 'max_length=21', 'max_length=50'),
    ('공백만 있는 질문을 거절하지 않는다', COMMON_SCH, 'if not content.strip():', 'if False:'),
    # 2026-12-22 팀 결정 Q1·Q2
    ('값이 같으면 이름 내림차순으로 놓는다', SVC, 'return sorted(result, key=lambda item: (-item[1], name_of(item[0])))',
     'return sorted(sorted(result, key=lambda item: name_of(item[0]), reverse=True), key=lambda item: -item[1])'),
    ('인사이트 프롬프트를 3800자에 맞추지 않는다', SVC, '    data = fit_insight_data(data, conditions)\n', ''),
    # 2026-12-22 인사이트 자동 표시(강사 피드백)
    ('보관한 인사이트를 다시 쓰지 않는다', 'backend/app/common/insight.py', '    item = _cache.get(prompt)\n', '    item = None\n'),
    ('refresh=true 를 무시한다', 'backend/app/common/insight.py', '    if not refresh and (hit := _cached(prompt)) is not None:\n        return hit\n    lock', '    if (hit := _cached(prompt)) is not None:\n        return hit\n    lock'),
]


def sh(cmd, timeout):
    try:
        return subprocess.run(cmd, cwd=CWD, env={**os.environ, 'PYTHONPATH': str(W), 'PYTHONIOENCODING': 'utf-8'}, capture_output=True, text=True,
                              timeout=timeout, encoding='utf8', errors='replace')
    except subprocess.TimeoutExpired:
        return None


def fails(p):
    out = p.stdout if p else ''
    return {line.split(' - ')[0].replace('FAILED ', '') for line in out.splitlines() if line.startswith('FAILED')}


if W.exists():
    shutil.rmtree(W)
W.mkdir()
IGN = shutil.ignore_patterns('__pycache__', '.pytest_cache')
for d in ('backend', 'qa_kit', 'frontend'):
    shutil.copytree(SRC / d, W / d, ignore=IGN)
shutil.copytree(SRC / 'qa' / SUB, W / 'qa' / SUB, ignore=IGN)
CWD = W / 'qa' / SUB
cmd = [sys.executable, '-m', 'pytest', 'tests', '-p', 'qa_kit.record', '-q', '--deselect', 'tests/test_def.py::test_I1_board_steps']
base = fails(sh(cmd, 180))
print('기준 실패', len(base), sorted(base))
assert base == set(), base
res = []
for i, (name, f, a, b) in enumerate(M, 1):
    path = W / f
    src = path.read_text(encoding='utf8')
    if a not in src:
        print(i, '못 찾음', name)
        res.append(dict(id=str(i), about=name, caught=None))
        continue
    path.write_text(src.replace(a, b, 1), encoding='utf8')
    t = time.time()
    p = sh(cmd, 120)
    new = fails(p) - base if p else None
    path.write_text(src, encoding='utf8')
    print(i, name, '→', '멈춤(시간 초과)' if p is None else f'새 실패 {len(new)}: ' + ', '.join(sorted(new))[:160], f'{time.time() - t:.0f}s')
    res.append(dict(id=str(i), about=name, caught=bool(new)))
(SRC / 'qa' / SUB / 'qa_result').mkdir(exist_ok=True)
(SRC / 'qa' / SUB / 'qa_result' / 'mutations.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf8')
print('잡음', sum(1 for r in res if r['caught']), '/', len(res), '→ qa/sub1/qa_result/mutations.json')
