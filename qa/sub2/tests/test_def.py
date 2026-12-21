"""D(정렬·통계), E(기간 범위), F(기준값·검사 순서), I(전체 흐름), J(DB) 항목."""

import pytest
from fastapi.testclient import TestClient
from qa_kit import record
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from exp import B, GROUP_CAFE, GROUP_KOREAN, RESIDENT_TOTAL, RESTAURANT_SHARE

CHAT = f'{B}/chat'
Q = [{'role': 'user', 'content': '질문'}]
YANG = "adm_dong_code = '5011066000'"   # 용담2동
JEONG = "adm_dong_code = '5013052000'"  # 정방동
ILDO = "adm_dong_code = '5011051000'"   # 일도1동


def summary(client, **params):
    return client.get(f'{B}/summary', params=params)


# ───────── D. 정렬과 통계 ─────────

def test_D4_tourist_share_tie_by_name(client):
    """관광객 비중이 같은 읍면동(용담2동·정방동 0.8333)은 이름순이고, 섬(우도면)은 맨 뒤다."""
    r = summary(client)
    got = [(d['dong'], d['touristShare']) for d in r.json()['inflow']['byDong']]
    record.same([('용담2동', 0.8333), ('정방동', 0.8333)], got[:2], '동점 2곳은 이름순', resp=r)
    record.same(('우도면', None), got[-1], '섬은 맨 뒤', resp=r)


def test_D4_tourist_share_tie_name_not_code(client_with_data):
    """동점은 행정동 코드순이 아니라 이름순이다. 애월읍(코드 앞)을 남원읍(코드 뒤)과 같은 도착으로 맞추면 남원읍이 먼저다."""
    sets = [f"UPDATE sub2_nav_arrival_monthly SET arrival_count = {n} WHERE adm_dong_code = '5011025000' AND visitor_type = '관광객' AND year_month = '{ym}'"
            for ym, n in (('202601', 20000), ('202602', 10000), ('202603', 15000), ('202604', 20000))]
    client = client_with_data(*sets, "UPDATE sub2_nav_arrival_monthly SET arrival_count = 5000 WHERE adm_dong_code = '5011025000' AND visitor_type = '도민'")
    r = summary(client)
    got = [(d['dong'], d['touristShare']) for d in r.json()['inflow']['byDong'] if d['dong'] in ('남원읍', '애월읍')]
    record.same([('남원읍', 0.7647), ('애월읍', 0.7647)], got, '동점 2곳은 이름순', resp=r)


def test_D4_seasonality_tie_by_name(client):
    """계절 변동폭이 같은 읍면동(남원읍·애월읍 2.0배)은 이름순이다."""
    r = summary(client)
    record.same(['정방동', '남원읍', '애월읍', '용담2동'], [s['dong'] for s in r.json()['inflow']['seasonality']], '배율 큰 순, 동점은 이름순', resp=r)


def test_D4_seasonality_max_month_tie_takes_later(client):
    """최대 달이 둘이면(남원읍 1월·4월 20,000건) 늦은 달을, 최소 달이 둘이면(용담2동 모두 50,000건) 이른 달을 고른다."""
    r = summary(client)
    got = {s['dong']: (s['maxMonth'], s['minMonth']) for s in r.json()['inflow']['seasonality']}
    record.same([('202604', '202602'), ('202604', '202601')], [got['남원읍'], got['용담2동']], '동점 달 고르기', resp=r)


def test_D4_price_compare_tie_by_code(client):
    """가격 비율이 같은 메뉴(김치찌개 백반·삼겹살 환산 후 1.0)는 코드순이다."""
    r = summary(client)
    record.same(['BA', 'BC', 'BE', 'BB'], [c['code'] for c in r.json()['price']['compare']], '비율 큰 순, 동점은 코드순', resp=r)


def test_D4_price_rank_tie_counts_only_higher(client):
    """다른 시도와 가격이 같으면 순위를 나눠 갖는다(냉면 제주 12,000원 = 대구 12,000원 → 1위)."""
    r = summary(client)
    record.same(1, r.json()['price']['compare'][0]['rank'], '냉면 순위', resp=r)


