/**
 * sub2 상세 대시보드 (도민 외식·유입 패턴). 1단계 sub2 단독 + 2단계 sub1 결합(유입 대비 소비, 차량 의존도. 도민 음식점업 비중 차트는 2026-12-15 화면에서 뺌).
 * - 차트(/api/sub2/summary)와 인사이트(/api/sub2/insight)는 따로 불러온다: 인사이트가 실패(502)해도 차트는 보여야 한다.
 * - AI 인사이트는 화면을 열거나 조건을 바꾸면 차트를 그린 뒤 자동으로 만든다(2026-12-22 강사 피드백, 전에는 버튼). 같은 조건은 백엔드가
 *   30분 보관한 결과를 바로 주고(팀 한도 1분 10회), 「다시 만들기」만 refresh=true 로 새로 만든다.
 * - 비중·증감률·지수·순위·제외 규칙은 백엔드(services/sub2.py)가 계산하고, 화면은 응답을 그리기만 한다.
 * - 시·읍면동 조건은 유입 패턴(내비)과 유입 대비 소비(sub1 결합)에만 걸린다. 상권 분석(sub3 결합)은 2026-09 한 달 스냅샷으로 조건과 상관없이 제주 전체를 그린다.
 * - sub1 카드·방문객 자료가 2026-09까지라 결합 영역은 기간이 잘릴 수 있다(combined.periodNote 를 그대로 보여 준다). 외식 소비·외식물가는 제주 전체 값이라 영역 제목 옆에 범위를 표시한다.
 * - 응답의 비중·증감률은 0~1 비율, 지수는 시작 월 = 100 이다.
 */

import { initLayout } from '../common/layout.js';
import { api } from '../common/api.js';
import { initChat } from '../common/chat.js';
import { debounce, renderInsight, formatNumber, formatWon, formatYm } from '../common/utils.js';
// 읍면동 지도 모양은 sub1 이 만든 파일을 읽기만 한다(직접 고치지 않음). 행정동 경계: vuski/admdongkor (CC BY 4.0)
import { JEJU_MAP } from '../sub1/jejuMap.js';

const SHARE_EACH = 5;   // 관광객 비중 차이 막대: 높은 곳·낮은 곳 각각 개수
const SPEND_EACH = 8;   // 1건당 소비 순위 막대: 높은 곳·낮은 곳 각각 개수
const SPEND_TABLE_ROWS = 6;   // 읍면동별 세부 표: 버튼(높은 곳/낮은 곳)마다 보여 줄 행 수. 스크롤 없이 한 번에 보이게

const COLOR = {
  primary: '#0f766e',
  accent: '#f97316',
  second: '#94a3b8',    // 비교 계열(도민 도착, 업종 소비 지수)
  grid: '#eef0f3',
  text: '#1f2933',
  muted: '#616e7c',
  up: '#dc2626',        // 기준보다 높음 (style.css --color-danger, 한국 관례: 상승 빨강)
  down: '#2563eb',      // 기준보다 낮음 (style.css --color-down)
};

const $ = (id) => document.getElementById(id);
const insightArea = $('insight-area');
const state = { ymFrom: '', ymTo: '', sigungu: '전체', dong: '전체' };
const charts = {};
let options = null;      // /api/sub2/options 응답
let current = null;      // 마지막으로 그린 /api/sub2/summary 응답
let spendOrder = 'high';
let supplySide = 'tourist';   // 상권 분석: tourist(관광객이 많은 동네) / local(도민이 많은 동네)
let supplyGroup = 'all';   // 상권 분석 업종 칩(전체·한식·카페 …). 지도와 '도착 대비 음식점 수'에만 걸린다

/* ───────── 포맷 ───────── */

const esc = (text) => String(text)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const manwon = (won) => (won === null || won === undefined ? '-' : `${(won / 1e4).toFixed(1)}만 원`);
const pct = (value, digits = 1) => (value === null || value === undefined ? '-' : `${(value * 100).toFixed(digits)}%`);
const monthLabel = (ym) => `${Number(ym.slice(4))}월`;
const shortYm = (ym) => `${ym.slice(2, 4)}.${ym.slice(4)}`;

/** 증감률(0~1) → '▲ 1.4%' + 색 클래스. 한국 관례: 상승 빨강, 하락 파랑. 색만으로 구분하지 않게 기호를 붙인다. */
const change = (rate) => {
  if (rate === null || rate === undefined) return { text: '비교할 이전 값 없음', cls: '' };
  const value = rate * 100;
  if (Math.abs(value) < 0.05) return { text: '0.0%', cls: '' };
  return value > 0 ? { text: `▲ ${value.toFixed(1)}%`, cls: 'tone--up' } : { text: `▼ ${Math.abs(value).toFixed(1)}%`, cls: 'tone--down' };
};
const changeHtml = (rate) => {
  const { text, cls } = change(rate);
  return cls ? `<span class="${cls}">${text}</span>` : text;
};

/* ───────── 화면 문구 ───────── */

const scopeLabel = () => {
  if (state.dong !== '전체') return state.dong;
  return state.sigungu === '전체' ? '제주 전체' : state.sigungu;
};
const periodLabel = (data) => (data.ymFrom === data.ymTo ? formatYm(data.ymFrom) : `${formatYm(data.ymFrom)}~${formatYm(data.ymTo)}`);
const conditionParams = () => ({ ...state });

/* ───────── KPI ───────── */

const setKpi = (n, value, subHtml) => {
  $(`kpi${n}-value`).textContent = value;
  $(`kpi${n}-sub`).innerHTML = subHtml;
};

const renderKpis = (data) => {
  // 카드 4개 모두 '끝 월 값 + 전월 대비'. 도착(1·2)과 관광객 외식(3)은 지역 조건을 따르고, 도민 외식(4)은 원본에 지역이 없어 제주 전체.
  const { kpi } = data;
  const scope = esc(scopeLabel());
  const monthCard = (n, mv, unitFormat, note) => {
    setKpi(n, unitFormat(mv.value), `${formatYm(mv.yearMonth)} · 전월 대비 ${changeHtml(mv.changeRate)} · ${note}`);
  };
  const count = (v) => `${formatNumber(v)}건`;
  // 끝 월에 내비 주의 표시가 있으면(2026-10 도민 도착 급증) 카드에도 알린다
  const endMonth = data.inflow.monthly.find((m) => m.yearMonth === kpi.residentArrivals.yearMonth);
  const warn = endMonth && endMonth.note ? '<br>⚠ 이 달은 주의 표시 달(월별 추이 참고)' : '';
  monthCard(1, kpi.touristArrivals, count, scope);
  monthCard(2, kpi.residentArrivals, count, `${scope}${warn}`);

  const touristSpend = kpi.touristDiningSpend;
  if (touristSpend) {
    // sub1 카드가 끝 월보다 먼저 끝나면(지금 9월) 그 달 값임을 밝힌다
    const cut = touristSpend.yearMonth !== data.ymTo ? ` · 카드 자료가 ${monthLabel(touristSpend.yearMonth)}까지` : '';
    monthCard(3, touristSpend, formatWon, `${scope}<br>내국인 관광객 음식점업${cut}`);
  } else {
    setKpi(3, '-', '이 기간에는 sub1 카드 자료가 없습니다(2026-09까지)');
  }
  monthCard(4, kpi.diningSpend, formatWon, '제주 전체');
};

/* ───────── 차트 공통 ───────── */

const draw = (key, canvasId, config) => {
  if (charts[key]) charts[key].destroy();
  charts[key] = new Chart($(canvasId), config);
};

const axis = (extra = {}) => ({
  grid: { color: COLOR.grid }, border: { display: false }, ticks: { color: COLOR.muted, ...extra },
});

const signedPct = (value, unit = '%') => `${value > 0 ? '+' : ''}${value}${unit}`;
const signColor = (value) => (value >= 0 ? COLOR.up : COLOR.down);
// 0선(기준선)만 진하게: 기준선 대비 차이 차트에서 쓴다
const zeroLineGrid = { color: (ctx) => (ctx.tick && ctx.tick.value === 0 ? COLOR.muted : COLOR.grid), lineWidth: (ctx) => (ctx.tick && ctx.tick.value === 0 ? 1.5 : 1) };

const hBar = (labels, values, colors, tooltipLabel, tickFormat, extra = {}) => ({
  type: 'bar',
  data: { labels, datasets: [{ data: values, backgroundColor: colors, borderRadius: 4, borderSkipped: false, maxBarThickness: 20, ...extra }] },
  options: {
    indexAxis: 'y',
    maintainAspectRatio: false,
    animation: { duration: 250 },
    plugins: { legend: { display: false }, tooltip: { callbacks: { label: tooltipLabel } } },
    scales: {
      x: axis({ callback: tickFormat }),
      y: { grid: { display: false }, ticks: { color: COLOR.text } },
    },
  },
});

/** 빗금 채우기: 색만으로 구분하지 않도록(색약·흑백 인쇄) 차량 의존 낮음 막대에 쓴다 */
const hatch = (color) => {
  const size = 8;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = `${color}55`;
  ctx.fillRect(0, 0, size, size);
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(0, size);
  ctx.lineTo(size, 0);
  ctx.moveTo(-2, 2);
  ctx.lineTo(2, -2);
  ctx.moveTo(size - 2, size + 2);
  ctx.lineTo(size + 2, size - 2);
  ctx.stroke();
  return ctx.createPattern(canvas, 'repeat');
};

