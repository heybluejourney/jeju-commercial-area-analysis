/**
 * sub1 상세 대시보드 (지역별 방문객 소비).
 * - 차트와 인사이트는 따로 불러온다: 인사이트가 실패(502)해도 차트는 보여야 한다.
 * - 지금은 백엔드 API가 없어 sampleData.js(data/processed/sub1 집계)로 그린다. API가 생기면 USE_SAMPLE 을 false 로 바꾼다.
 * - 화면 규칙 근거: docs/01_서비스기획_아키텍처설계서/sub1.md Q1~Q12, 5.4
 *   · 빈 셀은 0이 아니라 "자료 없음"(null, 선 끊김, `-`)            (Q7)
 *   · 이상치(outlier) 셀은 합계에 포함, 순위·지수에서는 제외          (Q6)
 *   · 이용건수 30건 미만 셀은 순위에서 제외, 표에서는 흐리게           (Q8)
 *   · 2026년은 1~9월, 전년 대비는 같은 개월 수끼리                    (Q2)
 *   · 방문 대비 소비 지수: 제주 평균 = 100, 외국인은 숙박 제외·2023년 이후 (Q4)
 */

import { initLayout } from '../common/layout.js';
import { api } from '../common/api.js';
import { initChat } from '../common/chat.js';
import { renderInsight, formatNumber, formatWon, formatPercent, debounce } from '../common/utils.js';
import { SAMPLE } from './sampleData.js';

const USE_SAMPLE = true;
const MIN_COUNT = 30;          // 순위·최고/최저에 넣는 최소 이용건수 (Q8)
const VERY_SMALL_COUNT = 10;   // 표본 매우 적음 (Q8)
const INDEX_FOREIGN_FROM = '2023';
const COVID_FROM = '202002';
const COVID_TO = '202212';
const TOP_N = 10;

const T_RESIDENT = 0;
const T_DOMESTIC = 1;
const T_FOREIGN = 2;
const LODGING = SAMPLE.industries.indexOf('숙박업');
const TYPE_KEYS = ['resident', 'domestic', 'foreign'];
const INDUSTRY_KEYS = ['retail', 'food', 'lodging', 'leisure', 'etc'];

const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const COLOR = {
  types: ['--color-visitor-resident', '--color-visitor-domestic', '--color-visitor-foreign'].map(cssVar),
  accent: cssVar('--color-accent'),
  grid: cssVar('--color-grid'),
  text: cssVar('--color-text'),
  muted: cssVar('--color-text-muted'),
  covid: cssVar('--color-covid-band'),
};

const $ = (id) => document.getElementById(id);
const insightArea = $('insight-area');
const state = {
  sigungu: '전체',
  area: '전체',
  dong: '전체',
  year: SAMPLE.years[SAMPLE.years.length - 1],
  industry: '전체',
  indexType: 0,   // 0 내국인, 1 외국인
};
const charts = {};

const esc = (text) => String(text)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const pct = (value, digits = 1) => `${(value * 100).toFixed(digits)}%`;
const won = (man) => (man === null ? '-' : formatWon(man * 10000));   // 샘플 금액은 만원 단위
const eok = (man) => (man === null ? '-' : (man / 10000).toLocaleString('ko-KR', { minimumFractionDigits: 1, maximumFractionDigits: 1 }));
const ymLabel = (ym) => `${ym.slice(0, 4)}-${ym.slice(4)}`;

const OUTLIER = new Set(SAMPLE.outliers.map((cell) => cell.join('-')));
const isOutlier = (d, t, i, m) => OUTLIER.has(`${d}-${t}-${i}-${m}`);
const ALL_DONGS = SAMPLE.dongs.map((_, d) => d);
const ALL_TYPES = [T_RESIDENT, T_DOMESTIC, T_FOREIGN];
const ALL_INDS = SAMPLE.industries.map((_, i) => i);

/* ───────── 기간·지역 범위 ───────── */

const monthsOf = (year) => SAMPLE.months.map((ym, m) => (ym.startsWith(year) ? m : -1)).filter((m) => m >= 0);
// 전년 같은 달 (2026년이 1~9월이면 2025년도 1~9월만)
const prevMonthsOf = (year) => monthsOf(year)
  .map((m) => SAMPLE.months.indexOf(`${Number(year) - 1}${SAMPLE.months[m].slice(4)}`))
  .filter((m) => m >= 0);
const yearLabel = (year = state.year) => {
  const count = monthsOf(year).length;
  return count === 12 ? `${year}년` : `${year}년 1~${count}월`;
};

const regionLevel = () => {
  if (state.dong !== '전체') return 'dong';
  if (state.area !== '전체') return 'area';
  if (state.sigungu !== '전체') return 'sigungu';
  return 'jeju';
};
const scopeLabel = () => {
  if (state.dong !== '전체') return state.dong;
  if (state.area !== '전체') return state.area;
  return state.sigungu === '전체' ? '제주 전체' : state.sigungu;
};
const industryLabel = () => (state.industry === '전체' ? '모든 업종' : state.industry);

