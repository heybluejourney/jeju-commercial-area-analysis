"""Alembic 리비전 파일 점검 (DB 없이 실행).

- head 가 하나인지: 두 사람이 같은 직전 리비전에서 갈라져 만들면 head 가 둘이 된다.
  그러면 python database/new_migration.py merge 로 합친다.
- 리비전 ID 와 파일 이름이 규칙을 지키는지: ID 는 12자리 시각, 파일은 {ID}_{scope}_{설명}.py
- Alembic 도입 전 SQL 파일이 바뀌지 않았는지: 공용 DB 에 이미 적용된 내용이라 고치면 DB 와 어긋난다.
"""

import hashlib
import re
import sys
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

ROOT_DIR = Path(__file__).resolve().parents[3]
LEGACY_SQL_DIR = ROOT_DIR / 'database' / 'migrations'
FILE_PATTERN = re.compile(r'^(\d{12})_(common|sub[1-5])_[a-z0-9_]+\.py$')

# 2026-12-22 Alembic 으로 옮길 때 공용 DB schema_migrations 에 기록된 체크섬 (CRLF 는 LF 로 바꿔 계산)
LEGACY_CHECKSUMS = {
    '202612091117__sub5__create_tables.sql': 'af7acce2ae4c91780082b291f4b79f35b891f0a36ea032fbf03fcc263cb412a0',
    '202612091518__sub5__drop_card_amount_monthly.sql': '5ce23e57e0f20e2c718388778afdccb27365d9e093a500de88a6699b1e430ed8',
    '202612101051__sub1__create_tables.sql': '294af2fc2604eb40ae429f4333fb0b48586df67411a319eab60a456f05db859b',
    '202612101056__sub4__create_tables.sql': 'f9d3ad4958efbd1201e619e97512da87c65ba38ad7e3005b76d59f200e7cc880',
    '202612101123__common__create_region.sql': 'df045450ad97aa49103d11f2c9786b0548f828ff780af12ca6513d5ad51f35d9',
    '202612101125__sub1__use_common_region.sql': '3832938989cb71a745e3d6b24e85adf96e46faac7d22e76c048c1f130c8f3be1',
    '202612101426__sub2__create_tables.sql': 'b731c5d2d48c2ea070fdd785ad2085bfebde13e518a6af216cbaac5689e6db40',
    '202612101541__sub2__move_menu_industry_to_service.sql': 'b789eb51b8bf7f71b6e7093fcfd2a5e9dc26ddc05e71f2e670f730d1f573a89e',
    '202612110926__sub3__create_tables.sql': 'af253f8b226fb474b11062198a7f3d9fc0d6d36d15d38edba4d94c2e6cc8eb16',
    '202612171637__common__update_stale_comments.sql': '06a0583629d15544674adbe53546b4697830d68347b346fe726bf460f247b4b4',
}


@pytest.fixture(scope='module')
def script():
    sys.path.insert(0, str(ROOT_DIR / 'database' / 'alembic'))
    return ScriptDirectory.from_config(Config(str(ROOT_DIR / 'alembic.ini')))


def test_head_is_single(script):
    heads = script.get_heads()
    assert len(heads) == 1, (
        f'head 가 {len(heads)}개입니다: {sorted(heads)}. python database/new_migration.py merge 로 합치세요.'
    )


def test_revision_id_and_file_name(script):
    for rev in script.walk_revisions():
        name = Path(rev.path).name
        match = FILE_PATTERN.match(name)
        assert match, f'파일 이름 규칙 위반: {name} (python database/new_migration.py 로 만드세요)'
        assert rev.revision == match.group(1), f'{name}: 리비전 ID({rev.revision})가 파일 이름 앞 12자리와 다릅니다'


def test_legacy_sql_files_unchanged():
    files = {path.name for path in LEGACY_SQL_DIR.glob('*.sql')}
    assert files == set(LEGACY_CHECKSUMS), (
        'database/migrations/ 에는 새 SQL 파일을 넣지 않습니다. 새 변경은 Alembic 리비전으로 추가하세요.'
    )
    for name, expected in LEGACY_CHECKSUMS.items():
        text = (LEGACY_SQL_DIR / name).read_text(encoding='utf-8').replace('\r\n', '\n')
        assert hashlib.sha256(text.encode('utf-8')).hexdigest() == expected, f'적용된 SQL 파일이 수정되었습니다: {name}'


def test_legacy_revisions_wrap_sql_in_order(script):
    """예전 SQL 파일마다 같은 버전의 리비전이 있고, 버전 순서대로 이어져 있어야 한다."""
    versions = sorted(name[:12] for name in LEGACY_CHECKSUMS)
    previous = None
    for version in versions:
        rev = script.get_revision(version)
        assert rev is not None, f'{version} 리비전이 없습니다'
        assert rev.down_revision == previous, f'{version} 의 직전 리비전은 {previous} 여야 합니다'
        source = Path(rev.path).read_text(encoding='utf-8')
        sql_name = next(name for name in LEGACY_CHECKSUMS if name.startswith(version))
        assert f"run_sql_file('{sql_name}')" in source
        previous = version
