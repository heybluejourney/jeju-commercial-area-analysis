/**
 * sub2 상세 대시보드 (도민 외식·유입 패턴, 1단계 단독판).
 * - 차트(/api/sub2/summary)와 인사이트(/api/sub2/insight)는 따로 불러온다: 인사이트가 실패(502)해도 차트는 보여야 한다.
 * - 비중·증감률·지수·순위·제외 규칙은 백엔드(services/sub2.py)가 계산하고, 화면은 응답을 그리기만 한다.
 * - 시·읍면동 조건은 유입 패턴(내비)에만 걸린다. 외식 소비·외식물가는 제주 전체 값이라 영역 제목 옆에 범위를 표시한다.
 * - 응답의 비중·증감률은 0~1 비율, 지수는 시작 월 = 100 이다.
 */

import { initLayout } from '../common/layout.js';
import { api } from '../common/api.js';
import { initChat } from '../common/chat.js';
import { renderInsight, formatNumber, formatWon, formatYm, debounce } from '../common/utils.js';

const SHARE_TOP = 10;   // 관광객 비중 막대 개수

const COLOR = {
  primary: '#0f766e',
  accent: '#f97316',
  second: '#94a3b8',    // 비교 계열(도민 도착, 업종 소비 지수)
  grid: '#eef0f3',
  text: '#1f2933',
  muted: '#616e7c',
};

const $ = (id) => document.getElementById(id);
const insightArea = $('insight-area');
const state = { ymFrom: '', ymTo: '', sigungu: '전체', dong: '전체', menu: '' };
const charts = {};
let options = null;      // /api/sub2/options 응답
let current = null;      // 마지막으로 그린 /api/sub2/summary 응답
let shareOrder = 'high';

/* ───────── 포맷 ───────── */

const esc = (text) => String(text)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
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
const conditionParams = () => ({ ...state, menu: state.menu || undefined });

/* ───────── KPI ───────── */

const setKpi = (n, value, subHtml) => {
  $(`kpi${n}-value`).textContent = value;
  $(`kpi${n}-sub`).innerHTML = subHtml;
};

const renderKpis = (data) => {
  const { kpi } = data;
  const tourist = kpi.touristArrivals;
  setKpi(1, `${formatNumber(tourist.value)}건`,
    `${formatYm(tourist.yearMonth)} · 전월 대비 ${changeHtml(tourist.changeRate)} · ${esc(scopeLabel())}`);

  const top = kpi.topTouristShareDong;
  if (top) {
    setKpi(2, top.dong, `관광객 비중 ${pct(top.touristShare)} · ${esc(top.sigungu)} · ${periodLabel(data)}`);
  } else {
    setKpi(2, '-', '비중을 계산할 읍면동이 없습니다(섬 지역은 제외)');
  }

  const spend = kpi.diningSpend;
  setKpi(3, formatWon(spend.value), `${formatYm(spend.yearMonth)} · 전월 대비 ${changeHtml(spend.changeRate)} · 제주 전체`);

  const menu = kpi.priciestMenu;
  if (menu) {
    setKpi(4, menu.name, `다른 시도 평균의 ${pct(menu.priceRatio)} · ${formatNumber(menu.jejuPrice)}원 vs ${formatNumber(menu.othersAvg)}원`);
  } else {
    setKpi(4, '-', '비교할 메뉴가 없습니다');
  }
};

/* ───────── 차트 공통 ───────── */

const draw = (key, canvasId, config) => {
  if (charts[key]) charts[key].destroy();
  charts[key] = new Chart($(canvasId), config);
};

const axis = (extra = {}) => ({
  grid: { color: COLOR.grid }, border: { display: false }, ticks: { color: COLOR.muted, ...extra },
});