/** 가로 막대 끝에 값을 적는 Chart.js 플러그인 (options.plugins.barEndLabels.format 으로 형식 지정) */
const barEndLabels = {
  id: 'barEndLabels',
  afterDatasetsDraw(chart, _args, opts) {
    const { ctx } = chart;
    ctx.save();
    ctx.font = '600 11px sans-serif';
    ctx.fillStyle = COLOR.text;
    ctx.textBaseline = 'middle';
    chart.data.datasets.forEach((dataset, i) => {
      chart.getDatasetMeta(i).data.forEach((bar, j) => {
        const v = dataset.data[j];
        if (v === null || v === undefined) return;
        ctx.fillText(opts.format ? opts.format(v) : String(v), bar.x + 4, bar.y);
      });
    });
    ctx.restore();
  },
};

/* ───────── 1. 유입 패턴 ───────── */

/** 데이터 마지막 달까지 조회했고 그 해가 끝나지 않았으면, 연말까지 남은 달(자료 없음)을 돌려준다. 일부러 앞쪽 기간만 고른 경우는 비우지 않는다 */
const monthsToYearEnd = (ymTo) => {
  const lastAvailable = options.yearMonths[options.yearMonths.length - 1];
  if (ymTo !== lastAvailable) return [];
  const year = ymTo.slice(0, 4);
  const rest = [];
  for (let m = Number(ymTo.slice(4)) + 1; m <= 12; m += 1) rest.push(`${year}${String(m).padStart(2, '0')}`);
  return rest;
};

/** 꺾은선 오른쪽 '자료 없음' 구간을 회색으로 칠하고 글자를 적는 Chart.js 플러그인 (options.plugins.emptyTail.from = 시작 인덱스) */
const emptyTail = {
  id: 'emptyTail',
  beforeDatasetsDraw(chart, _args, opts) {
    const { from, label } = opts;
    if (from === undefined || from === null || from >= chart.data.labels.length) return;
    const { ctx, chartArea, scales } = chart;
    const step = scales.x.getPixelForValue(1) - scales.x.getPixelForValue(0);
    const left = scales.x.getPixelForValue(from) - step / 2;
    ctx.save();
    ctx.fillStyle = 'rgba(148, 163, 184, 0.12)';
    ctx.fillRect(left, chartArea.top, chartArea.right - left, chartArea.bottom - chartArea.top);
    ctx.fillStyle = COLOR.muted;
    ctx.font = '500 12px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(label, (left + chartArea.right) / 2, chartArea.top + 16);
    ctx.restore();
  },
};

const renderNavMonth = (data) => {
  const months = data.inflow.monthly;
  const tail = monthsToYearEnd(data.ymTo);
  const labels = [...months.map((m) => m.yearMonth), ...tail].map(monthLabel);
  const pad = (values) => [...values, ...tail.map(() => null)];
  const noted = months.map((m) => Boolean(m.note));
  draw('navMonth', 'chart-nav-month', {
    type: 'line',
    plugins: [emptyTail],
    data: {
      labels,
      datasets: [
        { label: '관광객', data: pad(months.map((m) => m.tourist)), borderColor: COLOR.primary, backgroundColor: COLOR.primary, tension: 0.25 },
        {
          label: '도민',
          data: pad(months.map((m) => m.resident)),
          borderColor: COLOR.second,
          backgroundColor: COLOR.second,
          tension: 0.25,
          // 원인 미확인 달(2026-10 도민 급증)은 감귤색 큰 점으로 표시
          pointBackgroundColor: noted.map((on) => (on ? COLOR.accent : COLOR.second)),
          pointRadius: noted.map((on) => (on ? 6 : 3)),
        },
      ],
    },
    options: {
      maintainAspectRatio: false,
      animation: { duration: 250 },
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { position: 'bottom', labels: { boxWidth: 12, color: COLOR.text } },
        emptyTail: { from: tail.length ? months.length : null, label: '자료 없음 (아직 제공되지 않은 달)' },
        tooltip: {
          filter: (ctx) => ctx.parsed.y !== null,
          callbacks: {
            label: (ctx) => `${ctx.dataset.label} ${formatNumber(ctx.parsed.y)}건`,
            footer: (items) => {
              if (!items.length) return '';
              const m = months[items[0].dataIndex];
              return [`도민 비중 ${pct(m.residentShare)}`, ...(m.note ? [`⚠ ${m.note}`] : [])];
            },
          },
        },
      },
      scales: { x: { grid: { display: false }, ticks: { color: COLOR.muted } }, y: axis({ callback: (v) => formatNumber(v) }) },
    },
  });
  const notes = months.filter((m) => m.note).map((m) => `${formatYm(m.yearMonth)}: ${m.note}`);
  const tailNote = tail.length ? `${monthLabel(tail[0])}~${monthLabel(tail[tail.length - 1])}은 아직 제공되지 않아 비워 두었습니다(값이 0이라는 뜻이 아님).` : '';
  $('c1-caption').textContent = [`${scopeLabel()} 기준 · 내비 이용자 표본이라 실제 방문자 수가 아닙니다.`, tailNote, ...notes].filter(Boolean).join(' ');
};

const renderShare = (data) => {
  // 0부터 그린 막대는 상위 10곳이 64~73%에 몰려 차이가 안 보인다.
  // 제주 전체 비중을 0선으로 두고 차이(%p)를 그려, 높은 곳·낮은 곳을 한 차트에 보여 준다.
  const base = data.inflow.touristShareJeju;
  const ranked = data.inflow.byDong.filter((d) => d.touristShare !== null);
  let items = ranked.length > SHARE_EACH * 2
    ? [...ranked.slice(0, SHARE_EACH), ...ranked.slice(-SHARE_EACH)]
    : ranked;
  const picked = ranked.find((d) => d.dong === state.dong);
  if (picked && !items.includes(picked)) {   // 고른 읍면동이 상·하위에 없으면 순서 자리에 끼워 넣는다
    items = ranked.filter((d) => items.includes(d) || d === picked);
  }
  const diff = (d) => +((d.touristShare - base) * 100).toFixed(1);
  const config = hBar(
    items.map((d) => d.dong),
    items.map(diff),
    items.map((d) => signColor(diff(d))),
    (ctx) => {
      const d = items[ctx.dataIndex];
      return [`관광객 비중 ${pct(d.touristShare)} · 제주 전체보다 ${signedPct(ctx.parsed.x, '%p')}`,
        `관광객 ${formatNumber(d.tourist)}건 · 도민 ${formatNumber(d.resident)}건`];
    },
    (v) => signedPct(v, '%p'),
    { borderColor: items.map((d) => (d === picked ? COLOR.text : 'transparent')), borderWidth: items.map((d) => (d === picked ? 2 : 0)) },
  );
  config.options.scales.x.grid = zeroLineGrid;
  draw('share', 'chart-share', config);
  // 설명은 짧게: 기준선, 계산식, 주의 한 가지, 제외 지역 이름만. 제외 사유 원문(EXCLUDED_DONGS)은 sub2.md 4.5에 있다
  const excluded = data.inflow.byDong.filter((d) => d.excludedReason).map((d) => d.dong);
  $('c2-caption').textContent = `0선 = 제주 전체 관광객 비중 ${pct(base)}. `
    + '관광객 비중 = 관광객 ÷ (관광객 + 도민) 도착. 도민은 내비를 덜 써서 실제보다 높게 나옵니다.'
    + `${excluded.length ? ` ${excluded.join('·')}은 섬이라 뺐습니다.` : ''}`;
};

/** 최대 달 → 계절: 12~2월 겨울, 6~8월 여름, 나머지는 그 밖 */
const seasonOf = (ym) => {
  const m = Number(ym.slice(4));
  if (m === 12 || m <= 2) return 'winter';
  if (m >= 6 && m <= 8) return 'summer';
  return 'other';
};
const SEASON_NAME = { winter: '겨울형', summer: '여름형', other: '그 밖의 달' };

const renderSeason = (data) => {
  const list = data.inflow.seasonality;
  const max = Math.max(2, ...list.map((s) => s.ratio)) * 1.05;
  $('season-list').innerHTML = list.map((s, i) => `
    <li class="bar-list__item">
      <span class="bar-list__name">${esc(s.dong)}<small>${esc(s.sigungu)}</small></span>
      <span class="bar-list__track" role="img" aria-label="${esc(s.dong)} 계절 변동폭 ${s.ratio.toFixed(2)}배, ${SEASON_NAME[seasonOf(s.maxMonth)]}">
        <span class="bar-list__fill bar-list__fill--${seasonOf(s.maxMonth)}" style="width: ${(s.ratio / max * 100).toFixed(1)}%"></span>
      </span>
      <span class="bar-list__value">${s.ratio.toFixed(2)}배<small>${monthLabel(s.maxMonth)} 최대 · ${monthLabel(s.minMonth)} 최소</small></span>
    </li>`).join('')
    || '<li class="bar-list__empty">기간이 2개월 이상이고 관광객 도착이 기준 이상인 읍면동이 없습니다.</li>';
  $('c3-caption').textContent = `관광객 도착이 가장 많은 달 ÷ 가장 적은 달. 클수록 성수기에 몰리는 곳입니다. 기간 관광객 도착 ${formatNumber(data.inflow.seasonalityMinArrivals)}건 미만인 읍면동과 섬 지역은 뺐습니다.`;
};