const dongsWhere = (fn) => ALL_DONGS.filter((d) => fn(SAMPLE.dongs[d]));
const scopeDongs = () => dongsWhere((dong) => (state.sigungu === '전체' || dong.sigungu === state.sigungu)
  && (state.area === '전체' || dong.area === state.area)
  && (state.dong === '전체' || dong.name === state.dong));
// 비교 목록(표·지수)은 읍면동을 고르면 같은 권역의 읍면동을 함께 보여 주고, 고른 곳을 강조한다.
const compareDongs = () => (state.dong === '전체'
  ? scopeDongs()
  : dongsWhere((dong) => dong.area === SAMPLE.dongs.find((item) => item.name === state.dong).area));
const selectedInds = () => (state.industry === '전체' ? ALL_INDS : [SAMPLE.industries.indexOf(state.industry)]);

/* ───────── 집계 (calc_summary 와 같은 역할을 화면 샘플용으로 단순하게) ───────── */

/**
 * 셀 합계. 값이 하나도 없으면 value 는 null(자료 없음).
 * excludeOutlier: 순위·지수용으로 이상치 셀을 뺀다. skipForeignLodging: 외국인 숙박업을 뺀다.
 */
const sumCells = ({ dongs, types = ALL_TYPES, inds = selectedInds(), months, excludeOutlier = false, skipForeignLodging = false }) => {
  let value = 0;
  let has = false;
  let outlier = false;
  dongs.forEach((d) => types.forEach((t) => inds.forEach((i) => {
    if (skipForeignLodging && t === T_FOREIGN && i === LODGING) return;
    const series = SAMPLE.amount[d][t][i];
    months.forEach((m) => {
      const amount = series[m];
      if (amount === null) return;
      if (isOutlier(d, t, i, m)) {
        outlier = true;
        if (excludeOutlier) return;
      }
      value += amount;
      has = true;
    });
  })));
  return { value: has ? value : null, outlier };
};

const useCountOf = ({ dongs, types = ALL_TYPES, inds = selectedInds(), year = state.year }) => {
  const y = SAMPLE.years.indexOf(year);
  let count = 0;
  dongs.forEach((d) => types.forEach((t) => inds.forEach((i) => { count += SAMPLE.useCount[d][t][i][y]; })));
  return count;
};

const growth = (now, before) => (now === null || before === null || before === 0 ? null : (now / before - 1) * 100);

const calc = () => {
  const dongs = scopeDongs();
  const months = monthsOf(state.year);
  const prevMonths = prevMonthsOf(state.year);
  const total = sumCells({ dongs, months }).value;
  const prev = prevMonths.length ? sumCells({ dongs, months: prevMonths }).value : null;

  const byType = ALL_TYPES.map((t) => {
    const now = sumCells({ dongs, types: [t], months }).value;
    const before = prevMonths.length ? sumCells({ dongs, types: [t], months: prevMonths }).value : null;
    return { t, name: SAMPLE.types[t], value: now, growth: growth(now, before) };
  });

  // 업종 순위: 이상치 제외 (Q6)
  const byIndustry = ALL_INDS
    .map((i) => ({ name: SAMPLE.industries[i], value: sumCells({ dongs, inds: [i], months, excludeOutlier: true }).value }))
    .filter((item) => item.value !== null)
    .sort((a, b) => b.value - a.value);

  // 읍면동 순위: 이상치 제외, 이용건수 30건 미만 제외 (Q6, Q8)
  const dongRank = dongs
    .map((d) => ({
      d,
      name: SAMPLE.dongs[d].name,
      value: sumCells({ dongs: [d], months, excludeOutlier: true }).value,
      count: useCountOf({ dongs: [d] }),
    }))
    .filter((item) => item.value !== null && item.count >= MIN_COUNT)
    .sort((a, b) => b.value - a.value);

  const outlierInScope = SAMPLE.outliers.filter(([d, , i, m]) => dongs.includes(d)
    && selectedInds().includes(i) && months.includes(m));

  return { dongs, months, total, prev, growth: growth(total, prev), byType, byIndustry, dongRank, outlierInScope };
};

/* ───────── 조회 조건 UI ───────── */

const setRegion = ({ sigungu = '전체', area = '전체', dong = '전체' }) => {
  // 아래 단계를 고르면 위 단계를 맞춰 채운다 (읍면동 → 권역 → 시).
  if (dong !== '전체') {
    const info = SAMPLE.dongs.find((item) => item.name === dong);
    area = info.area;
    sigungu = info.sigungu;
  } else if (area !== '전체') {
    sigungu = area.split(' ')[0];
  }
  Object.assign(state, { sigungu, area, dong });
  syncRegionUi();
  render();
};