const hBar = (labels, values, colors, tooltipLabel, tickFormat) => ({
  type: 'bar',
  data: { labels, datasets: [{ data: values, backgroundColor: colors, borderRadius: 4, maxBarThickness: 20 }] },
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

/* ───────── 1. 유입 패턴 ───────── */

const renderNavMonth = (data) => {
  const months = data.inflow.monthly;
  const noted = months.map((m) => Boolean(m.note));
  draw('navMonth', 'chart-nav-month', {
    type: 'line',
    data: {
      labels: months.map((m) => monthLabel(m.yearMonth)),
      datasets: [
        { label: '관광객', data: months.map((m) => m.tourist), borderColor: COLOR.primary, backgroundColor: COLOR.primary, tension: 0.25 },
        {
          label: '도민',
          data: months.map((m) => m.resident),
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
        tooltip: {
          callbacks: {
            label: (ctx) => `${ctx.dataset.label} ${formatNumber(ctx.parsed.y)}건`,
            footer: (items) => {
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
  $('c1-caption').textContent = [`${scopeLabel()} 기준 · 내비 이용자 표본이라 실제 방문자 수가 아닙니다.`, ...notes].join(' ');
};

const renderShare = (data) => {
  const ranked = data.inflow.byDong.filter((d) => d.touristShare !== null);
  const items = shareOrder === 'high' ? ranked.slice(0, SHARE_TOP) : ranked.slice(-SHARE_TOP).reverse();
  const highlight = state.dong !== '전체' ? items.findIndex((d) => d.dong === state.dong) : 0;
  draw('share', 'chart-share', hBar(
    items.map((d) => d.dong),
    items.map((d) => +(d.touristShare * 100).toFixed(1)),
    items.map((_, i) => (i === highlight ? COLOR.accent : COLOR.primary)),
    (ctx) => {
      const d = items[ctx.dataIndex];
      return `관광객 비중 ${ctx.parsed.x}% (관광객 ${formatNumber(d.tourist)}건 · 도민 ${formatNumber(d.resident)}건)`;
    },
    (v) => `${v}%`,
  ));
  $('c2-title').textContent = `읍면동별 관광객 비중 ${shareOrder === 'high' ? '높은' : '낮은'} 곳`;
  const excluded = data.inflow.byDong.filter((d) => d.excludedReason);
  const excludedText = excluded.length
    ? ` 순위에서 뺀 곳: ${excluded.map((d) => `${d.dong}(${d.excludedReason})`).join(', ')}.`
    : '';
  $('c2-caption').textContent = `관광객 비중 = 관광객 도착 ÷ (관광객 + 도민 도착). 도민은 내비를 덜 써서 비중이 실제보다 높게 나옵니다.${excludedText}`;
};

const renderSeason = (data) => {
  const list = data.inflow.seasonality;
  const max = Math.max(2, ...list.map((s) => s.ratio)) * 1.05;
  $('season-list').innerHTML = list.map((s, i) => `
    <li class="bar-list__item${i === 0 ? ' bar-list__item--top' : ''}">
      <span class="bar-list__name">${esc(s.dong)}<small>${esc(s.sigungu)}</small></span>
      <span class="bar-list__track" role="img" aria-label="${esc(s.dong)} 계절 변동폭 ${s.ratio.toFixed(2)}배">
        <span class="bar-list__fill" style="width: ${(s.ratio / max * 100).toFixed(1)}%"></span>
      </span>
      <span class="bar-list__value">${s.ratio.toFixed(2)}배<small>${monthLabel(s.maxMonth)} 최대 · ${monthLabel(s.minMonth)} 최소</small></span>
    </li>`).join('')
    || '<li class="bar-list__empty">기간이 2개월 이상이고 관광객 도착이 기준 이상인 읍면동이 없습니다.</li>';
  $('c3-caption').textContent = `관광객 도착이 가장 많은 달 ÷ 가장 적은 달. 클수록 성수기에 몰리는 곳입니다. 기간 관광객 도착 ${formatNumber(data.inflow.seasonalityMinArrivals)}건 미만인 읍면동과 섬 지역은 뺐습니다.`;
};

/* ───────── 2. 도민 외식 구성 ───────── */

const renderSpendMonth = (data) => {
  const months = data.dining.monthly;
  draw('spendMonth', 'chart-spend-month', {
    type: 'bar',
    data: {
      labels: months.map((m) => monthLabel(m.yearMonth)),
      datasets: [{
        data: months.map((m) => +(m.amount / 1e8).toFixed(1)),
        backgroundColor: months.map((_, i) => (i === months.length - 1 ? COLOR.accent : COLOR.primary)),
        borderRadius: 4,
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
            label: (ctx) => `${formatWon(months[ctx.dataIndex].amount)} · 전월 대비 ${change(months[ctx.dataIndex].changeRate).text}`,
          },
        },
      },
      scales: { x: { grid: { display: false }, ticks: { color: COLOR.muted } }, y: axis({ callback: (v) => formatNumber(v) }) },
    },
  });
  const last = months[months.length - 1];
  $('c4-caption').innerHTML = `${formatYm(last.yearMonth)} ${formatWon(last.amount)} · 전월 대비 ${changeHtml(last.changeRate)} · 제주 전체, BC카드 도민·개인 결제`;
};

const renderComposition = (data) => {
  const items = data.dining.composition;
  draw('composition', 'chart-composition', hBar(
    items.map((i) => i.name),
    items.map((i) => +(i.share * 100).toFixed(1)),
    items.map((_, idx) => (idx === 0 ? COLOR.accent : COLOR.primary)),
    (ctx) => `${ctx.parsed.x}% · ${formatWon(items[ctx.dataIndex].amount)}`,
    (v) => `${v}%`,
  ));
  $('c5-caption').textContent = `${periodLabel(data)} 합계 기준 · 세부업종 ${items.length}개`;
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

/* ───────── 3. 외식물가 대비 소비 ───────── */

const renderExcludedMenus = (excluded) => {
  const box = $('excluded-menu-notice');
  box.hidden = !excluded.length;
  box.innerHTML = excluded
    .map((e) => `<p><strong>${esc(e.name)}은(는) 비교에서 제외했습니다.</strong> ${esc(e.reason)}</p>`).join('');
};

const renderPrice = (data) => {
  const { menu, trend } = data.price;
  draw('price', 'chart-price', {
    type: 'line',
    data: {
      labels: trend.map((t) => monthLabel(t.yearMonth)),
      datasets: [
        { label: `${menu.name} 제주 가격 지수`, data: trend.map((t) => t.priceIndex), borderColor: COLOR.accent, backgroundColor: COLOR.accent, tension: 0.2 },
        { label: `${menu.industryName} 소비 지수`, data: trend.map((t) => t.spendIndex), borderColor: COLOR.primary, backgroundColor: COLOR.primary, tension: 0.2 },
      ],
    },
    options: {
      maintainAspectRatio: false,
      animation: { duration: 250 },
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { position: 'bottom', labels: { boxWidth: 12, color: COLOR.text } },
        tooltip: {
          callbacks: {
            label: (ctx) => `${ctx.dataset.label} ${ctx.parsed.y === null ? '-' : ctx.parsed.y.toFixed(1)}`,
            footer: (items) => {
              const t = trend[items[0].dataIndex];
              return `제주 ${formatNumber(t.jejuPrice)}원 · 다른 시도 평균 ${formatNumber(t.othersAvg)}원`;
            },
          },
        },
      },
      scales: { x: { grid: { display: false }, ticks: { color: COLOR.muted } }, y: axis() },
    },
  });
  const note = menu.mappingNote ? ` 연결 근거: ${menu.mappingNote}.` : '';
  const auto = state.menu ? '' : ' (메뉴를 고르지 않아 기간 중 제주 가격 변동이 가장 큰 메뉴를 보여 줍니다)';
  $('c7-caption').textContent = `시작 월 = 100. ${menu.name} → ${menu.industryName} 연결은 팀 확정 전 제안안이고, 같은 업종에 연결된 메뉴는 소비 지수가 같습니다.${note} 두 선이 함께 움직여도 원인이라고 단정할 수 없습니다.${auto}`;
};

const renderCompare = (data) => {
  const list = data.price.compare;
  const max = Math.max(1.2, ...list.map((c) => c.priceRatio)) * 1.05;
  $('c8-unit').textContent = `${formatYm(data.ymTo)} 기준`;
  $('compare-list').innerHTML = list.map((c, i) => `
    <li class="bar-list__item${i === 0 ? ' bar-list__item--top' : ''}">
      <span class="bar-list__name">${esc(c.name)}<small>${formatNumber(c.jejuPrice)}원 · ${c.rank}위/${c.rankTotal}</small></span>
      <span class="bar-list__track" role="img" aria-label="${esc(c.name)} 제주 가격은 다른 시도 평균의 ${pct(c.priceRatio)}">
        <span class="bar-list__fill" style="width: ${(c.priceRatio / max * 100).toFixed(1)}%"></span>
        <span class="bar-list__mark" style="left: ${(1 / max * 100).toFixed(1)}%" aria-hidden="true"></span>
      </span>
      <span class="bar-list__value">${pct(c.priceRatio)}<small>평균 ${formatNumber(c.othersAvg)}원</small></span>
    </li>`).join('')
    || '<li class="bar-list__empty">비교할 메뉴가 없습니다.</li>';
  $('c8-caption').textContent = '세로 선은 다른 시도 15개 평균(100%)입니다. 순위는 16개 시도 중 비싼 순입니다. 시도마다 조사 업소가 달라 참고용으로 봅니다.';
};

/* ───────── 인사이트 ───────── */

let insightSeq = 0;
const loadInsight = async () => {
  const seq = ++insightSeq;
  $('insight-error').hidden = true;
  renderInsight(insightArea, { state: 'loading' });
  try {
    const data = await api.getInsight('/api/sub2/insight', conditionParams());
    if (seq !== insightSeq) return;   // 더 새로운 요청이 있으면 버린다
    renderInsight(insightArea, { state: 'done', data });
  } catch (error) {
    if (seq !== insightSeq) return;
    insightArea.innerHTML = '';
    $('insight-error-text').textContent = typeof error.detail === 'string' ? error.detail : error.message;
    $('insight-error').hidden = false;
  }
};
const refreshInsight = debounce(loadInsight, 250);

/* ───────── 질문하기 (공통 컴포넌트 js/common/chat.js) ───────── */

const chat = initChat($('chat-area'), {
  endpoint: '/api/sub2/chat',
  getContext: () => conditionParams(),
  getContextLabel: () => (current ? `${periodLabel(current)} · ${scopeLabel()}` : scopeLabel()),
  suggestions: ['관광객 비중이 높은 동네는 어디야?', '도민 외식에서 늘어난 업종은?', '제주가 비싼 메뉴는 뭐야?'],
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

const fillMenuSelect = () => {
  // 제외 메뉴(삼겹살 환산 전)는 options.menus 에 없다. 사유는 excludedMenus 로 따로 받아 안내한다.
  $('menu-select').innerHTML = ['<option value="">자동(가격 변동이 가장 큰 메뉴)</option>',
    ...options.menus.map((m) => `<option value="${esc(m.code)}">${esc(m.name)} → ${esc(m.industryName)}</option>`)].join('');
  $('menu-select').value = state.menu;
  renderExcludedMenus(options.excludedMenus);
};

/* ───────── 조회 ───────── */

const showSummaryError = (error) => {
  const detail = error.detail && typeof error.detail === 'string' ? ` ${error.detail}` : '';
  $('summary-error-text').textContent = `${error.message}${detail}`;
  $('summary-error').hidden = false;
};

const renderFooter = (data) => {
  $('foot-source').textContent = '출처: 제주관광빅데이터플랫폼(내비게이션 도착, 제주 소비 음식점 세부·BC카드), '
    + `행정안전부 지방물가정보(외식비, 원출처 국가데이터처) · 기간 ${periodLabel(data)}`;
  $('foot-notes').innerHTML = data.notes.map((note) => `<li>${esc(note)}</li>`).join('');
};

let summarySeq = 0;
const render = async () => {
  const seq = ++summarySeq;
  $('summary-error').hidden = true;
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
    renderSpendMonth(data);
    renderComposition(data);
    renderChanges(data);
    renderExcludedMenus(data.price.excludedMenus);
    renderPrice(data);
    renderCompare(data);
    renderFooter(data);
  } catch (error) {
    if (seq !== summarySeq) return;
    showSummaryError(error);
    return;
  }
  refreshInsight();
  chat.reset();   // 조건이 바뀌면 근거 데이터가 달라지므로 대화를 새로 시작한다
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
  $('menu-select').addEventListener('change', (event) => { state.menu = event.target.value; render(); });
  $('share-order').addEventListener('click', (event) => {
    const button = event.target.closest('[data-order]');
    if (!button || button.dataset.order === shareOrder) return;
    shareOrder = button.dataset.order;
    $('share-order').querySelectorAll('[data-order]').forEach((el) => {
      const on = el === button;
      el.classList.toggle('segmented__btn--active', on);
      el.setAttribute('aria-pressed', String(on));
    });
    if (current) renderShare(current);   // 정렬만 바꾸므로 다시 조회하지 않는다
  });
  $('filter-form').addEventListener('submit', (event) => { event.preventDefault(); render(); });
  $('insight-refresh').addEventListener('click', loadInsight);
  $('insight-retry').addEventListener('click', loadInsight);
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
  fillMenuSelect();
  bindEvents();
  render();
};

init();
