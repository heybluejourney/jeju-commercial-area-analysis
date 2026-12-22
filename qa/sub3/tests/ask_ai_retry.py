"""실제 AI 검수에서 답을 받지 못한 회차만 다시 묻는다. 이미 받은 답은 그대로 둔다.

qa_kit/ask_ai.py 는 고치지 않고 그 함수(send, fill, dig)를 그대로 쓴다. 질문·본문·앞 대화는 처음 실행 때 저장한 값을 쓴다.
한도 초과(429)로 502 가 나면 60초 쉬고 최대 3번 다시 묻는다. 사람이 허락한 뒤에만 실행한다(실제 AI 사용량이 든다).
실행 (qa/sub3 폴더에서): python tests/ask_ai_retry.py [처음 기다릴 초]
"""

import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from qa_kit import ask_ai  # noqa: E402

sys.stdout.reconfigure(encoding='utf8')
OUT = Path('qa_result')
ai = json.loads((OUT / 'board.json').read_text(encoding='utf8'))['ai']
saved = json.loads((OUT / 'ai_answers.json').read_text(encoding='utf8'))
answers = saved['answers']
todo = [(q, i) for q in ai['questions'] for i, r in enumerate(answers[q['id']]['runs']) if r['status'] != 200]
print(f'다시 물을 회차 {len(todo)}개:', ', '.join(f"{q['id']}-{i + 1}" for q, i in todo), flush=True)
time.sleep(int(sys.argv[1]) if len(sys.argv) > 1 else 0)

for q, i in todo:
    o = answers[q['id']]
    if o['question'] != q['question']:
        raise SystemExit(f"{q['id']}: 저장된 질문과 보드 질문이 다릅니다. ask_ai.py 를 처음부터 다시 실행하세요.")
    msgs = o['before'] + [dict(role='user', content=q['question'])]
    for attempt in range(4):
        t = time.time()
        st, text = ask_ai.send('POST', ai['base'] + ai['url'], ask_ai.fill(ai['body'], q['question'], msgs, q.get('body', {})))
        try:
            got = json.loads(text)
        except ValueError:
            got = {}
        a = ask_ai.dig(got, ai['answer']) if st == 200 else None
        run = dict(status=st, answer=a if a is None else str(a), error=None if st == 200 else text[:300], sec=round(time.time() - t, 1))
        print(f"  {q['id']} {i + 1}번째 (시도 {attempt + 1}): {st} {run['sec']}초", flush=True)
        if st == 200 or '429' not in text or attempt == 3:
            break
        time.sleep(60)
    o['runs'][i] = run
    saved['date'] = datetime.now().strftime('%Y-%m-%d %H:%M')
    (OUT / 'ai_answers.json').write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding='utf8')   # 중간에 멈춰도 받은 답은 남긴다
    time.sleep(ai.get('wait', 4))

left = [f"{q['id']}-{i + 1}" for q in ai['questions'] for i, r in enumerate(answers[q['id']]['runs']) if r['status'] != 200]
print('남은 실패 회차:', left or '없음')
