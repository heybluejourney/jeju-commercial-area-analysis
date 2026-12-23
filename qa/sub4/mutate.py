"""6단계 버그 넣어 보기: 앱 사본(프로젝트 폴더 밖 %TEMP%/qa_mut_sub4)에 버그를 하나씩 넣고 테스트가 새로 실패하는지 본다.
원본 앱은 건드리지 않는다. 결과는 qa/sub4/mutate_result.json 에 남기고, build_board.py 가 보드의 bugs 로 옮긴다.
실행 (저장소 루트): python qa/run.py sub4 mutate
"""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

SRC = Path(__file__).resolve().parents[2]   # 저장소 루트
SUB = 'sub4'
W = Path(os.environ.get('TEMP', '/tmp')) / 'qa_mut_sub4'   # 프로젝트 폴더 밖
LIMIT = 120   # 버그 하나당 제한 시간(초). 넘으면 「멈춤」으로 적고 잡은 것으로 세지 않는다
SVC, SCH, COM, CHATPY, AIC, MAIN = ('backend/app/services/sub4.py', 'backend/app/schemas/sub4.py', 'backend/app/schemas/common.py',
                                    'backend/app/common/chat.py', 'backend/app/common/ai_client.py', 'backend/app/main.py')
# (규칙 번호, 설명, 파일, 바꿀 글, 넣을 글)
M = [
    (1, '법인을 빼지 않는다', SVC, "EXCLUDED_USER_TYPES = ('법인',)", 'EXCLUDED_USER_TYPES = ()'),
    (1, '법인을 DB 조회에서만 빼지 않는다(묶을 때는 뺀다)', 'backend/app/repositories/sub4.py', 'stmt = stmt.where(Card.user_type.not_in(exclude_user_types))', 'stmt = stmt'),
    (2, '일본을 외국인 관광객으로 묶지 않는다', SVC, "'일본': '외국인 관광객',", "'일본': '일본',"),
    (2, '내국인을 도민으로 묶는다', SVC, "'내국인': '내국인 관광객',", "'내국인': '도민',"),
    (3, '응답 칸을 camelCase 로 바꾸지 않는다', 'backend/app/schemas/common.py', 'model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)',
     'model_config = ConfigDict(populate_by_name=True)'),
    (4, 'AI 토큰을 프롬프트에 넣는다', AIC, "res = await client.post(url, headers=headers, json={'prompt': prompt})",
     "res = await client.post(url, headers=headers, json={'prompt': prompt + settings.ai_team_token})"),
    (5, '연도를 3~5자리도 받는다', SCH, r"pattern=r'^([0-9]{4})?$'", r"pattern=r'^([0-9]{3,5})?$'"),
    (5, '연도에 전각·아랍 숫자도 받는다(팀 결정 Q2)', SCH, r"pattern=r'^([0-9]{4})?$'", r"pattern=r'^(\d{4})?$'"),
    (7, '빈 방문객 유형을 404로 거절한다(팀 결정 Q3)', SVC, 'if not visitor_type or visitor_type == ALL_VISITORS:', 'if visitor_type == ALL_VISITORS:'),
    (7, '방문객 유형의 앞뒤 공백을 지우지 않는다(팀 결정 C3)', COM, 'return value.strip() if isinstance(value, str) else value', 'return value'),
    (17, '같은 조건이어도 인사이트를 보관하지 않는다(팀 결정 C4)', SVC, 'return await create_insight_cached(ROLE, TOPIC, data, conditions, FOCUS, refresh=refresh)',
     'return await create_insight_cached(ROLE, TOPIC, data, conditions, FOCUS, refresh=True)'),
    (17, 'refresh=true 여도 보관 결과를 준다(팀 결정 C4)', SVC, 'return await create_insight_cached(ROLE, TOPIC, data, conditions, FOCUS, refresh=refresh)',
     'return await create_insight_cached(ROLE, TOPIC, data, conditions, FOCUS, refresh=False)'),
    (6, '데이터 없는 연도도 200으로 돌려준다', SVC, 'if not time_rows:', 'if False:'),
    (6, '데이터 없는 연도 안내 문구가 다르다', SVC, "f'{year}년 데이터가 없습니다.'", "f'{year} 연도 자료 없음'"),
    (7, '없는 방문객 유형을 404로 거절하지 않는다', SVC, 'if visitor_type not in USER_ORDER:', 'if False:'),
    (8, '질문하기는 연도를 검사하지 않는다', 'backend/app/routers/sub4.py', 'answer = await service.get_chat(session, body.year or None,', "answer = await service.get_chat(session, None if body.year == '2016' else body.year or None,"),
    (9, '메시지 최대 21개 → 50개', COM, 'max_length=21', 'max_length=50'),
    (9, '메시지 하나 최대 500자 → 5,000자', COM, 'max_length=500', 'max_length=5000'),
    (10, '마지막이 사용자 질문인지 검사하지 않는다', COM, "if messages[-1].role != 'user':", 'if False:'),
    (10, '빈 messages 를 받는다', COM, 'min_length=1,\n        max_length=21', 'min_length=0,\n        max_length=21'),
    (11, '이전 대화를 10개가 아니라 30개 넣는다', CHATPY, 'MAX_HISTORY = 10', 'MAX_HISTORY = 30'),
    (11, '이전 대화를 9개만 넣는다', CHATPY, 'MAX_HISTORY = 10', 'MAX_HISTORY = 9'),
    (12, 'AI 실패를 502가 아니라 500으로 낸다', AIC, 'HTTPException(status_code=502,', 'HTTPException(status_code=500,'),
    (12, '연결 실패를 잡지 않는다', AIC, 'except httpx.RequestError as exc:', 'except ZeroDivisionError as exc:'),
    (13, '한도 초과 안내 문구가 다르다', AIC, "'AI 서버 호출 한도를 넘었습니다(429). 팀 토큰은 팀 전체가 나눠 쓰니 잠시 후 다시 시도하세요.'", "'AI 서버 오류(429)'"),
    (14, '굵게 글자를 HTML 로 넣는다', 'frontend/js/common/chat.js', 'strong.textContent = part;', 'strong.innerHTML = part;'),
    (14, '사용자 질문도 굵게로 바꾼다', 'frontend/js/common/chat.js', "role === 'assistant' ? boldNodes(text)", "role ? boldNodes(text)"),
    (None, '공휴일 많은 달 기준 2일 → 1일', SVC, 'MANY_HOLIDAYS = 2', 'MANY_HOLIDAYS = 1'),
    (None, '최다 시간대를 금액 작은 순으로 고른다', SVC, 'ranked = sorted(hourly, key=lambda item: -item.amount_million)', 'ranked = sorted(hourly, key=lambda item: item.amount_million)'),
    (None, '최다 연령대에 알수없음을 넣는다', SVC, 'known_ages = [age for age in by_age if age != UNKNOWN_AGE]', 'known_ages = list(by_age)'),
    (None, '동점 연령대를 뒤 연령대로 고른다', SVC, '(by_age[age], -_order_key(AGE_ORDER, age))', '(by_age[age], _order_key(AGE_ORDER, age))'),
    (None, '비율을 소수 1자리로 반올림한다', SVC, 'return round(part / total * 100, 2) if total else None', 'return round(part / total * 100, 1) if total else None'),
    (None, '연령대×시간대에서 알수없음을 빼지 않는다', SVC, "rows = [row for row in age_time_rows if row['age_range'] != UNKNOWN_AGE]", 'rows = list(age_time_rows)'),
    (None, '공휴일 지수를 그해 평균이 아니라 전체 평균으로 낸다', SVC, "avg = year_avg[item.year_month[:4]]", 'avg = sum(t.amount_million for t in trend) / len(trend)'),
    (None, '인사이트 프롬프트에 조건을 넣지 않는다', SVC, "return await create_insight_cached(ROLE, TOPIC, data, conditions, FOCUS, refresh=refresh)",
     'return await create_insight_cached(ROLE, TOPIC, data, None, FOCUS, refresh=refresh)'),
    (None, '질문 앞뒤 공백을 지우지 않는다', CHATPY, "text = (text or '').strip()", "text = (text or '')"),
    (None, '프롬프트 4,000자 맞추기를 하지 않는다', SVC, 'while len(messages) > 1 and len(build_chat_prompt(', 'while False and len(build_chat_prompt('),
]


