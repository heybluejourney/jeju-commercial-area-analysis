/**
 * sub1 상세 대시보드 (지역별 방문객 소비). 화면은 pages/sub1.html, 스타일은 css/sub1.css.
 *
 * 이 파일은 "그리기만" 한다. 집계는 하지 않는다.
 * - 데이터는 data.js 의 source 에서 받는다: 백엔드 API(/api/sub1/options, /summary, /insight) 또는
 *   백엔드가 꺼져 있을 때 같은 모양을 만드는 샘플 어댑터(sampleAdapter.js). 화면은 둘을 구분하지 않는다.
 * - 받는 값의 단위는 원·명이다. 억 원·만 명으로 바꾸는 일은 아래 "표시 변환" 함수에서만 한다.
 * - 계산 규칙(자료 없음 null, 이상치, 30건·10건, 같은 달 비교, 지수)은 백엔드 services/sub1.py 에 있다. sub1.md Q1~Q15.
 *
 * 화면 구성
 * - 소비 추이: 보기 3가지 (합계와 구성 = 쌓은 영역 / 유형별 따로 = 작은 그래프 3개 / 같은 달끼리 비교 = 1~12월 × 연도)
 * - 방문객 추이: 이중 축 대신 내국인·외국인을 위아래 두 그래프로 나눔, 외국인 비중 보기
 * - 두 차트의 가로축(월)을 맞추고 마우스를 올리면 같은 달에 점선을 함께 그린다(syncHover)
 * - 톤앤매너 차트 규칙: 선 2.5px·tension 0.3·점은 마지막 값에만, 감귤색은 「고른 연도 최고 달」 한 곳에만,
 *   이상치는 현무암 테두리 점, 코로나 기간은 빗금
 * - 차트와 인사이트는 따로 불러온다: 인사이트가 실패(502)해도 차트는 보여야 한다.
 * - 미리보기: ?trend=split|season&visitor=share 로 처음 보기를, ?insight=error 로 오류 상태를, ?data=sample|api 로 데이터 출처를 고른다.
 */

import { initLayout } from '../common/layout.js';
import { initChat } from '../common/chat.js';
import { renderInsight, formatNumber, formatWon, formatPercent, debounce } from '../common/utils.js';
import { createSource } from './data.js';
import { JEJU_MAP } from './jejuMap.js';

