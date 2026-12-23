/**
 * sub4 상세 대시보드 (시간대·연령대별 소비 패턴) — MVP 의 Presenter.
 * - View(pages/sub4.html, css/sub4.css)는 모양만 갖고, 이 파일이 데이터를 받아 화면에 채운다.
 * - 데이터는 fetchData() 하나로만 받는다. 샘플(sampleData.js)도 그 함수 안에서만 쓴다.
 *     GET /api/sub4/summary?year=&visitorType= → {
 *       hourly:  [{timeType, amountMillion, ratio}],
 *       userAge: [{userType, ageRange, amountMillion, ratio}],   (원본에 없는 조합은 행이 없다)
 *       userTime: [{userType, timeType, amountMillion, ratio}],  (ratio 는 그 구분 안에서의 비율, 구분마다 합 100)
 *       ageTime: [{ageRange, timeType, amountMillion, ratio}],   (ratio 는 그 연령대 안에서의 비율, '알수없음' 제외)
 *       trend:   [{yearMonth, amountMillion, holidayCount, weekdayHolidayCount}],
 *       kpi:     {topTime, secondTime, topAge, unknownAgeRatio, residentRatio, holidayGap},
 *     }
 *   year 를 비우면 전체 기간, visitorType(방문객 유형, sub5 와 같은 이름)을 비우거나 '전체'면 모든 방문객.
 *   한 유형을 고르면 모든 값과 ratio 가 그 유형 합계 기준이고, 전체에서의 비중은 kpi.visitorShare 다.
 *   금액은 백만원(amountMillion), ratio 는 0~100(%).
 *   이용자 구분은 3개(도민·내국인 관광객·외국인 관광객), 법인 카드 사용분은 백엔드에서 모든 값에서 뺀다.
 * - KPI 와 핵심 한 줄은 화면에서 계산하지 않고 응답의 kpi 를 그대로 그린다.
 *   화면이 하는 일은 kpi 두 값의 차이를 SIMILAR_THRESHOLD_P 와 비교해 "거의 비슷"을 붙이는 것뿐이다.
 * - 금액 표시는 formatAmount() 한 곳에서만 한다 (단위가 바뀌면 그 함수만 고친다).
 * - 차트와 인사이트는 따로 불러온다: 인사이트가 실패(502)해도 차트는 보여야 한다.
 * - AI 인사이트는 화면을 열거나 조건을 바꾸면 차트를 그린 뒤 자동으로 만든다(2026-12-23, sub1·sub2 와 같은 방식, 전에는 버튼).
 *   같은 조건은 백엔드가 30분 보관한 결과를 바로 주고(팀 한도 1분 10회), 「다시 만들기」만 refresh=true 로 새로 만든다.
 * - 차트는 Chart.js, 연령대 × 시간대 히트맵만 ECharts 로 그린다 (CDN 이 실패해도 다른 차트는 그대로 보인다).
 */

import { initLayout } from '../common/layout.js';
import { api } from '../common/api.js';
import { initChat } from '../common/chat.js';
import { renderInsight, formatNumber, debounce } from '../common/utils.js';
import { SAMPLE_RESPONSES } from './sampleData.js';

const USE_SAMPLE = false;   // 백엔드 API 연결 후 false 로 바꾼다
// 두 값의 차이가 이 값(p)보다 작으면 "거의 비슷"으로 표시한다 (최다 시간대 1·2위, 공휴일 지수 차이, 핵심 한 줄)
const SIMILAR_THRESHOLD_P = 1;

// 표시 순서 (API 가 어떤 순서로 주든 이 순서로 그린다)
const TIME_ORDER = ['오전', '점심', '오후', '저녁', '밤'];
const USER_ORDER = ['도민', '내국인 관광객', '외국인 관광객'];
// 이용자 구분별 색 이름 (css/sub4.css 의 user-swatch--*, ratio-list__fill--* 와 짝)
const USER_KEYS = { '도민': 'resident', '내국인 관광객': 'domestic', '외국인 관광객': 'foreign' };
// 질문 속 낱말 → 이용자 구분 (예: "일본 관광객은…" → 외국인 관광객)
const USER_WORDS = [
  { name: '도민', test: /도민/ },
  { name: '내국인 관광객', test: /내국인/ },
  { name: '외국인 관광객', test: /외국인|일본|중국|동남아|외국/ },
];
const AGE_ORDER = ['10대', '20대', '30대', '40대', '50대', '60대', '70대 이상', '알수없음'];
const AGE_KEYS = ['age-10', 'age-20', 'age-30', 'age-40', 'age-50', 'age-60', 'age-70', 'age-unknown'];
const UNKNOWN_AGE = '알수없음';
const ALL_VISITORS = '전체';
const VISITOR_TYPES = [ALL_VISITORS, ...USER_ORDER];   // 방문객 유형 선택지 (백엔드 VISITOR_TYPES 와 같다)
const KNOWN_AGES = AGE_ORDER.filter((age) => age !== UNKNOWN_AGE);   // 히트맵 세로축 (10대 → 70대 이상)
const CHART_FONT = 'Pretendard, "Noto Sans KR", sans-serif';
// 평일 공휴일 수 구간: 0일, 1일, 2일, 3일 이상 (KPI 의 "많은 달"은 2일 이상, "적은 달"은 0일)
const HOLIDAY_GROUPS = [
  { label: '0일', test: (n) => n === 0 },
  { label: '1일', test: (n) => n === 1 },
  { label: '2일', test: (n) => n === 2 },
  { label: '3일 이상', test: (n) => n >= 3 },
];

const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const COLOR = {
  topic: cssVar('--color-topic-sub4'),
  accent: cssVar('--color-accent'),
  grid: cssVar('--color-grid'),
  muted: cssVar('--color-text-muted'),
  text: cssVar('--color-text'),
  surface: cssVar('--color-surface'),
  unknown: cssVar('--color-age-unknown'),
  weekday: cssVar('--color-holiday-weekday'),
  weekend: cssVar('--color-holiday-weekend'),
};
// 이용자 구분 색: sub4.css 의 color-mix() 값을 브라우저가 계산한 색으로 바꿔 Chart.js 에 넘긴다 (새 색을 정하지 않음)
const resolveColor = (varName) => {
  const probe = document.createElement('span');
  probe.style.color = `var(${varName})`;
  document.body.appendChild(probe);
  const color = getComputedStyle(probe).color;
  probe.remove();
  return color;
};
const USER_COLORS = {
  resident: resolveColor('--color-user-resident'),
  domestic: resolveColor('--color-user-domestic'),
  foreign: resolveColor('--color-user-foreign'),
};

const $ = (id) => document.getElementById(id);
const insightArea = $('insight-area');
const state = { year: '', visitorType: ALL_VISITORS };   // year '' = 전체 기간, visitorType '전체' = 모든 방문객
const charts = {};

/* ───────── 데이터 공급 (Model 연결 지점: 화면 데이터는 모두 여기를 거친다) ───────── */

/**
 * 화면에 필요한 응답 6가지를 한 번에 받는다. 연도를 비우면 전체 기간, 방문객 유형 '전체'면 모든 방문객.
 * 돌려주는 모양: { hourly, userAge, userTime, ageTime, trend, kpi } (키는 camelCase)
 */
