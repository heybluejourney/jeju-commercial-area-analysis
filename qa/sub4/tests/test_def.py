"""D(정렬·통계), E(연도 범위), F(한도·검사 순서), I(전체 흐름), J(DB) 항목."""

import pytest
from fastapi.testclient import TestClient
from qa_kit import record
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from exp import (CHAT, FACTOR, GAP_2019, GAP_ALL, GAP_FULL_YEAR, GROUP_UNIT, INSIGHT, KPI_ALL, KPI_DOMESTIC, KPI_FOREIGN, KPI_RESIDENT, SUMMARY,
                 USER_TIME, hourly, total)

Q = [{'role': 'user', 'content': '질문'}]
CARD = 'sub4_card_time_monthly'


# ───────── D. 정렬과 통계 ─────────

@pytest.mark.parametrize('visitor,kpi', [('도민', KPI_RESIDENT), ('내국인 관광객', KPI_DOMESTIC), ('외국인 관광객', KPI_FOREIGN)])
def test_D7_kpi_by_visitor_type(client, visitor, kpi):
    """방문객 유형을 고르면 모든 값이 그 유형 기준이고, 전체 대비 비중(visitorShare)이 따로 나온다."""
    r = client.get(SUMMARY, params={'visitorType': visitor})
    record.check(r, 200, sample=f'visitorType={visitor}', kpi=kpi)


def test_D7_visitor_totals_add_up(client):
    """방문객 유형 3개의 합은 전체와 같고, 법인 금액은 어디에도 없다(규칙 1·2)."""
    parts = [total(client.get(SUMMARY, params={'visitorType': v}).json()) for v in ('도민', '내국인 관광객', '외국인 관광객')]
    r = client.get(SUMMARY)
    record.same([72 * 57, 84 * 57, 36 * 57, 192 * 57], parts + [total(r.json())], '유형별 합계와 전체(법인 제외)', resp=r)


def test_D7_corporate_excluded_everywhere(client):
    """법인 카드(50대 연령과 오전 96배)는 시간대·연령대·월별 추이 어디에도 들어가지 않는다(규칙 1)."""
    r = client.get(SUMMARY)
    body = r.json()
    record.same(sorted({'도민', '내국인 관광객', '외국인 관광객'}), sorted({i['userType'] for i in body['userAge'] + body['userTime']}), '이용자 구분은 3개(법인 없음)', resp=r)
    record.same(False, any(i['ageRange'] == '50대' for i in body['userAge'] + body['ageTime']), '법인만 있는 50대가 없다', resp=r)
    record.same(192 * 57, sum(i['amountMillion'] for i in body['trend']), '월별 추이 합계에 법인 없음', resp=r)


def test_D7_foreign_types_are_merged(client):
    """외국인 관광객은 일본·중국·동남아·기타외국 4개를 더한 값이다(규칙 2)."""
    r = client.get(SUMMARY, params={'visitorType': '외국인 관광객'})
    body = r.json()
    record.same([{'userType': '외국인 관광객', 'ageRange': '알수없음', 'amountMillion': 36 * 57, 'ratio': 100.0}], body['userAge'], '연령은 알수없음 한 행', resp=r)
    record.same([], body['ageTime'], '연령대 × 시간대는 비어 있다', resp=r)


@pytest.mark.parametrize('year,gap', [('2017', GAP_FULL_YEAR), ('2018', GAP_FULL_YEAR), ('2019', GAP_2019), (None, GAP_ALL)])
def test_D7_holiday_gap(client, year, gap):
    """공휴일 많은 달(평일 공휴일 2일 이상)과 0일인 달의 소비 지수(그해 월평균=100) 평균과 차이. 전체 기간은 나누어떨어지지 않는다."""
    r = client.get(SUMMARY, params={'year': year} if year else {})
    record.same(gap, r.json()['kpi']['holidayGap'], f'{year or "전체 기간"} 공휴일 비교')


def test_D7_three_month_year(client):
    """진행 중인 해(2019년, 3개월)는 있는 달만 더한다."""
    r = client.get(SUMMARY, params={'year': '2019'})
    body = record.check(r, 200, sample='year=2019 (3개월)', hourly=hourly('2019'))
    record.same([('201901', 1152, 2, 2), ('201902', 576, 1, 0), ('201903', 576, 1, 1)],
                [(t['yearMonth'], t['amountMillion'], t['holidayCount'], t['weekdayHolidayCount']) for t in body['trend']], '2019년 월별 추이와 공휴일 수', resp=r)


