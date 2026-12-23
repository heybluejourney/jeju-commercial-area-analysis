import json, shutil, subprocess, sys, os, time
from pathlib import Path
SRC = Path(__file__).resolve().parents[2]   # 저장소 루트
SUB = 'sub5'
W = Path(os.environ['TEMP']) / 'qa_mut_sub5'   # 프로젝트 폴더 밖
M = [
 ('outlier 제외 빼기', 'backend/app/repositories/sub5.py', "CARD.c.quality_flag.is_distinct_from('outlier')", "CARD.c.quality_flag.is_distinct_from('zzz')"),
 ('증감률 분모를 현재 값으로', 'backend/app/services/sub5.py', '(current / previous - 1) * 100', '(current - previous) / current * 100'),
 ('실질 = 명목 x 지수', 'backend/app/services/sub5.py', 'return amount * 100 / price_index', 'return amount * price_index / 100'),
 ('건수 적음 기준 30→20', 'backend/app/services/sub5.py', 'MIN_COUNT_RANK = 30', 'MIN_COUNT_RANK = 20'),
 ('증감률 숨김 기준 10→5', 'backend/app/services/sub5.py', 'MIN_COUNT_RATE = 10', 'MIN_COUNT_RATE = 5'),
 ('상관 최소 짝 10→5', 'backend/app/services/sub5.py', 'MIN_PAIRS = 10', 'MIN_PAIRS = 5'),
 ('연평균 최소 달 6→3', 'backend/app/services/sub5.py', 'MIN_SENTIMENT_MONTHS = 6', 'MIN_SENTIMENT_MONTHS = 3'),
 ('프롬프트 상한 3800→4500', 'backend/app/services/sub5.py', 'PROMPT_MAX_CHARS = 3800', 'PROMPT_MAX_CHARS = 4500'),
 ('조건 앞뒤 공백을 지우지 않는다(팀 결정 C3)', 'backend/app/schemas/common.py', 'return value.strip() if isinstance(value, str) else value', 'return value'),
 ('출력 상한 3800→9000', 'backend/app/services/sub5.py', 'OUTPUT_MAX_CHARS = 3800', 'OUTPUT_MAX_CHARS = 9000'),
 ('순위에서 건수 적음을 앞으로', 'backend/app/services/sub5.py', 'return (item.low_count or value is None, value is None, -(value or 0), item.name)', 'return (value is None, value is None, -(value or 0), item.name)'),
 ('순위를 오름차순으로', 'backend/app/services/sub5.py', 'return (item.low_count or value is None, value is None, -(value or 0), item.name)', 'return (item.low_count or value is None, value is None, (value or 0), item.name)'),
 ('연도 거꾸로 바꾸기 빼기', 'backend/app/schemas/sub5.py', 'if self.from_year > self.to_year:', 'if False:'),
 ('12개월 안 찬 연도 허용', 'backend/app/services/sub5.py', "if str(year) not in complete:\n            raise _not_found(f'{year}년은", "if False:\n            raise _not_found(f'{year}년은"),
 ('없는 방문객 유형 404 빼기', 'backend/app/services/sub5.py', "if cond.visitor_type not in repo.list_visitor_types(session):", "if False:"),
 ('명목은 늘고 실질은 준 해 문장 빼기', 'backend/app/services/sub5.py', 'if flipped:', 'if False:'),
 ('질문 이전 대화 10→30', 'backend/app/common/chat.py', 'MAX_HISTORY = 10', 'MAX_HISTORY = 30'),
 ('실질 마이너스 해 위험 문장 빼기', 'backend/app/services/sub5.py', 'if declined:\n        risks.append', 'if False:\n        risks.append'),
 ('질문 최대 500→5000자', 'backend/app/schemas/common.py', 'max_length=500', 'max_length=5000'),
 ('질문 최대 21개→50개', 'backend/app/schemas/common.py', 'max_length=21', 'max_length=50'),
 ('공백만 있는 질문을 거절하지 않는다', 'backend/app/schemas/common.py', 'if not content.strip():', 'if False:'),
 ('동률 그룹을 이름순으로 정렬하지 않는다', 'backend/app/services/sub5.py', '-(value or 0), item.name)', '-(value or 0), 0)'),
 ('연도 최소 2020→2000', 'backend/app/schemas/sub5.py', 'ge=2020, le=2100, description=\'시작', 'ge=2000, le=2100, description=\'시작'),
]
def sh(cmd, t):
    try: return subprocess.run(cmd, cwd=CWD, env={**os.environ, 'PYTHONPATH': str(W), 'PYTHONIOENCODING': 'utf-8'}, capture_output=True, text=True, timeout=t, encoding='utf8', errors='replace')
    except subprocess.TimeoutExpired: return None
def fails(p):
    out = p.stdout if p else ''
    return {l.split(' - ')[0].replace('FAILED ','') for l in out.splitlines() if l.startswith('FAILED')}
if W.exists(): shutil.rmtree(W)
W.mkdir()
IGN = shutil.ignore_patterns('__pycache__', '.pytest_cache')
for d in ('backend', 'qa_kit', 'frontend'):
    shutil.copytree(SRC / d, W / d, ignore=IGN)
shutil.copytree(SRC / 'qa' / SUB, W / 'qa' / SUB, ignore=IGN)
shutil.copytree(SRC / 'qa' / 'common', W / 'qa' / 'common', ignore=IGN)   # 공통 입력 검증 테스트(test_common.py 가 불러옴)
CWD = W / 'qa' / SUB
cmd = [sys.executable,'-m','pytest','tests','-p','qa_kit.record','-q','-x' if False else '-q','--deselect','tests/test_def.py::test_I1_board_steps']
base = fails(sh(cmd, 120)); print('기준 실패', len(base)); assert not base, base
res = []
for i,(name,f,a,b) in enumerate(M,1):
    path = W/f; src = path.read_text(encoding='utf8')
    if a not in src: print('못 찾음', name); res.append((name,None)); continue
    path.write_text(src.replace(a,b,1), encoding='utf8')
    t=time.time(); p = sh(cmd, 120)
    new = fails(p) - base if p else None
    path.write_text(src, encoding='utf8')
    print(i, name, '→', ('시간초과' if p is None else f'새 실패 {len(new)}: '+', '.join(sorted(new))[:140]), f'{time.time()-t:.0f}s')
    res.append((name, None if new is None else len(new)))
json.dump(res, open(W/'result.json','w',encoding='utf8'), ensure_ascii=False)