def test_D4_combined_rank_uses_clean_amount(client):
    """1건당 소비 순위는 이상치 칸을 뺀 금액으로 매긴다. 이상치가 큰 용담2동(포함 6,120원, 제외 120원)은 1위가 아니다."""
    r = summary(client)
    items = r.json()['combined']['dongs']
    record.same(['남원읍', '애월읍', '일도1동', '용담2동'], [d['dong'] for d in items if d['ranked']], '순위 포함 4곳의 순서', resp=r)
    record.same('단발성 고액 결제 의심 칸 1개는 순위 계산에서 뺌', next(d for d in items if d['dong'] == '용담2동')['rankNote'], '이상치 안내', resp=r)


def test_D4_combined_unranked_go_last_by_name(client):
    """순위에서 뺀 곳(섬 우도면, 30건 미만 정방동)은 뒤에 이름순으로 오고 사유가 있다."""
    r = summary(client)
    tail = [(d['dong'], d['rankNote']) for d in r.json()['combined']['dongs'] if not d['ranked']]
    record.same([('우도면', '섬 지역: 차량 반입 제한으로 지수 왜곡'), ('정방동', '카드 이용건수 30건 미만')], tail, '뺀 곳과 사유', resp=r)


def test_D4_supply_sorted_by_density(client):
    """상권 분석은 도착 1만 건당 음식점 수가 적은 순이고 계산 못 한 섬은 뒤다."""
    r = summary(client)
    record.same(['용담2동', '남원읍', '애월읍', '정방동', '일도1동', '우도면'], [d['dong'] for d in r.json()['supply']['dongs']], '적은 순', resp=r)


def test_D7_first_month_has_no_change(client):
    """데이터 첫 달은 전월 대비가 없다(null). 2025-12 내비 자료는 세 테이블에 다 있지 않아 전월로 쓰지 않는다."""
    r = summary(client, ymFrom='202601', ymTo='202601')
    body = r.json()
    record.same([None, None, None], [body['kpi']['touristArrivals']['prevValue'], body['kpi']['touristArrivals']['changeRate'], body['dining']['monthly'][0]['changeRate']], '첫 달 전월 대비 없음', resp=r)


def test_D7_prev_month_outside_period(client):
    """조회 기간 밖이라도 데이터에 전월이 있으면 비교한다(2026-03만 골라도 2월과 비교)."""
    r = summary(client, ymFrom='202603', ymTo='202603')
    k = r.json()['kpi']['touristArrivals']
    record.same(['202603', 107080, 91050, 0.1761], [k['yearMonth'], k['value'], k['prevValue'], k['changeRate']], '3월 관광객 도착과 2월 대비', resp=r)


def test_D7_single_month_period(client):
    """한 달만 고르면 계절 변동폭과 업종 증감은 비어 있고, 월평균은 그 달 값이다."""
    r = summary(client, ymFrom='202602', ymTo='202602')
    body = r.json()
    record.same([[], [], [], 1820000], [body['inflow']['seasonality'], body['dining']['increases'], body['dining']['decreases'], body['dining']['monthlyAvg']], '한 달 조회', resp=r)


def test_D7_composition_shares_add_up(client):
    """구성비 합은 1(반올림 오차 안)이고 업종 금액 합은 월 총액 합과 같다."""
    r = summary(client)
    d = r.json()['dining']
    record.same([True, True], [abs(sum(c['share'] for c in d['composition']) - 1) < 0.001,
                               sum(c['amount'] for c in d['composition']) == sum(m['amount'] for m in d['monthly'])], '구성비·금액 합', resp=r)


def test_D7_unchanged_price_menu(client):
    """기간 내내 가격이 같은 메뉴(비빔밥)는 증감 0, 바뀐 달 없음이다."""
    r = summary(client)
    bb = next(c for c in r.json()['price']['changes'] if c['code'] == 'BB')
    record.same([0.0, []], [bb['changeRate'], bb['changedMonths']], '비빔밥', resp=r)


def test_D7_excluded_menu_not_in_price(client):
    """삼겹살 환산 전(BD)은 가격 변화·비교·가장 비싼 메뉴 어디에도 없다(제주 20,000원으로 가장 비싸도)."""
    r = summary(client)
    p = r.json()['price']
    record.same(False, any(c['code'] == 'BD' for c in p['compare'] + p['changes']) or r.json()['kpi']['priciestMenu']['code'] == 'BD', '삼겹살 환산 전 없음', resp=r)