const fetchData = async (year, visitorType = ALL_VISITORS) => {
  if (USE_SAMPLE) {
    // 실제 API 처럼 약간 늦게 돌려준다 (로딩 처리를 미리 확인하려고)
    await new Promise((resolve) => setTimeout(resolve, 150));
    const sample = (SAMPLE_RESPONSES[year || 'all'] || {})[visitorType];
    if (!sample) throw new Error(`${year || '전체 기간'} · ${visitorType} 샘플 데이터가 없습니다.`);
    return sample;
  }
  // 백엔드가 여섯 부분을 한 번에 계산해 돌려준다 (backend/app/services/sub4.py calc_summary)
  return api.get('/api/sub4/summary', conditionParams(year, visitorType));
};

/** 조회 조건 → 쿼리 파라미터. 기본값(전체 기간, 전체 방문객)은 보내지 않는다 */
function conditionParams(year = state.year, visitorType = state.visitorType) {
  const params = {};
  if (year) params.year = year;
  if (visitorType && visitorType !== ALL_VISITORS) params.visitorType = visitorType;
  return params;
}

const isAllVisitors = () => state.visitorType === ALL_VISITORS;

/* ───────── 표시 형식 (금액·비율 변환은 여기서만) ───────── */

const AMOUNT_UNIT = '백만원';   // 팀 결정 전까지 원본 단위 그대로

/** 금액 표시. amountMillion 은 백만원 단위 숫자. 단위를 바꾸려면 이 함수와 AMOUNT_UNIT 만 고친다. */
const formatAmount = (amountMillion, { withUnit = true } = {}) => {
  if (amountMillion === null || amountMillion === undefined) return '-';
  return `${formatNumber(amountMillion)}${withUnit ? ` ${AMOUNT_UNIT}` : ''}`;
};
/** 비율(0~100) 표시: 28.21 → '28.2%' */
const formatRatio = (ratio, digits = 1) => (ratio === null || ratio === undefined ? '-' : `${Number(ratio).toFixed(digits)}%`);
/** 0 보다 크고 0.1% 미만이면 '0.1% 미만' (0.0% 로 보이면 없는 것처럼 읽히므로). 그 밖에는 formatRatio 와 같다 */
const formatSmallRatio = (ratio, digits = 1) => (ratio !== null && ratio !== undefined && ratio > 0 && ratio < 0.1
  ? '0.1% 미만' : formatRatio(ratio, digits));
/** 연령 '알수없음' 덧붙임 문구: 정확히 0 이면 빈 문자열(언급하지 않음) */
const unknownAgeNote = (ratio, format) => (ratio ? format(formatSmallRatio(ratio)) : '');
// 외국인 관광객: 연령 정보가 없고 금액이 작아 지수가 크게 흔들린다
const FOREIGN_VISITORS = '외국인 관광객';
const HOLIDAY_CAUTION = '금액이 작고 연도별 변화가 커서 지수가 크게 흔들릴 수 있습니다. 공휴일 효과로 단정할 수 없습니다.';
/** 지수 차이(%p) 표시: 5.2 → '▲ 5.2p' */
const formatGap = (gap) => (gap === null || gap === undefined ? '-' : `${gap > 0 ? '▲ ' : gap < 0 ? '▼ ' : ''}${Math.abs(gap).toFixed(1)}p`);

const esc = (text) => String(text)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const ymLabel = (ym) => `${ym.slice(0, 4)}-${ym.slice(4)}`;
const ymDot = (ym) => `${ym.slice(0, 4)}.${ym.slice(4)}`;
// 받침에 맞는 조사: josa('20대', '이', '가') → '20대가', josa('70대 이상', '이', '가') → '70대 이상이'
const hasFinal = (word) => {
  const code = word.charCodeAt(word.length - 1) - 0xac00;
  return code >= 0 && code <= 11171 && code % 28 !== 0;
};
const josa = (word, withFinal, withoutFinal) => `${word}${hasFinal(word) ? withFinal : withoutFinal}`;

/** 두 값(같은 단위)의 차이가 기준보다 작으면 true. 값이 없으면 false */
const isSimilar = (a, b) => a !== null && a !== undefined && b !== null && b !== undefined
  && Math.abs(a - b) < SIMILAR_THRESHOLD_P;
/** 최다 시간대 1·2위가 거의 비슷한지 (kpi.topTime, kpi.secondTime 비율만 비교) */
const isTopTimeClose = (kpi) => Boolean(kpi && kpi.topTime && kpi.secondTime && isSimilar(kpi.topTime.ratio, kpi.secondTime.ratio));

/* ───────── 차트용 정리 (KPI 가 아닌, 그래프를 그리기 위한 묶기·정렬) ───────── */

const sumBy = (rows, key) => rows.reduce((acc, row) => acc + (Number(row[key]) || 0), 0);

/** 그룹별 금액 합과 전체 대비 비율(0~100). order 순서대로, 원본에 없는 항목은 0. */
const groupShare = (rows, key, order) => {
  const total = sumBy(rows, 'amountMillion');
  return order.map((name) => {
    const amount = sumBy(rows.filter((row) => row[key] === name), 'amountMillion');
    return { name, amount, ratio: total ? (amount / total) * 100 : null };
  });
};

/**
 * 평일 공휴일 수 구간별 소비 지수: 각 달 금액을 "그 해 월평균 = 100" 으로 바꿔 구간별 평균을 낸다.
 * (KPI 의 holidayGap 과 같은 방식. KPI 는 백엔드 값을 쓰고, 이 표는 구간을 더 잘게 나눠 보여 준다)
 */
const holidayGroups = (trend) => {
  const yearAvg = {};
  trend.forEach((row) => {
    const year = row.yearMonth.slice(0, 4);
    yearAvg[year] = yearAvg[year] || { sum: 0, n: 0 };
    yearAvg[year].sum += Number(row.amountMillion);
    yearAvg[year].n += 1;
  });
  const indexed = trend.map((row) => {
    const avg = yearAvg[row.yearMonth.slice(0, 4)];
    return { ...row, index: (Number(row.amountMillion) / (avg.sum / avg.n)) * 100 };
  });
  return HOLIDAY_GROUPS.map((group) => {
    const months = indexed.filter((row) => group.test(Number(row.weekdayHolidayCount)));
    return { label: group.label, months: months.length, index: months.length ? sumBy(months, 'index') / months.length : null };
  });
};

const toView = (data) => ({
  kpi: data.kpi,
  total: sumBy(data.hourly, 'amountMillion'),
  hourly: TIME_ORDER.map((name) => {
    const row = data.hourly.find((item) => item.timeType === name);
    return { name, amount: row ? Number(row.amountMillion) : null, ratio: row ? Number(row.ratio) : null };
  }),
  users: groupShare(data.userAge, 'userType', USER_ORDER),
  ages: groupShare(data.userAge, 'ageRange', AGE_ORDER),
  userAges: USER_ORDER.map((user) => {
    const rows = data.userAge.filter((row) => row.userType === user);
    return { name: user, total: sumBy(rows, 'amountMillion'), parts: groupShare(rows, 'ageRange', AGE_ORDER) };
  }),
  // 구분 × 시간대: 응답의 ratio(구분 안 비율)를 그대로 쓰고, 시간대 순서로 맞추기만 한다
  userTime: USER_ORDER.map((user) => {
    const rows = (data.userTime || []).filter((row) => row.userType === user);
    const find = (time) => rows.find((row) => row.timeType === time);
    return {
      name: user,
      ratios: TIME_ORDER.map((time) => (find(time) ? Number(find(time).ratio) : null)),
      amounts: TIME_ORDER.map((time) => (find(time) ? Number(find(time).amountMillion) : null)),
    };
  }),
  // 연령대 × 시간대 히트맵 칸: [시간대 위치, 연령대 위치, 비율, 금액]. 비율은 응답 값 그대로, 원본에 없는 칸은 뺀다
  ageTime: (data.ageTime || [])
    .filter((row) => KNOWN_AGES.includes(row.ageRange) && TIME_ORDER.includes(row.timeType) && row.ratio !== null)
    .map((row) => [TIME_ORDER.indexOf(row.timeType), KNOWN_AGES.indexOf(row.ageRange), Number(row.ratio), Number(row.amountMillion)]),
  trend: data.trend,
  holiday: holidayGroups(data.trend),
});