const syncRegionUi = () => {
  $('sigungu-group').querySelectorAll('[data-sigungu]').forEach((el) => {
    const on = el.dataset.sigungu === state.sigungu;
    el.classList.toggle('segmented__btn--active', on);
    el.setAttribute('aria-pressed', String(on));
  });

  const areas = SAMPLE.areas.filter((area) => state.sigungu === '전체' || area.startsWith(state.sigungu));
  $('area-select').innerHTML = ['전체', ...areas]
    .map((area) => `<option value="${esc(area)}">${area === '전체' ? '권역 전체' : esc(area)}</option>`).join('');
  $('area-select').value = state.area;

  const dongs = SAMPLE.dongs.filter((dong) => (state.sigungu === '전체' || dong.sigungu === state.sigungu)
    && (state.area === '전체' || dong.area === state.area));
  $('dong-select').innerHTML = ['전체', ...dongs.map((dong) => dong.name)]
    .map((name) => `<option value="${esc(name)}">${name === '전체' ? '읍면동 전체' : esc(name)}</option>`).join('');
  $('dong-select').value = state.dong;

  renderRegionPath();
};

const renderRegionPath = () => {
  const steps = [{ label: '제주 전체', region: {} }];
  if (state.sigungu !== '전체') steps.push({ label: state.sigungu, region: { sigungu: state.sigungu } });
  if (state.area !== '전체') steps.push({ label: state.area, region: { area: state.area } });
  if (state.dong !== '전체') steps.push({ label: state.dong, region: { dong: state.dong } });
  $('region-path').innerHTML = steps.map((step, index) => {
    const last = index === steps.length - 1;
    const body = last
      ? `<span class="region-path__current" aria-current="location">${esc(step.label)}</span>`
      : `<button type="button" class="region-path__link" data-path='${esc(JSON.stringify(step.region))}'>${esc(step.label)}</button>`;
    return `<span class="region-path__item">${body}</span>`;
  }).join('');
};

const fillStaticSelects = () => {
  $('year-select').innerHTML = SAMPLE.years.slice().reverse()
    .map((year) => `<option value="${year}">${yearLabel(year)}</option>`).join('');
  $('year-select').value = state.year;
  $('industry-select').innerHTML = ['전체', ...SAMPLE.industries]
    .map((name) => `<option value="${esc(name)}">${name === '전체' ? '전체 업종' : esc(name)}</option>`).join('');
};

/* ───────── 기준 표시 ───────── */

const renderBasis = () => {
  $('data-basis').innerHTML = [
    `<span class="data-basis__item">데이터 기준월 <strong>${ymLabel(SAMPLE.baseYm)}</strong></span>`,
    `<span class="data-basis__item">원본 내려받은 날 <strong>${SAMPLE.downloadedAt}</strong></span>`,
    '<span class="data-basis__item">과거 값은 제공처 정정으로 바뀔 수 있음</span>',
  ].join('');
};

/* ───────── KPI ───────── */

const setKpi = (n, value, sub, label, tone) => {
  if (label) $(`kpi${n}-label`).textContent = label;
  const el = $(`kpi${n}-value`);
  el.textContent = value;
  el.classList.remove('tone--up', 'tone--down');
  if (tone) el.classList.add(tone);
  $(`kpi${n}-sub`).textContent = sub;
};

const renderKpis = (c) => {
  setKpi(1, won(c.total), `${scopeLabel()} · ${yearLabel()} · ${industryLabel()}`, '소비금액');

  if (c.growth === null) {
    setKpi(2, '-', state.year === SAMPLE.years[0] ? '2019년 자료가 없어 비교할 수 없습니다' : '비교할 자료가 없습니다', '전년 대비');
  } else {
    const mark = c.growth > 0 ? '▲' : c.growth < 0 ? '▼' : '';
    const prevLabel = yearLabel(String(Number(state.year) - 1)).replace(/1~12월/, '');
    setKpi(2, `${mark} ${formatPercent(c.growth)}`, `${prevLabel}${monthsOf(state.year).length < 12 ? `(같은 1~${monthsOf(state.year).length}월)` : ''} ${won(c.prev)} 대비`,
      '전년 대비', c.growth > 0 ? 'tone--up' : c.growth < 0 ? 'tone--down' : '');
  }

  const tourist = (c.byType[T_DOMESTIC].value || 0) + (c.byType[T_FOREIGN].value || 0);
  if (c.total) {
    setKpi(3, pct(tourist / c.total), `내국인 ${pct((c.byType[T_DOMESTIC].value || 0) / c.total)} · 외국인 ${pct((c.byType[T_FOREIGN].value || 0) / c.total)}`, '관광객 소비 비중');
  } else {
    setKpi(3, '-', '자료 없음', '관광객 소비 비중');
  }

  if (state.industry === '전체') {
    const top = c.byIndustry[0];
    setKpi(4, top ? top.name : '-', top && c.total ? `${won(top.value)} · ${pct(top.value / c.total)}` : '자료 없음', '최다 업종');
  } else {
    const top = c.dongRank[0];
    setKpi(4, top ? top.name : '-', top ? `${won(top.value)} · ${state.industry}` : `이용건수 ${MIN_COUNT}건 이상인 곳이 없습니다`, '소비 최다 읍면동');
  }
};

