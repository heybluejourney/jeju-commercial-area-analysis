솔직하게 말씀드리면, **해 오신 분석 작업(한 번 불러와서 pandas로 가공)에는 ORM의 장점이 크지 않습니다.** ORM은 분석을 더 잘하게 해 주는 도구가 아니라, **여러 사람이 오래 굴리는 웹 서비스 코드**에서 장점이 나는 도구입니다.

## 분석 노트북 vs 대시보드 API
| | 분석 노트북 (해 오신 방식) | 대시보드 API (이번 프로젝트) |
| --- | --- | --- |
| 실행 | 내가 한 번 돌림 | 사용자가 필터를 바꿀 때마다 계속 |
| 조건 | 코드에 고정 | 기간·읍면동·유형이 요청마다 바뀜 |
| 코드 작성자 | 나 혼자 | 5명이 같은 DB, 같은 테이블 |
| 테이블 변경 | 거의 없음 | 마이그레이션으로 수시로 바뀜 |

ORM의 장점은 오른쪽 열에서만 생깁니다.

## ORM으로 얻는 장점 (이번 프로젝트 기준)
1. **조건이 바뀌는 쿼리를 안전하게 만듭니다.**
   - 문자열 방식은 `f"... WHERE dong = '{dong}'"`처럼 쓰기 쉽습니다. 이렇게 하면 사용자 입력이 SQL에 그대로 들어가서 위험합니다(SQL 인젝션).
   - 선택된 필터만 조건으로 붙이려면 문자열을 이리저리 이어 붙여야 해서 코드가 지저분해집니다.
   - ORM은 `if dong: stmt = stmt.where(...)` 한 줄씩 붙이면 되고, 값은 자동으로 안전하게 들어갑니다.
2. **테이블이 바뀌면 깨지는 곳이 바로 보입니다.**
   - 컬럼 이름이 바뀌면, 문자열 SQL은 그 API를 호출해 봐야 에러가 납니다.
   - ORM은 모델 한 곳만 고치면 되고, 틀린 이름을 쓴 곳은 에디터가 표시해 줍니다.
3. **다른 사람 테이블을 쉽게 씁니다.**
   - `CommonRegion`, sub1 모델을 import하면 컬럼 이름이 자동완성됩니다. SQL 파일을 열어 컬럼명을 확인하지 않아도 됩니다.
   - sub1과 결합하는 분석에서 특히 편합니다.
4. **연결 관리를 맡아 줍니다.**
   - 요청마다 연결을 빌리고, 커밋·롤백하고, 반납하는 일을 `get_session()`이 처리합니다. 직접 `conn.close()`를 챙길 필요가 없습니다.
5. **팀 코드 모양이 같아집니다.**
   - 5명이 같은 방식으로 쓰면 서로 리뷰하고 합치기 쉽습니다. 지금은 이것이 가장 현실적인 이유입니다(팀 규칙).

## ORM으로 얻지 못하는 것
- **분석 기능**: pivot, rolling, 결측 처리, 복잡한 가공은 여전히 pandas가 훨씬 편합니다.
- **복잡한 SQL을 쉽게 쓰는 것**: 윈도우 함수가 많은 긴 쿼리는 ORM 문법이 오히려 더 길어질 수 있습니다.
- **배우는 비용**: `select()`, `join()`, `group_by()` 문법을 새로 익혀야 합니다.

## 그래서 이렇게 섞어 쓰시면 됩니다
pandas를 버릴 필요는 없습니다. **불러오기는 ORM, 가공은 pandas**로 나누면 하시던 방식과 거의 같습니다.

```python
# repositories/sub2.py: 필요한 행만, 조인까지 DB에서
stmt = (
    select(Sub2NavArrivalMonthly.year_month, CommonRegion.emd_name,
           Sub2NavArrivalMonthly.visitor_type, Sub2NavArrivalMonthly.arrival_count)
    .join(CommonRegion)
    .where(Sub2NavArrivalMonthly.year_month.between(start, end))
)
df = pd.read_sql(stmt, session.connection())   # 결과는 하시던 대로 DataFrame
```
```python
# services/sub2.py: 여기부터는 원래 하시던 pandas 가공
pivot = df.pivot_table(index='emd_name', columns='visitor_type', values='arrival_count', aggfunc='sum')
```

예전의 `connection → read_sql(문자열 SQL) → pandas` 흐름이 이렇게 바뀝니다: `session → read_sql(ORM 쿼리) → pandas`.

바뀌는 건 **SQL 문자열을 ORM 쿼리로 쓰는 부분 하나**입니다. 나머지 pandas 작업은 그대로 하시면 됩니다.

## 실제 sub2 구현에서는 (2026-12-15 추가)
- `repositories/sub2.py`·`services/sub2.py`는 **pandas 없이** ORM 쿼리 결과를 dict 목록으로 받아 파이썬으로 계산합니다(sub1 repository와 같은 모양). 데이터가 읍면동 43개 × 10개월 정도로 작아서 pandas가 필요할 만큼 무겁지 않기 때문입니다.
- 위의 "ORM으로 불러와 pandas로 가공" 방식도 틀린 건 아니라, 복잡한 pivot·rolling이 필요해지면 그때 섞어 쓰면 됩니다.
- 팀 규칙(ORM 기본, `Depends(get_session)`)은 CLAUDE.md 확인 필요 11번에 있고, 서버 구조 전체는 `12/Fastapi.md`에 정리했습니다.