/* ───────── 기간 표시 ───────── */

let allTrend = [];   // 연도 목록·기준월용. 처음에 fetchData('') 로 받은 전체 기간 추이

const periodLabel = (year = state.year) => {
  if (!year) {
    return allTrend.length ? `전체 기간(${ymDot(allTrend[0].yearMonth)}~${ymDot(allTrend[allTrend.length - 1].yearMonth)})` : '전체 기간';
  }
  const count = allTrend.filter((row) => row.yearMonth.startsWith(year)).length;
  return count === 12 || count === 0 ? `${year}년` : `${year}년 1~${count}월`;
};

const visitorLabel = () => (isAllVisitors() ? '모든 방문객' : state.visitorType);
const scopeLabel = () => `${periodLabel()} · ${visitorLabel()}`;
/** 비율의 분모 이름: 전체면 '전체 이용금액', 한 유형이면 '도민 합계' 처럼 */
const baseLabel = () => (isAllVisitors() ? '전체 이용금액' : `${state.visitorType} 합계`);

const fillVisitorSelect = () => {
  $('visitor-select').innerHTML = VISITOR_TYPES.map((name) => `<option value="${esc(name)}">${esc(name === ALL_VISITORS ? '전체' : name)}</option>`).join('');
  $('visitor-select').value = state.visitorType;
};

const fillYearSelect = () => {
  const years = [...new Set(allTrend.map((row) => row.yearMonth.slice(0, 4)))].reverse();
  $('year-select').innerHTML = [`<option value="">${esc(periodLabel(''))}</option>`,
    ...years.map((year) => `<option value="${year}">${esc(periodLabel(year))}</option>`)].join('');
  $('year-select').value = state.year;
};

const renderBasis = () => {
  const last = allTrend.length ? allTrend[allTrend.length - 1].yearMonth : null;
  $('data-basis').innerHTML = [
    `<span class="data-basis__item">데이터 기준월 <strong>${last ? ymLabel(last) : '-'}</strong></span>`,
    `<span class="data-basis__item">금액 단위 <strong>${AMOUNT_UNIT}</strong></span>`,
    '<span class="data-basis__item">비율은 선택한 기간·방문객 유형의 합계 대비 (법인 제외)</span>',
  ].join('');
  $('c5-unit').textContent = `선: ${AMOUNT_UNIT} · 막대: 일`;
};

/* ───────── KPI (응답의 kpi 를 그리기만 한다) ───────── */

/** badge 를 주면 값 옆에 작은 회색 글자로 붙인다 (예: '거의 비슷') */
const setKpi = (n, value, sub, tone = '', badge = '') => {
  const el = $(`kpi${n}-value`);
  el.textContent = value;
  if (badge) el.insertAdjacentHTML('beforeend', `<span class="kpi-badge">${esc(badge)}</span>`);
  el.classList.remove('tone--up', 'tone--down', 'tone--similar');
  if (tone) el.classList.add(tone);
  $(`kpi${n}-sub`).textContent = sub;
};

/** 'X(27.9%)과' 처럼 이름 받침에 맞춰 와/과를 붙인다 */
const nameWithRatio = (item) => `${item.timeType}(${formatRatio(item.ratio)})${hasFinal(item.timeType) ? '과' : '와'}`;

const renderKpis = (kpi) => {
  const { topTime, topAge, unknownAgeRatio, residentRatio, visitorShare, holidayGap } = kpi || {};
  const close = isTopTimeClose(kpi);
  const base = isAllVisitors() ? '전체' : state.visitorType;
  setKpi(1, topTime ? topTime.timeType : '-', topTime
    ? `${base}의 ${formatRatio(topTime.ratio)} · ${periodLabel()}${close ? ` · ${nameWithRatio(kpi.secondTime)} 거의 비슷` : ''}` : '자료 없음');
  if (topAge) {
    setKpi(2, topAge.ageRange, `${base}의 ${formatRatio(topAge.ratio)}${unknownAgeNote(unknownAgeRatio, (text) => ` · 알수없음(${text}) 제외 순위`)}`);
  } else {
    setKpi(2, '-', isAllVisitors() ? '자료 없음' : `${state.visitorType}은 연령 정보가 없습니다`);
  }
  if (isAllVisitors()) {
    $('kpi3-label').textContent = '도민 소비 비중';
    setKpi(3, formatRatio(residentRatio), '전체 이용금액(법인 제외) 중 도민 결제 비중');
  } else {
    // 한 유형만 고르면 도민 비중 대신 그 유형이 전체에서 차지하는 비중 (응답의 kpi.visitorShare)
    $('kpi3-label').textContent = `${state.visitorType} 소비 비중`;
    setKpi(3, formatRatio(visitorShare), `${periodLabel()} · 전체 이용금액(법인 제외) 중 ${state.visitorType} 비중`);
  }
  if (!holidayGap || holidayGap.gap === null || holidayGap.gap === undefined) {
    setKpi(4, '-', '비교할 달이 부족합니다 (평일 공휴일 2일 이상인 달 또는 0일인 달이 없음)');
  } else {
    const sub = `평일 공휴일 2일↑ ${holidayGap.manyMonths}개월 ${formatNumber(holidayGap.manyIndex, 1)} vs 0일 ${holidayGap.fewMonths}개월 ${formatNumber(holidayGap.fewIndex, 1)} (그 해 월평균=100)`;
    if (isSimilar(holidayGap.gap, 0)) {
      // 기준 미만: 숫자는 그대로(부호만 표시), 화살표·색 강조 없이 회색 + "거의 비슷"
      const sign = holidayGap.gap > 0 ? '+' : holidayGap.gap < 0 ? '−' : '';
      setKpi(4, `${sign}${Math.abs(holidayGap.gap).toFixed(1)}p`, sub, 'tone--similar', '거의 비슷');
    } else {
      setKpi(4, formatGap(holidayGap.gap), sub, holidayGap.gap > 0 ? 'tone--up' : 'tone--down');
    }
    // 계산은 그대로 두고, 외국인 관광객일 때만 해석 주의 문구를 붙인다
    if (state.visitorType === FOREIGN_VISITORS) {
      $('kpi4-sub').insertAdjacentHTML('beforeend', `<span class="kpi-caution"><strong>주의</strong> ${esc(HOLIDAY_CAUTION)}</span>`);
    }
  }
};

/* ───────── 핵심 한 줄 카드 (응답의 kpi 만 쓴다, sub5 와 같은 모양) ───────── */

const isNum = (value) => value !== null && value !== undefined;