def sh(cmd, cwd, t):
    try:
        return subprocess.run(cmd, cwd=cwd, env={**os.environ, 'PYTHONPATH': str(W), 'PYTHONIOENCODING': 'utf-8'}, capture_output=True, text=True,
                              timeout=t, encoding='utf8', errors='replace')
    except subprocess.TimeoutExpired:
        return None


def fails(p):
    out = p.stdout if p else ''
    return {line.split(' - ')[0].replace('FAILED ', '').strip() for line in out.splitlines() if line.startswith('FAILED')}


def main():
    if W.exists():
        shutil.rmtree(W)
    W.mkdir(parents=True)
    ign = shutil.ignore_patterns('__pycache__', '.pytest_cache', 'qa_result', 'mutate_result.json')
    for d in ('backend', 'qa_kit', 'frontend'):
        shutil.copytree(SRC / d, W / d, ignore=ign)
    shutil.copytree(SRC / 'qa' / SUB, W / 'qa' / SUB, ignore=ign)
    cwd = W / 'qa' / SUB
    cmd = [sys.executable, '-m', 'pytest', 'tests', '-p', 'qa_kit.record', '-q', '-p', 'no:cacheprovider', '--deselect', 'tests/test_def.py::test_I1_board_steps']
    base = fails(sh(cmd, cwd, LIMIT))
    print('원래 앱에서 실패하는 테스트', len(base))
    res = []
    for i, (rule, about, f, a, b) in enumerate(M, 1):
        path = W / f
        src = path.read_text(encoding='utf8')
        if src.count(a) != 1:
            print(i, about, '→ 바꿀 글을 찾지 못함', src.count(a))
            res.append(dict(rule=rule, about=about, caught=False, note='바꿀 글을 찾지 못함'))
            continue
        path.write_text(src.replace(a, b, 1), encoding='utf8')
        t = time.time()
        p = sh(cmd, cwd, LIMIT)
        path.write_text(src, encoding='utf8')
        new = sorted(fails(p) - base) if p else None
        state = '멈춤(시간 초과)' if p is None else f'새 실패 {len(new)}'
        print(i, f'[규칙 {rule}]' if rule else '[계산]', about, '→', state, ', '.join(new)[:160], f'{time.time() - t:.0f}s')
        res.append(dict(rule=rule, about=f'{about} (규칙 {rule})' if rule else about, caught=bool(new), note=state, new=new or []))
    out = Path(__file__).resolve().parent / 'mutate_result.json'
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf8')
    print('잡음', sum(r['caught'] for r in res), '/', len(res), '→', out)


main()