def test_D7_island_excluded_from_share_and_baseline(client):
    """우도면은 관광객 비중이 가장 높아도(0.9149) 비중·1위·계절 변동폭·제주 기준선에서 빠진다. 도착 수는 그대로 보인다."""
    r = summary(client)
    inflow = r.json()['inflow']
    udo = next(d for d in inflow['byDong'] if d['dong'] == '우도면')
    record.same([430, 40, None, '섬 지역: 차량 반입 제한으로 지수 왜곡'], [udo['tourist'], udo['resident'], udo['touristShare'], udo['excludedReason']], '우도면 줄', resp=r)
    record.same(False, any(s['dong'] == '우도면' for s in inflow['seasonality']), '계절 변동폭에 없음', resp=r)


def test_D7_foreign_tourist_not_counted(client):
    """외국인 관광객 카드(애월읍 음식점업 약 1억 원)는 유입 대비 소비에 들어가지 않는다."""
    r = summary(client)
    ae = next(d for d in r.json()['combined']['dongs'] if d['dong'] == '애월읍')
    record.same(18000000, ae['touristSpend'], '애월읍 내국인 관광객 소비', resp=r)


def test_D7_industry_breakdown(client):
    """읍면동별 업종 5개 소비와 비중: 자료 없는 업종은 0이 아니라 null이다(애월읍)."""
    r = summary(client)
    ae = next(d for d in r.json()['combined']['dongs'] if d['dong'] == '애월읍')
    got = [(i['name'], i['amount'], i['share']) for i in ae['industries']]
    record.same([('소매업', 3000000, 0.1667), ('음식점업', 9000000, 0.5), ('숙박업', 6000000, 0.3333), ('예술스포츠여가업', None, None), ('기타서비스업', None, None)], got, '애월읍 업종 5개', resp=r)


def test_D7_resident_restaurant_share(client):
    """도민 음식점업 비중(이상치 뺀 금액)과 도민 전체 카드 소비 대비 세부업종 비중이 손계산과 같다."""
    r = summary(client)
    body = r.json()
    han = next(c for c in body['dining']['composition'] if c['code'] == '56111')
    record.same([RESTAURANT_SHARE, RESIDENT_TOTAL, 0.1375], [body['combined']['restaurantSharePeriod'], body['dining']['residentTotalAmount'], han['shareOfResidentTotal']], '도민 음식점업 비중·도민 전체·한식 비중', resp=r)


def test_D7_food_stores_only(client):
    """상권의 음식점 수는 대분류 음식(I2)만 센다(애월읍 소매 100곳은 빠진다)."""
    r = summary(client)
    ae = next(d for d in r.json()['supply']['dongs'] if d['dong'] == '애월읍')
    record.same(40, ae['foodStores'], '애월읍 음식점 수', resp=r)


def test_D7_supply_group_korean_and_cafe(client):
    """업종 칩(한식·카페)의 점포 수·기준선·유형이 손계산과 같다. 한식만 보면 애월읍은 음식점 많음(dense)이다."""
    r = summary(client)
    groups = {g['code']: g for g in r.json()['supply']['groups']}
    k = groups['korean']
    got = (k['storesJeju'], k['storeDensityJeju'], {d['dong']: (d['stores'], d['storeDensity'], d['type']) for d in k['dongs']})
    record.same(GROUP_KOREAN, got, '한식 칩', resp=r)
    record.same(GROUP_CAFE, (groups['cafe']['storesJeju'], groups['cafe']['storeDensityJeju']), '카페 칩', resp=r)