const renderHeadline = (kpi) => {
  const { topTime, secondTime, topAge, residentRatio, visitorShare } = kpi || {};
  const box = $('headline');
  if (!topTime) { box.hidden = true; return; }
  const subject = isAllVisitors() ? '' : `${josa(state.visitorType, '은', '는')} `;
  const time = isTopTimeClose(kpi)
    ? `${subject}${josa(topTime.timeType, '과', '와')} ${secondTime.timeType}에 가장 많이 쓰고`
    : `${subject}${topTime.timeType}(${formatRatio(topTime.ratio)})에 가장 많이 쓰고`;
  // 전체: 도민 비중 / 한 유형: 그 유형이 전체에서 차지하는 비중
  const share = isAllVisitors()
    ? (isNum(residentRatio) ? `도민이 ${formatRatio(residentRatio)}` : '')
    : (isNum(visitorShare) ? `전체의 ${formatRatio(visitorShare)}를 차지하며` : '');
  let sentence;
  if (topAge) {
    sentence = [time, share, `${josa(topAge.ageRange, '이', '가')} 가장 많이 씁니다.`].filter(Boolean).join(', ');
  } else if (share) {
    // 연령 정보가 없으면(외국인 관광객) 비중으로 문장을 끝낸다
    sentence = `${time}, ${isAllVisitors() ? `${share}입니다.` : share.replace('차지하며', '차지합니다.')}`;
  } else {
    sentence = `${time.replace(/쓰고$/, '씁니다.')}`;
  }
  $('headline-title').textContent = sentence;
  $('headline-text').textContent = `${scopeLabel()} · 법인 제외${topAge ? '' : ' · 연령 정보 없음'}`;
  box.hidden = false;
};

/* ───────── 차트 공통 ───────── */

const draw = (key, canvasId, config) => {
  if (charts[key]) charts[key].destroy();
  charts[key] = new Chart($(canvasId), config);
};

// 막대 위에 비율 숫자를 적는다 (금액보다 비율을 먼저 읽게)
const barValueLabel = {
  id: 'barValueLabel',
  afterDatasetsDraw(chart) {
    const { ctx } = chart;
    ctx.save();
    ctx.font = '600 12px Pretendard, "Noto Sans KR", sans-serif';
    ctx.fillStyle = COLOR.muted;
    ctx.textAlign = 'center';
    chart.getDatasetMeta(0).data.forEach((bar, index) => {
      const value = chart.data.datasets[0].data[index];
      if (value !== null) ctx.fillText(formatSmallRatio(value), bar.x, bar.y - 6);
    });
    ctx.restore();
  },
};

/**
 * 막대 위 숫자가 빡빡하지 않게: 세로축 맨 위를 "최댓값보다 한 눈금(5%p) 이상 위"로 잡는다.
 * 최댓값을 5 단위로 올린 뒤 한 눈금을 더한다 → 28.2% → 35%, 24.8% → 30%, 25.0% → 30%.
 * 모든 막대그래프가 이 함수를 쓰므로 유형·연도를 바꿔도 같은 규칙이다.
 */
const AXIS_STEP_P = 5;
const BAR_PADDING_TOP = 20;   // 그래도 캔버스 위쪽에 숫자 들어갈 자리를 남긴다
const axisMaxFor = (values) => {
  const top = Math.max(0, ...values.filter((value) => Number.isFinite(value)));
  return (Math.ceil(top / AXIS_STEP_P) + 1) * AXIS_STEP_P;
};
/** 비율 막대그래프 공통 세로축 (0 ~ axisMaxFor, 5%p 눈금) */
const ratioYAxis = (values) => ({
  beginAtZero: true, min: 0, max: axisMaxFor(values),
  grid: { color: COLOR.grid }, border: { display: false },
  ticks: { color: COLOR.muted, stepSize: AXIS_STEP_P, callback: (value) => `${value}%` },
});

/** 비율 막대 차트 (y축 %). colors 는 막대별 색, amounts 는 툴팁에 보일 금액 */
const ratioBarConfig = (labels, values, colors, amounts) => ({
  type: 'bar',
  data: { labels, datasets: [{ label: '비율', data: values, backgroundColor: colors, borderRadius: 4, maxBarThickness: 56 }] },
  options: {
    maintainAspectRatio: false,
    animation: { duration: 250 },
    layout: { padding: { top: BAR_PADDING_TOP } },
    plugins: {
      legend: { display: false },
      tooltip: { callbacks: { label: (ctx) => `${formatRatio(ctx.parsed.y)} · ${formatAmount(amounts[ctx.dataIndex])}` } },
    },
    scales: {
      x: { grid: { display: false }, ticks: { color: COLOR.muted } },
      y: ratioYAxis(values),
    },
  },
  plugins: [barValueLabel],
});

/* ───────── 1. 시간대별 비율 ───────── */

const renderHourly = (v) => {
  // 강조색(감귤색)은 화면에서 한 곳만: KPI 가 알려 준 최다 시간대 막대
  const top = v.kpi && v.kpi.topTime ? v.kpi.topTime.timeType : null;
  const colors = v.hourly.map((item) => (item.name === top ? COLOR.accent : COLOR.topic));
  draw('hourly', 'chart-hourly', ratioBarConfig(v.hourly.map((item) => item.name), v.hourly.map((item) => item.ratio), colors, v.hourly.map((item) => item.amount)));
  $('c1-caption').textContent = `${scopeLabel()} · 합계 ${formatAmount(v.total)} · 감귤색 막대가 가장 많이 쓰는 시간대입니다.`;
};

/* ───────── 2. 이용자 유형별 비율 ───────── */

// 이용자 구분 색 표시 (범례 역할). 모르는 구분이면 그리지 않는다
const userSwatch = (name) => (USER_KEYS[name] ? `<span class="user-swatch user-swatch--${USER_KEYS[name]}" aria-hidden="true"></span>` : '');

const renderUsers = (v) => {
  const max = Math.max(...v.users.map((item) => item.ratio || 0)) || 1;
  const sorted = v.users.slice().sort((a, b) => (b.ratio || 0) - (a.ratio || 0));
  $('user-ratio').innerHTML = sorted.map((item, index) => `<li class="ratio-list__item${index === 0 ? ' ratio-list__item--top' : ''}">
      <span class="ratio-list__label">${userSwatch(item.name)}${esc(item.name)}</span>
      <span class="ratio-list__track" role="img" aria-label="${esc(item.name)} ${formatRatio(item.ratio)}">
        <span class="ratio-list__fill${USER_KEYS[item.name] ? ` ratio-list__fill--${USER_KEYS[item.name]}` : ''}" style="width: ${(((item.ratio || 0) / max) * 100).toFixed(1)}%"></span>
      </span>
      <span class="ratio-list__value" title="${esc(formatAmount(item.amount))}">${formatRatio(item.ratio)}</span>
    </li>`).join('');
  $('c2-caption').textContent = `${periodLabel()} · 비율이 큰 순서. 외국인 관광객은 일본·중국·동남아·기타외국을 합친 값이며, 법인 카드 사용분은 제외했습니다.`;
};

/* ───────── 2-1. 이용자 구분 × 시간대 (누가, 언제) ───────── */

const renderUserTime = (v) => {
  const datasets = v.userTime.map((user) => ({
    label: user.name,
    data: user.ratios,
    amounts: user.amounts,
    backgroundColor: USER_COLORS[USER_KEYS[user.name]] || COLOR.topic,
    borderRadius: 3,
    maxBarThickness: 36,
  }));
  draw('userTime', 'chart-user-time', {
    type: 'bar',
    data: { labels: TIME_ORDER, datasets },
    options: {
      maintainAspectRatio: false,
      animation: { duration: 250 },
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { display: false },   // 범례는 HTML(#user-time-legend)로 그린다
        tooltip: {
          callbacks: {
            label: (ctx) => `${ctx.dataset.label} ${formatRatio(ctx.parsed.y)} · ${formatAmount(ctx.dataset.amounts[ctx.dataIndex])}`,
          },
        },
      },
      scales: {
        x: { grid: { display: false }, ticks: { color: COLOR.muted } },
        y: ratioYAxis(datasets.flatMap((dataset) => dataset.data)),
      },
    },
  });
  $('user-time-legend').innerHTML = USER_ORDER.map((name) => `<li class="share-legend__item">${userSwatch(name)}${esc(name)}</li>`).join('');
  const foreign = v.users.find((item) => item.name === '외국인 관광객');
  $('c7-caption').textContent = `${periodLabel()} · 막대 높이는 그 구분 안에서의 비율이라 구분마다 5개 시간대 합이 100%입니다.`
    + `${foreign && foreign.ratio !== null ? ` 외국인 관광객은 전체의 ${formatRatio(foreign.ratio)}로 금액이 작아 기간에 따라 비율이 크게 흔들릴 수 있습니다.` : ''}`;
};