def test_D7_ratios_sum_to_100(client):
    """userTime은 구분마다, ageTime은 연령대마다 비율 합이 100(반올림 오차 0.02 이내)이다."""
    body = client.get(SUMMARY).json()
    sums = {}
    for i in body['userTime']:
        sums[('구분', i['userType'])] = sums.get(('구분', i['userType']), 0) + i['ratio']
    for i in body['ageTime']:
        sums[('연령', i['ageRange'])] = sums.get(('연령', i['ageRange']), 0) + i['ratio']
    r = client.get(SUMMARY)
    record.same([], [k for k, v in sums.items() if abs(v - 100) > 0.02], '합이 100이 아닌 묶음', resp=r)


def test_D7_corporate_only_year_is_404(client_with_data):
    """법인 자료만 있는 해는 데이터가 없는 해와 같다(404). 0개 데이터."""
    client = client_with_data(f"DELETE FROM {CARD} WHERE year_month LIKE '2019%' AND user_type <> '법인'")
    record.check(client.get(SUMMARY, params={'year': '2019'}), 404, kind='없는 조건', sample='2019년 법인만 남김', detail='2019년 데이터가 없습니다.')


def test_D7_one_row_year(client_with_data):
    """자료가 1행뿐인 해도 계산된다(1개 데이터): 비율 100%, 2위 없음."""
    client = client_with_data(f"DELETE FROM {CARD} WHERE year_month LIKE '2019%' AND NOT (year_month = '201902' AND user_type = '제주도민' AND age_range = '30대' AND time_type = '점심')")
    r = client.get(SUMMARY, params={'year': '2019'})
    body = record.check(r, 200, sample='2019년 1행')
    record.same([{'timeType': '점심', 'ratio': 100.0}, None, {'ageRange': '30대', 'ratio': 100.0}],
                [body['kpi']['topTime'], body['kpi']['secondTime'], body['kpi']['topAge']], '1행일 때 KPI', resp=r)


@pytest.mark.parametrize('where,expect', [('오전', '오전'), ('밤', '밤')], ids=['max_first', 'max_last'])
def test_D7_top_time_first_or_last(client_with_data, where, expect):
    """최다 시간대가 맨 앞(오전)이거나 맨 끝(밤)이어도 맞게 고른다(가운데 오후는 기본 데이터)."""
    client = client_with_data(f"UPDATE {CARD} SET amount_million = amount_million * 10 WHERE time_type = '{where}' AND user_type <> '법인'")
    r = client.get(SUMMARY)
    record.same(expect, r.json()['kpi']['topTime']['timeType'], f'{where}을 10배로 키움')


@pytest.mark.parametrize('n,many,few', [(1, 7, 10), (2, 8, 10)], ids=['weekday1', 'weekday2'])
def test_F1_many_holiday_threshold(client_with_data, n, many, few):
    """평일 공휴일 2일 이상만 「많은 달」이다(기본: 많은 달 7, 0일 달 11). 2017년 2월(0일)을 1일로 바꾸면 어느 쪽도 아니고, 2일이면 많은 달이 된다."""
    client = client_with_data(f"UPDATE sub4_holiday_monthly SET weekday_holiday_count = {n} WHERE year_month = '201702'")
    r = client.get(SUMMARY)
    gap = r.json()['kpi']['holidayGap']
    record.same([many, few], [gap['manyMonths'], gap['fewMonths']], f'2017년 2월 평일 공휴일 {n}일', resp=r)


def test_D4_top_age_tie(client):
    """연령대 금액이 같으면(내국인 관광객 20대 = 30대) 앞 연령대(20대)가 최다다. 다시 불러도 같다."""
    a = client.get(SUMMARY, params={'visitorType': '내국인 관광객'}).json()['kpi']['topAge']
    r = client.get(SUMMARY, params={'visitorType': '내국인 관광객'})
    record.same([{'ageRange': '20대', 'ratio': 42.86}] * 2, [a, r.json()['kpi']['topAge']], '동점 연령대', resp=r)


def test_D4_second_time_tie(client):
    """시간대 금액이 같으면(외국인 관광객 오후 = 저녁) 앞 시간대(오후)가 2위다."""
    r = client.get(SUMMARY, params={'visitorType': '외국인 관광객'})
    record.same({'timeType': '오후', 'ratio': 22.22}, r.json()['kpi']['secondTime'], '동점 시간대의 2위')