/* ───────── 차트 공통 ───────── */

// 코로나 기간(2020-02~2022-12) 음영 (Q1)
const covidBand = {
  id: 'covidBand',
  beforeDatasetsDraw(chart) {
    const { ctx, chartArea, scales: { x } } = chart;
    const from = x.getPixelForValue(SAMPLE.months.indexOf(COVID_FROM));
    const to = x.getPixelForValue(SAMPLE.months.indexOf(COVID_TO));
    ctx.save();
    ctx.fillStyle = COLOR.covid;
    ctx.fillRect(from, chartArea.top, to - from, chartArea.bottom - chartArea.top);
    ctx.restore();
  },
};

const lineOptions = (unitLabel, maxTicks = 14) => ({
  maintainAspectRatio: false,
  animation: { duration: 250 },
  interaction: { mode: 'index', intersect: false },
  spanGaps: false,   // 자료 없음은 선을 끊는다 (Q7)
  plugins: {
    legend: { display: false },
    tooltip: { callbacks: { label: (ctx) => `${ctx.dataset.label}: ${formatNumber(ctx.parsed.y, 1)}${unitLabel}` } },
  },
  scales: {
    x: { grid: { display: false }, ticks: { color: COLOR.muted, maxTicksLimit: maxTicks, maxRotation: 0 } },
    y: { grid: { color: COLOR.grid }, border: { display: false }, ticks: { color: COLOR.muted, callback: (v) => formatNumber(v) } },
  },
});

const draw = (key, canvasId, config) => {
  if (charts[key]) charts[key].destroy();
  charts[key] = new Chart($(canvasId), config);
};

/* ───────── 1. 월별 소비 추이 ───────── */

const renderTrend = (c) => {
  const labels = SAMPLE.months.map(ymLabel);
  const datasets = ALL_TYPES.map((t) => {
    const points = SAMPLE.months.map((_, m) => sumCells({ dongs: c.dongs, types: [t], months: [m] }));
    const outlierAt = points.map((p) => p.outlier);
    return {
      label: SAMPLE.types[t],
      data: points.map((p) => (p.value === null ? null : p.value / 10000)),
      borderColor: COLOR.types[t],
      backgroundColor: COLOR.types[t],
      borderWidth: 2,
      tension: 0.25,
      pointRadius: outlierAt.map((on) => (on ? 5 : 0)),
      pointHoverRadius: 4,
      pointBackgroundColor: outlierAt.map((on) => (on ? COLOR.accent : COLOR.types[t])),
      pointBorderColor: outlierAt.map((on) => (on ? '#fff' : COLOR.types[t])),
      outlierAt,
    };
  });
  const options = lineOptions('억 원');
  options.plugins.tooltip.callbacks.afterLabel = (ctx) => (ctx.dataset.outlierAt[ctx.dataIndex] ? '  └ 단발성 고액 결제 의심 셀 포함' : '');
  draw('trend', 'chart-trend', { type: 'line', data: { labels, datasets }, options, plugins: [covidBand] });

  $('c1-title').textContent = `${scopeLabel()} 방문객 유형별 월별 소비 추이`;
  $('c1-caption').textContent = `${industryLabel()} · 2020-01~${ymLabel(SAMPLE.baseYm)} · 선이 끊긴 곳은 원본 미제공(자료 없음) 구간`
    + `${c.outlierInScope.length ? ` · ${yearLabel()} 이상치 의심 셀 ${c.outlierInScope.length}개` : ''}`;
};

/* ───────── 2. 방문객 유형별 업종 구성 ───────── */

const segs = (parts, keys) => {
  const total = parts.reduce((acc, value) => acc + (value || 0), 0) || 1;
  return parts.map((value, index) => (value
    ? `<span class="share-bar__seg share-bar__seg--${keys[index]}" style="width: ${((value / total) * 100).toFixed(2)}%" title="${pct(value / total)}"></span>`
    : '')).join('');
};

const renderTypeShare = (c) => {
  $('type-share').innerHTML = ALL_TYPES.map((t) => {
    const parts = ALL_INDS.map((i) => sumCells({ dongs: c.dongs, types: [t], inds: [i], months: c.months }).value);
    const total = parts.reduce((acc, value) => acc + (value || 0), 0);
    const label = parts.map((value, i) => `${SAMPLE.industries[i]} ${value ? pct(value / (total || 1)) : '-'}`).join(', ');
    return `<li class="share-list__item">
      <span class="share-list__label">${esc(SAMPLE.types[t])}</span>
      <span class="share-bar" role="img" aria-label="${esc(SAMPLE.types[t])} 업종 구성: ${esc(label)}">${total ? segs(parts, INDUSTRY_KEYS) : ''}</span>
      <span class="share-list__value">${total ? won(total) : '-'}</span>
    </li>`;
  }).join('');
  $('industry-legend').innerHTML = SAMPLE.industries.map((name, i) => `<li class="share-legend__item">
    <span class="share-legend__swatch share-bar__seg--${INDUSTRY_KEYS[i]}"></span>${esc(name)}</li>`).join('');
  $('c2-caption').textContent = `${scopeLabel()} · ${yearLabel()} · 업종 조건과 상관없이 5개 업종 모두. 외국인 숙박업에는 카지노·리조트 결제가 섞일 수 있습니다.`;
};