/* ───────── 3. 연령대별 비율 ───────── */

/** 고른 방문객 유형에 연령 정보가 없는지 (외국인 관광객: 연령이 모두 '알수없음'이라 ageTime 이 비어 온다) */
const hasNoAge = (v) => !isAllVisitors() && v.ageTime.length === 0;
const noAgeText = () => `${state.visitorType}은 연령 정보가 없습니다.`;

/** 연령 정보가 없으면 차트 상자를 숨기고 안내를 보인다. 안내를 보였으면 true */
const toggleNoAge = (v, chartBoxId, emptyId) => {
  const noAge = hasNoAge(v);
  $(chartBoxId).hidden = noAge;
  $(emptyId).hidden = !noAge;
  if (noAge) $(emptyId).textContent = noAgeText();
  return noAge;
};

const renderAges = (v) => {
  if (toggleNoAge(v, 'age-chart-box', 'age-empty')) {
    if (charts.age) { charts.age.destroy(); delete charts.age; }
    $('c3-caption').textContent = `${scopeLabel()} · 연령대별 비율을 낼 수 없습니다.`;
    return;
  }
  // 막대는 주제색 하나로 그리고, 알수없음만 회색으로 구분한다 (연령대 색 8개는 오른쪽 구성비 막대에서 쓴다)
  // 알수없음 금액이 정확히 0 이면(예: 도민) 막대와 캡션에서 뺀다
  const ages = v.ages.filter((item) => item.name !== UNKNOWN_AGE || item.amount > 0);
  const colors = ages.map((item) => (item.name === UNKNOWN_AGE ? COLOR.unknown : COLOR.topic));
  draw('age', 'chart-age', ratioBarConfig(ages.map((item) => item.name), ages.map((item) => item.ratio), colors, ages.map((item) => item.amount)));
  const unknown = ages.find((item) => item.name === UNKNOWN_AGE);
  $('c3-caption').textContent = `${scopeLabel()} · ${baseLabel()} 대비 비율`
    + `${unknown ? ` · "알수없음" ${formatSmallRatio(unknown.ratio)} (회색 막대)` : ''}`;
};

/* ───────── 4. 이용자 유형별 연령대 구성 ───────── */

const topPart = (parts) => parts.reduce((best, part) => (best === null || (part.ratio || 0) > (best.ratio || 0) ? part : best), null);

const renderUserAges = (v) => {
  $('user-age-share').innerHTML = v.userAges.map((user) => {
    const top = topPart(user.parts.filter((part) => part.name !== UNKNOWN_AGE));
    const label = user.parts.map((part) => `${part.name} ${formatRatio(part.ratio)}`).join(', ');
    const segs = user.parts.map((part, i) => (part.amount
      ? `<span class="share-bar__seg share-bar__seg--${AGE_KEYS[i]}" style="width: ${part.ratio.toFixed(2)}%" title="${esc(part.name)} ${formatRatio(part.ratio)}"></span>`
      : '')).join('');
    const topText = top && top.ratio ? `${top.name} ${formatRatio(top.ratio, 0)}` : '연령 정보 없음';
    return `<li class="share-list__item">
      <span class="share-list__label">${userSwatch(user.name)}${esc(user.name)}</span>
      <span class="share-bar" role="img" aria-label="${esc(user.name)} 연령대 구성: ${esc(label)}">${user.total ? segs : ''}</span>
      <span class="share-list__value">${esc(topText)}</span>
    </li>`;
  }).join('') || '<li class="share-list__empty">표시할 자료가 없습니다.</li>';
  $('age-legend').innerHTML = AGE_ORDER.map((name, i) => `<li class="share-legend__item">
    <span class="share-legend__swatch share-bar__seg--${AGE_KEYS[i]}"></span>${esc(name)}</li>`).join('');
  $('c4-caption').textContent = `${periodLabel()} · 막대 하나가 그 구분의 100%입니다. 오른쪽 숫자는 알수없음을 뺀 가장 큰 연령대입니다. 외국인 관광객은 연령 정보가 없습니다.`;
};

/* ───────── 4-1. 연령대 × 시간대 히트맵 (ECharts) ───────── */

let ageTimeChart = null;

const renderAgeTime = (v) => {
  const box = $('chart-age-time');
  const noAge = toggleNoAge(v, 'chart-age-time', 'age-time-empty');
  // 노란 안내: 전체는 기본 문장, 도민·내국인 관광객은 그 유형 기준, 연령 정보가 없으면(외국인) 숨긴다
  const note = $('age-time-note');
  note.hidden = noAge;
  note.textContent = isAllVisitors()
    ? '연령 정보가 있는 도민·내국인 관광객 기준, 연령대 안에서의 비율입니다. 10대는 금액이 작아 비율이 크게 흔들릴 수 있습니다.'
    : `${state.visitorType} 기준, 연령대 안에서의 비율입니다. 10대는 금액이 작아 비율이 크게 흔들릴 수 있습니다.`;
  if (noAge) {
    $('c8-caption').textContent = `${scopeLabel()} · 히트맵을 그릴 연령 정보가 없습니다.`;
    return;
  }
  if (typeof echarts === 'undefined') {   // CDN 을 못 불러오면 이 영역만 안내하고 나머지는 그대로 둔다
    box.innerHTML = '<p class="heatmap-box__error">히트맵을 불러오지 못했습니다. 네트워크(CDN) 연결을 확인해 주세요.</p>';
    $('c8-caption').textContent = '';
    return;
  }
  const ratios = v.ageTime.map((cell) => cell[2]);
  // 색 단계는 지금 보이는 칸들의 최저~최고 비율 기준 (그리기 위한 범위일 뿐, 지표 계산이 아니다)
  const min = ratios.length ? Math.floor(Math.min(...ratios)) : 0;
  const max = ratios.length ? Math.ceil(Math.max(...ratios)) : 100;
  ageTimeChart = echarts.getInstanceByDom(box) || echarts.init(box);
  ageTimeChart.setOption({
    animationDuration: 250,
    textStyle: { fontFamily: CHART_FONT },
    grid: { left: 72, right: 96, top: 8, bottom: 28 },
    tooltip: {
      formatter: (p) => `${esc(KNOWN_AGES[p.value[1]])} · ${esc(TIME_ORDER[p.value[0]])}<br>`
        + `연령대 안 비율 <strong>${formatRatio(p.value[2])}</strong> · ${esc(formatAmount(p.value[3]))}`,
    },
    xAxis: {
      type: 'category', data: TIME_ORDER, position: 'bottom',
      axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: COLOR.muted },
    },
    yAxis: {
      type: 'category', data: KNOWN_AGES, inverse: true,   // 10대를 맨 위에
      axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: COLOR.muted },
    },
    // 주제색 한 가지에 투명도만 바꿔 진하기를 나타낸다 (새 색을 정하지 않음)
    visualMap: {
      type: 'continuous', dimension: 2, min, max, calculable: false,
      orient: 'vertical', right: 8, top: 'middle', itemHeight: 160, itemWidth: 12,
      text: ['높음', '낮음'], textStyle: { color: COLOR.muted },
      formatter: (value) => `${Math.round(value)}%`,
      inRange: { color: [COLOR.topic], colorAlpha: [0.12, 1] },
    },
    series: [{
      type: 'heatmap',
      data: v.ageTime,
      label: { show: true, color: COLOR.text, fontSize: 12, formatter: (p) => formatRatio(p.value[2]) },
      itemStyle: { borderColor: COLOR.surface, borderWidth: 2, borderRadius: 3 },
      emphasis: { itemStyle: { borderColor: COLOR.text, borderWidth: 1 } },
    }],
  }, true);
  $('c8-caption').textContent = v.ageTime.length
    ? `${scopeLabel()} · 색이 진할수록 그 연령대 안에서 비율이 높습니다. 색 단계는 이 표의 최저 ${min}% ~ 최고 ${max}% 기준입니다.`
    : `${scopeLabel()} · 표시할 자료가 없습니다.`;
  ageTimeChart.resize();   // 안내 상태에서 다시 보이게 된 경우 크기를 맞춘다
};