const ALL = '전체';
const T_DOMESTIC = 1;
const T_FOREIGN = 2;
const ALL_TYPES = [0, 1, 2];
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
  primary: cssVar('--color-primary'),
  faint: cssVar('--color-line-faint'),
  surface: cssVar('--color-surface'),
  danger: cssVar('--color-danger'),
  down: cssVar('--color-down'),
  prev: cssVar('--color-line-prev'),
  basalt: cssVar('--color-basalt'),
  hatch: cssVar('--color-covid-hatch'),
};
const FONT = getComputedStyle(document.body).fontFamily;
const alpha = (hex, a) => {
  const n = parseInt(hex.replace('#', ''), 16);
  return `rgba(${n >> 16}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
};

/* 차트 마감: 서체·툴팁을 페이지와 맞춘다 */
Chart.defaults.font.family = FONT;
Chart.defaults.font.size = 11;
Chart.defaults.color = COLOR.muted;
Object.assign(Chart.defaults.plugins.tooltip, {
  backgroundColor: COLOR.basalt,
  titleColor: '#ffffff',
  bodyColor: '#e4e7eb',
  footerColor: '#ffffff',
  padding: 10,
  cornerRadius: 8,
  boxWidth: 8,
  boxHeight: 8,
  boxPadding: 4,
  usePointStyle: true,
  titleFont: { weight: '700', size: 12 },
  footerFont: { weight: '700', size: 12 },
});

// 위에서 아래로 옅어지는 영역 채움
const fade = (color, top = 0.22) => (ctx) => {
  const { chart } = ctx;
  if (!chart.chartArea) return alpha(color, top / 2);
  const gradient = chart.ctx.createLinearGradient(0, chart.chartArea.top, 0, chart.chartArea.bottom);
  gradient.addColorStop(0, alpha(color, top));
  gradient.addColorStop(1, alpha(color, 0));
  return gradient;
};

// 톤앤매너: 점은 마지막 값에만. 이상치 셀은 현무암 테두리 점으로 따로 표시한다.
const lastPointStyle = (data, color, outlierAt = []) => {
  const last = lastIndexOf(data);
  return {
    pointRadius: data.map((_, k) => (k === last ? 4 : outlierAt[k] ? 3.5 : 0)),
    pointBackgroundColor: data.map((_, k) => (outlierAt[k] && k !== last ? '#ffffff' : color)),
    pointBorderColor: data.map((_, k) => (outlierAt[k] && k !== last ? COLOR.basalt : '#ffffff')),
    pointBorderWidth: 2,
    pointHoverRadius: 4,
    pointHoverBorderWidth: 2,
    pointHoverBorderColor: '#ffffff',
  };
};

const $ = (id) => document.getElementById(id);
const insightArea = $('insight-area');

/* ───────── 표시 변환 (단위 변환은 여기서만) ───────── */

const esc = (text) => String(text)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const sharePct = (part, total, digits = 1) => (total ? `${((part / total) * 100).toFixed(digits)}%` : '-');   // 비율 → '12.3%'
const pctText = (value, digits = 1) => (value === null ? '-' : `${formatNumber(value, digits)}%`);   // 이미 % 단위인 값
const won = (value) => (value === null ? '-' : formatWon(value));                                   // 원 → '3.9조 원'
const eok = (value) => (value === null ? '-' : (value / 1e8).toLocaleString('ko-KR', { minimumFractionDigits: 1, maximumFractionDigits: 1 }));   // 원 → '39,836.0'
const toEok = (value) => (value === null ? null : value / 1e8);   // 차트 눈금용: 원 → 억 원
const toMan = (value) => (value === null ? null : value / 1e4);   // 차트 눈금용: 명 → 만 명
const ymLabel = (ym) => `${ym.slice(0, 4)}-${ym.slice(4)}`;
const monthName = (ym) => `${Number(ym.slice(4))}월`;
const lastIndexOf = (values) => {
  let last = values.length - 1;
  while (last >= 0 && (values[last] === null || values[last] === undefined)) last -= 1;
  return last;
};
const sumPresent = (values) => (values.some((v) => v !== null) ? values.reduce((acc, v) => acc + (v || 0), 0) : null);

/* ───────── 데이터 출처 ───────── */

let source;
try {
  source = await createSource();
} catch (error) {
  // ?data=api 인데 백엔드에 연결할 수 없을 때
  initLayout('sub1');
  $('summary-error').textContent = `데이터를 불러오지 못했습니다: ${error.message}`;
  $('summary-error').hidden = false;
  throw error;
}
const O = source.options;
const MONTHS = O.months;
const YEARS = O.years;
const VISITOR_TYPES = O.visitorTypes;
const INDUSTRIES = O.industries;

const state = {
  sigungu: ALL,
  area: ALL,
  dong: ALL,
  year: YEARS[YEARS.length - 1],
  industry: ALL,
  indexType: 'domestic',
  trendView: 'stack',     // stack 합계와 구성 / split 유형별 따로 / season 같은 달끼리 비교
  seasonType: 'all',      // 같은 달 비교에서 볼 유형: all 또는 0·1·2
  visitorView: 'split',   // split 인원 나눠 보기 / share 외국인 비중
  dongView: 'map',        // map 제주 구역 지도 / table 읍면동 표
};
const charts = {};
let S = null;   // 지금 화면의 summary 응답

const requestParams = () => ({
  sigungu: state.sigungu, area: state.area, dong: state.dong, year: state.year, industry: state.industry,
});
const yearLabelOf = (year) => {
  const count = MONTHS.filter((ym) => ym.startsWith(year)).length;
  return count === 12 ? `${year}년` : `${year}년 1~${count}월`;
};

/* ───────── 조회 조건 UI ───────── */

const setRegion = ({ sigungu = ALL, area = ALL, dong = ALL }) => {
  // 아래 단계를 고르면 위 단계를 맞춰 채운다 (읍면동 → 권역 → 시). 백엔드도 같은 규칙으로 정리한다.
  if (dong !== ALL) {
    const info = O.dongs.find((item) => item.name === dong);
    area = info.area;
    sigungu = info.sigungu;
  } else if (area !== ALL) {
    [sigungu] = area.split(' ');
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

  const areas = O.areas.filter((area) => state.sigungu === ALL || area.startsWith(state.sigungu));
  $('area-select').innerHTML = [ALL, ...areas]
    .map((area) => `<option value="${esc(area)}">${area === ALL ? '권역 전체' : esc(area)}</option>`).join('');
  $('area-select').value = state.area;

  const dongs = O.dongs.filter((dong) => (state.sigungu === ALL || dong.sigungu === state.sigungu)
    && (state.area === ALL || dong.area === state.area));
  $('dong-select').innerHTML = [ALL, ...dongs.map((dong) => dong.name)]
    .map((name) => `<option value="${esc(name)}">${name === ALL ? '읍면동 전체' : esc(name)}</option>`).join('');
  $('dong-select').value = state.dong;

  renderRegionPath();
};

const renderRegionPath = () => {
  const steps = [{ label: '제주 전체', region: {} }];
  if (state.sigungu !== ALL) steps.push({ label: state.sigungu, region: { sigungu: state.sigungu } });
  if (state.area !== ALL) steps.push({ label: state.area, region: { area: state.area } });
  if (state.dong !== ALL) steps.push({ label: state.dong, region: { dong: state.dong } });
  $('region-path').innerHTML = steps.map((step, index) => {
    const last = index === steps.length - 1;
    const body = last
      ? `<span class="region-path__current" aria-current="location">${esc(step.label)}</span>`
      : `<button type="button" class="region-path__link" data-path='${esc(JSON.stringify(step.region))}'>${esc(step.label)}</button>`;
    return `<span class="region-path__item">${body}</span>`;
  }).join('');
};

const fillStaticSelects = () => {
  $('year-select').innerHTML = YEARS.slice().reverse()
    .map((year) => `<option value="${year}">${yearLabelOf(year)}</option>`).join('');
  $('year-select').value = state.year;
  $('industry-select').innerHTML = [ALL, ...INDUSTRIES]
    .map((name) => `<option value="${esc(name)}">${name === ALL ? '전체 업종' : esc(name)}</option>`).join('');
};

/* ───────── 기준 표시·각주 ───────── */

const renderBasis = () => {
  $('data-basis').innerHTML = [
    `<span class="data-basis__item">데이터 기준월 <strong>${ymLabel(O.baseYm)}</strong></span>`,
    `<span class="data-basis__item">원본 내려받은 날 <strong>${esc(O.downloadedAt)}</strong></span>`,
    '<span class="data-basis__item">과거 값은 제공처 정정으로 바뀔 수 있음</span>',
  ].join('');

  const badge = $('data-badge');
  badge.hidden = source.kind === 'api';
  if (source.kind === 'sample') {
    badge.textContent = source.fallback ? '예시 데이터 · 백엔드 연결 안 됨' : '예시 데이터';
    badge.title = source.fallback
      ? `${source.fallback} 백엔드를 켜고 새로 고치면 실제 API 로 바뀝니다.`
      : '주소에 ?data=sample 이 있어 예시 데이터(data/processed/sub1 집계)로 그렸습니다.';
  }

  const lastYear = YEARS[YEARS.length - 1];
  const lastCount = MONTHS.filter((ym) => ym.startsWith(lastYear)).length;
  $('foot-partial').textContent = lastCount === 12
    ? '전년 대비는 같은 달끼리 비교합니다.'
    : `${lastYear}년은 1~${lastCount}월 자료이며, 전년 대비는 같은 개월 수(1~${lastCount}월)끼리 비교합니다.`;
  $('foot-outliers').textContent = formatNumber(O.outlierCells);
};

/* ───────── KPI ───────── */

const toneOf = (g) => (g === null ? '' : g > 0 ? 'tone--up' : g < 0 ? 'tone--down' : '');
const arrow = (g) => (g > 0 ? '▲' : g < 0 ? '▼' : '');

const setKpi = (n, value, sub, label, tone) => {
  if (label) $(`kpi${n}-label`).textContent = label;
  const el = $(`kpi${n}-value`);
  el.textContent = value;
  el.classList.remove('tone--up', 'tone--down');
  if (tone) el.classList.add(tone);
  $(`kpi${n}-sub`).textContent = sub;
};

const renderKpis = () => {
  const { scope, kpi } = S;
  setKpi(1, won(kpi.total), `${scope.label} · ${scope.yearLabel} · ${scope.industryLabel}`, '소비금액');

  if (kpi.growth === null) {
    const why = scope.prevYearLabel === null
      ? `${Number(scope.year) - 1}년 자료가 없어 비교할 수 없습니다`
      : `비교할 자료가 없거나 이용건수가 ${O.verySmallCount}건 미만입니다`;
    setKpi(2, '-', why, '전년 대비');
  } else {
    setKpi(2, `${arrow(kpi.growth)} ${formatPercent(kpi.growth)}`, `${scope.prevYearLabel} ${won(kpi.prev)} 대비`, '전년 대비', toneOf(kpi.growth));
  }

  if (kpi.total) {
    const [, domestic, foreign] = kpi.byType.map((item) => item.amount || 0);
    setKpi(3, pctText(kpi.touristShare), `내국인 ${sharePct(domestic, kpi.total)} · 외국인 ${sharePct(foreign, kpi.total)}`, '관광객 소비 비중');
  } else {
    setKpi(3, '-', '자료 없음', '관광객 소비 비중');
  }

  const noRank = `이용건수 ${O.minCount}건 이상인 곳이 없습니다`;
  if (scope.industry === ALL) {
    const top = kpi.topIndustry;
    setKpi(4, top ? top.name : '-', top ? `${won(top.amount)} · ${pctText(top.share)}` : '자료 없음', '최다 업종');
  } else if (scope.dong === ALL) {
    const top = kpi.topDong;
    setKpi(4, top ? top.name : '-', top ? `${won(top.amount)} · ${scope.industry}` : noRank, '소비 최다 읍면동');
  } else {
    // 읍면동을 고르면 같은 권역 안에서 몇 위인지 보여 준다 (자기 자신이 1위로만 보이는 문제 방지)
    const top = kpi.topDong;
    setKpi(4, top ? `${top.rank}위 / ${top.rankOf}곳` : '-',
      top ? `${scope.compareArea} · ${scope.industry} ${won(top.amount)}` : `이용건수 ${O.minCount}건 미만이라 순위에서 뺐습니다`,
      '권역 내 순위');
  }
};

/* ───────── 차트 공통 ───────── */

const covidRange = (x) => [x.getPixelForValue(MONTHS.indexOf(O.covidFrom)), x.getPixelForValue(MONTHS.indexOf(O.covidTo))];

// 코로나 기간 음영 (Q1). options.plugins.covidBand.label 이 true 면 음영 위에 이름을 쓴다.
const covidBand = {
  id: 'covidBand',
  beforeDatasetsDraw(chart) {
    const { ctx, chartArea, scales: { x } } = chart;
    const [from, to] = covidRange(x);
    if (!Number.isFinite(from) || !Number.isFinite(to)) return;
    const height = chartArea.bottom - chartArea.top;
    ctx.save();
    ctx.fillStyle = COLOR.covid;
    ctx.fillRect(from, chartArea.top, to - from, height);
    // 옅은 빗금 (회색 덩어리보다 데이터가 덜 가려진다)
    ctx.beginPath();
    ctx.rect(from, chartArea.top, to - from, height);
    ctx.clip();
    ctx.strokeStyle = COLOR.hatch;
    ctx.lineWidth = 1;
    for (let sx = from - height; sx < to; sx += 7) {
      ctx.moveTo(sx, chartArea.bottom);
      ctx.lineTo(sx + height, chartArea.top);
    }
    ctx.stroke();
    ctx.restore();
  },
  // 이름표는 선 위에 그린다
  afterDatasetsDraw(chart, args, opts) {
    if (!opts || !opts.label) return;
    const { ctx, chartArea, scales: { x } } = chart;
    const [from, to] = covidRange(x);
    if (!Number.isFinite(from) || !Number.isFinite(to)) return;
    ctx.save();
    ctx.font = `600 11px ${FONT}`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    const text = '코로나 기간';
    const width = ctx.measureText(text).width + 16;
    const cx = (from + to) / 2;
    ctx.fillStyle = '#ffffff';
    ctx.strokeStyle = COLOR.grid;
    ctx.beginPath();
    ctx.roundRect(cx - width / 2, chartArea.top + 4, width, 20, 10);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = COLOR.muted;
    ctx.fillText(text, cx, chartArea.top + 14);
    ctx.restore();
  },
};

/*
 * 고른 연도의 최고 달: 감귤색 점 하나 (톤앤매너: 감귤은 한 화면에 강조 1곳)
 * options.plugins.peakMarker = { index(달 위치), value(그 달 쌓은 높이, 억 원), text }
 * 맨 위 데이터셋의 점 위치를 빌리지 않고 값으로 직접 좌표를 구한다(맨 위 유형이 그 달 자료가 없어도 제자리에 찍힌다).
 */
const peakMarker = {
  id: 'peakMarker',
  afterDatasetsDraw(chart, args, opts) {
    if (!opts || opts.index === null || opts.index === undefined || !Number.isFinite(opts.value)) return;
    const { ctx, scales: { x, y } } = chart;
    const px = x.getPixelForValue(opts.index);
    const py = y.getPixelForValue(opts.value);
    if (!Number.isFinite(px) || !Number.isFinite(py)) return;
    ctx.save();
    ctx.beginPath();
    ctx.arc(px, py, 9, 0, Math.PI * 2);
    ctx.fillStyle = alpha(COLOR.accent, 0.18);
    ctx.fill();
    ctx.beginPath();
    ctx.arc(px, py, 5, 0, Math.PI * 2);
    ctx.fillStyle = COLOR.accent;
    ctx.strokeStyle = '#ffffff';
    ctx.lineWidth = 2;
    ctx.fill();
    ctx.stroke();
    ctx.font = `700 11px ${FONT}`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'bottom';
    ctx.fillStyle = cssVar('--color-accent-text');
    ctx.fillText(opts.text, px, py - 13);
    ctx.restore();
  },
};

/*
 * 선·영역 끝에 이름(또는 마지막 값)을 직접 쓴다. 범례를 오가지 않아도 어떤 선인지 알 수 있다.
 * options.plugins.endLabels = { show, stacked(쌓은 영역이면 띠 가운데), only(이 role 만), format(set, index), noDot }
 */
const endLabels = {
  id: 'endLabels',
  afterDatasetsDraw(chart, args, opts) {
    if (!opts || !opts.show) return;
    const { ctx, chartArea } = chart;
    const items = [];
    chart.data.datasets.forEach((set, i) => {
      if (opts.only && !opts.only.includes(set.role)) return;
      const last = lastIndexOf(set.data);
      if (last < 0) return;
      const point = chart.getDatasetMeta(i).data[last];
      if (!point || !Number.isFinite(point.x) || !Number.isFinite(point.y)) return;
      let { y } = point;
      if (opts.stacked) {
        const below = i > 0 ? chart.getDatasetMeta(i - 1).data[last]?.y : chartArea.bottom;
        y = (point.y + (Number.isFinite(below) ? below : chartArea.bottom)) / 2;
      }
      items.push({ x: point.x + 8, y, text: opts.format ? opts.format(set, last) : set.label, color: set.labelColor || set.borderColor });
    });
    // 이름이 겹치지 않게 최소 16px 간격을 둔다
    items.sort((a, b) => a.y - b.y);
    for (let k = 1; k < items.length; k += 1) {
      if (items[k].y - items[k - 1].y < 16) items[k].y = items[k - 1].y + 16;
    }
    ctx.save();
    ctx.font = `600 12px ${FONT}`;
    ctx.textBaseline = 'middle';
    items.forEach((item) => {
      if (!opts.noDot) {   // 선 끝에 이미 점이 있으면(noDot) 이름표 점은 생략한다
        ctx.fillStyle = item.color;
        ctx.beginPath();
        ctx.arc(item.x + 4, item.y, 4, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.fillStyle = COLOR.basalt;   // 글자는 계열 색이 아니라 현무암색
      ctx.fillText(item.text, item.x + 12, item.y);
    });
    ctx.restore();
  },
};

/*
 * 같은 달 맞춰 보기: 월별 소비(합계와 구성)와 방문객 그래프의 가로축은 같은 월 목록이다.
 * 한 그래프에 마우스를 올리면 sync 에 등록된 모든 그래프의 같은 달에 점선을 그린다.
 */
const sync = { index: null, charts: new Set() };
const setSyncIndex = (index) => {
  if (sync.index === index) return;
  sync.index = index;
  sync.charts.forEach((chart) => chart.draw());
};
const syncHover = {
  id: 'syncHover',
  afterEvent(chart, { event }) {
    if (event.type === 'mouseout') { setSyncIndex(null); return; }
    if (event.type !== 'mousemove') return;
    const { left, right } = chart.chartArea;
    if (event.x < left || event.x > right) { setSyncIndex(null); return; }
    setSyncIndex(Math.round(chart.scales.x.getValueForPixel(event.x)));
  },
  afterDatasetsDraw(chart) {
    if (sync.index === null) return;
    const { ctx, chartArea, scales: { x } } = chart;
    const px = x.getPixelForValue(sync.index);
    ctx.save();
    ctx.strokeStyle = COLOR.basalt;
    ctx.globalAlpha = 0.35;
    ctx.lineWidth = 1;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(px, chartArea.top);
    ctx.lineTo(px, chartArea.bottom);
    ctx.stroke();
    ctx.restore();
  },
};

// 위아래 그래프의 세로축 폭과 오른쪽 여백을 똑같이 둬서 같은 달이 같은 세로선에 오게 한다.
const Y_AXIS_WIDTH = 64;
const END_LABEL_SPACE = 112;
const fixedAxis = (axis) => { axis.width = Y_AXIS_WIDTH; };

// 세로축 눈금: 작은 값(예: 추자면 외국인 0.05만 명)도 0 으로 뭉개지지 않게 자릿수를 늘린다
const tickLabel = (v) => {
  const abs = Math.abs(v);
  return formatNumber(v, abs === 0 || abs >= 10 ? 0 : abs >= 1 ? 1 : 2);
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
    x: { grid: { display: false }, border: { color: cssVar('--color-border') }, ticks: { color: COLOR.muted, maxTicksLimit: maxTicks, maxRotation: 0, padding: 6 } },
    y: { grid: { color: COLOR.grid, drawTicks: false }, border: { display: false }, ticks: { color: COLOR.muted, padding: 8, callback: tickLabel } },
  },
  // 톤앤매너 차트 규칙: 선 2.5px, tension 0.3
  elements: {
    line: { borderWidth: 2.5, tension: 0.3, borderCapStyle: 'round', borderJoinStyle: 'round' },
  },
});

const draw = (key, canvasId, config, synced = false) => {
  dropChart(key);
  charts[key] = new Chart($(canvasId), config);
  if (synced) sync.charts.add(charts[key]);
};
const dropChart = (key) => {
  if (!charts[key]) return;
  sync.charts.delete(charts[key]);
  charts[key].destroy();
  delete charts[key];
};

// 보기 전환 버튼 상태
const pressOnly = (group, attr, value) => {
  group.querySelectorAll(`[${attr}]`).forEach((el) => {
    const on = el.getAttribute(attr) === String(value);
    el.classList.toggle('segmented__btn--active', on);
    el.setAttribute('aria-pressed', String(on));
  });
};

const takeawayHtml = ({ label, value, sub, tone = '' }) => `<div class="takeaway">
  <p class="takeaway__label">${esc(label)}</p>
  <p class="takeaway__value">${esc(value)}</p>
  <p class="takeaway__sub ${tone}">${esc(sub)}</p>
</div>`;
const changeText = (g, unit = '') => (g === null ? '비교할 전년 같은 달 자료 없음' : `전년 같은 달보다 ${arrow(g)} ${formatPercent(g)}${unit}`);
const yearAxisTicks = (v) => (MONTHS[v].endsWith('01') ? MONTHS[v].slice(0, 4) : null);

/* ───────── 1. 월별 소비 추이 (보기 3가지) ───────── */

const TREND_HOWTO = {
  stack: '색 띠의 두께가 방문객 유형별 소비이고, 맨 위 가장자리가 세 유형을 합친 전체 소비입니다. 옅은 빗금은 코로나 기간, 감귤색 점은 고른 연도에서 가장 많이 쓴 달입니다. 마우스를 올리면 아래 방문객 그래프의 같은 달에도 점선이 표시됩니다.',
  split: '세 유형을 따로 그려 그래프마다 눈금이 다릅니다. 크기 비교가 아니라 각 유형이 언제 오르내렸는지를 보는 보기입니다. 금액이 작은 외국인 관광객도 흐름이 보입니다.',
  season: '',   // 고른 연도에 따라 renderTrendSeason 에서 채운다
};

/*
 * 쌓은 영역에서 아래쪽 띠가 비고 그 위 띠에 값이 있으면, 위 띠가 기댈 바닥이 없어 채움과 높이가 어긋난다.
 * 그런 달만 세 띠를 모두 비워(선 끊김) 잘못된 모양을 그리지 않는다. 값은 「유형별 따로」 보기에서 볼 수 있다. (Q7)
 * 맨 위 띠(외국인)만 빈 달은 그대로 그린다: 아래 두 띠의 합이 곧 "있는 값끼리 더한 합계"(KPI 와 같은 규칙)다.
 */
const stackGapMonths = () => MONTHS.map((_, m) => {
  const values = S.trend.map((series) => series.amounts[m]);
  return values.some((v, t) => v === null && values.slice(t + 1).some((above) => above !== null));
});

const renderTrendStack = () => {
  const labels = MONTHS.map(ymLabel);
  const gaps = stackGapMonths();
  const datasets = S.trend.map((series, t) => {
    const outlierAt = series.outliers;
    return {
      label: series.visitorType,
      data: series.amounts.map((v, m) => (gaps[m] ? null : toEok(v))),
      fill: t === 0 ? 'origin' : '-1',
      backgroundColor: alpha(COLOR.types[t], 0.78),
      borderColor: COLOR.surface,     // 띠 사이 흰 경계선
      borderWidth: 1.5,
      labelColor: COLOR.types[t],
      // 이상치 셀은 현무암 테두리 점 (감귤색은 최고 달 한 곳에만)
      pointRadius: outlierAt.map((on) => (on ? 3.5 : 0)),
      pointHoverRadius: 3,
      pointBackgroundColor: outlierAt.map((on) => (on ? '#ffffff' : COLOR.types[t])),
      pointBorderColor: outlierAt.map((on) => (on ? COLOR.basalt : COLOR.surface)),
      pointBorderWidth: 2,
      outlierAt,
    };
  });
  const options = lineOptions('억 원');
  options.layout = { padding: { right: END_LABEL_SPACE } };
  options.scales.y.stacked = true;
  options.scales.y.beginAtZero = true;
  options.scales.y.afterFit = fixedAxis;
  options.plugins.covidBand = { label: true };
  options.plugins.endLabels = { show: true, stacked: true };
  const { peak } = S.takeaways;
  const peakIndex = peak ? MONTHS.indexOf(peak.yearMonth) : -1;
  const peakTop = peakIndex >= 0 ? sumPresent(datasets.map((set) => set.data[peakIndex])) : null;
  options.plugins.peakMarker = {
    index: peakIndex >= 0 ? peakIndex : null,
    value: peakTop,
    text: peak ? `최고 ${monthName(peak.yearMonth)}` : '',
  };
  options.plugins.tooltip.itemSort = (a, b) => b.datasetIndex - a.datasetIndex;   // 그래프와 같은 순서(위 → 아래)
  options.plugins.tooltip.callbacks.afterLabel = (ctx) => (ctx.dataset.outlierAt[ctx.dataIndex] ? '  └ 단발성 고액 결제 의심 셀 포함' : '');
  options.plugins.tooltip.callbacks.footer = (items) => `전체: ${formatNumber(items.reduce((acc, item) => acc + (item.parsed.y || 0), 0), 1)}억 원`;
  draw('trend', 'chart-trend', { type: 'line', data: { labels, datasets }, options, plugins: [covidBand, endLabels, peakMarker, syncHover] }, true);
};

const renderTrendSplit = () => {
  const labels = MONTHS.map(ymLabel);
  S.trend.forEach((series, t) => {
    const data = series.amounts.map(toEok);
    const options = lineOptions('억 원');
    options.scales.x.ticks = { color: COLOR.muted, autoSkip: false, maxRotation: 0, padding: 6, callback: yearAxisTicks };
    options.scales.y.ticks.maxTicksLimit = 5;
    options.scales.y.beginAtZero = true;
    draw(`split${t}`, `chart-split-${t}`, {
      type: 'line',
      data: {
        labels,
        datasets: [{
          label: series.visitorType,
          data,
          borderColor: COLOR.types[t],
          backgroundColor: fade(COLOR.types[t]),
          fill: 'origin',
          ...lastPointStyle(data, COLOR.types[t], series.outliers),
          outlierAt: series.outliers,
        }],
      },
      options,
      plugins: [covidBand],
    });

    const { latest } = series;
    $(`split-${t}-value`).textContent = latest ? `${eok(latest.amount)}억 원` : '자료 없음';
    $(`split-${t}-sub`).innerHTML = latest
      ? `${ymLabel(latest.yearMonth)} · <span class="${toneOf(latest.growth)}">${esc(changeText(latest.growth))}</span>`
      : '';
  });
};

const renderTrendSeason = () => {
  const types = state.seasonType === 'all' ? ALL_TYPES : [Number(state.seasonType)];
  const typeName = state.seasonType === 'all' ? '세 유형 합계' : VISITOR_TYPES[types[0]];
  const color = state.seasonType === 'all' ? COLOR.primary : COLOR.types[types[0]];
  const sel = S.scope.year;
  const prev = String(Number(sel) - 1);
  const hasPrev = YEARS.includes(prev);
  const labels = Array.from({ length: 12 }, (_, k) => `${k + 1}월`);

  const datasets = YEARS.map((year) => {
    const data = labels.map((_, k) => {
      const m = MONTHS.indexOf(`${year}${String(k + 1).padStart(2, '0')}`);
      return m < 0 ? null : toEok(sumPresent(types.map((t) => S.trend[t].amounts[m])));
    });
    const role = year === sel ? 'sel' : year === prev ? 'prev' : 'other';
    return {
      label: `${year}년`,
      data,
      role,
      // 고른 해 = 유형 색, 전년 = 현무암 회색 점선, 그 밖의 해 = 옅은 회색
      borderColor: role === 'sel' ? color : role === 'prev' ? COLOR.prev : COLOR.faint,
      backgroundColor: role === 'sel' ? fade(color, 0.14) : 'transparent',
      fill: role === 'sel' ? 'origin' : false,
      labelColor: role === 'sel' ? color : role === 'prev' ? COLOR.prev : COLOR.faint,
      borderWidth: role === 'sel' ? 2.5 : role === 'prev' ? 1.75 : 1.5,
      borderDash: role === 'prev' ? [5, 4] : [],
      ...(role === 'sel' ? lastPointStyle(data, color) : { pointRadius: 0, pointHoverRadius: role === 'other' ? 0 : 3 }),
      order: role === 'sel' ? 0 : role === 'prev' ? 1 : 2,   // 고른 해를 맨 위에 그린다
    };
  });
  const options = lineOptions('억 원', 12);
  options.layout = { padding: { right: 64 } };
  options.scales.y.beginAtZero = true;
  options.plugins.endLabels = { show: true, only: ['sel', 'prev'], noDot: true };
  options.plugins.tooltip.filter = (item) => item.dataset.role !== 'other';
  options.plugins.tooltip.itemSort = (a, b) => a.dataset.order - b.dataset.order;
  draw('season', 'chart-season', { type: 'line', data: { labels, datasets }, options, plugins: [endLabels] });

  const key = $('season-key');
  key.style.setProperty('--line-color', color);
  key.innerHTML = [
    `<span class="line-key__item"><span class="line-key__line"></span>${esc(S.scope.yearLabel)}</span>`,
    hasPrev ? `<span class="line-key__item"><span class="line-key__line line-key__line--prev"></span>${esc(prev)}년</span>` : '',
    '<span class="line-key__item"><span class="line-key__line line-key__line--other"></span>그 밖의 해</span>',
  ].join('');
  TREND_HOWTO.season = `가로축이 1~12월이라 해마다 같은 달끼리 겹쳐 봅니다. 굵은 선(${sel}년)이 점선(${hasPrev ? `${prev}년` : '전년 없음'})보다 위에 있으면 작년 같은 달보다 많이 쓴 것입니다. `
    + `지금은 ${typeName}을 보고 있습니다. 연도는 위 조회 조건에서 바꿉니다.`;
};

const renderTrendTakeaways = () => {
  const { latest, peak, low } = S.takeaways;
  const { yearLabel } = S.scope;
  $('trend-takeaways').innerHTML = [
    { label: `최근 달 (${ymLabel(latest.yearMonth)}) 전체 소비`, value: latest.amount === null ? '자료 없음' : `${eok(latest.amount)}억 원`, sub: changeText(latest.growth), tone: toneOf(latest.growth) },
    { label: `${yearLabel} 가장 많이 쓴 달`, value: peak ? `${monthName(peak.yearMonth)} · ${eok(peak.amount)}억 원` : '-', sub: `단발성 고액 결제 의심 셀·이용건수 ${O.minCount}건 미만은 빼고 비교` },
    { label: `${yearLabel} 가장 적게 쓴 달`, value: low ? `${monthName(low.yearMonth)} · ${eok(low.amount)}억 원` : '-', sub: peak && low && low.amount ? `가장 많은 달의 ${sharePct(low.amount, peak.amount, 0)} 수준` : '' },
  ].map(takeawayHtml).join('');
};

// 캡션: 자료가 없는 달이 있으면 유형별로 몇 개월인지 알린다 (선이 왜 끊겼는지 바로 알 수 있게)
const trendCaption = () => {
  const missing = S.trend
    .map((series) => [series.visitorType, series.amounts.filter((v) => v === null).length])
    .filter(([, count]) => count > 0)
    .map(([name, count]) => `${name} ${count}개월`);
  const gapCount = stackGapMonths().filter(Boolean).length;
  const parts = [`${S.scope.industryLabel} · ${ymLabel(MONTHS[0])}~${ymLabel(O.baseYm)}`];
  parts.push(missing.length ? `자료 없음(원본 미제공, 선 끊김): ${missing.join(', ')}` : '선이 끊긴 곳은 원본 미제공(자료 없음) 구간');
  if (state.trendView === 'stack' && gapCount) parts.push(`아래쪽 유형이 빈 ${gapCount}개월은 쌓을 수 없어 비움(「유형별 따로」에서 확인)`);
  if (S.outlierInScope) parts.push(`${S.scope.yearLabel} 이상치 의심 셀 ${S.outlierInScope}개`);
  return parts.join(' · ');
};

const renderTrend = () => {
  ['stack', 'split', 'season'].forEach((view) => { $(`trend-view-${view}`).hidden = view !== state.trendView; });
  // 보이지 않는 보기의 그래프는 지운다 (숨긴 캔버스는 크기가 0이라 다시 보일 때 새로 그린다)
  if (state.trendView !== 'stack') dropChart('trend');
  if (state.trendView !== 'split') ALL_TYPES.forEach((t) => dropChart(`split${t}`));
  if (state.trendView !== 'season') dropChart('season');

  if (state.trendView === 'stack') renderTrendStack();
  if (state.trendView === 'split') renderTrendSplit();
  if (state.trendView === 'season') renderTrendSeason();
  renderTrendTakeaways();

  $('trend-howto').textContent = TREND_HOWTO[state.trendView];
  $('c1-title').textContent = `${S.scope.label} 방문객 유형별 월별 소비 추이`;
  $('c1-caption').textContent = trendCaption();
};

/* ───────── 2. 방문객 유형별 업종 구성 ───────── */

const segs = (parts, keys) => {
  const total = parts.reduce((acc, value) => acc + (value || 0), 0) || 1;
  return parts.map((value, index) => (value
    ? `<span class="share-bar__seg share-bar__seg--${keys[index]}" style="width: ${((value / total) * 100).toFixed(2)}%" title="${sharePct(value, total)}"></span>`
    : '')).join('');
};

const renderTypeShare = () => {
  $('type-share').innerHTML = S.typeShare.map((row) => {
    const label = row.parts.map((value, i) => `${INDUSTRIES[i]} ${value ? sharePct(value, row.total) : '-'}`).join(', ');
    return `<li class="share-list__item">
      <span class="share-list__label">${esc(row.label)}</span>
      <span class="share-bar" role="img" aria-label="${esc(row.label)} 업종 구성: ${esc(label)}">${row.total ? segs(row.parts, INDUSTRY_KEYS) : ''}</span>
      <span class="share-list__value">${row.total ? won(row.total) : '-'}</span>
    </li>`;
  }).join('');
  $('industry-legend').innerHTML = INDUSTRIES.map((name, i) => `<li class="share-legend__item">
    <span class="share-legend__swatch share-bar__seg--${INDUSTRY_KEYS[i]}"></span>${esc(name)}</li>`).join('');
  $('c2-caption').textContent = `${S.scope.label} · ${S.scope.yearLabel} · 업종 조건과 상관없이 5개 업종 모두. 외국인 숙박업에는 카지노·리조트 결제가 섞일 수 있습니다.`;
};

/* ───────── 3. 지역 비교 (권역·읍면동, 합계 + 방문객 유형 구성비) ───────── */

const renderRegionShare = () => {
  const { title, rows } = S.regionShare;
  $('region-share').innerHTML = rows.map((row) => {
    const label = row.parts.map((value, t) => `${VISITOR_TYPES[t]} ${value ? sharePct(value, row.total) : '-'}`).join(', ');
    const hint = row.label === '제주시 서부지역' ? ' title="추자면 포함"' : '';
    return `<li class="share-list__item${row.active ? ' share-list__item--active' : ''}">
      <button type="button" class="share-list__label data-table__dong" data-path='${esc(JSON.stringify(row.path))}'${hint}>${esc(row.label)}</button>
      <span class="share-bar" role="img" aria-label="${esc(row.label)} 방문객 유형 구성: ${esc(label)}">${row.total ? segs(row.parts, TYPE_KEYS) : ''}</span>
      <span class="share-list__value">${row.total ? won(row.total) : '-'}</span>
    </li>`;
  }).join('') || '<li class="share-list__empty">표시할 지역이 없습니다.</li>';

  $('c3-title').textContent = `${title} 비교`;
  $('c3-caption').textContent = `${S.scope.yearLabel} · ${S.scope.industryLabel} · 이름을 누르면 그 지역으로 들어갑니다. 권역마다 읍면동 수(2~19개)가 달라 합계와 구성비를 함께 봅니다.`;
};

/* ───────── 4. 방문 대비 소비 지수 (제주 평균 = 100) ───────── */

const renderIndex = () => {
  const result = S.index[state.indexType];
  const foreign = state.indexType === 'foreign';
  const kindLabel = foreign ? '외국인 관광객' : '내국인 관광객';

  if (result.blocked) {
    $('index-rank').innerHTML = `<li class="share-list__empty">외국인 지수는 ${O.indexForeignFrom}년 이후만 계산합니다(코로나 기간에는 방문객이 매우 적어 왜곡이 큽니다).</li>`;
  } else {
    const max = Math.max(120, ...result.items.map((item) => item.value)) * 1.08;
    $('index-rank').innerHTML = result.items.map((item) => `<li class="index-rank__item">
        <span class="${item.name === state.dong ? 'share-list__item--active' : ''}"><span class="share-list__label">${item.rank}. ${esc(item.name)}</span></span>
        <span class="index-rank__track" role="img" aria-label="${esc(item.name)} 방문 대비 소비 지수 ${item.value.toFixed(0)}">
          <span class="index-rank__fill" style="width: ${((item.value / max) * 100).toFixed(1)}%"></span>
          <span class="index-rank__mark" style="left: ${((100 / max) * 100).toFixed(1)}%" aria-hidden="true"></span>
        </span>
        <span class="index-rank__value">${formatNumber(item.value)}</span>
      </li>`).join('') || '<li class="share-list__empty">조건에 맞는 읍면동이 없습니다.</li>';
  }
  $('c4-title').textContent = `방문 대비 소비 지수 (${kindLabel})`;
  $('c4-caption').textContent = `세로 선은 제주 평균(100)입니다. ${S.scope.yearLabel} · 모든 업종${foreign ? '(숙박업 제외)' : ''} 기준, 소비 자료가 있는 달의 방문객끼리 비교. `
    + `"1인당 소비"가 아니라 지역끼리 비교하는 상대 값입니다. 이상치 셀과 이용건수 ${O.minCount}건 미만인 곳은 뺐습니다(${result.count}곳 계산). 도민은 방문객 자료가 없어 계산하지 않습니다.`;
};

/* ───────── 5. 읍면동별 소비금액 표 ───────── */

const cellHtml = (cell) => {
  if (cell.amount === null) return '<td class="data-table__cell data-table__cell--empty" title="원본 미제공(거래 없음 또는 비공개)">-</td>';
  const classes = ['data-table__cell'];
  const notes = [`${won(cell.amount)} · ${formatNumber(cell.useCount)}건`];
  if (cell.sample !== 'ok') {
    classes.push('data-table__cell--sparse');
    notes.push(cell.sample === 'very_small' ? '표본 매우 적음' : '표본 적음');
  }
  if (cell.outlier) {
    classes.push('data-table__cell--outlier');
    notes.push('단발성 고액 결제 의심 셀 포함');
  }
  return `<td class="${classes.join(' ')}" title="${esc(notes.join(' · '))}">${eok(cell.amount)}</td>`;
};

const renderTable = () => {
  const head = ['읍면동', ...VISITOR_TYPES, '합계']
    .map((name, index) => `<th class="data-table__th${index === 0 ? ' data-table__th--row' : ''}" scope="col">${esc(name)}</th>`).join('');
  const body = S.table.map((row) => `<tr class="data-table__row${row.active ? ' data-table__row--active' : ''}">
      <th class="data-table__th data-table__th--row" scope="row">
        <button type="button" class="data-table__dong" data-path='${esc(JSON.stringify({ dong: row.dong }))}'>${esc(row.dong)}</button>
      </th>${row.cells.map(cellHtml).join('')}</tr>`).join('');
  $('dong-table').innerHTML = `<thead><tr>${head}</tr></thead><tbody>${body}</tbody>`;
};

/* ───────── 5-1. 제주 구역 지도 (해안·중산간·부속 섬, Q16) ───────── */

const ZONE_KIND = { coast: '해안', mountain: '중산간', island: '부속 섬' };
const MAP_LIGHT = [200, 230, 224];   // 구역 소비가 가장 적을 때 (#c8e6e0, 바다색 바탕에서도 보이게)
const MAP_DARK = [11, 93, 85];       // 가장 많을 때 (#0b5d55, 제주 바다를 진하게)
const MAP_NODATA = '#e4e7eb';
const rgb = ([r, g, b]) => `rgb(${r}, ${g}, ${b})`;
const mapColor = (t) => rgb(MAP_LIGHT.map((v, k) => Math.round(v + (MAP_DARK[k] - v) * t)));
const svgEl = (tag, attrs) => `<${tag} ${Object.entries(attrs).map(([k, v]) => `${k}="${esc(v)}"`).join(' ')}/>`;
const ZONE_OF = new Map(O.zones.flatMap((zone) => zone.dongs.map((dong) => [dong, zone])));

// 지도 뼈대(바다·읍면동 경계·추자도 상자·한라산 표시)는 처음 한 번만 그린다. 값이 바뀌면 색과 이름표만 바꾼다.
const buildMapBase = () => {
  const [w, h] = JEJU_MAP.viewBox;
  const svg = $('jeju-map');
  svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
  const { inset } = JEJU_MAP;
  const [px, py] = JEJU_MAP.hallasan;
  svg.innerHTML = [
    svgEl('rect', { class: 'jeju-map__sea', x: 0, y: 0, width: w, height: h, rx: 10 }),
    svgEl('rect', { class: 'jeju-map__inset', x: inset.x, y: inset.y, width: inset.w, height: inset.h, rx: 6 }),
    `<text class="jeju-map__note" x="${inset.x + 8}" y="${inset.y + 14}">${esc(inset.label)}</text>`,
    `<text class="jeju-map__note" x="${inset.x + 8}" y="${inset.y + inset.h - 7}">실제는 북쪽 약 45km</text>`,
    '<g id="map-dongs">',
    ...O.dongs.map((dong) => svgEl('path', { class: 'jeju-map__dong', d: JEJU_MAP.dongs[dong.name], 'data-dong': dong.name, 'data-zone': ZONE_OF.get(dong.name).name })),
    '</g>',
    '<g id="map-scope"></g>',
    svgEl('path', { class: 'jeju-map__peak', d: `M${px - 6},${py + 5}L${px},${py - 6}L${px + 6},${py + 5}Z` }),
    `<text class="jeju-map__note" x="${px + 9}" y="${py + 4}">한라산</text>`,
    '<g id="map-labels"></g>',
  ].join('');
};

const zoneLabelHtml = (zone, info, max) => {
  const { anchor: [ax, ay], label: [lx, ly] } = JEJU_MAP.zones[zone.name];
  const bw = 120;
  const bh = 54;
  const x0 = lx - bw / 2;
  const y0 = ly - bh / 2;
  // 이름표 상자 가장자리에서 선을 시작한다(상자 안을 가로지르지 않게)
  const ex = Math.max(x0, Math.min(ax, x0 + bw));
  const ey = Math.max(y0, Math.min(ay, y0 + bh));
  const total = zone.total || 0;
  let cursor = x0 + 12;
  const bar = zone.parts.map((value, t) => {
    const width = total && value ? ((bw - 24) * value) / total : 0;
    const seg = width ? svgEl('rect', { x: cursor.toFixed(1), y: y0 + 41, width: Math.max(width - 1, 0.5).toFixed(1), height: 5, rx: 1.5, fill: COLOR.types[t] }) : '';
    cursor += width;
    return seg;
  }).join('');
  const share = max && zone.total ? ` · ${sharePct(zone.total, info.jejuTotal, 0)}` : '';
  return `<g class="jeju-map__label" data-zone="${esc(zone.name)}">
    ${svgEl('line', { class: 'jeju-map__leader', x1: ax, y1: ay, x2: ex, y2: ey })}
    ${svgEl('circle', { class: 'jeju-map__anchor', cx: ax, cy: ay, r: 2.6 })}
    ${svgEl('rect', { class: 'jeju-map__label-box', x: x0, y: y0, width: bw, height: bh, rx: 8 })}
    <text class="jeju-map__label-name" x="${x0 + 12}" y="${y0 + 16}">${esc(zone.name)}<tspan class="jeju-map__label-kind" dx="4">${esc(ZONE_KIND[info.kind])}${esc(share)}</tspan></text>
    <text class="jeju-map__label-value" x="${x0 + 12}" y="${y0 + 34}">${zone.total === null ? '자료 없음' : `${eok(zone.total)}억`}</text>
    ${bar}
  </g>`;
};

const renderDongMap = () => {
  if (!$('map-dongs')) buildMapBase();
  const { zones, dongs } = S.map;
  const totals = zones.map((zone) => zone.total).filter((v) => v !== null);
  const max = totals.length ? Math.max(...totals) : 0;
  const min = totals.length ? Math.min(...totals) : 0;
  const jejuTotal = totals.reduce((acc, v) => acc + v, 0);
  // 색은 로그 눈금: 제주 시내가 다른 구역보다 몇 배 커서 금액 그대로 칠하면 나머지가 모두 옅게 뭉친다.
  const logT = (v) => (max === min || min <= 0 ? 1 : (Math.log(v) - Math.log(min)) / (Math.log(max) - Math.log(min)));
  const zoneColor = new Map(zones.map((zone) => [zone.name,
    zone.total === null || !max ? MAP_NODATA : mapColor(logT(zone.total))]));

  $('map-dongs').querySelectorAll('[data-dong]').forEach((path) => { path.setAttribute('fill', zoneColor.get(path.dataset.zone)); });

  // 고른 지역(시·권역·읍면동)은 진한 테두리. 제주 전체면 표시하지 않는다.
  $('map-scope').innerHTML = S.scope.level === 'jeju' ? '' : dongs.filter((dong) => dong.inScope)
    .map((dong) => svgEl('path', { class: `jeju-map__scope${dong.name === S.scope.dong ? ' jeju-map__scope--active' : ''}`, d: JEJU_MAP.dongs[dong.name] })).join('');

  const kindOf = new Map(O.zones.map((zone) => [zone.name, zone.kind]));
  $('map-labels').innerHTML = zones.map((zone) => zoneLabelHtml(zone, { kind: kindOf.get(zone.name), jejuTotal }, max)).join('');

  const ranked = zones.filter((zone) => zone.total !== null).sort((a, b) => b.total - a.total);
  $('jeju-map').setAttribute('aria-label', `제주 구역별 소비금액 지도 (${S.scope.yearLabel}, ${S.scope.industryLabel}): `
    + ranked.map((zone) => `${zone.name} ${eok(zone.total)}억 원`).join(', '));
  $('map-legend').innerHTML = [
    `<span>구역 소비 적음 <span class="jeju-map__ramp" style="background: linear-gradient(90deg, ${mapColor(0)}, ${mapColor(1)})"></span> 많음`
      + ` (${totals.length ? `${eok(min)}억 ~ ${eok(max)}억, 로그 눈금` : '-'})</span>`,
    `<span><span class="jeju-map__nodata"></span> 자료 없음</span>`,
    S.scope.level === 'jeju' ? '' : `<span><span class="jeju-map__scope-key"></span> 고른 지역(${esc(S.scope.label)})</span>`,
    '<span>막대: 도민 · 내국인 · 외국인 관광객 구성</span>',
  ].join('');
};

// 읍면동에 마우스를 올리면 그 구역을 강조하고 구역·읍면동 값을 툴팁으로 보여 준다.
const mapTipHtml = (dongName) => {
  const dong = S.map.dongs.find((item) => item.name === dongName);
  const zone = S.map.zones.find((item) => item.name === dong.zone);
  const rows = zone.parts.map((value, t) => `<div class="jeju-map__tip-row"><span><span class="jeju-map__tip-swatch" style="background: ${COLOR.types[t]}"></span>${esc(VISITOR_TYPES[t])}</span>`
    + `<span>${value === null ? '-' : `${eok(value)}억 (${sharePct(value, zone.total, 0)})`}</span></div>`).join('');
  return `<strong>${esc(zone.name)}</strong> · ${esc(ZONE_KIND[ZONE_OF.get(dongName).kind])} · 읍면동 ${ZONE_OF.get(dongName).dongs.length}곳<br>`
    + `<div class="jeju-map__tip-row"><span>구역 합계</span><strong>${zone.total === null ? '자료 없음' : `${eok(zone.total)}억 원`}</strong></div>${rows}`
    + `${zone.outlier ? '<div>단발성 고액 결제 의심 셀 포함</div>' : ''}`
    + `<hr style="border: 0; border-top: 1px solid rgba(255,255,255,0.2); margin: 0.375rem 0">`
    + `<div class="jeju-map__tip-row"><span>${esc(dong.name)}</span><strong>${dong.total === null ? '자료 없음' : `${eok(dong.total)}억 원`}</strong></div>`
    + '<div style="opacity: 0.75">누르면 이 읍면동으로 이동</div>';
};

const setMapHover = (dongName, event) => {
  const box = $('dong-view-map');
  const tip = $('map-tip');
  if (!dongName || !S) {
    box.classList.remove('is-hovering');
    box.querySelectorAll('.is-hot').forEach((el) => el.classList.remove('is-hot'));
    tip.hidden = true;
    return;
  }
  const zoneName = ZONE_OF.get(dongName).name;
  box.classList.add('is-hovering');
  box.querySelectorAll('[data-zone]').forEach((el) => el.classList.toggle('is-hot', el.dataset.zone === zoneName));
  tip.innerHTML = mapTipHtml(dongName);
  tip.hidden = false;
  const rect = box.getBoundingClientRect();
  const x = event.clientX - rect.left;
  const y = event.clientY - rect.top;
  const left = x + 16 + tip.offsetWidth > rect.width ? x - 16 - tip.offsetWidth : x + 16;
  tip.style.left = `${Math.max(0, left)}px`;
  tip.style.top = `${Math.max(0, Math.min(y - 20, rect.height - tip.offsetHeight))}px`;
};

const renderDongs = () => {
  ['map', 'table'].forEach((view) => { $(`dong-view-${view}`).hidden = view !== state.dongView; });
  const { scope } = S;
  if (state.dongView === 'map') {
    renderDongMap();
    $('c5-title').textContent = `제주 구역별 소비금액 (${scope.yearLabel}, ${scope.industryLabel})`;
    $('c5-caption').textContent = '구역은 읍면동을 마을·시가지가 있는 위치로 묶은 것입니다(해안 6 · 중산간 1 · 부속 섬 1). '
      + '읍면동 경계가 한라산까지 이어져 있어 산 쪽까지 같은 색으로 칠해지며, 한 읍면동 안의 해안·산간 소비는 나누지 않습니다. '
      + '지역 조건과 상관없이 제주 전체를 보여 주고, 고른 지역은 진한 테두리로 표시합니다. 정확한 숫자는 「표」에서 볼 수 있습니다. '
      + `${JEJU_MAP.source}`;
  } else {
    setMapHover(null);
    renderTable();
    $('c5-title').textContent = `${scope.compareArea || scope.label} 읍면동별 소비금액 (${scope.yearLabel}, ${scope.industryLabel})`;
    $('c5-caption').textContent = '`-` 원본 미제공(거래 없음 또는 비공개) · 흐린 값은 이용건수 30건 미만(표본 적음) · 테두리 점은 단발성 고액 결제 의심 셀 포함';
  }
};

/* ───────── 6. 방문객 추이 (내국인·외국인 나눠 보기 / 외국인 비중) ───────── */

const VISITOR_KINDS = [
  { key: 'domestic', name: '내국인 방문객', color: () => COLOR.types[T_DOMESTIC] },
  { key: 'foreign', name: '외국인 방문객', color: () => COLOR.types[T_FOREIGN] },
];

const VISITOR_HOWTO = {
  split: '내국인과 외국인은 규모가 수십 배 달라서, 한 그래프에 두 눈금을 쓰지 않고 위아래로 나눠 그렸습니다. 두 그래프는 눈금이 다르니 높이로 크기를 비교하지 말고 오르내림을 보세요. 위 소비 그래프와 같은 달이 같은 세로선에 옵니다.',
  share: '방문객(내국인 + 외국인) 가운데 외국인이 차지하는 비율입니다. 눈금이 하나라 그대로 읽으면 됩니다. 코로나 기간에 거의 0으로 떨어졌다가 얼마나 회복했는지 볼 수 있습니다.',
};

const renderVisitorSplit = () => {
  const labels = MONTHS.map(ymLabel);
  VISITOR_KINDS.forEach((kind, k) => {
    const data = S.visitors[kind.key].map(toMan);
    const color = kind.color();
    const options = lineOptions('만 명', 14);
    options.layout = { padding: { right: END_LABEL_SPACE } };
    options.scales.y.beginAtZero = true;
    options.scales.y.afterFit = fixedAxis;
    options.scales.y.ticks.maxTicksLimit = 4;
    if (k === 0) options.scales.x.ticks.display = false;   // 위 그래프는 달 이름을 아래 그래프와 같이 쓴다
    options.plugins.covidBand = { label: k === 0 };
    options.plugins.endLabels = { show: true, noDot: true, format: (set, last) => `${formatNumber(set.data[last], 1)}만 명` };
    draw(`visitors${k}`, `chart-visitors-${k}`, {
      type: 'line',
      data: {
        labels,
        datasets: [{
          label: kind.name,
          data,
          borderColor: color,
          backgroundColor: fade(color),
          fill: 'origin',
          ...lastPointStyle(data, color),
        }],
      },
      options,
      plugins: [covidBand, endLabels, syncHover],
    }, true);
  });
};

const renderVisitorShare = () => {
  const labels = MONTHS.map(ymLabel);
  const data = S.visitors.foreignShare;
  const color = COLOR.types[T_FOREIGN];
  const options = lineOptions('%', 14);
  options.layout = { padding: { right: END_LABEL_SPACE } };
  options.scales.y.beginAtZero = true;
  options.scales.y.afterFit = fixedAxis;
  options.scales.y.ticks.callback = (v) => `${v}%`;
  options.plugins.covidBand = { label: true };
  options.plugins.endLabels = { show: true, noDot: true, format: (set, last) => `${formatNumber(set.data[last], 1)}%` };
  draw('visitorsShare', 'chart-visitors-share', {
    type: 'line',
    data: {
      labels,
      datasets: [{
        label: '외국인 비중',
        data,
        borderColor: color,
        backgroundColor: fade(color),
        fill: 'origin',
        ...lastPointStyle(data, color),
      }],
    },
    options,
    plugins: [covidBand, endLabels, syncHover],
  }, true);
};

const renderVisitorTakeaways = () => {
  const t = S.visitors.takeaways;
  if (!t.yearMonth) {
    $('visitor-takeaways').innerHTML = takeawayHtml({ label: '방문객', value: '자료 없음', sub: '' });
    return;
  }
  const ym = ymLabel(t.yearMonth);
  const kindCard = (kind) => {
    const item = t[kind.key];
    return { label: `${ym} ${kind.name}`, value: `${formatNumber(toMan(item.amount), 1)}만 명`, sub: changeText(item.growth), tone: toneOf(item.growth) };
  };
  const diff = t.foreignShareDiff;
  $('visitor-takeaways').innerHTML = [
    kindCard(VISITOR_KINDS[0]),
    kindCard(VISITOR_KINDS[1]),
    {
      label: `${ym} 방문객 중 외국인 비중`,
      value: pctText(t.foreignShare),
      sub: diff === null ? '비교할 전년 같은 달 자료 없음' : `전년 같은 달보다 ${arrow(diff)} ${formatNumber(Math.abs(diff), 1)}%p`,
      tone: toneOf(diff),
    },
  ].map(takeawayHtml).join('');
};

const renderVisitors = () => {
  ['split', 'share'].forEach((view) => { $(`visitor-view-${view}`).hidden = view !== state.visitorView; });
  if (state.visitorView !== 'split') [0, 1].forEach((k) => dropChart(`visitors${k}`));
  if (state.visitorView !== 'share') dropChart('visitorsShare');

  if (state.visitorView === 'split') renderVisitorSplit();
  else renderVisitorShare();
  renderVisitorTakeaways();

  $('visitor-howto').textContent = VISITOR_HOWTO[state.visitorView];
  $('visitor-unit').textContent = state.visitorView === 'split' ? '단위: 만 명(연인원)' : '단위: %';
  $('c6-title').textContent = `${S.scope.label} 월별 방문객 추이`;
};

/* ───────── 인사이트 ───────── */

const INSIGHT_ERROR_CODE = { 0: '연결 실패', 404: '오류 · 404', 422: '오류 · 422', 502: '오류 · 502', 503: '오류 · 503' };

let insightSeq = 0;
const loadInsight = async () => {
  const seq = ++insightSeq;
  $('insight-error').hidden = true;
  renderInsight(insightArea, { state: 'loading' });
  try {
    if (new URLSearchParams(location.search).get('insight') === 'error') {
      throw Object.assign(new Error('AI 인사이트를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.'), { status: 502 });
    }
    const data = await source.getInsight(requestParams());
    if (seq !== insightSeq) return;   // 더 새로운 요청이 있으면 버린다
    renderInsight(insightArea, { state: 'done', data });
  } catch (error) {
    if (seq !== insightSeq) return;
    // 공통 renderInsight 의 오류 상태(role=alert, aria-busy=false)로 그리고, 아래 안내 줄에 상태 코드와 다시 시도 버튼을 둔다.
    renderInsight(insightArea, { state: 'error', message: error.message });
    $('insight-error-code').textContent = INSIGHT_ERROR_CODE[error.status] || `오류 · ${error.status ?? '알 수 없음'}`;
    $('insight-error').hidden = false;
  }
};

/* ───────── 질문하기 (공통 컴포넌트 js/common/chat.js) ───────── */

const chat = initChat($('chat-area'), {
  endpoint: '/api/sub1/chat',
  getContext: requestParams,
  getContextLabel: () => (S ? `${S.scope.label} · ${S.scope.yearLabel} · ${S.scope.industryLabel}` : ''),
  suggestions: ['소비 흐름을 요약해줘', '소비가 가장 많은 곳은 어디야?', '외국인 관광객 소비는 어때?', '주의할 위험 요인은 뭐야?'],
  placeholder: '예: 애월읍 소비는 얼마야? (Enter 보내기, Shift+Enter 줄바꿈)',
  sampleAnswer: source.sampleAnswer,   // 백엔드에 연결되면 null 이라 실제 API 로 묻는다
});

/* ───────── 그리기·이벤트 ───────── */

const refreshInsight = debounce(loadInsight, 250);

const drawAll = () => {
  renderKpis();
  renderTrend();
  renderTypeShare();
  renderRegionShare();
  renderIndex();
  renderDongs();
  renderVisitors();
  $('foot-source').textContent = `출처: 제주관광빅데이터플랫폼 (BC카드 개인 소비, SKT 방문객) · ${S.scope.label} · ${S.scope.yearLabel} · ${S.scope.industryLabel}`;
};

let summarySeq = 0;
const render = async () => {
  const seq = ++summarySeq;
  const main = document.querySelector('main');
  main.setAttribute('aria-busy', 'true');
  try {
    const summary = await source.getSummary(requestParams());
    if (seq !== summarySeq) return;   // 조건을 빠르게 바꾸면 늦게 온 옛 응답은 버린다
    S = summary;
    $('summary-error').hidden = true;
    drawAll();
    refreshInsight();
    chat.reset();   // 조건이 바뀌면 근거 데이터가 달라지므로 대화를 새로 시작한다
  } catch (error) {
    if (seq !== summarySeq) return;
    $('summary-error').textContent = `데이터를 불러오지 못했습니다: ${error.message}${error.detail ? ` (${error.detail})` : ''}`;
    $('summary-error').hidden = false;
  } finally {
    if (seq === summarySeq) main.setAttribute('aria-busy', 'false');
  }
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

  // 지수 종류 전환: summary 에 두 종류가 모두 있으므로 다시 요청하지 않는다.
  $('index-group').addEventListener('click', (event) => {
    const button = event.target.closest('[data-index]');
    if (!button || !S) return;
    state.indexType = button.dataset.index === '1' ? 'foreign' : 'domestic';
    pressOnly($('index-group'), 'data-index', button.dataset.index);
    renderIndex();
  });

  // 보기 전환: 조건(지역·연도·업종)은 그대로이므로 해당 차트만 다시 그린다. 인사이트·대화는 건드리지 않는다.
  $('trend-view-group').addEventListener('click', (event) => {
    const button = event.target.closest('[data-view]');
    if (!button || !S) return;
    state.trendView = button.dataset.view;
    pressOnly($('trend-view-group'), 'data-view', state.trendView);
    renderTrend();
  });
  $('season-type-group').addEventListener('click', (event) => {
    const button = event.target.closest('[data-season]');
    if (!button || !S) return;
    state.seasonType = button.dataset.season;
    pressOnly($('season-type-group'), 'data-season', state.seasonType);
    renderTrend();
  });
  $('visitor-view-group').addEventListener('click', (event) => {
    const button = event.target.closest('[data-view]');
    if (!button || !S) return;
    state.visitorView = button.dataset.view;
    pressOnly($('visitor-view-group'), 'data-view', state.visitorView);
    renderVisitors();
  });

  $('dong-view-group').addEventListener('click', (event) => {
    const button = event.target.closest('[data-view]');
    if (!button || !S) return;
    state.dongView = button.dataset.view;
    pressOnly($('dong-view-group'), 'data-view', state.dongView);
    renderDongs();
  });
  // 지도: 마우스를 올리면 구역 강조·툴팁, 누르면 그 읍면동으로 이동 (이벤트 위임)
  // 공통 throttle 은 대기 중 마지막 이벤트를 버려 툴팁이 옛 위치에 남을 수 있다. 화면 갱신마다 "가장 최근" 위치 하나만 처리한다.
  const mapSvg = $('jeju-map');
  let pendingMove = null;
  mapSvg.addEventListener('mousemove', (event) => {
    if (!pendingMove) {
      requestAnimationFrame(() => {
        const latest = pendingMove;
        pendingMove = null;
        const path = latest.target.closest('[data-dong]');
        setMapHover(path ? path.dataset.dong : null, latest);
      });
    }
    pendingMove = event;
  });
  mapSvg.addEventListener('mouseleave', () => { pendingMove = null; setMapHover(null); });
  mapSvg.addEventListener('click', (event) => {
    const path = event.target.closest('[data-dong]');
    if (path) setRegion({ dong: path.dataset.dong });
  });

  $('insight-refresh').addEventListener('click', loadInsight);
  $('insight-retry').addEventListener('click', loadInsight);
};

// 미리보기용: ?trend=split|season&visitor=share 로 처음 보기를 고를 수 있다 (?insight=error 와 같은 방식)
const query = new URLSearchParams(location.search);
if (['stack', 'split', 'season'].includes(query.get('trend'))) state.trendView = query.get('trend');
if (['split', 'share'].includes(query.get('visitor'))) state.visitorView = query.get('visitor');
if (['map', 'table'].includes(query.get('dongs'))) state.dongView = query.get('dongs');
pressOnly($('dong-view-group'), 'data-view', state.dongView);
pressOnly($('trend-view-group'), 'data-view', state.trendView);
pressOnly($('visitor-view-group'), 'data-view', state.visitorView);

initLayout('sub1');
renderBasis();
fillStaticSelects();
syncRegionUi();
bindEvents();
render();