/* ───────── 3. 지역 비교 (권역·읍면동, 합계 + 방문객 유형 구성비) ───────── */

const regionGroups = () => {
  const level = regionLevel();
  if (level === 'jeju' || level === 'sigungu') {
    return SAMPLE.areas
      .filter((area) => level === 'jeju' || area.startsWith(state.sigungu))
      .map((area) => ({ label: area, region: { area }, dongs: dongsWhere((dong) => dong.area === area), active: false }));
  }
  return compareDongs().map((d) => ({
    label: SAMPLE.dongs[d].name,
    region: { dong: SAMPLE.dongs[d].name },
    dongs: [d],
    active: SAMPLE.dongs[d].name === state.dong,
  }));
};

const renderRegionShare = (c) => {
  const level = regionLevel();
  const groups = regionGroups().map((group) => {
    const parts = ALL_TYPES.map((t) => sumCells({ dongs: group.dongs, types: [t], months: c.months }).value);
    return { ...group, parts, total: parts.reduce((acc, value) => acc + (value || 0), 0) };
  });
  if (level === 'area' || level === 'dong') groups.sort((a, b) => b.total - a.total);

  $('region-share').innerHTML = groups.map((group) => {
    const label = ALL_TYPES.map((t) => `${SAMPLE.types[t]} ${group.parts[t] ? pct(group.parts[t] / (group.total || 1)) : '-'}`).join(', ');
    const title = group.label === '제주시 서부지역' ? ' title="추자면 포함"' : '';
    return `<li class="share-list__item${group.active ? ' share-list__item--active' : ''}">
      <button type="button" class="share-list__label data-table__dong" data-path='${esc(JSON.stringify(group.region))}'${title}>${esc(group.label)}</button>
      <span class="share-bar" role="img" aria-label="${esc(group.label)} 방문객 유형 구성: ${esc(label)}">${group.total ? segs(group.parts, TYPE_KEYS) : ''}</span>
      <span class="share-list__value">${group.total ? won(group.total) : '-'}</span>
    </li>`;
  }).join('') || '<li class="share-list__empty">표시할 지역이 없습니다.</li>';

  const where = level === 'jeju' || level === 'sigungu' ? `${scopeLabel()} 권역(제공처 구분)` : `${SAMPLE.dongs[compareDongs()[0]].area} 읍면동`;
  $('c3-title').textContent = `${where} 비교`;
  $('c3-caption').textContent = `${yearLabel()} · ${industryLabel()} · 이름을 누르면 그 지역으로 들어갑니다. 권역마다 읍면동 수(2~19개)가 달라 합계와 구성비를 함께 봅니다.`;
};

/* ───────── 4. 방문 대비 소비 지수 (제주 평균 = 100) ───────── */

const indexValue = (dongs, kind, months) => {
  const types = [kind === 0 ? T_DOMESTIC : T_FOREIGN];
  const amount = sumCells({ dongs, types, inds: ALL_INDS, months, excludeOutlier: true, skipForeignLodging: true }).value;
  let visitors = 0;
  dongs.forEach((d) => months.forEach((m) => { visitors += SAMPLE.visitors[d][kind][m] || 0; }));
  return { amount, visitors, count: useCountOf({ dongs, types, inds: ALL_INDS }) };
};

const calcIndex = (c) => {
  const kind = state.indexType;
  if (kind === 1 && state.year < INDEX_FOREIGN_FROM) return { blocked: true, list: [] };
  const avg = indexValue(ALL_DONGS, kind, c.months);
  if (!avg.amount || !avg.visitors) return { blocked: false, list: [] };
  const base = avg.amount / avg.visitors;
  const list = compareDongs()
    .map((d) => {
      const v = indexValue([d], kind, c.months);
      if (v.amount === null || !v.visitors || v.count < MIN_COUNT) return null;
      return { d, name: SAMPLE.dongs[d].name, value: (v.amount / v.visitors / base) * 100 };
    })
    .filter(Boolean)
    .sort((a, b) => b.value - a.value);
  return { blocked: false, list };
};