// 창 크기가 바뀌면 히트맵 크기도 맞춘다 (Chart.js 차트는 스스로 맞춘다)
window.addEventListener('resize', debounce(() => { if (ageTimeChart) ageTimeChart.resize(); }, 150));

/* ───────── 5. 월별 추이 + 공휴일 수 ───────── */

const renderTrend = (v) => {
  const labels = v.trend.map((row) => ymLabel(row.yearMonth));
  const weekday = v.trend.map((row) => Number(row.weekdayHolidayCount));
  const weekend = v.trend.map((row) => Math.max(0, Number(row.holidayCount) - Number(row.weekdayHolidayCount)));
  const thinBar = { barPercentage: 0.5, maxBarThickness: 10 };   // 소비 선이 먼저 보이도록 공휴일 막대는 가늘게
  const datasets = [
    {
      type: 'line', label: '카드 이용금액', data: v.trend.map((row) => Number(row.amountMillion)),
      borderColor: COLOR.topic, backgroundColor: COLOR.topic, borderWidth: 2, tension: 0.25,
      pointRadius: state.year ? 3 : 0, pointHoverRadius: 4, yAxisID: 'y', order: 0,
    },
    { type: 'bar', label: '평일 공휴일', data: weekday, backgroundColor: COLOR.weekday, yAxisID: 'y1', stack: 'holiday', order: 1, ...thinBar },
    { type: 'bar', label: '주말과 겹친 공휴일', data: weekend, backgroundColor: COLOR.weekend, yAxisID: 'y1', stack: 'holiday', order: 1, ...thinBar },
  ];
  draw('trend', 'chart-trend', {
    data: { labels, datasets },
    options: {
      maintainAspectRatio: false,
      animation: { duration: 250 },
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (ctx) => (ctx.dataset.type === 'line'
              ? `${ctx.dataset.label}: ${formatAmount(ctx.parsed.y)}`
              : `${ctx.dataset.label}: ${ctx.parsed.y}일`),
          },
        },
      },
      scales: {
        x: {
          stacked: true, grid: { display: false },
          ticks: {
            color: COLOR.muted, autoSkip: false, maxRotation: 0,
            // 전체 기간은 1월만, 한 해를 고르면 모든 달의 글자를 보인다 (툴팁은 항상 달마다)
            callback(value) {
              const label = this.getLabelForValue(value);
              return state.year || label.endsWith('-01') ? label : '';
            },
          },
        },
        y: { grid: { color: COLOR.grid }, border: { display: false }, ticks: { color: COLOR.muted, callback: (value) => formatAmount(value, { withUnit: false }) } },
        // 공휴일 막대는 아래쪽 절반에만 보이도록 축을 넉넉하게 잡는다
        y1: { stacked: true, position: 'right', beginAtZero: true, suggestedMax: 12, grid: { display: false }, border: { display: false }, ticks: { color: COLOR.muted, stepSize: 2, callback: (value) => `${value}일` } },
      },
    },
  });
  // 외국인 관광객 일부 기간은 축이 0에서 시작하므로, 실제로 그려진 축의 시작값을 보고 붙인다
  const axisNote = charts.trend.scales.y.min > 0 ? ' 금액 세로축(왼쪽)은 0에서 시작하지 않습니다.' : '';
  $('c5-caption').textContent = `${scopeLabel()} · 막대 높이가 그 달 공휴일 수입니다(평일 + 주말과 겹친 날). 소비 규모는 계절·코로나 영향도 함께 받습니다.${axisNote}`;
};

/* ───────── 6. 평일 공휴일 수별 소비 지수 ───────── */

const renderHolidayIndex = (v) => {
  const shown = v.holiday.filter((group) => group.index !== null);
  const max = Math.max(110, ...shown.map((group) => group.index)) * 1.05;
  $('holiday-index').innerHTML = v.holiday.map((group) => `<li class="index-list__item">
      <span class="index-list__label">평일 공휴일 ${esc(group.label)}<span class="index-list__months">${group.months}개월</span></span>
      ${group.index === null
    ? '<span class="index-list__empty">해당 달 없음</span><span class="index-list__value">-</span>'
    : `<span class="index-list__track" role="img" aria-label="평일 공휴일 ${esc(group.label)}인 달 소비 지수 ${group.index.toFixed(1)}">
          <span class="index-list__fill" style="width: ${((group.index / max) * 100).toFixed(1)}%"></span>
          <span class="index-list__mark" style="left: ${((100 / max) * 100).toFixed(1)}%" aria-hidden="true"></span>
        </span>
        <span class="index-list__value">${formatNumber(group.index, 1)}</span>`}
    </li>`).join('');
  $('c6-caption').textContent = `세로 선은 그 해 월평균(100)입니다. ${periodLabel()} · 달 수가 적은 구간은 한두 달 값에 크게 흔들립니다. `
    + '명절(설·추석)·휴가철처럼 공휴일과 함께 오는 계절 영향이 섞여 있어, 공휴일만의 효과로 단정할 수 없습니다.';
};

/* ───────── 인사이트 ───────── */

// 샘플 인사이트: 응답의 kpi 로 문장을 조립한다. 백엔드 연결 후에는 AI 응답(summary/risks/actions)으로 대체된다.
const buildSampleInsight = (v) => {
  const { topTime, topAge, unknownAgeRatio, residentRatio, visitorShare, holidayGap } = v.kpi;
  const night = v.hourly.find((item) => item.name === '밤');
  const gap = holidayGap ? holidayGap.gap : null;
  const ageText = topAge ? `연령대는 ${topAge.ageRange}(${formatRatio(topAge.ratio)})` : '연령 정보는 없고';
  const shareText = isAllVisitors() ? `도민 결제 비중은 ${formatRatio(residentRatio)}` : `전체에서 차지하는 비중은 ${formatRatio(visitorShare)}`;
  const summary = `${scopeLabel()} 제주 카드 소비는 ${topTime.timeType} 시간대가 ${formatRatio(topTime.ratio)}로 가장 많고, `
    + `${ageText}, ${shareText}입니다(법인 제외).`
    + `${gap === null ? '' : ` 평일 공휴일이 2일 이상인 달의 소비 지수는 0일인 달보다 ${Math.abs(gap).toFixed(1)}p ${gap >= 0 ? '높습니다' : '낮습니다'}(그 해 월평균=100).`}`;
  const risks = [];
  if (unknownAgeRatio > 10) risks.push(`연령 "알수없음"이 ${formatRatio(unknownAgeRatio)}라 연령대 비율은 개인 결제 일부만 반영합니다.`);
  if (!isAllVisitors() && isNum(visitorShare) && visitorShare < 5) risks.push(`${state.visitorType}은 전체의 ${formatRatio(visitorShare)}로 금액이 작아 비율이 크게 흔들릴 수 있습니다.`);
  if (gap !== null) risks.push('공휴일이 많은 달은 명절·휴가철과 겹쳐, 차이를 공휴일 효과로만 해석하면 안 됩니다.');
  if (!state.year) risks.push('전체 기간에는 코로나 기간(2020~2022)이 포함되어 관광객 비중이 크게 흔들렸습니다.');
  const actions = [];
  if (night) actions.push(`밤 시간대 비중이 ${formatRatio(night.ratio)}로 낮아, 야간 상권 활성화 정책의 기준선으로 활용할 수 있습니다.`);
  actions.push(isAllVisitors()
    ? `도민 비중(${formatRatio(residentRatio)})을 연도별로 비교해 관광 의존도 변화를 확인합니다.`
    : `${state.visitorType} 비중(${formatRatio(visitorShare)})을 연도별로 비교해 변화를 확인합니다.`);
  actions.push('물가를 반영한 실질 소비(sub5)와 함께 보면 금액 변화의 원인을 더 나눠 볼 수 있습니다.');
  return { summary, risks, actions, parsed: true };
};