/* ───────── 3. 도민 외식 구성 ───────── */

const renderSpendMonth = (data) => {
  // 0부터 그리면 월 차이(약 16%)가 안 보여 기간 월평균을 0선으로 두고 차이(%)를 그린다. 금액은 툴팁·설명에 남긴다.
  const months = data.dining.monthly;
  const avg = data.dining.monthlyAvg;
  const values = months.map((m) => (m.vsAvgRate === null ? null : +(m.vsAvgRate * 100).toFixed(1)));
  draw('spendMonth', 'chart-spend-month', {
    type: 'bar',
    data: {
      labels: months.map((m) => monthLabel(m.yearMonth)),
      datasets: [{
        data: values,
        backgroundColor: values.map((v) => signColor(v ?? 0)),
        borderRadius: 4,
        borderSkipped: false,
        maxBarThickness: 32,
      }],
    },
    options: {
      maintainAspectRatio: false,
      animation: { duration: 250 },
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (ctx) => {
              const m = months[ctx.dataIndex];
              return [`${formatWon(m.amount)} · 월평균보다 ${signedPct(ctx.parsed.y)}`, `전월 대비 ${change(m.changeRate).text}`];
            },
          },
        },
      },
      scales: {
        x: { grid: { display: false }, ticks: { color: COLOR.muted } },
        y: { ...axis({ callback: (v) => signedPct(v) }), grid: zeroLineGrid },
      },
    },
  });
  const last = months[months.length - 1];
  const high = months.reduce((a, b) => (b.amount > a.amount ? b : a));
  const low = months.reduce((a, b) => (b.amount < a.amount ? b : a));
  const range = months.length > 1
    ? ` 최고 ${monthLabel(high.yearMonth)} ${formatWon(high.amount)}, 최저 ${monthLabel(low.yearMonth)} ${formatWon(low.amount)}.`
    : '';
  $('c4-caption').innerHTML = `0선 = 기간 월평균 ${formatWon(avg)}.${range} `
    + `${formatYm(last.yearMonth)} ${formatWon(last.amount)} · 전월 대비 ${changeHtml(last.changeRate)} · 제주 전체, BC카드 도민·개인 결제`;
};

const renderComposition = (data) => {
  const items = data.dining.composition;
  draw('composition', 'chart-composition', hBar(
    items.map((i) => i.name),
    items.map((i) => +(i.share * 100).toFixed(1)),
    items.map((_, idx) => (idx === 0 ? COLOR.accent : COLOR.primary)),
    (ctx) => {
      const item = items[ctx.dataIndex];
      const resident = item.shareOfResidentTotal === null || item.shareOfResidentTotal === undefined
        ? '' : ` · 도민 전체 카드 소비의 ${pct(item.shareOfResidentTotal, 2)}`;
      return `${ctx.parsed.x}% · ${formatWon(item.amount)}${resident}`;
    },
    (v) => `${v}%`,
  ));
  const c = data.combined;
  const resident = data.dining.residentTotalAmount
    ? ` 막대에 마우스를 올리면 도민 전체 카드 소비(sub1, ${formatYm(c.ymFrom)}~${formatYm(c.ymTo)}) 대비 비중도 보입니다.`
    : '';
  $('c5-caption').textContent = `${periodLabel(data)} 합계 기준 · 세부업종 ${items.length}개.${resident}`;
};

const changeTable = (title, rows) => {
  if (!rows.length) return '';
  const body = rows.map((c) => `
    <tr>
      <td>${esc(c.name)}</td>
      <td class="num">${pct(c.shareFrom)} → ${pct(c.shareTo)}</td>
      <td class="num">${changeHtml(c.changeRate)}</td>
    </tr>`).join('');
  return `<table class="change-table">
    <caption>${title}</caption>
    <thead><tr><th scope="col">업종</th><th scope="col" class="num">구성비</th><th scope="col" class="num">증감률</th></tr></thead>
    <tbody>${body}</tbody>
  </table>`;
};

const renderChanges = (data) => {
  const { increases, decreases, minShareForRank } = data.dining;
  $('c6-unit').textContent = data.ymFrom === data.ymTo ? '' : `${shortYm(data.ymFrom)} → ${shortYm(data.ymTo)}`;
  if (data.ymFrom === data.ymTo) {
    $('change-tables').innerHTML = '<p class="bar-list__empty">시작 월과 끝 월이 같아 증감을 계산하지 않습니다.</p>';
  } else {
    $('change-tables').innerHTML = (changeTable('늘어난 업종', increases) + changeTable('줄어든 업종', decreases))
      || '<p class="bar-list__empty">증감을 비교할 업종이 없습니다.</p>';
  }
  $('c6-caption').textContent = `시작 월 대비 끝 월 소비 증감입니다. 기간 구성비 ${pct(minShareForRank, 0)} 미만 업종은 금액이 작아 증감률이 튀므로 뺐습니다. 단월 비교라 계절 영향이 섞입니다.`;
};

/* ───────── 2. 유입 대비 소비 (sub1 결합) ───────── */

const industryShare = (d, name) => {
  const found = d.industries.find((i) => i.name === name);
  return found ? found.share : null;
};

const renderCombined = (data) => {
  const c = data.combined;
  const notice = $('combined-notice');
  notice.hidden = !c.periodNote;
  notice.innerHTML = c.periodNote ? `<p><strong>결합 분석 기간</strong> ${esc(c.periodNote)}</p>` : '';
  $('combined-grid').hidden = !c.available;
  $('combined-scope').textContent = c.available
    ? `${scopeLabel()} 기준 · ${formatYm(c.ymFrom)}~${formatYm(c.ymTo)}`
    : '';
  if (!c.available) {
    if (charts.combined) { charts.combined.destroy(); delete charts.combined; }
    return;
  }

  // 1건당 소비 순위 막대: 축은 1건당 소비 하나만 두고, 차량 의존도가 낮은 곳은 회색 빗금으로만 구분한다.
  // (산점도는 두 축이 모두 비율이라 읽기 어려웠다. 1~3위가 모두 차량 의존 낮음이라, 그 아래 첫 진한 막대가 '차로 오는 곳 중 1위')
  const ranked = c.dongs.filter((d) => d.ranked);
  let items = ranked.length > SPEND_EACH * 2 ? [...ranked.slice(0, SPEND_EACH), ...ranked.slice(-SPEND_EACH)] : ranked;
  const picked = ranked.find((d) => d.dong === state.dong);
  if (picked && !items.includes(picked)) items = ranked.filter((d) => items.includes(d) || d === picked);
  const value = (d) => +(d.spendPerArrival / 1e4).toFixed(1);
  const dataset = (label, low, background) => ({
    label,
    data: items.map((d) => (d.lowVehicle === low ? value(d) : null)),
    backgroundColor: background,
    borderColor: items.map((d) => (d === picked ? COLOR.text : 'transparent')),
    borderWidth: items.map((d) => (d === picked ? 2 : 0)),
    borderRadius: 4,
    borderSkipped: 'start',
    maxBarThickness: 18,
    grouped: false,
  });
  draw('combined', 'chart-combined', {
    type: 'bar',
    data: {
      labels: items.map((d) => d.dong),
      datasets: [
        dataset('차로 오는 곳', false, COLOR.primary),   // 범례는 짧게, 설명은 캡션에
        dataset('차량 의존 낮음', true, hatch(COLOR.second)),
      ],
    },
    plugins: [barEndLabels],
    options: {
      indexAxis: 'y',
      maintainAspectRatio: false,
      animation: { duration: 250 },
      layout: { padding: { right: 44 } },   // 막대 끝 값 자리
      plugins: {
        legend: { position: 'bottom', labels: { boxWidth: 12, color: COLOR.text } },
        barEndLabels: { format: (v) => `${v}만` },
        tooltip: {
          filter: (ctx) => ctx.raw !== null,
          callbacks: {
            label: (ctx) => {
              const d = items[ctx.dataIndex];
              return [`1건당 ${manwon(d.spendPerArrival)} (${d.sigungu})`,
                `관광객 도착 ${formatNumber(d.touristArrivals)}건 · 차량 의존도 ${d.vehicleDependency ?? '-'}`,
                ...(d.lowVehicle ? ['차 없이 오는 방문객이 많아 1건당 소비가 부풀려질 수 있음'] : [])];
            },
          },
        },
      },
      scales: {
        x: { ...axis({ callback: (v) => `${v}만` }), beginAtZero: true },
        y: { grid: { display: false }, ticks: { color: COLOR.text } },
      },
    },
  });
  const shown = items.length < ranked.length ? `높은 곳·낮은 곳 각 ${SPEND_EACH}개입니다. ` : '';
  $('c9-caption').textContent = `${shown}1건당 소비 = 내국인 관광객 카드 소비(BC카드) ÷ 내비 관광객 도착. `
    + '회색 빗금은 차량 의존도가 낮은 곳(걸어서·대중교통으로 온 사람의 결제가 분자에만 들어감)이라 값이 부풀려질 수 있습니다.'
    + ` 차량 의존도 기준은 지역 조건과 상관없이 제주 전체(섬 제외) 하위 25%(${c.lowVehicleThreshold} 이하)입니다.`;
  renderSpendTable(data);
};

