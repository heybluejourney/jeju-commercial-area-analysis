"""(사용 중지) 2026-12-22 부터 스키마 마이그레이션은 Alembic 으로 한다.

예전 명령과 바뀐 명령 (저장소 루트에서):
  python database/migrate.py up            ->  alembic upgrade head
  python database/migrate.py status        ->  alembic current   (적용된 리비전)
                                               alembic history   (전체 리비전 목록)
  python database/migrate.py new sub3 x    ->  python database/new_migration.py sub3 x
  python database/migrate.py mark <버전>   ->  alembic stamp <리비전>

- 예전 SQL 파일(database/migrations/*.sql)은 그대로 두고, 같은 버전 번호의 리비전
  (database/alembic/versions/)이 그 파일을 실행한다. 공용 DB 에는 이미 적용되어 있어 stamp 만 해 두었다.
- 예전 적용 기록 테이블 schema_migrations 는 이력 보존용으로 남겨 둔다. 이제 기록은 alembic_version 에 남는다.
- 자세한 내용: docs/02_구축운영가이드/02_DB_마이그레이션.md
"""

import sys

if __name__ == '__main__':
    print(__doc__)
    sys.exit(1)