const renderIndex = (c) => {
  const result = calcIndex(c);
  const kindLabel = state.indexType === 0 ? '내국인 관광객' : '외국인 관광객';
  let list = result.list.slice(0, TOP_N);
  // 고른 읍면동이 상위에 없으면 끝에 붙여서 위치를 보여 준다.
  const selected = result.list.find((item) => item.name === state.dong);
  if (selected && !list.includes(selected)) list = [...list, selected];

  if (result.blocked) {
    $('index-rank').innerHTML = `<li class="share-list__empty">외국인 지수는 ${INDEX_FOREIGN_FROM}년 이후만 계산합니다(코로나 기간에는 방문객이 매우 적어 왜곡이 큽니다).</li>`;
  } else {
    const max = Math.max(120, ...list.map((item) => item.value)) * 1.08;
    $('index-rank').innerHTML = list.map((item) => {
      const rank = result.list.indexOf(item) + 1;
      return `<li class="index-rank__item">
        <span class="${item.name === state.dong ? 'share-list__item--active' : ''}"><span class="share-list__label">${rank}. ${esc(item.name)}</span></span>
        <span class="index-rank__track" role="img" aria-label="${esc(item.name)} 방문 대비 소비 지수 ${item.value.toFixed(0)}">
          <span class="index-rank__fill" style="width: ${((item.value / max) * 100).toFixed(1)}%"></span>
          <span class="index-rank__mark" style="left: ${((100 / max) * 100).toFixed(1)}%" aria-hidden="true"></span>
        </span>
        <span class="index-rank__value">${formatNumber(item.value)}</span>
      </li>`;
    }).join('') || '<li class="share-list__empty">조건에 맞는 읍면동이 없습니다.</li>';
  }
  $('c4-title').textContent = `방문 대비 소비 지수 (${kindLabel})`;
  $('c4-caption').textContent = `세로 선은 제주 평균(100)입니다. ${yearLabel()} · 모든 업종${state.indexType === 1 ? '(숙박업 제외)' : ''} 기준. `
    + `"1인당 소비"가 아니라 지역끼리 비교하는 상대 값입니다. 이상치 셀과 이용건수 ${MIN_COUNT}건 미만인 곳은 뺐습니다. 도민은 방문객 자료가 없어 계산하지 않습니다.`;
  return result;
};

/* ───────── 5. 읍면동별 소비금액 표 ───────── */

const cellHtml = (dongs, types, months) => {
  const { value, outlier } = sumCells({ dongs, types, months });
  if (value === null) return '<td class="data-table__cell data-table__cell--empty" title="원본 미제공(거래 없음 또는 비공개)">-</td>';
  const count = useCountOf({ dongs, types });
  const classes = ['data-table__cell'];
  const notes = [`${won(value)} · ${formatNumber(count)}건`];
  if (count < MIN_COUNT) {
    classes.push('data-table__cell--sparse');
    notes.push(count < VERY_SMALL_COUNT ? '표본 매우 적음' : '표본 적음');
  }
  if (outlier) {
    classes.push('data-table__cell--outlier');
    notes.push('단발성 고액 결제 의심 셀 포함');
  }
  return `<td class="${classes.join(' ')}" title="${esc(notes.join(' · '))}">${eok(value)}</td>`;
};

const renderTable = (c) => {
  const rows = compareDongs()
    .map((d) => ({ d, total: sumCells({ dongs: [d], months: c.months }).value }))
    .sort((a, b) => (b.total || 0) - (a.total || 0));
  const head = ['읍면동', ...SAMPLE.types, '합계']
    .map((name, index) => `<th class="data-table__th${index === 0 ? ' data-table__th--row' : ''}" scope="col">${esc(name)}</th>`).join('');
  const body = rows.map(({ d }) => {
    const dong = SAMPLE.dongs[d];
    const active = dong.name === state.dong ? ' data-table__row--active' : '';
    const cells = ALL_TYPES.map((t) => cellHtml([d], [t], c.months)).join('');
    return `<tr class="data-table__row${active}">
      <th class="data-table__th data-table__th--row" scope="row">
        <button type="button" class="data-table__dong" data-path='${esc(JSON.stringify({ dong: dong.name }))}'>${esc(dong.name)}</button>
      </th>${cells}${cellHtml([d], ALL_TYPES, c.months)}</tr>`;
  }).join('');
  $('dong-table').innerHTML = `<thead><tr>${head}</tr></thead><tbody>${body}</tbody>`;
  $('c5-title').textContent = `${state.dong === '전체' ? scopeLabel() : SAMPLE.dongs[compareDongs()[0]].area} 읍면동별 소비금액 (${yearLabel()}, ${industryLabel()})`;
};

/* ───────── 6. 방문객 추이 ───────── */