const requestParams = () => conditionParams();

// 인사이트는 버튼 없이 바로 보여 준다(sub1·sub2 와 같은 방식). AI 서버는 팀 토큰 하나를 팀 전체가 1분 10회로 나눠 쓰므로
// - 조건이 바뀌면 INSIGHT_WAIT_MS 동안 기다렸다가 마지막 조건으로 한 번만 부르고(연달아 바꿔도 한 번),
// - 같은 조건의 결과는 백엔드가 보관해 두었다가 다시 준다(common/insight.py create_insight_cached). 「다시 만들기」만 refresh=true.
const INSIGHT_WAIT_MS = 1000;   // 다섯 주제 공통 1초 (2026-12-22 팀 결정 C4)
const INSIGHT_BUTTON = { idle: '다시 만들기', done: '다시 만들기', loading: '만드는 중…' };
const INSIGHT_ERROR_CODE = { 0: '연결 실패', 404: '오류 · 404', 422: '오류 · 422', 502: '오류 · 502', 503: '오류 · 503' };

const setInsightButton = (mode) => {
  const button = $('insight-refresh');
  button.textContent = INSIGHT_BUTTON[mode];
  button.disabled = mode === 'loading';   // 만드는 중에 여러 번 눌러 호출이 쌓이지 않게 한다
};

// 조건이 바뀐 직후(아직 부르기 전): 옛 인사이트 대신 곧 만든다는 안내를 보이고, 버튼은 잠근다.
const showInsightWaiting = () => {
  $('insight-error').hidden = true;
  $('insight-basis').hidden = true;
  insightArea.setAttribute('aria-busy', 'true');
  insightArea.innerHTML = '<p class="insight-card__status">지금 조건(기간 · 방문객 유형)으로 AI 인사이트를 만들고 있습니다…</p>'
    + '<p class="insight-card__notice">처음 만드는 조건은 응답까지 10초 안팎 걸립니다. 한 번 만든 조건은 바로 보여 줍니다.</p>';
  setInsightButton('loading');
};

// 차트 데이터를 불러오지 못하면 인사이트도 만들지 않는다(근거가 같은 집계값이라 어차피 실패한다).
const showInsightSkipped = () => {
  insightArea.setAttribute('aria-busy', 'false');
  insightArea.innerHTML = '<p class="insight-card__status">데이터를 불러오지 못해 AI 인사이트를 만들지 않았습니다. 「다시 만들기」로 다시 시도할 수 있습니다.</p>';
  setInsightButton('idle');
};

let insightSeq = 0;
const loadInsight = async ({ refresh = false } = {}) => {
  const seq = ++insightSeq;
  const basis = scopeLabel();
  $('insight-error').hidden = true;
  $('insight-basis').hidden = true;
  setInsightButton('loading');
  renderInsight(insightArea, { state: 'loading' });
  try {
    if (new URLSearchParams(location.search).get('insight') === 'error') {
      throw Object.assign(new Error('미리보기: 오류 상태'), { status: 502 });
    }
    const data = USE_SAMPLE
      ? await new Promise((resolve) => setTimeout(() => resolve(buildSampleInsight(current)), 500))
      : await api.getInsight('/api/sub4/insight', refresh ? { ...requestParams(), refresh: true } : requestParams());
    if (seq !== insightSeq) return;   // 그사이 조건이 바뀌었으면 옛 조건의 결과는 버린다
    renderInsight(insightArea, { state: 'done', data });
    $('insight-basis').textContent = `기준: ${basis}`;
    $('insight-basis').hidden = !basis;
    setInsightButton('done');
  } catch (error) {
    if (seq !== insightSeq) return;
    insightArea.innerHTML = '';
    insightArea.setAttribute('aria-busy', 'false');
    $('insight-error-code').textContent = INSIGHT_ERROR_CODE[error.status] || `오류 · ${error.status ?? '알 수 없음'}`;
    $('insight-error').hidden = false;
    setInsightButton('idle');
  }
};

// 조건이 바뀌면: 만들던 인사이트와 예약은 버리고(insightSeq 증가), 보이던 인사이트는 지운 뒤 곧 만든다고 안내한다.
const resetInsight = () => {
  insightSeq += 1;
  showInsightWaiting();
};
// 차트를 그린 뒤 scheduleInsight(insightSeq) 로 부른다. 기다리는 사이 조건이 또 바뀌면 번호가 달라져 옛 예약은 실행되지 않는다
// (debounce 만으로는 새 차트를 받는 동안 옛 예약이 먼저 실행되어 AI 를 두 번 부를 수 있다).
const scheduleInsight = debounce((seq) => { if (seq === insightSeq) loadInsight(); }, INSIGHT_WAIT_MS);

/* ───────── 질문하기 (공통 컴포넌트 js/common/chat.js) ───────── */

// 그 구분에서 비율이 가장 큰 시간대 안내 (샘플 답변용)
const topUserTime = (name) => {
  const ut = current && current.userTime.find((item) => item.name === name);
  if (!ut) return '';
  const best = ut.ratios.reduce((bestIndex, ratio, i) => ((ratio || 0) > (ut.ratios[bestIndex] || 0) ? i : bestIndex), 0);
  return ut.ratios[best] ? ` 시간대는 ${TIME_ORDER[best]}(${formatRatio(ut.ratios[best])})에 가장 많이 씁니다.` : '';
};