def test_D4_top_time_tie_made_on_purpose(client_with_data):
    """전체 1위와 2위를 일부러 같게(저녁을 오후와 같게) 만들면 앞 시간대(오후)가 1위, 저녁이 2위다."""
    # 정확한 동점: 저녁 행을 지우고 오후 행을 복사해 넣는다(오후·저녁 모두 53 × 57).
    client = client_with_data(f"DELETE FROM {CARD} WHERE time_type = '저녁'",
                              f"INSERT INTO {CARD} SELECT year_month, '저녁', user_type, age_range, amount_million FROM {CARD} WHERE time_type = '오후'")
    r = client.get(SUMMARY)
    kpi = r.json()['kpi']
    record.same(['오후', '저녁', True], [kpi['topTime']['timeType'], kpi['secondTime']['timeType'], kpi['topTime']['ratio'] == kpi['secondTime']['ratio']],
                '동점이면 오후가 1위, 저녁이 2위', resp=r)


def test_D4_fixed_display_order(client):
    """목록 순서는 금액과 상관없이 정해진 순서다: 시간대 오전→밤, 구분 도민→내국인→외국인, 연령 10대→70대 이상."""
    r = client.get(SUMMARY)
    body = r.json()
    record.same(['오전', '점심', '오후', '저녁', '밤'], [i['timeType'] for i in body['hourly']], '시간대 순서', resp=r)
    record.same([(u, t) for u, t, _, _ in USER_TIME], [(i['userType'], i['timeType']) for i in body['userTime']], '구분 → 시간대 순서', resp=r)
    record.same(['20대'] * 5 + ['30대'] * 5 + ['40대'] * 5, [i['ageRange'] for i in body['ageTime']], '연령대 순서', resp=r)
    months = [t['yearMonth'] for t in body['trend']]
    record.same(sorted(months), months, '월별 추이는 연월 순서', resp=r)


def test_D6_year_and_visitor_together(client):
    """연도와 방문객 유형을 함께 고르면(2018년 내국인 관광객) 둘 다 반영된다."""
    r = client.get(SUMMARY, params={'year': '2018', 'visitorType': '내국인 관광객'})
    body = record.check(r, 200, sample='2018 + 내국인 관광객')
    record.same([84 * 30, 12, 43.75, GAP_FULL_YEAR], [total(body), len(body['trend']), body['kpi']['visitorShare'], body['kpi']['holidayGap']],
                '합계·개월·비중·공휴일 비교', resp=r)
    record.same([7 * 30, 14 * 30, 21 * 30, 28 * 30, 14 * 30], [i['amountMillion'] for i in body['hourly']], '시간대 금액', resp=r)


def test_D7_trend_keeps_months_without_holiday_row(client_with_data):
    """공휴일 표에 어떤 달이 빠져도 그 달 카드 금액은 월별 추이에서 사라지지 않는다(시간대 합계와 월별 합계가 같다)."""
    client = client_with_data("DELETE FROM sub4_holiday_monthly WHERE year_month = '201805'")
    r = client.get(SUMMARY, params={'year': '2018'})
    body = r.json()
    record.same([12, total(body)], [len(body['trend']), sum(t['amountMillion'] for t in body['trend'])], '2018년 월별 추이 개월 수와 합계', resp=r)


# ───────── E. 연도 범위 ─────────

@pytest.mark.parametrize('year,status', [('2016', 404), ('2017', 200), ('2019', 200), ('2020', 404)])
def test_E1_year_edges(client, year, status):
    """고를 수 있는 연도는 2017~2019(최근 월 201903)다. 첫해 전해·첫해·마지막 해·다음 해를 본다."""
    r = client.get(SUMMARY, params={'year': year})
    record.check(r, status, kind=None if status == 200 else '없는 조건', sample=f'{year}년')


def test_E1_latest_month_moves_with_data(client_with_data):
    """최근 월이 바뀌면(2020년 1월 자료 추가) 2020년도 고를 수 있다. 연도 범위는 시계가 아니라 데이터가 정한다."""
    client = client_with_data(f"INSERT INTO {CARD} VALUES ('202001', '오후', '제주도민', '30대', 5)",
                              "INSERT INTO sub4_holiday_monthly VALUES ('202001', 3, 2)")
    r = client.get(SUMMARY, params={'year': '2020'})
    record.check(r, 200, sample='2020년 1월 1행 추가')
    record.same([{'yearMonth': '202001', 'amountMillion': 5, 'holidayCount': 3, 'weekdayHolidayCount': 2}], r.json()['trend'], '2020년 월별 추이', resp=r)


# ───────── F. 한도와 검사 순서 ─────────

@pytest.mark.parametrize('api', ['summary', 'insight', 'chat'])
def test_F6_year_format_before_visitor(client, ai, api):
    """연도 형식 오류(422)가 없는 방문객 유형(404)보다 먼저다."""
    cond = {'year': '20', 'visitorType': '없음'}
    r = client.post(CHAT, json={**cond, 'messages': Q}) if api == 'chat' else client.get(f'/api/sub4/{api}', params=cond)
    record.check(r, 422, kind='잘못된 입력', sample=f'{api}: 연도 2자리 + 없는 유형')


