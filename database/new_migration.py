"""새 Alembic 리비전 파일을 만든다 (DB 접속 없이 파일만 만든다).

리비전 ID 를 현재 시각 12자리(YYYYMMDDHHMM)로 정하고 이름 규칙을 검사한다.
`alembic revision` 을 직접 쓰면 ID 가 무작위 16진수가 되어 테스트(test_alembic_migrations.py)에서 실패한다.

사용법 (저장소 루트에서):
  python database/new_migration.py sub3 add_index   # database/alembic/versions/{ID}_sub3_add_index.py 생성
  python database/new_migration.py merge            # head 가 2개 이상일 때 하나로 합치는 리비전 생성

  scope: common 또는 sub1~sub5, 설명: 영문 소문자·숫자·밑줄
"""

import re
import sys
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

ROOT_DIR = Path(__file__).resolve().parents[1]
SCOPES = ('common', 'sub1', 'sub2', 'sub3', 'sub4', 'sub5')


def load_config():
    config = Config(str(ROOT_DIR / 'alembic.ini'))
    sys.path.insert(0, str(ROOT_DIR / 'database' / 'alembic'))  # 리비전 파일의 sql_runner import 용
    return config


def new_rev_id(script):
    rev_id = f'{datetime.now():%Y%m%d%H%M}'
    if rev_id in {s.revision for s in script.walk_revisions()}:
        raise SystemExit(f'같은 분({rev_id})에 만든 리비전이 이미 있습니다. 1분 뒤 다시 실행하세요.')
    return rev_id


def cmd_new(scope, name):
    if scope not in SCOPES:
        raise SystemExit('scope 는 common, sub1~sub5 중 하나여야 합니다.')
    if not re.fullmatch(r'[a-z0-9_]+', name):
        raise SystemExit('설명은 영문 소문자, 숫자, 밑줄만 쓸 수 있습니다. 예: add_index')
    config = load_config()
    script = ScriptDirectory.from_config(config)
    heads = script.get_heads()
    if len(heads) > 1:
        raise SystemExit(
            f'head 가 {len(heads)}개입니다({", ".join(sorted(heads))}). '
            '먼저 python database/new_migration.py merge 로 합치세요.'
        )
    created = command.revision(config, message=f'{scope} {name}', rev_id=new_rev_id(script))
    print(f'생성: {Path(created.path).relative_to(ROOT_DIR)} (직전 리비전: {created.down_revision})')


def cmd_merge():
    config = load_config()
    script = ScriptDirectory.from_config(config)
    heads = script.get_heads()
    if len(heads) < 2:
        raise SystemExit('head 가 하나뿐이라 합칠 필요가 없습니다.')
    created = command.merge(config, 'heads', message='common merge_heads', rev_id=new_rev_id(script))
    print(f'생성: {Path(created.path).relative_to(ROOT_DIR)} (합친 리비전: {", ".join(sorted(heads))})')
    print('두 갈래가 같은 테이블을 고치지 않는지 확인한 뒤 커밋하세요.')


def main(argv):
    if argv == ['merge']:
        cmd_merge()
    elif len(argv) == 2:
        cmd_new(*argv)
    else:
        raise SystemExit(__doc__)


if __name__ == '__main__':
    main(sys.argv[1:])