const renderVisitors = (c) => {
  const labels = SAMPLE.months.map(ymLabel);
  const series = [0, 1].map((kind) => SAMPLE.months.map((_, m) => {
    let total = 0;
    let has = false;
    c.dongs.forEach((d) => {
      const value = SAMPLE.visitors[d][kind][m];
      if (value === null) return;
      total += value;
      has = true;
    });
    return has ? total / 10000 : null;
  }));
  const datasets = [
    { label: '내국인 방문객', data: series[0], borderColor: COLOR.types[T_DOMESTIC], backgroundColor: COLOR.types[T_DOMESTIC] },
    { label: '외국인 방문객', data: series[1], borderColor: COLOR.types[T_FOREIGN], backgroundColor: COLOR.types[T_FOREIGN], yAxisID: 'y1' },
  ].map((set) => ({ ...set, borderWidth: 2, tension: 0.25, pointRadius: 0, pointHoverRadius: 4 }));
  // 외국인은 내국인의 수십 분의 1이라 같은 축에서는 바닥에 붙는다. 오른쪽 축을 따로 쓴다.
  const options = lineOptions('만 명', 7);
  options.scales.y.title = { display: true, text: '내국인', color: COLOR.types[T_DOMESTIC] };
  options.scales.y1 = {
    position: 'right',
    grid: { display: false },
    border: { display: false },
    ticks: { color: COLOR.muted, callback: (v) => formatNumber(v) },
    title: { display: true, text: '외국인', color: COLOR.types[T_FOREIGN] },
  };
  draw('visitors', 'chart-visitors', { type: 'line', data: { labels, datasets }, options, plugins: [covidBand] });
  $('c6-title').textContent = `${scopeLabel()} 월별 방문객 추이`;
};

/* ───────── 인사이트 ───────── */

// 샘플 인사이트: 집계값에서 문장을 조립한다. 백엔드 연결 후에는 AI 응답(summary/risks/actions)으로 대체된다.
const buildSampleInsight = (c, index) => {
  const growthText = (g) => (g === null ? '비교 불가' : `${g > 0 ? '▲' : '▼'} ${formatPercent(g)}`);
  const top = c.dongRank[0];
  const summary = `${scopeLabel()}의 ${yearLabel()} ${industryLabel()} 카드 소비는 ${won(c.total)}이며, 전년 같은 기간 대비 ${growthText(c.growth)}입니다. `
    + `방문객 유형별로는 ${c.byType.map((item) => `${item.name} ${growthText(item.growth)}`).join(', ')}입니다.`
    + `${top && state.dong === '전체' ? ` 소비가 가장 많은 읍면동은 ${top.name}(${won(top.value)})입니다.` : ''}`;
  const risks = [];
  c.byType.filter((item) => item.growth !== null && item.growth < -5)
    .forEach((item) => risks.push(`${item.name} 소비가 전년보다 ${formatPercent(item.growth)} 줄었습니다.`));
  if (c.outlierInScope.length) risks.push(`단발성 고액 결제 의심 셀 ${c.outlierInScope.length}개가 있어, 해당 월의 급증은 실제 추세가 아닐 수 있습니다.`);
  if (c.total && (c.byType[T_FOREIGN].value || 0) / c.total < 0.03) risks.push('외국인 관광객 소비 비중이 3% 미만이라 작은 변화에도 증감률이 크게 흔들립니다.');
  const actions = [];
  const hot = index.list[0];
  if (hot) actions.push(`방문 대비 소비 지수가 가장 높은 ${hot.name}(${formatNumber(hot.value)})의 업종 구성을 살펴, 다른 지역에 적용할 수 있는 점을 찾습니다.`);
  const grow = c.byType.filter((item) => item.growth !== null).sort((a, b) => b.growth - a.growth)[0];
  if (grow && grow.growth > 0) actions.push(`늘고 있는 ${grow.name} 소비에 맞춘 업종·상권 지원을 검토합니다.`);
  actions.push('점포 수(sub3)와 함께 보면 소비가 많은 곳의 경쟁 강도도 확인할 수 있습니다.');
  return { summary, risks, actions, parsed: true };
};

let insightSeq = 0;
const loadInsight = async (c, index) => {
  const seq = ++insightSeq;
  $('insight-error').hidden = true;
  renderInsight(insightArea, { state: 'loading' });
  try {
    if (new URLSearchParams(location.search).get('insight') === 'error') throw new Error('미리보기: 오류 상태');
    const data = USE_SAMPLE
      ? await new Promise((resolve) => setTimeout(() => resolve(buildSampleInsight(c, index)), 500))
      : await api.getInsight('/api/sub1/insight', requestParams());
    if (seq !== insightSeq) return;   // 더 새로운 요청이 있으면 버린다
    renderInsight(insightArea, { state: 'done', data });
  } catch (error) {
    if (seq !== insightSeq) return;
    insightArea.innerHTML = '';
    $('insight-error').hidden = false;
  }
};

const requestParams = () => ({
  sigungu: state.sigungu, area: state.area, dong: state.dong, year: state.year, industry: state.industry,
});

/* ───────── 질문하기 (공통 컴포넌트 js/common/chat.js) ───────── */