@pytest.mark.parametrize('api', ['summary', 'insight', 'chat'])
def test_F6_no_data_year_and_bad_visitor(client, ai, api):
    """데이터 없는 연도와 없는 방문객 유형을 함께 보내면 404다(어느 안내가 먼저인지는 명세에 없다)."""
    cond = {'year': '2016', 'visitorType': '없음'}
    r = client.post(CHAT, json={**cond, 'messages': Q}) if api == 'chat' else client.get(f'/api/sub4/{api}', params=cond)
    body = record.check(r, 404, kind='없는 조건', sample=f'{api}: 2016년 + 없는 유형')
    record.same(True, '방문객 유형' in body['detail'] or '2016년' in body['detail'], '둘 중 하나를 안내한다', resp=r)


def test_F6_body_validation_before_condition(client, ai):
    """질문하기는 본문 형식 오류(422)가 없는 조건(404)보다 먼저다."""
    record.check(client.post(CHAT, json={'visitorType': '없음', 'year': '2016', 'messages': []}), 422, kind='잘못된 입력', sample='빈 대화 + 없는 조건')
    record.check(client.post(CHAT, json={'visitorType': '없음', 'messages': [{'role': 'assistant', 'content': '답'}]}), 422, kind='잘못된 입력',
                 sample='마지막이 AI 말 + 없는 유형')


def test_F6_message_count_before_length(client, ai):
    """메시지 22개이면서 501자가 섞여도 422 하나로 거절한다(둘 다 규칙 9)."""
    msgs = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': '가' * (501 if i == 3 else 3)} for i in range(22)]
    msgs[-1]['role'] = 'user'
    record.check(client.post(CHAT, json={'messages': msgs}), 422, kind='잘못된 입력', sample='22개 + 501자')


@pytest.mark.parametrize('n_history,first_kept', [(10, '대화00끝'), (11, '대화01끝')], ids=['10history', '11history'])
def test_F1_history_limit_10(client, ai, n_history, first_kept):
    """이전 대화가 10개면 모두 넣고, 11개면 가장 오래된 1개를 뺀다(규칙 11)."""
    msgs = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': f'대화{i:02d}끝'} for i in range(n_history)]
    msgs.append({'role': 'user', 'content': '마지막질문'})
    r =client.post(CHAT, json={'messages': msgs})
    record.check(r, 200, sample=f'이전 대화 {n_history}개')
    p = ai.prompts[-1]
    kept = [f'대화{i:02d}끝' for i in range(n_history) if f'대화{i:02d}끝' in p]
    record.same([min(n_history, 10), first_kept], [len(kept), kept[0]], f'이전 대화 {n_history}개 중 넣은 것', resp=r)


# ───────── I. 전체 흐름 ─────────

def test_I1_visitor_reads_then_asks(client, ai):
    """사용자 순서: 전체 요약 → 연도·유형 고르기 → 인사이트 → 질문 → 이어 묻기. 화면 숫자와 AI에게 보낸 숫자가 같다."""
    record.check(client.get(SUMMARY), 200, sample='1 처음 화면(전체 기간)', kpi=KPI_ALL)
    s = client.get(SUMMARY, params={'year': '2018', 'visitorType': '도민'})
    body = record.check(s, 200, sample='2 2018년 도민으로 바꿈')
    record.check(client.get(INSIGHT, params={'year': '2018', 'visitorType': '도민'}), 200, sample='3 인사이트', parsed=True)
    record.same(True, f'"합계_백만원": {72 * 30}' in ai.prompts[-1] and '"방문객 유형": "도민"' in ai.prompts[-1], '인사이트에 화면과 같은 합계·조건', resp=s)
    ai.reply = '도민은 오후에 가장 많이 씁니다.'
    first = client.post(CHAT, json={'year': '2018', 'visitorType': '도민', 'messages': Q})
    record.check(first, 200, sample='4 질문', answer='도민은 오후에 가장 많이 씁니다.')
    follow = Q + [{'role': 'assistant', 'content': first.json()['answer']}, {'role': 'user', 'content': '그럼 2위는?'}]
    record.check(client.post(CHAT, json={'year': '2018', 'visitorType': '도민', 'messages': follow}), 200, sample='5 이어 묻기')
    record.same(True, 'AI: 도민은 오후에 가장 많이 씁니다.' in ai.prompts[-1] and f'"합계_백만원": {total(body)}' in ai.prompts[-1], '이어 묻기에 앞 답과 같은 숫자')