def test_D6_sigungu_filter(client):
    """시 조건(서귀포시)은 유입·유입 대비 소비에만 걸리고, 외식 소비·외식물가·상권과 기준선(제주 전체)은 그대로다."""
    all_body = summary(client).json()
    r = summary(client, sigungu='서귀포시')
    body = r.json()
    record.same([44000, 16000, 27000, 38000], [m['tourist'] for m in body['inflow']['monthly']], '서귀포시 월별 관광객 도착', resp=r)
    record.same(['정방동', '남원읍'], [d['dong'] for d in body['inflow']['byDong']], '서귀포시 읍면동만', resp=r)
    record.same(['남원읍', '정방동'], [d['dong'] for d in body['combined']['dongs']], '유입 대비 소비도 서귀포시만', resp=r)
    record.same([all_body['dining'], all_body['price'], all_body['supply'], all_body['inflow']['touristShareJeju'], all_body['combined']['lowVehicleThreshold']],
                [body['dining'], body['price'], body['supply'], body['inflow']['touristShareJeju'], body['combined']['lowVehicleThreshold']], '제주 전체 값은 그대로', resp=r)


def test_D6_dong_and_period_filter(client):
    """읍면동(애월읍)과 기간(2026-02~03)을 함께 넣으면 손계산과 같다."""
    r = summary(client, sigungu='제주시', dong='애월읍', ymFrom='202602', ymTo='202603')
    body = record.check(r, 200, sample='애월읍 + 2~3월')
    record.same([('애월읍', 45000, 20000, 0.6923)], [(d['dong'], d['tourist'], d['resident'], d['touristShare']) for d in body['inflow']['byDong']], '애월읍 2~3월', resp=r)
    record.same([('애월읍', 45000, 12000000, 266.7)], [(d['dong'], d['touristArrivals'], d['touristSpend'], d['spendPerArrival']) for d in body['combined']['dongs']], '애월읍 2~3월 1건당 소비', resp=r)
    record.same(None, body['combined']['periodNote'], '결합 기간이 조회 기간과 같으면 안내 없음', resp=r)


def test_D6_whole_sigungu_with_dong_all(client):
    """시 '전체'에 읍면동을 고르면 그 읍면동만 본다(시를 몰라도 된다)."""
    r = summary(client, dong='정방동')
    record.same(['정방동'], [d['dong'] for d in r.json()['inflow']['byDong']], '정방동만', resp=r)


def test_D7_combined_not_available_after_sub1(client):
    """sub1 자료가 없는 달만 고르면(2026-04) 결합 분석은 없다고 안내하고, 관광객 외식 KPI·1건당 소비 1위는 null이다."""
    r = summary(client, ymFrom='202604', ymTo='202604')
    body = r.json()
    c = body['combined']
    record.same([False, [], 'sub1 카드·방문객 자료가 2026-03까지라 이 기간에는 결합 분석을 할 수 없습니다.'], [c['available'], c['dongs'], c['periodNote']], '결합 분석 없음', resp=r)
    record.same([None, None], [body['kpi']['touristDiningSpend'], body['kpi']['topSpendPerArrivalDong']], 'KPI null', resp=r)


def test_D7_supply_not_available_without_snapshot(client_with_data):
    """sub3 점포 스냅샷이 없으면 상권 분석은 없다고 안내한다(다른 영역은 그대로 200)."""
    client = client_with_data('DELETE FROM sub3_store_count', 'DELETE FROM sub3_snapshot')
    r = summary(client)
    s = record.check(r, 200, sample='스냅샷 없음')['supply']
    record.same([False, 'sub3 상가정보 점포 수가 없습니다.', []], [s['available'], s['note'], s['dongs']], '상권 분석 없음', resp=r)


# ───────── E. 기간 범위 ─────────

@pytest.mark.parametrize('ym,status', [('202512', 422), ('202601', 200), ('202604', 200), ('202605', 422)])
@pytest.mark.parametrize('name', ['ymFrom', 'ymTo'])
def test_E1_month_edges(client, name, ym, status):
    """고를 수 있는 달은 2026-01~04다. 앞뒤 경계 한 달씩을 본다(2025-12는 내비에만 있다)."""
    params = {name: ym}
    if name == 'ymFrom' and ym == '202605':
        params['ymTo'] = '202605'
    r = summary(client, **params)
    record.check(r, status, kind=None if status == 200 else '잘못된 입력', sample=f'{name}={ym}')


def test_E1_reversed_months_are_rejected(client):
    """시작 월이 끝 월보다 늦으면 422로 거절한다."""
    r = summary(client, ymFrom='202604', ymTo='202601')
    body = record.check(r, 422, kind='잘못된 입력', sample='202604~202601')
    record.same(True, '시작 월(ymFrom)이 끝 월(ymTo)보다 늦습니다' in str(body['detail']), '안내 문구', resp=r)