const renderSpendTable = (data) => {
  const c = data.combined;
  if (!c.available) return;
  const ranked = c.dongs.filter((d) => d.ranked);
  // 높은 곳은 1위부터, 낮은 곳은 꼴찌부터 SPEND_TABLE_ROWS 행만. 순위 번호는 전체 순위 그대로 둔다
  const rows = (spendOrder === 'high' ? ranked : [...ranked].reverse()).slice(0, SPEND_TABLE_ROWS);
  const row = (d, rank) => `
    <tr class="${[d.dong === state.dong ? 'is-selected' : '', rank ? '' : 'is-excluded'].join(' ').trim()}">
      <td class="num">${rank || '-'}</td>
      <td>${esc(d.dong)}${d.lowVehicle ? '<span class="tag" title="차량 의존도 하위 25%: 1건당 소비가 부풀려질 수 있음">차량 의존 낮음</span>' : ''}<small>${esc(d.sigungu)}${d.rankNote ? ` · ${esc(d.rankNote)}` : ''}</small></td>
      <td class="num spend-col">${manwon(d.spendPerArrival)}</td>
      <td class="num">${d.vehicleDependency === null ? '-' : d.vehicleDependency.toFixed(1)}</td>
      <td class="num">${pct(industryShare(d, '숙박업'))}</td>
      <td class="num">${pct(industryShare(d, '음식점업'))}</td>
    </tr>`;
  const order = new Map(ranked.map((d, i) => [d.dong, i + 1]));
  // 정렬 방향을 열 색(높은 곳 빨강·낮은 곳 파랑)과 머리글 화살표로 보여 준다
  const table = $('spend-table');
  table.classList.toggle('spend-table--high', spendOrder === 'high');
  table.classList.toggle('spend-table--low', spendOrder === 'low');
  $('spend-col').textContent = spendOrder === 'high' ? '1건당 소비 ▼' : '1건당 소비 ▲';
  $('spend-col').setAttribute('aria-sort', spendOrder === 'high' ? 'descending' : 'ascending');
  table.querySelector('tbody').innerHTML = rows.map((d) => row(d, order.get(d.dong))).join('')
    || '<tr><td colspan="6" class="bar-list__empty">결합할 읍면동이 없습니다.</td></tr>';
  $('c10-caption').textContent = `1건당 소비 = 내국인 관광객 카드 소비(BC카드, 가맹점 위치 기준) ÷ 내비 관광객 도착. `
    + `전체 ${ranked.length}곳 중 순위입니다. 카드 이용건수 ${formatNumber(c.minUseCount)}건 미만·섬 지역(${c.dongs.filter((d) => !d.ranked).map((d) => d.dong).join('·') || '없음'})은 순위에서 뺐습니다. `
    + '숙박·음식점 비중은 그 읍면동 관광객 카드 소비 중 업종 비중입니다.';
};

/* ───────── 2-2. 상권 분석 (sub3 결합) ─────────
 * 2026-09 한 달 스냅샷(sub3 상가정보 기준월). 조회 기간·지역 조건과 상관없이 제주 전체를 계산하고, 고른 읍면동만 진한 테두리로 표시한다.
 * 유형 = 관광객 비중(제주 전체보다 높음/낮음) × 도착 1만 건당 음식점 수(제주 전체보다 많음/적음). 계산은 백엔드가 한다.
 * 화면은 먼저 버튼으로 '관광객이 많은 동네 / 도민이 많은 동네'을 고르고, 그 안에서 음식점 많음·적음 두 색만 칠한다(4색을 한 번에 쓰지 않음).
 * 버튼으로 한쪽만 칠하므로 두 쪽 모두 위쪽 차트와 같은 규칙: 많음 빨강·적음 파랑(dataviz validate_palette.js 통과).
 * 고르지 않은 쪽은 연회색, 섬 지역은 회색. */

const SUPPLY_SIDE = {
  tourist: { label: '관광객이 많은 동네', short: '관광객 많음', dense: '#dc2626', few: '#2563eb' },
  local: { label: '도민이 많은 동네', short: '도민 많음', dense: '#dc2626', few: '#2563eb' },
};
const SUPPLY_OTHER = '#e5e7eb';      // 고르지 않은 쪽
const SUPPLY_EXCLUDED = '#cbd5e1';   // 섬 지역
const sideOf = (d) => (d.type === 'excluded' ? null : d.type.split('_')[0]);
const isDense = (d) => d.type.endsWith('_dense');
const supplyColor = (d) => {
  const side = sideOf(d);
  if (!side) return SUPPLY_EXCLUDED;
  if (side !== supplySide) return SUPPLY_OTHER;
  return isDense(d) ? SUPPLY_SIDE[side].dense : SUPPLY_SIDE[side].few;
};
const supplyLabel = (d, word = '음식점') => {
  const side = sideOf(d);
  if (!side) return '섬 지역(계산 안 함)';
  return `${SUPPLY_SIDE[side].short}·${word} ${isDense(d) ? '많음' : '적음'}`;
};

const SUPPLY_METRIC = {
  per10k: { value: (d) => d.storeDensity, fmt: (v) => `${Number(v).toFixed(v < 10 ? 1 : 0)}곳`, base: (s) => s.storeDensityJeju },   // 일식처럼 적은 칩은 소수 한 자리
  perStore: { value: (d) => (d.spendPerStore === null ? null : +(d.spendPerStore / 1e4).toFixed(1)), fmt: (v) => `${v}만`, base: () => null },
};

/** 막대 차트에 제주 전체 기준선(세로 점선)을 긋는다 */
const refLine = {
  id: 'refLine',
  afterDatasetsDraw(chart, _args, opts) {
    if (opts.value === null || opts.value === undefined) return;
    const { ctx, chartArea, scales } = chart;
    const x = scales.x.getPixelForValue(opts.value);
    if (x < chartArea.left || x > chartArea.right) return;
    ctx.save();
    ctx.strokeStyle = COLOR.muted;
    ctx.setLineDash([4, 3]);
    ctx.beginPath();
    ctx.moveTo(x, chartArea.top);
    ctx.lineTo(x, chartArea.bottom);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.font = '11px sans-serif';
    ctx.fillStyle = COLOR.muted;
    ctx.textAlign = 'left';
    ctx.fillText(opts.label || '', x + 4, chartArea.top - 6);   // 막대에 가리지 않게 차트 위 여백에 쓴다
    ctx.restore();
  },
};

/** 칩 이름에서 괄호 설명을 뺀 짧은 이름. 전체는 '음식점' */
const groupWord = (group) => (!group || group.code === 'all' ? '음식점' : group.name.replace(/\s*\(.*\)$/, ''));

/**
 * 고른 업종 칩 기준으로 본 상권 분석 값. 관광객 비중 축은 그대로 두고, 점포 수·도착 1만 건당 점포 수·유형·기준선만 칩 값으로 바꾼다.
 * 1곳당 관광객 소비(spendPerStore)는 카드 업종을 나눌 수 없어 늘 음식점 전체 값이다.
 */
const supplyView = (s) => {
  const group = s.groups.find((g) => g.code === supplyGroup) || s.groups[0];
  if (!group) return { ...s, group: { code: 'all', name: '전체' } };
  const byDong = new Map(group.dongs.map((g) => [g.dong, g]));
  return {
    ...s,
    group,
    storeDensityJeju: group.storeDensityJeju,
    dongs: s.dongs.map((d) => {
      const g = byDong.get(d.dong);
      return g ? { ...d, groupStores: g.stores, storeDensity: g.storeDensity, type: g.type } : d;
    }),
  };
};

/** 범례: 고른 쪽의 많음·적음 두 색 + 다른 쪽(연회색) + 섬 지역 */
const renderSupplyLegends = (word) => {
  const side = SUPPLY_SIDE[supplySide];
  const other = SUPPLY_SIDE[supplySide === 'tourist' ? 'local' : 'tourist'];
  const item = (color, text) => `<li class="chart-legend__item" style="--legend-color: ${color}">${esc(text)}</li>`;
  const map = [item(side.dense, `${word} 많음 (제주 전체보다)`), item(side.few, `${word} 적음`),
    item(SUPPLY_OTHER, `${other.label} (다른 버튼)`), item(SUPPLY_EXCLUDED, '섬 지역(계산 안 함)')].join('');
  $('supply-legend-map').innerHTML = map;
  $('supply-legend-density').innerHTML = [item(side.dense, `${word} 많음`), item(side.few, `${word} 적음`)].join('');
  $('supply-legend-store').innerHTML = [item(side.dense, '음식점 많음'), item(side.few, '음식점 적음')].join('');
};

const supplyTip = (d, s) => {
  const word = groupWord(s.group);
  const stores = d.groupStores ?? d.foodStores ?? 0;
  const rows = d.type === 'excluded'
    ? [`${word} ${formatNumber(stores)}곳 · 도착 ${formatNumber(d.arrivals)}건`, esc(d.note || '')]
    : [
      `관광객 비중 ${pct(d.touristShare)} (제주 ${pct(s.touristShareJeju)})`,
      `도착 1만 건당 ${word} ${d.storeDensity}곳 (제주 ${s.storeDensityJeju}곳)`,
      `${word} ${formatNumber(stores)}곳 · 도착 ${formatNumber(d.arrivals)}건`,
      `음식점 전체 1곳당 관광객 소비 ${d.spendPerStore === null ? '-' : manwon(d.spendPerStore)}`,
    ];
  return `<strong>${esc(d.dong)} <small>${esc(d.sigungu)}</small></strong>${esc(supplyLabel(d, word))}<br>${rows.join('<br>')}`;
};

