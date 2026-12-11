"""모든 ORM 모델이 상속하는 기준 클래스.

- 테이블은 `database/migrations/` 의 SQL 이 만든다. 모델은 그 테이블을 읽고 쓰기 위한 매핑일 뿐이라
  `Base.metadata.create_all()` 로 테이블을 만들지 않는다.
- 주제별 모델은 `models/subN.py` 에, 여러 주제가 함께 쓰는 테이블(`common_`)은 `models/common.py` 에 둔다.
"""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