def test_E1_reversed_months_in_chat(client, ai):
    """질문하기 본문의 기간도 거꾸로면 422이고 AI를 부르지 않는다."""
    r = client.post(CHAT, json={'ymFrom': '202604', 'ymTo': '202601', 'messages': Q})
    record.check(r, 422, kind='잘못된 입력', sample='chat 202604~202601')
    record.same(0, len(ai.prompts), 'AI 호출 없음', resp=r)


def test_E1_only_from_given_with_later_default_to(client):
    """시작 월만 주면 끝 월은 데이터 마지막 달이다. 시작 월이 마지막 달이어도 된다."""
    record.check(summary(client, ymFrom='202604'), 200, sample='ymFrom=202604만', ymFrom='202604', ymTo='202604')


# ───────── F. 기준값과 검사 순서 ─────────

@pytest.mark.parametrize('uc,ranked', [(29, False), (30, True)])
def test_F1_min_use_count_for_rank(client_with_data, uc, ranked):
    """1건당 소비 순위는 카드 이용건수 30건 이상만 넣는다(일도1동 3개월 합 29건·30건)."""
    client = client_with_data(f"UPDATE sub1_card_consumption_monthly SET use_count = {uc - 20} WHERE {ILDO} AND year_month = '202601' AND visitor_type = '내국인 관광객'")
    r = summary(client)
    item = next(d for d in r.json()['combined']['dongs'] if d['dong'] == '일도1동')
    record.same([uc, ranked], [item['useCount'], item['ranked']], f'이용건수 {uc}건', resp=r)


@pytest.mark.parametrize('first,included', [(13999, False), (14000, True)])
def test_F1_seasonality_min_arrivals(client_with_data, first, included):
    """계절 변동폭은 기간 관광객 도착 5만 건 이상만 넣는다(정방동 합계 49,999건·50,000건)."""
    client = client_with_data(f"UPDATE sub2_nav_arrival_monthly SET arrival_count = {first} WHERE {JEONG} AND year_month = '202601' AND visitor_type = '관광객'")
    r = summary(client)
    record.same(included, any(s['dong'] == '정방동' for s in r.json()['inflow']['seasonality']), f'정방동 합계 {first + 36000}건', resp=r)


@pytest.mark.parametrize('last,included', [(13500, False), (14000, True)])
def test_F1_min_share_for_change_rank(client_with_data, last, included):
    """업종 증감 순위는 기간 구성비 1% 이상만 넣는다(기타 간이 0.99%·1.00%)."""
    client = client_with_data("UPDATE sub2_dining_spend_monthly SET spend_amount = 20000 WHERE industry_code = '56199'",
                              f"UPDATE sub2_dining_spend_monthly SET spend_amount = {last} WHERE industry_code = '56199' AND year_month = '202604'")
    r = summary(client)
    d = r.json()['dining']
    share = next(c['share'] for c in d['composition'] if c['code'] == '56199')
    record.same([0.01 if included else 0.0099, included], [share, any(c['code'] == '56199' for c in d['decreases'])], f'기타 간이 구성비 {share}', resp=r)


@pytest.mark.parametrize('uc,has', [(29, False), (30, True)])
def test_F1_min_use_count_for_spend_per_store(client_with_data, uc, has):
    """음식점 1곳당 관광객 소비는 기준월 카드 이용건수 30건 이상일 때만 낸다(정방동 29건·30건)."""
    client = client_with_data(f"UPDATE sub1_card_consumption_monthly SET use_count = {uc} WHERE {JEONG} AND year_month = '202603' AND visitor_type = '내국인 관광객'")
    r = summary(client)
    item = next(d for d in r.json()['supply']['dongs'] if d['dong'] == '정방동')
    record.same(22500.0 if has else None, item['spendPerStore'], f'정방동 {uc}건', resp=r)