const renderSupplyMap = (s) => {
  const svg = $('supply-map');
  const [w, h] = JEJU_MAP.viewBox;
  const { inset } = JEJU_MAP;
  const word = groupWord(s.group);
  svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
  const paths = s.dongs.filter((d) => JEJU_MAP.dongs[d.dong]).map((d) => {
    const selected = state.dong === d.dong;
    return `<path class="supply-map__dong${selected ? ' is-selected' : ''}" d="${JEJU_MAP.dongs[d.dong]}" fill="${supplyColor(d)}"`
      + ` data-dong="${esc(d.dong)}" tabindex="0" aria-label="${esc(`${d.dong}: ${supplyLabel(d, word)}`)}"></path>`;
  });
  // 고른 읍면동 테두리가 이웃에 가리지 않게 맨 뒤에 그린다
  paths.sort((a, b) => a.includes('is-selected') - b.includes('is-selected'));
  svg.innerHTML = `<rect class="supply-map__sea" x="0" y="0" width="${w}" height="${h}" rx="10"></rect>`
    + `<rect class="supply-map__inset" x="${inset.x}" y="${inset.y}" width="${inset.w}" height="${inset.h}" rx="6"></rect>`
    + `<text class="supply-map__note" x="${inset.x + 8}" y="${inset.y + inset.h - 7}">추자면(실제는 북쪽)</text>`
    + paths.join('');
};

const showSupplyTip = (target, event) => {
  const view = current ? supplyView(current.supply) : null;
  const d = view?.dongs.find((x) => x.dong === target.dataset.dong);
  const tip = $('supply-tip');
  if (!d) { tip.hidden = true; return; }
  tip.innerHTML = supplyTip(d, view);
  tip.hidden = false;
  const box = tip.parentElement.getBoundingClientRect();
  const rect = target.getBoundingClientRect();
  const x = event && event.clientX ? event.clientX - box.left : rect.left - box.left + rect.width / 2;
  const y = event && event.clientY ? event.clientY - box.top : rect.top - box.top + rect.height / 2;
  tip.style.left = `${Math.min(Math.max(x + 12, 0), box.width - tip.offsetWidth)}px`;
  tip.style.top = `${y + 16 + tip.offsetHeight > box.height ? y - tip.offsetHeight - 12 : y + 16}px`;
};

// 지표 두 개는 뜻이 달라 차트를 따로 그린다(per10k: 도착 1만 건당 음식점 수, perStore: 음식점 1곳당 관광객 소비)
const SUPPLY_CHART = { per10k: { key: 'supplyDensity', canvas: 'chart-supply-density', panel: 'c13' },
  perStore: { key: 'supplyStore', canvas: 'chart-supply-store', panel: 'c14' } };

/** 고른 쪽(관광객이 많은 동네 / 도민이 많은 동네) 읍면동만, 값 큰 순 */
const supplyRanked = (s, metric) => {
  const m = SUPPLY_METRIC[metric];
  return s.dongs.filter((d) => sideOf(d) === supplySide && m.value(d) !== null).sort((a, b) => m.value(b) - m.value(a));
};

const renderSupplyBars = (s, metric) => {
  const m = SUPPLY_METRIC[metric];
  const target = SUPPLY_CHART[metric];
  const items = supplyRanked(s, metric);
  const picked = items.find((d) => d.dong === state.dong);
  const base = m.base(s);
  const word = metric === 'per10k' ? groupWord(s.group) : '음식점';
  draw(target.key, target.canvas, {
    type: 'bar',
    data: {
      labels: items.map((d) => d.dong),
      datasets: [{
        data: items.map(m.value),
        backgroundColor: items.map(supplyColor),
        borderColor: items.map((d) => (d === picked ? COLOR.text : 'transparent')),
        borderWidth: items.map((d) => (d === picked ? 2 : 0)),
        borderRadius: 4,
        borderSkipped: 'start',
        maxBarThickness: 16,
      }],
    },
    plugins: [barEndLabels, refLine],
    options: {
      indexAxis: 'y',
      maintainAspectRatio: false,
      animation: { duration: 250 },
      layout: { padding: { right: 44, top: base === null ? 0 : 16 } },
      plugins: {
        legend: { display: false },
        barEndLabels: { format: m.fmt },
        refLine: { value: base, label: base === null ? '' : `제주 전체 ${m.fmt(base)}` },
        tooltip: { callbacks: { label: (ctx) => {
          const d = items[ctx.dataIndex];
          return [`${supplyLabel(d, word)} (${d.sigungu})`,
            `관광객 비중 ${pct(d.touristShare)} · ${word} ${formatNumber(metric === 'per10k' ? (d.groupStores ?? d.foodStores) : d.foodStores)}곳`,
            metric === 'per10k' ? `도착 1만 건당 ${word} ${d.storeDensity}곳` : `1곳당 관광객 소비 ${manwon(d.spendPerStore)}`];
        } } },
      },
      scales: {
        x: { ...axis({ callback: (v) => (metric === 'per10k' ? `${v}곳` : `${v}만`) }), beginAtZero: true },
        y: { grid: { display: false }, ticks: { color: COLOR.text } },
      },
    },
  });
  const side = `${SUPPLY_SIDE[supplySide].label} ${items.length}곳입니다. `;
  $(`${target.panel}-caption`).textContent = metric === 'per10k'
    ? `${side}도착 1만 건당 ${word} 수 = ${word} 점포 수 ÷ 내비 도착(관광객 + 도민) × 10,000. 점선 = 제주 전체(섬 제외). `
      + `적을수록 들어오는 차량에 비해 ${word}${josa(word, '이', '가')} 적다는 뜻입니다.`
      + (supplySide === 'tourist' ? ' 용담2동은 제주공항이 있어 도착이 많아 값이 낮게 나옵니다.' : '')
    : `${side}음식점 1곳당 관광객 소비 = 내국인 관광객 음식점업 카드 소비(sub1 BC카드, 이상치 뺌) ÷ 음식점 수, 한 달 값입니다. `
      + '카드 소비는 업종이 음식점업 하나뿐이라 한식·카페 등으로 나눌 수 없어, 업종 칩과 상관없이 음식점 전체 기준이고 막대 색도 음식점 전체 기준입니다. '
      + '카드 이용건수 30건 미만·섬 지역은 뺐습니다. 도민·외국인 결제는 들어 있지 않아 실제 매출이 아닙니다.';
};

const renderSupply = (data) => {
  const s = data.supply;
  $('supply-notice').hidden = s.available;
  $('supply-grid').hidden = !s.available;
  if (!s.available) {
    $('supply-notice').textContent = s.note || '상권 분석 자료가 없습니다.';
    $('supply-scope').textContent = '';
    return;
  }
  const ym = formatYm(s.yearMonth);
  $('supply-scope').textContent = `제주 전체 · ${ym} 한 달 기준(조회 기간과 무관)`;
  $('c12-unit').textContent = `${ym} 기준`;
  renderSupplyButtons(s);
  renderSupplyGroup(s);
};

const renderSupplyButtons = (s) => {
  $('supply-side').querySelectorAll('[data-side]').forEach((el) => {
    const on = el.dataset.side === supplySide;
    el.classList.toggle('segmented__btn--active', on);
    el.setAttribute('aria-pressed', String(on));
    const n = s.dongs.filter((d) => sideOf(d) === el.dataset.side).length;
    el.textContent = `${SUPPLY_SIDE[el.dataset.side].label} ${n}곳`;
  });
  $('supply-group').innerHTML = s.groups.map((g) => {
    const on = g.code === supplyGroup;
    return `<button type="button" class="segmented__btn${on ? ' segmented__btn--active' : ''}" data-group="${esc(g.code)}" aria-pressed="${on}"`
      + ` title="${esc(`${g.mclsNames.join('·')} ${formatNumber(g.storesJeju)}곳`)}">${esc(g.code === 'all' ? '전체' : groupWord(g))}</button>`;
  }).join('');
};

/** 관광객/도민 버튼이나 업종 칩이 바뀌면 지도·막대 2개·범례·인사이트·캡션을 다시 그린다 */
const renderSupplyGroup = (s) => {
  const view = supplyView(s);
  const word = groupWord(view.group);
  const ym = formatYm(s.yearMonth);
  $('supply-grid').dataset.side = supplySide;
  renderSupplyLegends(word);
  renderSupplyMap(view);
  renderSupplyBars(view, 'per10k');
  renderSupplyBars(s, 'perStore');
  $('c12-title').textContent = `읍면동 유형 지도 (${SUPPLY_SIDE[supplySide].label} × ${word} 수)`;
  $('c13-title').textContent = `도착 대비 ${word} 수`;
  setInsight('c12', insightSupplyMap(view));
  setInsight('c13', insightSupplyBars(view, 'per10k'));
  setInsight('c14', insightSupplyBars(s, 'perStore'));
  const what = view.group.code === 'all'
    ? `음식점 = sub3 상가정보 대분류 '음식' 점포 수`
    : `${word} = sub3 상가정보 음식 중분류 ${view.group.mclsNames.join('·')} 점포 수(제주 ${formatNumber(view.group.storesJeju)}곳)`;
  $('c12-caption').textContent = `관광객이 많은 동네 = 관광객 비중이 제주 전체(${pct(s.touristShareJeju)}, 섬 제외)보다 높은 곳, 도민이 많은 동네 = 낮은 곳(시내·시외와 상관없음). `
    + `${word} 많음·적음 = 도착 1만 건당 ${word} 수가 제주 전체(${view.storeDensityJeju}곳)보다 많은지 적은지. `
    + `${what}(${ym} 한 시점), 도착 = 내비 관광객 + 도민 도착(${ym}). `
    + '내비 이용자 표본이라 실제 방문자 수가 아니며, 지역 조건과 상관없이 제주 전체를 보여 주고 고른 읍면동은 진한 테두리로 표시합니다. '
    + JEJU_MAP.source;
};