def test_I1_holiday_months_visible(client):
    """사용자 순서: 월별 추이에서 공휴일이 있는 달을 확인한다(공휴일 없는 달은 0)."""
    r = client.get(SUMMARY, params={'year': '2017'})
    trend = r.json()['trend']
    record.same([('201701', 2, 2), ('201702', 1, 0), ('201704', 0, 0)], [(t['yearMonth'], t['holidayCount'], t['weekdayHolidayCount']) for t in trend if t['yearMonth'] in ('201701', '201702', '201704')],
                '1월(공휴일 2), 2월(주말 공휴일만), 4월(0)', resp=r)


def test_I2_rejected_requests_change_nothing(client, ai):
    """거절된 요청 앞뒤로 저장된 데이터가 같다(sub4는 읽기만 한다)."""
    for cond in ({'year': 'abcd'}, {'year': '2016'}, {'visitorType': '없음'}):
        client.get(SUMMARY, params=cond)
        client.get(INSIGHT, params=cond)
        client.post(CHAT, json={**cond, 'messages': Q})
    r = client.post(CHAT, json={'messages': []})
    record.same(True, r.status_code == 422, '거절된 요청 뒤에도 데이터 그대로(기록 도구가 앞뒤를 비교)')


def test_I1_board_steps(client, ai):
    """보드 2페이지의 단계를 순서대로 실행해 기대 동작과 비교한다(서버를 다시 켜는 단계는 같은 DB로 다시 시작)."""
    record.run_steps(client, reset=lambda: None)


# ───────── J. 데이터베이스 ─────────

def _real_session_client(monkeypatch, session_local):
    from app import main as app_main
    from app.core import database
    monkeypatch.setattr(app_main, 'open_pool', lambda: None)
    monkeypatch.setattr(app_main, 'close_pool', lambda: None)
    app_main.app.dependency_overrides.clear()
    monkeypatch.setattr(database, 'SessionLocal', session_local)
    return record.Client(TestClient(app_main.app, raise_server_exceptions=False))


@pytest.mark.parametrize('method,path', [('GET', SUMMARY), ('GET', INSIGHT), ('POST', CHAT)])
def test_J3_database_not_configured_is_503(monkeypatch, ai, method, path):
    """DB 주소가 없으면 DB를 쓰는 API는 한국어 안내와 함께 503이고 AI를 부르지 않는다."""
    client = _real_session_client(monkeypatch, None)
    r = client.request(method, path, **({'json': {'messages': Q}} if method == 'POST' else {}))
    body = record.check(r, 503, kind='DB 사용 불가', sample=f'{path} DATABASE_URL 없음')
    record.same([True, 0], ['DATABASE_URL' in body['detail'], len(ai.prompts)], '원인 안내와 AI 미호출', resp=r)


@pytest.mark.parametrize('method,path', [('GET', SUMMARY), ('GET', INSIGHT), ('POST', CHAT)])
def test_J3_database_down_is_503(monkeypatch, tmp_path, ai, method, path):
    """DB에 연결할 수 없으면 503이다(서버 오류 500이 아니다)."""
    engine = create_engine(f'sqlite:///{tmp_path / "missing" / "x.db"}')
    client = _real_session_client(monkeypatch, sessionmaker(bind=engine))
    r = client.request(method, path, **({'json': {'messages': Q}} if method == 'POST' else {}))
    record.check(r, 503, kind='DB 사용 불가', sample=f'{path} DB 연결 실패')


def test_J3_same_result_after_restart(engine, monkeypatch):
    """서버를 다시 켜도(새 TestClient) 같은 DB면 같은 결과다."""
    from app import main as app_main
    from app.core import database
    from sqlalchemy.orm import Session

    def fake_session():
        with Session(engine) as s:
            yield s
    monkeypatch.setattr(app_main, 'open_pool', lambda: None)
    monkeypatch.setattr(app_main, 'close_pool', lambda: None)
    app_main.app.dependency_overrides[database.get_session] = fake_session
    try:
        with TestClient(app_main.app, raise_server_exceptions=False) as c1:
            first = c1.get(SUMMARY).json()
        with TestClient(app_main.app, raise_server_exceptions=False) as c2:
            client = record.Client(c2)
            r = client.get(SUMMARY)
    finally:
        app_main.app.dependency_overrides.clear()
    record.same(first, r.json(), '다시 켠 뒤 같은 요약', resp=r)
    record.same(FACTOR[None] * GROUP_UNIT['도민'], sum(i['amountMillion'] for i in r.json()['userTime'] if i['userType'] == '도민'), '도민 합계', resp=r)