def test_D7_spend_per_store_excludes_outlier(client_with_data):
    """음식점 1곳당 관광객 소비는 이상치 칸을 뺀 금액으로 낸다. 관광객 음식점 소비(touristFoodSpend)에는 이상치가 들어간다(애월읍 2026-03 음식점업을 이상치로 표시)."""
    client = client_with_data("UPDATE sub1_card_consumption_monthly SET quality_flag = 'outlier' WHERE adm_dong_code = '5011025000' AND year_month = '202603' "
                              "AND visitor_type = '내국인 관광객' AND industry_name = '음식점업'")
    r = summary(client)
    ae = next(d for d in r.json()['supply']['dongs'] if d['dong'] == '애월읍')
    record.same([3000000, 0.0], [ae['touristFoodSpend'], ae['spendPerStore']], '이상치 포함 소비, 이상치 뺀 1곳당 소비', resp=r)


def test_F1_low_vehicle_uses_less_or_equal(client_with_data):
    """차량 의존도가 하위 25% 기준값과 같으면 '낮음'이다. 일도1동을 용담2동과 같은 125로 맞추면 기준값도 125가 되어 둘 다 낮음이다."""
    # 일도1동 관광객 도착 01~03 합을 18,750건(= 125 × 150,000 ÷ 1,000)으로: 6,250건씩
    client = client_with_data(f"UPDATE sub2_nav_arrival_monthly SET arrival_count = 6250 WHERE {ILDO} AND visitor_type = '관광객' AND year_month IN ('202601', '202602', '202603')")
    r = summary(client)
    c = r.json()['combined']
    got = {d['dong']: (d['vehicleDependency'], d['lowVehicle']) for d in c['dongs'] if d['dong'] in ('일도1동', '용담2동')}
    record.same([125.0, {'일도1동': (125.0, True), '용담2동': (125.0, True)}], [c['lowVehicleThreshold'], got], '기준값과 같으면 낮음', resp=r)


def test_F6_format_before_order(client):
    """월 형식 오류가 기간 순서 오류보다 먼저다."""
    r = summary(client, ymFrom='2026-04', ymTo='202601')
    body = record.check(r, 422, kind='잘못된 입력', sample='형식 오류 + 거꾸로')
    record.same(['query', 'ymFrom'], body['detail'][0]['loc'], '형식 오류가 먼저', resp=r)


def test_F6_order_before_range(client):
    """기간 순서 오류가 기간 범위 오류보다 먼저다(202605~202601: 범위 밖이면서 거꾸로)."""
    r = summary(client, ymFrom='202605', ymTo='202601')
    body = record.check(r, 422, kind='잘못된 입력', sample='범위 밖 + 거꾸로')
    record.same(True, '시작 월(ymFrom)이 끝 월(ymTo)보다 늦습니다' in str(body['detail']), '순서 안내가 먼저', resp=r)


def test_F6_no_data_before_range(client_with_data):
    """데이터가 없으면(404) 기간 범위 오류(422)보다 먼저 알린다."""
    client = client_with_data('DELETE FROM sub2_dining_price_monthly')
    r = summary(client, ymTo='202612')
    body = record.check(r, 404, kind='데이터 없음', sample='데이터 없음 + 범위 밖')
    record.same(True, 'sub2 데이터가 없습니다' in body['detail'], '데이터 없음 안내', resp=r)


def test_F6_range_before_sigungu(client):
    """기간 범위 오류(422)가 없는 시(404)보다 먼저다."""
    r = summary(client, ymTo='202605', sigungu='울릉군')
    record.check(r, 422, kind='잘못된 입력', sample='범위 밖 + 없는 시', detail='조회 기간은 202601~202604 안에서 고르세요: 202605')


def test_F6_sigungu_before_dong(client):
    """없는 시가 없는 읍면동보다 먼저 안내된다."""
    r = summary(client, sigungu='울릉군', dong='없는동')
    record.check(r, 404, kind='없는 조건', sample='없는 시 + 없는 읍면동', detail='없는 시입니다: 울릉군')


def test_F6_missing_dong_before_mismatch(client):
    """없는 읍면동이면 '시에 속하지 않음'보다 '없는 읍면동'으로 안내한다."""
    r = summary(client, sigungu='서귀포시', dong='없는동')
    record.check(r, 404, kind='없는 조건', sample='서귀포시 + 없는 읍면동', detail='없는 읍면동입니다: 없는동')


