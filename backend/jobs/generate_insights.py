"""AI 인사이트 하루 1회 배치: 주제별 대표 조건의 인사이트를 미리 만들어 DB(common_insight)에 저장한다.

2026-12-23 결정(00_공통설계서.md 3.6). 대표 조건은 81개(sub1 21, sub2 3, sub3 13, sub4 44)다.
- 화면과 똑같은 프롬프트가 되도록 주제 서비스의 get_insight 를 그대로 부른다(batch_mode 안이라 source='batch').
- 저장된 결과의 prompt_hash 가 지금 프롬프트와 같으면(데이터가 바뀌지 않음) AI 를 부르지 않고 건너뛴다. --force 면 새로 만든다.
- AI 를 부른 뒤에는 10초 쉬어(1분 6회) 팀원 몫(1분 10회 중 4회)을 남긴다.
- 실패(429·502·수치 검증 실패·404)는 그 조건만 건너뛰고 로그에 남긴다. 다음 배치나 화면의 첫 요청이 다시 만든다.
- 마지막에 첫 요청 때 만든 지 7일이 지난 행(source='on_demand')을 지운다.
- 시작 전에 AI 서버 /health 를 확인해 꺼져 있으면 바로 끝내고, 도중에 AI 서버 연결 실패가 3번 연달아 나면 멈춘다
  (조건마다 30초 시간 초과 + 10초 휴식으로 81개가 모두 실패하는 데 1시간 가까이 걸리기 때문, 2026-12-23).
- 서버 안 스케줄러로 돌리지 않는다: 팀원 서버 여러 대가 같은 공용 DB 를 써서 서버 수만큼 돌기 때문이다.
  매일 아침 한 사람이 한 번, 그리고 데이터를 다시 적재(load.py)한 직후에 실행한다(결정 D4).

사용법 (저장소 루트에서, alembic upgrade head 를 먼저 적용):
  python backend/jobs/generate_insights.py              # 네 주제 모두
  python backend/jobs/generate_insights.py --topic sub3 # 한 주제만 (여러 번 써도 됨)
  python backend/jobs/generate_insights.py --force      # 데이터가 같아도 새로 만듦
  python backend/jobs/generate_insights.py --list       # 대표 조건 목록만 출력(AI·DB 미사용)
"""

import argparse
import asyncio
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # backend/ 를 경로에 넣어 `import app` 이 되게 한다

from fastapi import HTTPException  # noqa: E402

from app.common import ai_client, insight  # noqa: E402
from app.core import database  # noqa: E402
from app.schemas.sub1 import Sub1Condition  # noqa: E402
from app.schemas.sub2 import Sub2Condition  # noqa: E402
from app.schemas.sub3 import Sub3Condition  # noqa: E402
from app.services import sub1, sub2, sub3, sub4  # noqa: E402

logger = logging.getLogger('generate_insights')

TOPICS = ('sub1', 'sub2', 'sub3', 'sub4')
REGIONS = ('전체', '제주시', '서귀포시')
SUB1_YEARS = ('2020', '2021', '2022', '2023', '2024', '2025', '2026')
SUB3_GENERAL_INDUSTRIES = ('음식', '소매', '숙박', '수리·개인', '교육', '예술·스포츠', '여행·렌터카')
SUB4_YEARS = (None, '2017', '2018', '2019', '2020', '2021', '2022', '2023', '2024', '2025', '2026')   # None = 전체 기간
PAUSE_SECONDS = 10    # AI 를 부른 뒤 쉬는 시간(1분 6회)
PURGE_DAYS = 7
MAX_CONNECT_FAILURES = 3   # AI 서버 연결 실패가 연달아 이만큼 나면 멈춘다


def representative_conditions() -> dict[str, list[tuple[str, object]]]:
    """주제별 대표 조건: (화면 표시용 이름, get_insight 를 부르는 함수 인자) 목록. 합계 81개."""
    return {
        # sub1: 지역(전체·제주시·서귀포시) × 연도 7 × 업종 전체 = 21
        'sub1': [(f'{region} {year}년', Sub1Condition(sigungu=region, year=year))
                 for region in REGIONS for year in SUB1_YEARS],
        # sub2: 기본 기간(전체 월) × 지역(전체·제주시·서귀포시) = 3
        'sub2': [(f'전체 기간 {region}', Sub2Condition(sigungu=region)) for region in REGIONS],
        # sub3: 구분 2 × 시·군 3 × 업종 전체 = 6, 일반 상권형 · 제주 전체 × 업종 묶음 7 = 13
        'sub3': [(f'{segment} {region}', Sub3Condition(segment=segment, region=region))
                 for segment in ('general', 'specialized') for region in REGIONS]
                + [(f'general 전체 {industry}', Sub3Condition(segment='general', industry=industry))
                   for industry in SUB3_GENERAL_INDUSTRIES],
        # sub4: 연도(전체 + 2017~2026) × 방문객 유형(전체·도민·내국인 관광객·외국인 관광객) = 44
        'sub4': [(f'{year or "전체 기간"} {visitor}', (year, visitor))
                 for year in SUB4_YEARS for visitor in sub4.VISITOR_TYPES],
    }