/* ───────── 4. 외식물가 ───────── */

const renderExcludedMenus = (excluded) => {
  const box = $('excluded-menu-notice');
  box.hidden = !excluded.length;
  box.innerHTML = excluded
    .map((e) => `<p><strong>${esc(e.name)}은(는) 비교에서 제외했습니다.</strong> ${esc(e.reason)}</p>`).join('');
};

const renderPrice = (data) => {
  // 가격 지수 꺾은선 + 업종 소비 지수는 가격이 그대로인 메뉴가 많아 관계를 설명하지 못해, 시작 월 → 끝 월 가격 변화 막대로 바꿨다.
  const list = data.price.changes;
  const reach = Math.max(3, ...list.map((c) => Math.abs((c.changeRate || 0) * 100))) * 1.1;   // 가운데에서 한쪽 끝까지의 %
  const months = (c) => c.changedMonths.map(monthLabel).join('·');
  $('c7-unit').textContent = `${formatYm(data.ymFrom)} → ${formatYm(data.ymTo)}`;
  $('price-change-list').innerHTML = (list.length ? `
    <li class="bar-list__scale" aria-hidden="true"><span></span><span><span>−${reach.toFixed(0)}%</span><span>변동 없음</span><span>+${reach.toFixed(0)}%</span></span><span></span></li>` : '')
    + list.map((c) => {
      const rate = c.changeRate || 0;
      const width = (Math.abs(rate * 100) / reach * 50).toFixed(1);
      const moved = c.changedMonths.length > 0;
      const { text, cls } = change(rate);
      const label = moved ? `${months(c)} 변동` : '기간 내내 같은 가격';
      return `
    <li class="bar-list__item">
      <span class="bar-list__name">${esc(c.name)}<small>${label}</small></span>
      <span class="bar-list__track" role="img" aria-label="${esc(c.name)} 제주 가격 ${moved ? text : '변동 없음'}">
        ${rate ? `<span class="bar-list__fill bar-list__fill--${rate > 0 ? 'up' : 'down'}" style="width: ${width}%"></span>` : ''}
        <span class="bar-list__axis" aria-hidden="true"></span>
      </span>
      <span class="bar-list__value">${rate ? `<span class="${cls}">${text}</span>` : '변동 없음'}<small>${moved ? `${formatNumber(c.priceFirst)} → ` : ''}${formatNumber(c.priceLast)}원</small></span>
    </li>`;
    }).join('')
    || '<li class="bar-list__empty">비교할 메뉴가 없습니다.</li>';
  $('c7-caption').textContent = '제주 평균 가격(행정안전부 지방물가정보, 조사 업소 평균)의 시작 월 대비 끝 월 증감입니다. '
    + '"n월 변동"은 전월과 가격이 달라진 달입니다. 조사 업소 평균이라 업소 한두 곳의 가격 조정만으로도 값이 바뀔 수 있습니다.';
};

const renderCompare = (data) => {
  // 0부터 그리면 89~115%의 차이가 작아 보여, 다른 시도 평균(100%)을 가운데 선으로 두고 좌우로 그린다.
  const list = data.price.compare;
  const gaps = list.map((c) => (c.priceRatio - 1) * 100);
  const reach = Math.max(5, ...gaps.map(Math.abs)) * 1.1;   // 가운데에서 한쪽 끝까지의 %
  $('c8-unit').textContent = `${formatYm(data.ymTo)} 기준 · 다른 시도 평균 대비`;
  $('compare-list').innerHTML = (list.length ? `
    <li class="bar-list__scale" aria-hidden="true"><span></span><span><span>−${reach.toFixed(0)}%</span><span>평균</span><span>+${reach.toFixed(0)}%</span></span><span></span></li>` : '')
    + list.map((c, i) => {
      const gap = gaps[i];
      const width = (Math.abs(gap) / reach * 50).toFixed(1);
      const { text, cls } = change(c.priceRatio - 1);
      return `
    <li class="bar-list__item">
      <span class="bar-list__name">${esc(c.name)}<small>${formatNumber(c.jejuPrice)}원 · ${c.rank}위/${c.rankTotal}</small></span>
      <span class="bar-list__track" role="img" aria-label="${esc(c.name)} 제주 가격은 다른 시도 평균보다 ${text}">
        <span class="bar-list__fill bar-list__fill--${gap >= 0 ? 'up' : 'down'}" style="width: ${width}%"></span>
        <span class="bar-list__axis" aria-hidden="true"></span>
      </span>
      <span class="bar-list__value"><span class="${cls}">${text}</span><small>평균 ${formatNumber(c.othersAvg)}원</small></span>
    </li>`;
    }).join('')
    || '<li class="bar-list__empty">비교할 메뉴가 없습니다.</li>';
  $('c8-caption').textContent = '가운데 선 = 다른 시도 15개 평균. 오른쪽(빨강)은 제주가 비싼 메뉴, 왼쪽(파랑)은 싼 메뉴입니다. 순위는 16개 시도 중 비싼 순입니다. 시도마다 조사 업소가 달라 참고용으로 봅니다.';
};

/* ───────── 차트·표 아래 인사이트 한 줄 ─────────
 * AI 가 아니라 조회 결과 숫자로 만든 고정 문장이다(조건을 바꾸면 숫자가 따라 바뀐다).
 * 인과로 단정하지 않고 '가장 큰 곳, 차이, 변화'만 말한다. 계산할 수 없으면 비운다(빈 줄은 CSS 로 숨김). */

const setInsight = (id, text) => { $(`${id}-insight`).textContent = text || ''; };
const pp = (value) => `${value > 0 ? '+' : ''}${(value * 100).toFixed(1)}%p`;
const signed = (rate) => `${rate > 0 ? '+' : ''}${(rate * 100).toFixed(1)}%`;
const maxBy = (list, key) => list.reduce((a, b) => (key(b) > key(a) ? b : a));
const minBy = (list, key) => list.reduce((a, b) => (key(b) < key(a) ? b : a));
const josa = (word, withBatchim, without) => {
  const code = word.charCodeAt(word.length - 1) - 0xac00;
  if (code < 0 || code > 11171) return withBatchim;
  return code % 28 ? withBatchim : without;
};

const insightNavMonth = (data) => {
  const months = data.inflow.monthly;
  if (months.length < 2) return '';
  const top = maxBy(months, (m) => m.tourist);
  const low = minBy(months, (m) => m.tourist);
  const res = maxBy(months, (m) => m.resident);
  return `관광객 도착은 ${monthLabel(top.yearMonth)}(${formatNumber(top.tourist)}건)이 가장 많고 ${monthLabel(low.yearMonth)}의 `
    + `${(top.tourist / low.tourist).toFixed(1)}배입니다. 도민 도착은 ${monthLabel(res.yearMonth)}이 가장 많습니다.`;
};

const insightShare = (data) => {
  const ranked = data.inflow.byDong.filter((d) => d.touristShare !== null);
  if (ranked.length < 2) return '';
  const hi = ranked[0];
  const lo = ranked[ranked.length - 1];
  return `관광객 비중이 가장 높은 ${hi.dong}(${pct(hi.touristShare)})과 가장 낮은 ${lo.dong}(${pct(lo.touristShare)})은 `
    + `${pp(hi.touristShare - lo.touristShare).replace('+', '')} 차이가 납니다.`;
};

const insightSeason = (data) => {
  const list = data.inflow.seasonality;
  if (!list.length) return '';
  const winter = list.filter((s) => seasonOf(s.maxMonth) === 'winter');
  const summer = list.filter((s) => seasonOf(s.maxMonth) === 'summer');
  const noted = winter.filter((s) => s.note);
  if (noted.length) {
    const reasons = noted.map((s) => `${s.dong}(${s.ratio.toFixed(2)}배)은 ${s.note}`).join('. ');
    return `상위 ${list.length}곳 중 겨울형은 ${winter.map((s) => s.dong).join('·')}, 여름형은 ${summer.length}곳입니다. ${reasons}.`;
  }
  return `상위 ${list.length}곳 중 겨울형 ${winter.length}곳, 여름형 ${summer.length}곳입니다. `
    + `가장 크게 몰리는 ${list[0].dong}은 ${monthLabel(list[0].maxMonth)}에 ${monthLabel(list[0].minMonth)}의 ${list[0].ratio.toFixed(2)}배입니다.`;
};