def test_F6_dong_sigungu_mismatch(client):
    """시와 맞지 않는 읍면동은 404다."""
    r = summary(client, sigungu='서귀포시', dong='애월읍')
    record.check(r, 404, kind='없는 조건', sample='서귀포시 + 애월읍', detail='애월읍은(는) 서귀포시에 속하지 않습니다.')


def test_F6_body_validation_before_condition(client, ai):
    """질문하기는 본문 형식 오류(422)가 없는 조건(404)보다 먼저 나온다."""
    r = client.post(CHAT, json={'sigungu': '울릉군', 'messages': []})
    record.check(r, 422, kind='잘못된 입력', sample='빈 대화 + 없는 시')


@pytest.mark.parametrize('path', ['/summary', '/insight'])
def test_F6_same_rules_for_insight(client, ai, path):
    """인사이트도 summary와 같은 순서와 안내로 거절한다."""
    r = client.get(B + path, params={'sigungu': '서귀포시', 'dong': '애월읍'})
    record.check(r, 404, kind='없는 조건', sample=f'{path} 서귀포시 + 애월읍', detail='애월읍은(는) 서귀포시에 속하지 않습니다.')


# ───────── I. 전체 흐름 ─────────

def test_I1_reads_then_asks(client, ai):
    """사용자 순서: 선택지 → 요약 → 인사이트 → 질문 → 이어 묻기. 인사이트·질문 프롬프트에 화면과 같은 숫자가 들어 있다."""
    record.check(client.get(f'{B}/options'), 200, sample='1 선택지')
    s = client.get(f'{B}/summary')
    record.check(s, 200, sample='2 요약')
    record.check(client.get(f'{B}/insight'), 200, sample='3 인사이트', parsed=True)
    record.same(True, '관광객 460,430, 도민 192,040' in ai.prompts[-1], '인사이트에 화면과 같은 도착 합계', resp=s)
    ai.reply = '용담2동과 정방동입니다.'
    record.check(client.post(CHAT, json={'messages': Q}), 200, sample='4 질문', answer='용담2동과 정방동입니다.')
    follow = [Q[0], {'role': 'assistant', 'content': '용담2동과 정방동입니다.'}, {'role': 'user', 'content': '그럼 그중 서귀포시는?'}]
    record.check(client.post(CHAT, json={'messages': follow}), 200, sample='5 이어 묻기')
    record.same(True, '[이전 대화]\n사용자: 질문\nAI: 용담2동과 정방동입니다.' in ai.prompts[-1], '앞 대화가 함께 간다', resp=s)


def test_I1_changes_condition_and_rereads(client, ai):
    """사용자 순서: 조건 바꾸기(서귀포시·정방동) → 요약 → 인사이트. 조건과 숫자가 바뀐다."""
    r = summary(client, sigungu='서귀포시', dong='정방동')
    record.check(r, 200, sample='정방동으로 바꿔 조회', sigungu='서귀포시', dong='정방동')
    client.get(f'{B}/insight', params={'sigungu': '서귀포시', 'dong': '정방동'})
    record.same(True, '"읍면동": "정방동"' in ai.prompts[-1] and '관광객 60,000, 도민 12,000' in ai.prompts[-1], '인사이트 조건과 숫자가 정방동 기준', resp=r)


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


def test_J3_database_not_configured_is_503(monkeypatch):
    """DB 주소가 없으면 DB를 쓰는 API는 한국어 안내와 함께 503이다."""
    client = _real_session_client(monkeypatch, None)
    body = record.check(client.get(f'{B}/summary'), 503, kind='DB 사용 불가', sample='DATABASE_URL 없음')
    record.same(True, 'DATABASE_URL' in body['detail'], '원인 안내')


def test_J3_database_down_is_503(monkeypatch, tmp_path):
    """DB에 연결할 수 없으면 503이다(서버 오류 500이 아니다)."""
    engine = create_engine(f'sqlite:///{tmp_path / "missing" / "x.db"}')
    client = _real_session_client(monkeypatch, sessionmaker(bind=engine))
    for path in ('/options', '/summary', '/insight'):
        record.check(client.get(B + path), 503, kind='DB 사용 불가', sample=f'DB 연결 실패 {path}')