// 샘플 응답: 지금 화면의 값으로 답한다. 맞는 질문이 없으면 연결 전이라고 알린다.
const answerSample = (question) => {
  const v = current;
  if (!v) return '데이터를 불러오는 중입니다. 잠시 후 다시 물어보세요.';
  // 이용자 구분 낱말이 들어 있으면 그 구분 이야기를 먼저 한다 (예: "내국인 관광객은 어느 연령대가 많아?")
  const word = USER_WORDS.find((item) => item.test.test(question));
  if (word && !isAllVisitors() && word.name !== state.visitorType) {
    return `지금은 방문객 유형을 ${state.visitorType}(으)로 골라 두어 ${word.name} 값은 없습니다. 방문객 유형을 '전체'나 ${word.name}(으)로 바꿔 물어보세요.`;
  }
  const user = word && v.users.find((item) => item.name === word.name);
  if (user) {
    const ua = v.userAges.find((item) => item.name === user.name);
    const top = topPart(ua.parts.filter((part) => part.name !== UNKNOWN_AGE));
    const userShare = isAllVisitors() ? user.ratio : v.kpi.visitorShare;   // 한 유형만 골랐으면 응답의 비중을 쓴다
    return `${josa(user.name, '은', '는')} ${periodLabel()} 전체 이용금액의 ${formatRatio(userShare)}(${formatAmount(user.amount)})입니다.`
      + `${top && top.ratio ? ` 그 안에서는 ${josa(top.name, '이', '가')} ${formatRatio(top.ratio)}로 가장 많습니다.` : ' 연령 정보는 거의 없습니다.'}`
      + `${topUserTime(user.name)}`;
  }
  if (/시간|언제|오전|점심|오후|저녁|밤/.test(question)) {
    return `${scopeLabel()} 시간대별 비율은 ${v.hourly.map((item) => `${item.name} ${formatRatio(item.ratio)}`).join(', ')}입니다. 가장 많이 쓰는 시간대는 ${v.kpi.topTime.timeType}입니다.`;
  }
  if (/연령|나이|세대/.test(question)) {
    if (!v.kpi.topAge) return noAgeText();
    return `${scopeLabel()} 연령대별 비율은 ${v.ages.map((item) => `${item.name} ${formatRatio(item.ratio)}`).join(', ')}입니다. 알수없음을 빼면 ${josa(v.kpi.topAge.ageRange, '이', '가')} 가장 많습니다.`;
  }
  if (/공휴일|휴일|연휴|명절/.test(question)) {
    return `${periodLabel()} 평일 공휴일 수별 소비 지수(그 해 월평균=100)는 ${v.holiday.map((g) => `${g.label} ${g.index === null ? '-' : formatNumber(g.index, 1)}(${g.months}개월)`).join(', ')}입니다. 계절 영향이 섞여 있어 참고용입니다.`;
  }
  if (/위험|주의|리스크/.test(question)) return buildSampleInsight(v).risks.join('\n') || '특별히 눈에 띄는 위험 요인이 없습니다.';
  if (/요약|정리|특징|누가/.test(question)) return buildSampleInsight(v).summary;
  return '이 질문은 AI 서버가 연결된 뒤에 답할 수 있습니다. 지금은 시간대, 연령대, 이용자 구분(도민·내국인 관광객·외국인 관광객), 공휴일, 위험 요인을 물어보세요.';
};

const chat = initChat($('chat-area'), {
  endpoint: '/api/sub4/chat',
  getContext: requestParams,
  getContextLabel: () => scopeLabel(),
  suggestions: ['소비 특징을 요약해줘', '언제 가장 많이 써?', '공휴일이 많은 달은 어때?', '주의할 위험 요인은 뭐야?'],
  placeholder: '예: 내국인 관광객은 어느 연령대가 많아? (Enter 보내기, Shift+Enter 줄바꿈)',
  sampleAnswer: USE_SAMPLE ? answerSample : null,   // API 연동 후에는 USE_SAMPLE 을 false 로
});

/* ───────── 방문객 유형을 하나 골랐을 때: 유형끼리 비교하는 패널 3개 숨김 ───────── */

const panelOf = (titleId) => $(titleId).closest('section');

const toggleComparePanels = () => {
  const single = !isAllVisitors();
  // 1행: 이용자 구분별 소비 비율(c2) 숨김 → 시간대(c1)가 전체 폭
  panelOf('c2-title').hidden = single;
  panelOf('c2-title').parentElement.classList.toggle('grid--single', single);
  // 2행: 이용자 구분별 연령대 구성(c4) 숨김 → 연령대(c3)가 전체 폭
  panelOf('c4-title').hidden = single;
  panelOf('c4-title').parentElement.classList.toggle('grid--single', single);
  // 이용자 구분별 시간대(c7)는 혼자 한 행이라 행째 숨김
  panelOf('c7-title').parentElement.hidden = single;
};

/* ───────── 패널 단위 표시·연령 안내 (방문객 유형에 맞춰) ───────── */

const renderUnits = () => {
  // 전체: '전체 이용금액 대비 %' / 한 유형: '내국인 관광객 합계 대비 %'
  ['c1-unit', 'c2-unit', 'c3-unit'].forEach((id) => { $(id).textContent = `${baseLabel()} 대비 %`; });
  // 연령대 그래프 아래 안내도 같은 기준으로 (외국인 관광객은 원래 문장이 그대로 맞다)
  $('age-note').textContent = isAllVisitors() || state.visitorType === FOREIGN_VISITORS
    ? '외국인 관광객은 연령 정보가 없어 연령 분석은 도민·내국인 관광객 기준입니다. 법인 카드 사용분은 제외했습니다.'
    : `${state.visitorType} 기준 연령대별 비율입니다. 법인 카드 사용분은 제외했습니다.`;
};

/* ───────── 그리기·이벤트 ───────── */

let current = null;
let loadSeq = 0;

const paint = (data) => {
  current = toView(data);
  toggleComparePanels();   // 숨김·전체 폭을 먼저 정하고 그린다 (Chart.js 가 바뀐 폭으로 그리게)
  renderUnits();
  renderHeadline(current.kpi);
  renderKpis(current.kpi);
  renderHourly(current);
  if (isAllVisitors()) {
    renderUsers(current);
    renderUserTime(current);
    renderUserAges(current);
  }
  renderAges(current);
  renderAgeTime(current);
  renderTrend(current);
  renderHolidayIndex(current);
  chat.reset();   // 조건이 바뀌면 근거 데이터가 달라지므로 대화를 새로 시작한다
  scheduleInsight(insightSeq);   // 인사이트는 버튼 없이 자동으로
};

const showDataError = (error) => {
  $('data-error-message').textContent = error.message || '데이터를 불러오지 못했습니다.';
  $('data-error').hidden = false;
  showInsightSkipped();
};

const render = async () => {
  const seq = ++loadSeq;
  $('data-error').hidden = true;
  resetInsight();   // 옛 조건의 인사이트가 남지 않게 바로 지우고 「만드는 중」 안내를 보인다
  try {
    const data = await fetchData(state.year, state.visitorType);
    if (seq !== loadSeq) return;   // 그사이 조건이 바뀌었으면 버린다
    paint(data);
  } catch (error) {
    if (seq === loadSeq) showDataError(error);
  }
};

// 처음에는 전체 기간을 받아 연도 목록·기준월을 만들고, 같은 응답으로 바로 그린다.
const init = async () => {
  const seq = ++loadSeq;
  $('data-error').hidden = true;
  resetInsight();
  try {
    const data = await fetchData('', ALL_VISITORS);
    if (seq !== loadSeq) return;
    allTrend = data.trend;
    renderBasis();
    fillYearSelect();
    fillVisitorSelect();
    if (state.year || !isAllVisitors()) render(); else paint(data);
  } catch (error) {
    if (seq === loadSeq) showDataError(error);
  }
};

$('year-select').addEventListener('change', (event) => { state.year = event.target.value; render(); });
$('visitor-select').addEventListener('change', (event) => { state.visitorType = event.target.value; render(); });
$('filter-form').addEventListener('submit', (event) => { event.preventDefault(); render(); });
$('data-retry').addEventListener('click', () => (allTrend.length ? render() : init()));
$('insight-refresh').addEventListener('click', () => loadInsight({ refresh: true }));   // 다시 만들기: 보관 결과 대신 새로
$('insight-retry').addEventListener('click', () => loadInsight());   // 실패는 보관하지 않으므로 그냥 다시 부르면 새로 만든다

$('data-badge').hidden = !USE_SAMPLE;
initLayout('sub4');
init();
