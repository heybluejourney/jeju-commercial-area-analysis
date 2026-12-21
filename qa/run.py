"""주제별 QA 실행기. qa_kit 은 고치지 않고, 주제마다 qa/<주제>/ 에서 돌린다.

사용법 (저장소 루트에서):
    python qa/run.py sub5 test      # 테스트 실행 → qa/sub5/qa_result/records.json
    python qa/run.py sub5 board     # board.json 생성 → 테스트 → 테스트_보드.html
    python qa/run.py sub5 mutate    # 앱 복사본(프로젝트 밖)에 버그를 넣어 테스트가 잡는지 확인
폴더 구조: qa/<주제>/tests/(테스트·보드 정의), qa/<주제>/qa_result/(결과). qa_kit 이 'qa_result' 를 현재 폴더 기준으로
읽고 쓰기 때문에 qa/<주제>/ 를 현재 폴더로 삼아 주제끼리 결과가 섞이지 않게 한다.
"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(cwd: Path, *args: str) -> int:
    env = {**os.environ, 'PYTHONPATH': str(ROOT), 'PYTHONIOENCODING': 'utf-8'}
    return subprocess.run([sys.executable, *args], cwd=cwd, env=env).returncode


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ('test', 'board', 'mutate'):
        sys.exit(__doc__)
    sub, cmd = sys.argv[1], sys.argv[2]
    cwd = ROOT / 'qa' / sub
    if not cwd.is_dir():
        sys.exit(f'{cwd} 폴더가 없습니다.')
    kit = str(ROOT / 'qa_kit' / 'make_board.py')
    if cmd == 'mutate':
        sys.exit(run(cwd, str(cwd / 'mutate.py')))
    if cmd == 'board':
        if run(cwd, 'tests/build_board.py'):
            sys.exit(1)
    code = run(cwd, '-m', 'pytest', 'tests', '-p', 'qa_kit.record', '-q')   # 문제를 찾아 실패하는 테스트가 있어도 보드는 만든다
    if cmd == 'board':
        sys.exit(run(cwd, kit))
    sys.exit(code)


main()