const insightSpendBar = (data) => {
  const c = data.combined;
  if (!c.available) return '';
  const ranked = c.dongs.filter((d) => d.ranked);
  const car = ranked.filter((d) => !d.lowVehicle);
  if (!car.length) return '';
  const top = car[0];
  const low = car[car.length - 1];
  const inflated = ranked.slice(0, ranked.indexOf(top));
  const head = inflated.length ? `${inflated.map((d) => d.dong).join('·')}${josa(inflated[inflated.length - 1].dong, '은', '는')} 차량 의존도가 낮아 빼고 보면, ` : '';
  return `${head}차로 오는 곳 중 1건당 소비 1위는 ${top.dong}(${manwon(top.spendPerArrival)})이고 `
    + `가장 낮은 ${low.dong}(${manwon(low.spendPerArrival)})의 ${(top.spendPerArrival / low.spendPerArrival).toFixed(1)}배입니다.`;
};

const insightSpendTable = (data) => {
  const c = data.combined;
  if (!c.available) return '';
  const ranked = c.dongs.filter((d) => d.ranked);
  const share = (d, name) => industryShare(d, name) ?? -1;
  const lodging = maxBy(ranked, (d) => share(d, '숙박업'));
  const food = maxBy(ranked, (d) => share(d, '음식점업'));
  if (share(lodging, '숙박업') < 0) return '';
  return `관광객 카드 소비 중 숙박 비중은 ${lodging.dong}(${pct(share(lodging, '숙박업'))}), `
    + `음식점 비중은 ${food.dong}(${pct(share(food, '음식점업'))})이 가장 높습니다.`;
};

const insightSpendMonth = (data) => {
  const months = data.dining.monthly.filter((m) => m.vsAvgRate !== null);
  if (months.length < 2) return '';
  const hi = maxBy(months, (m) => m.vsAvgRate);
  const lo = minBy(months, (m) => m.vsAvgRate);
  return `도민 외식 소비는 ${monthLabel(hi.yearMonth)}이 월평균보다 ${signed(hi.vsAvgRate)}로 가장 많고, `
    + `${monthLabel(lo.yearMonth)}이 ${signed(lo.vsAvgRate)}로 가장 적습니다.`;
};

const insightSupplyMap = (s) => {
  if (!s.available) return '';
  const word = groupWord(s.group);
  const side = SUPPLY_SIDE[supplySide];
  const mine = s.dongs.filter((d) => sideOf(d) === supplySide);
  if (!mine.length) return '';
  const few = mine.filter((d) => !isDense(d));
  if (!few.length) return `${side.label} ${mine.length}곳은 모두 도착 대비 ${word}${josa(word, '이', '가')} 제주 전체보다 많습니다.`;
  const least = minBy(few, (d) => d.storeDensity);
  const digits = s.storeDensityJeju < 10 ? 1 : 0;   // 일식·중식처럼 점포가 적은 칩은 소수 한 자리
  return `${side.label} ${mine.length}곳 중 도착 대비 ${word}${josa(word, '이', '가')} 적은 곳은 ${few.length}곳입니다. `
    + `가장 적은 ${least.dong}${josa(least.dong, '은', '는')} 도착 1만 건당 ${word} ${least.storeDensity.toFixed(digits)}곳으로 제주 전체(${s.storeDensityJeju.toFixed(digits)}곳)의 ${(least.storeDensity / s.storeDensityJeju * 100).toFixed(0)}% 수준입니다.`;
};

const insightSupplyBars = (s, metric) => {
  if (!s.available) return '';
  const m = SUPPLY_METRIC[metric];
  const ranked = supplyRanked(s, metric);
  if (ranked.length < 2) return '';
  const hi = ranked[0];
  const lo = ranked[ranked.length - 1];
  const where = `${SUPPLY_SIDE[supplySide].label} 중 `;
  if (metric === 'per10k') {
    const word = groupWord(s.group);
    if (!m.value(lo)) return `${where}도착 1만 건당 ${word}${josa(word, '은', '는')} ${hi.dong}(${m.fmt(m.value(hi))})이 가장 많고, ${ranked.filter((d) => !m.value(d)).map((d) => d.dong).join('·')}에는 없습니다.`;
    return `${where}도착 1만 건당 ${word}${josa(word, '은', '는')} ${hi.dong}(${m.fmt(m.value(hi))})이 가장 많고 ${lo.dong}(${m.fmt(m.value(lo))})이 가장 적어 ${(m.value(hi) / m.value(lo)).toFixed(1)}배 차이입니다.`;
  }
  return `${where}음식점 1곳당 관광객 소비는 ${hi.dong}이 ${manwon(hi.spendPerStore)}으로 가장 크고, ${lo.dong}(${manwon(lo.spendPerStore)})의 ${(m.value(hi) / m.value(lo)).toFixed(1)}배입니다.`;
};

const insightComposition = (data) => {
  const items = data.dining.composition;
  if (!items.length) return '';
  const top3 = items.slice(0, 3);
  const sum = top3.reduce((a, b) => a + b.share, 0);
  return `${items[0].name}${josa(items[0].name, '이', '가')} ${pct(items[0].share)}로 가장 크고, 상위 3개 업종(${top3.map((i) => i.name).join('·')})이 ${pct(sum)}를 차지합니다.`;
};

const insightChanges = (data) => {
  if (data.ymFrom === data.ymTo) return '';
  const { increases, decreases } = data.dining;
  const parts = [];
  if (increases.length) parts.push(`가장 많이 늘어난 업종은 ${increases[0].name}(${signed(increases[0].changeRate)})`);
  if (decreases.length) parts.push(`가장 많이 줄어든 업종은 ${decreases[0].name}(${signed(decreases[0].changeRate)})`);
  return parts.length ? `${shortYm(data.ymFrom)} → ${shortYm(data.ymTo)} ${parts.join(', ')}입니다.` : '';
};

const insightPrice = (data) => {
  const list = data.price.changes;
  if (!list.length) return '';
  const moved = list.filter((c) => c.changedMonths.length);
  if (!moved.length) return `${list.length}개 메뉴 모두 기간 내내 제주 가격이 같습니다.`;
  const parts = moved.map((c) => `${c.name} ${signed(c.changeRate)}`);
  return `${list.length}개 메뉴 중 ${moved.length}개만 제주 가격이 바뀌었습니다(${parts.join(', ')}). 나머지 ${list.length - moved.length}개는 기간 내내 같은 가격입니다.`;
};

const insightCompare = (data) => {
  const list = data.price.compare;
  if (!list.length) return '';
  const hi = maxBy(list, (c) => c.priceRatio);
  const lo = minBy(list, (c) => c.priceRatio);
  const pricier = list.filter((c) => c.priceRatio > 1).length;
  return `${list.length}개 메뉴 중 ${pricier}개가 다른 시도 평균보다 비쌉니다. 가장 비싼 ${hi.name}${josa(hi.name, '은', '는')} ${signed(hi.priceRatio - 1)}, `
    + `가장 싼 ${lo.name}${josa(lo.name, '은', '는')} ${signed(lo.priceRatio - 1)}입니다.`;
};

const renderPanelInsights = (data) => {
  setInsight('c1', insightNavMonth(data));
  setInsight('c2', insightShare(data));
  setInsight('c3', insightSeason(data));
  setInsight('c9', insightSpendBar(data));
  setInsight('c10', insightSpendTable(data));
  setInsight('c4', insightSpendMonth(data));
  setInsight('c5', insightComposition(data));
  setInsight('c6', insightChanges(data));
  setInsight('c7', insightPrice(data));
  setInsight('c8', insightCompare(data));
};

/* ───────── 인사이트 ───────── */

// 인사이트는 버튼 없이 바로 보여 준다(2026-12-22 강사 피드백, sub1 과 같은 방식). AI 서버는 팀 토큰 하나를 팀 전체가 1분 10회로 나눠 쓰므로
// - 조건이 바뀌면 INSIGHT_WAIT_MS 동안 기다렸다가 마지막 조건으로 한 번만 부르고(연달아 바꿔도 한 번),
// - 같은 조건의 결과는 백엔드가 보관해 두었다가 다시 준다(common/insight.py create_insight_cached). 「다시 만들기」만 refresh=true.
const INSIGHT_WAIT_MS = 1000;   // 다섯 주제 공통 1초 (2026-12-22 팀 결정 C4, 전에는 0.8초)
const INSIGHT_BUTTON = { idle: '다시 만들기', done: '다시 만들기', loading: '만드는 중…' };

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
  insightArea.innerHTML = '<p class="insight-card__status">지금 조건(기간 · 시 · 읍면동)으로 AI 인사이트를 만들고 있습니다…</p>'
    + '<p class="insight-card__notice">처음 만드는 조건은 응답까지 10초 안팎 걸립니다. 한 번 만든 조건은 바로 보여 줍니다.</p>';
  setInsightButton('loading');
};

// 차트 데이터를 불러오지 못하면 인사이트도 만들지 않는다(근거가 같은 집계값이라 어차피 실패한다).
const showInsightSkipped = () => {
  insightArea.setAttribute('aria-busy', 'false');
  insightArea.innerHTML = '<p class="insight-card__status">데이터를 불러오지 못해 AI 인사이트를 만들지 않았습니다. 「다시 만들기」로 다시 시도할 수 있습니다.</p>';
  setInsightButton('idle');
};

// AI 가 **굵게** 로 감싼 곳을 <strong> 으로 바꾼다. renderInsight 가 이미 HTML 을 이스케이프한 뒤라 안전하고, 짝이 안 맞는 ** 는 지운다.
const boldInsight = (container) => {
  container.querySelectorAll('.insight-card__summary, .insight-card__list li').forEach((el) => {
    el.innerHTML = el.innerHTML.replace(/\*\*([^*\n]+?)\*\*/g, '<strong>$1</strong>').replace(/\*\*/g, '');
  });
};