async def _run_one(topic: str, args):
    session = database.SessionLocal()
    try:
        if topic == 'sub1':
            return await sub1.get_insight(session, args)
        if topic == 'sub2':
            return await sub2.get_insight(session, args)
        if topic == 'sub3':
            return await sub3.get_insight(session, args)
        return await sub4.get_insight(session, *args)
    finally:
        session.close()


def _is_parsed(result) -> bool:
    """결과가 JSON 으로 읽힌(parsed) 인사이트인지. parsed=false 는 저장하지 않으므로 다음 실행에서 다시 만든다."""
    value = result.get('parsed') if isinstance(result, dict) else getattr(result, 'parsed', True)
    return value is not False


def _is_connect_failure(error: HTTPException) -> bool:
    """AI 서버에 닿지 못한 실패(연결 불가·시간 초과)인지. 429·400·수치 검증 실패는 서버가 켜져 있으므로 아니다."""
    detail = str(error.detail)
    return error.status_code == 502 and ('연결할 수 없습니다' in detail or '응답이 없습니다' in detail)


async def run(topics: list[str], force: bool) -> dict:
    calls = {'n': 0}
    real_generate = ai_client.generate

    async def counting_generate(prompt):   # AI 를 실제로 부른 횟수를 세어 쉬는 시간을 정한다
        calls['n'] += 1
        return await real_generate(prompt)

    ai_client.generate = counting_generate
    stats = {'made': 0, 'kept': 0, 'failed': 0, 'stopped': False}
    connect_failures = 0
    try:
        with insight.batch_mode(force=force):
            for topic, conditions in representative_conditions().items():
                if topic not in topics:
                    continue
                for label, args in conditions:
                    before = calls['n']
                    try:
                        result = await _run_one(topic, args)
                        made = calls['n'] > before
                        connect_failures = 0
                        if not _is_parsed(result):
                            # AI 답이 JSON 이 아니면 화면에는 보여 주지만 저장하지 않는다(다음 실행에서 다시 만듦)
                            stats['failed'] += 1
                            logger.warning('%s %s: AI 답이 JSON 형식이 아니어서 저장하지 않음(다시 실행하면 새로 만듦)', topic, label)
                        else:
                            stats['made' if made else 'kept'] += 1
                            logger.info('%s %s: %s', topic, label, '새로 만듦' if made else '데이터가 같아 건너뜀')
                    except HTTPException as error:
                        stats['failed'] += 1
                        logger.warning('%s %s: 실패(%s) %s', topic, label, error.status_code, error.detail)
                        connect_failures = connect_failures + 1 if _is_connect_failure(error) else 0
                        if connect_failures >= MAX_CONNECT_FAILURES:
                            logger.error('AI 서버 연결 실패가 %d번 연달아 나서 멈춥니다. AI 서버가 켜졌는지 확인한 뒤 다시 실행하세요.',
                                         connect_failures)
                            stats['stopped'] = True
                            return stats
                    except sub4.NoDataError as error:
                        stats['failed'] += 1
                        logger.warning('%s %s: 데이터 없음 %s', topic, label, error)
                    if calls['n'] > before:
                        await asyncio.sleep(PAUSE_SECONDS)
    finally:
        ai_client.generate = real_generate
    return stats


def main(argv=None):
    parser = argparse.ArgumentParser(description='AI 인사이트 하루 1회 배치(대표 조건 81개)')
    parser.add_argument('--topic', action='append', choices=TOPICS, help='이 주제만 (여러 번 쓸 수 있음)')
    parser.add_argument('--force', action='store_true', help='데이터가 같아도 새로 만듦')
    parser.add_argument('--list', action='store_true', help='대표 조건 목록만 출력')
    options = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    topics = options.topic or list(TOPICS)

    if options.list:
        total = 0
        for topic, conditions in representative_conditions().items():
            if topic in topics:
                print(f'{topic} ({len(conditions)}개): ' + ', '.join(label for label, _ in conditions))
                total += len(conditions)
        print(f'합계 {total}개')
        return 0

    database.open_pool()
    if database.SessionLocal is None:
        print('DATABASE_URL 이 설정되지 않았습니다. 프로젝트 루트의 .env 를 확인하세요.')
        return 1
    try:
        if asyncio.run(ai_client.health()) != 'ok':
            print('AI 서버(/health)에 연결할 수 없어 배치를 시작하지 않습니다. AI 서버가 켜졌는지, PC가 172.18.31.x 대역인지 확인하세요.')
            return 1
        started = time.monotonic()
        stats = asyncio.run(run(topics, options.force))
        purged = insight.purge_on_demand(PURGE_DAYS)
        if stats['stopped']:
            print('AI 서버 연결 실패가 연달아 나서 중간에 멈췄습니다.')
        print(f"새로 만듦 {stats['made']}개, 데이터가 같아 건너뜀 {stats['kept']}개, 실패 {stats['failed']}개, "
              f'오래된 첫 요청 결과 {purged}개 삭제 ({time.monotonic() - started:.0f}초)')
        return 1 if stats['failed'] else 0
    finally:
        database.close_pool()


if __name__ == '__main__':
    sys.exit(main())