// 샘플 응답: 현재 조건의 집계값과 질문 속 읍면동 이름으로 답한다. 맞는 질문이 없으면 연결 전이라고 알린다.
const answerSample = (question) => {
  const dong = SAMPLE.dongs.find((item) => question.includes(item.name));
  if (dong) {
    const d = SAMPLE.dongs.indexOf(dong);
    const parts = ALL_TYPES.map((t) => `${SAMPLE.types[t]} ${won(sumCells({ dongs: [d], types: [t], months: current.months }).value)}`).join(', ');
    return `${dong.name}(${dong.area})의 ${yearLabel()} ${industryLabel()} 소비는 ${won(sumCells({ dongs: [d], months: current.months }).value)}입니다. 유형별로는 ${parts}입니다.`;
  }
  if (/외국인/.test(question)) {
    const item = current.byType[T_FOREIGN];
    return `${scopeLabel()} 외국인 관광객 소비는 ${yearLabel()} ${won(item.value)}, 전년 같은 기간 대비 ${item.growth === null ? '비교 불가' : formatPercent(item.growth)}입니다. 외국 발행 카드 결제 기준이라 국내 체류 외국인이 포함될 수 있습니다.`;
  }
  if (/많|최다|순위|어디/.test(question)) {
    const list = current.dongRank.slice(0, 3).map((item) => `${item.name} ${won(item.value)}`).join(', ');
    return list ? `${scopeLabel()} ${yearLabel()} ${industryLabel()} 기준 소비가 많은 읍면동은 ${list}입니다. 이상치 셀과 이용건수 ${MIN_COUNT}건 미만은 순위에서 뺐습니다.` : '조건에 맞는 읍면동이 없습니다.';
  }
  if (/위험|주의|리스크/.test(question)) {
    return buildSampleInsight(current, currentIndex).risks.join('\n') || '특별히 눈에 띄는 위험 요인이 없습니다.';
  }
  if (/추이|흐름|요약|늘|줄/.test(question)) return buildSampleInsight(current, currentIndex).summary;
  return '이 질문은 AI 서버가 연결된 뒤에 답할 수 있습니다. 지금은 소비 흐름, 소비가 많은 곳, 외국인 소비, 위험 요인, 특정 읍면동 이름을 물어보세요.';
};

const chat = initChat($('chat-area'), {
  endpoint: '/api/sub1/chat',
  getContext: requestParams,
  getContextLabel: () => `${scopeLabel()} · ${yearLabel()} · ${industryLabel()}`,
  suggestions: ['소비 흐름을 요약해줘', '소비가 가장 많은 곳은 어디야?', '외국인 관광객 소비는 어때?', '주의할 위험 요인은 뭐야?'],
  placeholder: '예: 애월읍 소비는 얼마야? (Enter 보내기, Shift+Enter 줄바꿈)',
  sampleAnswer: USE_SAMPLE ? answerSample : null,   // API 연동 후에는 USE_SAMPLE 을 false 로
});

/* ───────── 그리기·이벤트 ───────── */

let current = null;
let currentIndex = null;
const refreshInsight = debounce(() => loadInsight(current, currentIndex), 250);

const render = () => {
  current = calc();
  renderKpis(current);
  renderTrend(current);
  renderTypeShare(current);
  renderRegionShare(current);
  currentIndex = renderIndex(current);
  renderTable(current);
  renderVisitors(current);
  $('foot-source').textContent = `출처: 제주관광빅데이터플랫폼 (BC카드 개인 소비, SKT 방문객) · ${scopeLabel()} · ${yearLabel()} · ${industryLabel()}`;
  refreshInsight();
  chat.reset();   // 조건이 바뀌면 근거 데이터가 달라지므로 대화를 새로 시작한다
};

const bindEvents = () => {
  $('sigungu-group').addEventListener('click', (event) => {
    const button = event.target.closest('[data-sigungu]');
    if (button) setRegion({ sigungu: button.dataset.sigungu });
  });
  $('area-select').addEventListener('change', (event) => setRegion({ sigungu: state.sigungu, area: event.target.value }));
  $('dong-select').addEventListener('change', (event) => setRegion({ sigungu: state.sigungu, area: state.area, dong: event.target.value }));
  $('year-select').addEventListener('change', (event) => { state.year = event.target.value; render(); });
  $('industry-select').addEventListener('change', (event) => { state.industry = event.target.value; render(); });
  $('filter-form').addEventListener('submit', (event) => { event.preventDefault(); render(); });

  // 지역 단계, 지역 비교, 표의 읍면동 이름: 이벤트 위임으로 한 번에 처리한다.
  document.querySelector('main').addEventListener('click', (event) => {
    const target = event.target.closest('[data-path]');
    if (target) setRegion(JSON.parse(target.dataset.path));
  });

  $('index-group').addEventListener('click', (event) => {
    const button = event.target.closest('[data-index]');
    if (!button) return;
    state.indexType = Number(button.dataset.index);
    $('index-group').querySelectorAll('[data-index]').forEach((el) => {
      const on = el === button;
      el.classList.toggle('segmented__btn--active', on);
      el.setAttribute('aria-pressed', String(on));
    });
    currentIndex = renderIndex(current);
  });

  $('insight-refresh').addEventListener('click', () => loadInsight(current, currentIndex));
  $('insight-retry').addEventListener('click', () => loadInsight(current, currentIndex));
};

$('data-badge').hidden = !USE_SAMPLE;
initLayout('sub1');
renderBasis();
fillStaticSelects();
syncRegionUi();
bindEvents();
render();