let insightSeq = 0;
const loadInsight = async ({ refresh = false } = {}) => {
  const seq = ++insightSeq;
  const basis = current ? `${periodLabel(current)} · ${scopeLabel()}` : scopeLabel();
  $('insight-error').hidden = true;
  $('insight-basis').hidden = true;
  setInsightButton('loading');
  renderInsight(insightArea, { state: 'loading' });
  try {
    const data = await api.getInsight('/api/sub2/insight', { ...conditionParams(), ...(refresh ? { refresh: 'true' } : {}) });
    if (seq !== insightSeq) return;   // 그사이 조건이 바뀌었으면 옛 조건의 결과는 버린다
    renderInsight(insightArea, { state: 'done', data });
    boldInsight(insightArea);
    $('insight-basis').textContent = `기준: ${basis}`;
    $('insight-basis').hidden = false;
    setInsightButton('done');
  } catch (error) {
    if (seq !== insightSeq) return;
    insightArea.innerHTML = '';
    insightArea.setAttribute('aria-busy', 'false');
    $('insight-error-code').textContent = error.status ? `오류 · ${error.status}` : '연결 실패';
    $('insight-error-text').textContent = typeof error.detail === 'string' ? error.detail : error.message;
    $('insight-error').hidden = false;
    setInsightButton('idle');
  }
};

// 조건이 바뀌면: 만들던 인사이트는 버리고(insightSeq 증가), 보이던 인사이트는 지운 뒤 곧 만든다고 안내한다.
const resetInsight = () => {
  insightSeq += 1;
  showInsightWaiting();
};
// 차트를 그린 뒤 부른다. 잠깐 기다리는 사이 조건이 또 바뀌면 앞의 예약은 취소되고 마지막 조건 한 번만 부른다.
const scheduleInsight = debounce(() => loadInsight(), INSIGHT_WAIT_MS);

/* ───────── 질문하기 (공통 컴포넌트 js/common/chat.js) ───────── */

const chat = initChat($('chat-area'), {
  endpoint: '/api/sub2/chat',
  getContext: () => conditionParams(),
  getContextLabel: () => (current ? `${periodLabel(current)} · ${scopeLabel()}` : scopeLabel()),
  suggestions: ['관광객이 들어온 만큼 많이 쓰는 동네는?', '도민 외식에서 늘어난 업종은?', '제주가 비싼 메뉴는 뭐야?'],
  placeholder: '예: 성수기에 관광객이 몰리는 곳은? (Enter 보내기, Shift+Enter 줄바꿈)',
});

/* ───────── 조건 UI ───────── */

const fillPeriod = () => {
  const html = options.yearMonths.map((ym) => `<option value="${ym}">${formatYm(ym)}</option>`).join('');
  $('from-select').innerHTML = html;
  $('to-select').innerHTML = html;
  state.ymFrom = options.yearMonths[0];
  state.ymTo = options.yearMonths[options.yearMonths.length - 1];
  $('from-select').value = state.ymFrom;
  $('to-select').value = state.ymTo;
};

const fillSigungu = () => {
  $('sigungu-group').innerHTML = options.sigungus.map((name) => {
    const on = name === state.sigungu;
    return `<button type="button" class="segmented__btn${on ? ' segmented__btn--active' : ''}" data-sigungu="${esc(name)}" aria-pressed="${on}">${name === '전체' ? '제주 전체' : esc(name)}</button>`;
  }).join('');
};

const fillDongSelect = () => {
  const dongs = options.dongs.filter((dong) => state.sigungu === '전체' || dong.sigungu === state.sigungu);
  $('dong-select').innerHTML = ['전체', ...dongs.map((dong) => dong.name)]
    .map((name) => `<option value="${esc(name)}">${name === '전체' ? '읍면동 전체' : esc(name)}</option>`).join('');
  $('dong-select').value = dongs.some((dong) => dong.name === state.dong) ? state.dong : '전체';
  state.dong = $('dong-select').value;
};

/* ───────── 조회 ───────── */

const showSummaryError = (error) => {
  const detail = error.detail && typeof error.detail === 'string' ? ` ${error.detail}` : '';
  $('summary-error-text').textContent = `${error.message}${detail}`;
  $('summary-error').hidden = false;
};

const renderFooter = (data) => {
  $('foot-source').textContent = '출처: 제주관광빅데이터플랫폼(내비게이션 도착, 제주 소비 음식점 세부, 지역별 소비 BC카드, 지역별 방문객 SKT), '
    + `행정안전부 지방물가정보(외식비, 원출처 국가데이터처) · 기간 ${periodLabel(data)}`;
  $('foot-notes').innerHTML = data.notes.map((note) => `<li>${esc(note)}</li>`).join('');
};

let summarySeq = 0;
const render = async () => {
  const seq = ++summarySeq;
  $('summary-error').hidden = true;
  resetInsight();   // 옛 조건의 인사이트가 남지 않게 바로 지우고 「만드는 중」 안내를 보인다
  try {
    const data = await api.get('/api/sub2/summary', conditionParams());
    if (seq !== summarySeq) return;   // 더 새로운 조회가 있으면 버린다
    current = data;
    $('inflow-scope').textContent = `${scopeLabel()} 기준`;
    $('dining-scope').textContent = data.dining.scopeNote;
    $('price-scope').textContent = data.price.scopeNote;
    renderKpis(data);
    renderNavMonth(data);
    renderShare(data);
    renderSeason(data);
    renderCombined(data);
    renderSupply(data);
    renderSpendMonth(data);
    renderComposition(data);
    renderChanges(data);
    renderExcludedMenus(data.price.excludedMenus);
    renderPrice(data);
    renderCompare(data);
    renderPanelInsights(data);
    renderFooter(data);
  } catch (error) {
    if (seq !== summarySeq) return;
    showSummaryError(error);
    showInsightSkipped();
    return;
  }
  chat.reset();   // 조건이 바뀌면 근거 데이터가 달라지므로 대화를 새로 시작한다
  scheduleInsight();   // 인사이트는 버튼 없이 자동으로(2026-12-22 강사 피드백)
};

const bindEvents = () => {
  $('from-select').addEventListener('change', (event) => {
    state.ymFrom = event.target.value;
    if (state.ymFrom > state.ymTo) { state.ymTo = state.ymFrom; $('to-select').value = state.ymTo; }
    render();
  });
  $('to-select').addEventListener('change', (event) => {
    state.ymTo = event.target.value;
    if (state.ymTo < state.ymFrom) { state.ymFrom = state.ymTo; $('from-select').value = state.ymFrom; }
    render();
  });
  $('sigungu-group').addEventListener('click', (event) => {
    const button = event.target.closest('[data-sigungu]');
    if (!button || button.dataset.sigungu === state.sigungu) return;
    state.sigungu = button.dataset.sigungu;
    fillSigungu();
    fillDongSelect();
    render();
  });
  $('dong-select').addEventListener('change', (event) => { state.dong = event.target.value; render(); });
  $('spend-order').addEventListener('click', (event) => {
    const button = event.target.closest('[data-order]');
    if (!button || button.dataset.order === spendOrder) return;
    spendOrder = button.dataset.order;
    $('spend-order').querySelectorAll('[data-order]').forEach((el) => {
      const on = el === button;
      el.classList.toggle('segmented__btn--active', on);
      el.setAttribute('aria-pressed', String(on));
    });
    if (current) renderSpendTable(current);
  });
  $('supply-group').addEventListener('click', (event) => {
    const button = event.target.closest('[data-group]');
    if (!button || button.dataset.group === supplyGroup || !current) return;
    supplyGroup = button.dataset.group;
    renderSupplyButtons(current.supply);
    renderSupplyGroup(current.supply);
  });
  $('supply-side').addEventListener('click', (event) => {
    const button = event.target.closest('[data-side]');
    if (!button || button.dataset.side === supplySide || !current) return;
    supplySide = button.dataset.side;
    renderSupplyButtons(current.supply);
    renderSupplyGroup(current.supply);
  });
  // 지도: 마우스·키보드 포커스 모두 같은 툴팁(이벤트 위임)
  const map = $('supply-map');
  map.addEventListener('mousemove', (event) => {
    const path = event.target.closest('[data-dong]');
    if (path) showSupplyTip(path, event); else $('supply-tip').hidden = true;
  });
  map.addEventListener('mouseleave', () => { $('supply-tip').hidden = true; });
  map.addEventListener('focusin', (event) => { const path = event.target.closest('[data-dong]'); if (path) showSupplyTip(path); });
  map.addEventListener('focusout', () => { $('supply-tip').hidden = true; });
  $('filter-form').addEventListener('submit', (event) => { event.preventDefault(); render(); });
  $('insight-refresh').addEventListener('click', () => loadInsight({ refresh: true }));   // 다시 만들기: 보관 결과 대신 새로
  $('insight-retry').addEventListener('click', () => loadInsight());   // 실패는 보관하지 않으므로 그냥 다시 부르면 새로 만든다
  $('summary-retry').addEventListener('click', render);
};

const init = async () => {
  initLayout('sub2');
  try {
    options = await api.get('/api/sub2/options');
  } catch (error) {
    showSummaryError(error);
    return;
  }
  fillPeriod();
  fillSigungu();
  fillDongSelect();
  renderExcludedMenus(options.excludedMenus);
  bindEvents();
  render();
};

init();
