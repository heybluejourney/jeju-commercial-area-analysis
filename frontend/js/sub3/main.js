/**
 * sub3 상세 대시보드 (점포·경쟁 강도).
 * - 차트(/api/sub3/summary)와 인사이트(/api/sub3/insight)는 따로 불러온다: 인사이트가 실패(502)해도 차트는 보여야 한다.
 * - 인사이트는 버튼을 누르지 않아도 자동으로 만든다: 처음 열 때와 조건이 바뀔 때, 차트 조회가 성공한 뒤 잠시(AUTO_INSIGHT_DELAY_MS) 기다렸다 부른다.
 *   조건을 연달아 바꾸면 마지막 조건으로 한 번만 부르고, 같은 조건으로 「조회」만 다시 누르면 부르지 않는다(팀 AI 호출 한도 보호).
 * - 집계(비중, 쏠림 지수, 최소 점포 기준)는 백엔드가 계산하고, 화면은 응답을 그리기만 한다.
 */

import { initLayout, aiReady, isAiReady } from '../common/layout.js';
import { api } from '../common/api.js';
import { initChat } from '../common/chat.js';
import { renderInsight, formatNumber } from '../common/utils.js';

const RANK_N = 8;

const COLOR = {
  primary: '#0f766e',
  accent: '#f97316',
  grid: '#eef0f3',
  text: '#1f2933',
  muted: '#616e7c',
};

const $ = (id) => document.getElementById(id);
const insightArea = $('insight-area');
const state = { segment: 'general', region: '전체', industry: '전체', dong: '전체' };
const charts = {};
let options = null;   // /api/sub3/options 응답
let current = null;   // 마지막으로 그린 /api/sub3/summary 응답

const esc = (text) => String(text)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const pct = (value, digits = 1) => `${(value * 100).toFixed(digits)}%`;

/* ───────── 화면 문구 ───────── */

const scopeLabel = () => {
  if (state.dong !== '전체') return state.dong;
  return state.region === '전체' ? '제주 전체' : state.region;
};
const industryLabel = () => (state.industry === '전체' ? '모든 업종' : state.industry);
const segmentName = () => (options.segments.find((item) => item.code === state.segment) || {}).name || '';
const conditionParams = () => ({ ...state });

/* ───────── KPI ───────── */

const setKpi = (n, value, sub, label) => {
  if (label) $(`kpi${n}-label`).textContent = label;
  $(`kpi${n}-value`).textContent = value;
  $(`kpi${n}-sub`).textContent = sub;
};

const renderKpis = (data) => {
  const { kpi } = data;
  setKpi(1, `${formatNumber(kpi.totalCount)}개`, `${scopeLabel()} · ${industryLabel()} · ${data.segmentName}`, '점포 수');

  const label2 = state.industry === '전체' ? '최다 업종' : '최다 세부 업종';
  if (kpi.topItem) {
    setKpi(2, kpi.topItem.name, `${formatNumber(kpi.topItem.value)}개 · ${scopeLabel()} 점포의 ${pct(kpi.topItem.value / (kpi.totalCount || 1))}`, label2);
  } else {
    setKpi(2, '-', '조건에 맞는 점포가 없습니다', label2);
  }

  if (kpi.dongRank) {
    setKpi(3, `${kpi.dongRank}위`, `제주 ${kpi.dongRankTotal}개 읍면동 중 · ${industryLabel()}`, `${state.dong} 점포 순위`);
  } else if (kpi.topDong) {
    setKpi(3, kpi.topDong.name, `${formatNumber(kpi.topDong.value)}개 · ${industryLabel()}`, '점포 최다 지역');
  } else {
    setKpi(3, '-', '조건에 맞는 점포가 없습니다', '점포 최다 지역');
  }

  const hot = data.concentration[0];
  if (hot) {
    const where = state.industry === '전체' ? `${hot.dong} · ${hot.industry}` : hot.dong;
    setKpi(4, where, `제주 평균의 ${hot.index.toFixed(2)}배 · ${formatNumber(hot.count)}개`, '쏠림이 가장 큰 곳');
  } else {
    setKpi(4, '-', `점포 ${data.minStores.applied}개 이상인 곳이 없습니다`, '쏠림이 가장 큰 곳');
  }
};

/* ───────── 차트 ───────── */

const baseBar = (labels, values, highlightIndex) => ({
  type: 'bar',
  data: {
    labels,
    datasets: [{
      data: values,
      backgroundColor: values.map((_, i) => (i === highlightIndex ? COLOR.accent : COLOR.primary)),
      borderRadius: 4,
      maxBarThickness: 36,
    }],
  },
  options: {
    maintainAspectRatio: false,
    animation: { duration: 250 },
    plugins: {
      legend: { display: false },
      tooltip: { callbacks: { label: (ctx) => `${formatNumber(ctx.parsed.y)}개` } },
    },
    scales: {
      x: { grid: { display: false }, ticks: { color: COLOR.text, autoSkip: false } },
      y: { grid: { color: COLOR.grid }, border: { display: false }, ticks: { color: COLOR.muted, callback: (v) => formatNumber(v) } },
    },
  },
});

const drawBar = (key, canvasId, items, highlightIndex) => {
  if (charts[key]) charts[key].destroy();
  charts[key] = new Chart($(canvasId), baseBar(items.map((i) => i.name), items.map((i) => i.value), highlightIndex));
};

const renderCharts = (data) => {
  $('c1-title').textContent = state.industry === '전체' ? '업종별 점포 수' : `${state.industry} 세부 업종별 점포 수`;
  drawBar('industry', 'chart-industry', data.industryChart, 0);
  $('c1-caption').textContent = data.industryChart.length
    ? `${scopeLabel()} 기준 · 점포 수가 가장 많은 항목만 감귤색으로 강조`
    : '표시할 데이터가 없습니다.';
};

/* ───────── 히트맵 ───────── */

const renderHeatmap = (data) => {
  const { dongs, industries, cells } = data.heatmap;
  const cellMap = new Map(cells.map((cell) => [`${cell.dong}|${cell.industry}`, cell]));
  const head = industries
    .map((industry) => `<th class="heatmap__th" scope="col"${industry === state.industry ? ' style="color: var(--color-primary)"' : ''}>${esc(industry)}</th>`)
    .join('');
  const rows = dongs.map((dong) => {
    const tds = industries.map((industry) => {
      const cell = cellMap.get(`${dong}|${industry}`) || { share: 0, count: 0, index: 0, reliable: false };
      const text = `${(cell.share * 100).toFixed(0)}%`;
      const tip = `${dong} ${industry}: ${formatNumber(cell.count)}개 · 비중 ${pct(cell.share)}${cell.reliable ? ` · 제주 평균의 ${cell.index.toFixed(2)}배` : ' · 점포가 적어 쏠림 비교에서 제외'}`;
      if (!cell.reliable) {
        return `<td class="heatmap__cell heatmap__cell--na" title="${esc(tip)}">${cell.count ? text : ''}</td>`;
      }
      // 1.0(평균)을 가운데로 둔 색: 2배·절반이면 가장 진하다 (log2 대칭)
      const level = Math.min(Math.abs(Math.log2(cell.index)) / 2, 1);
      const alpha = 0.08 + 0.87 * level;
      const rgb = cell.index >= 1 ? '249, 115, 22' : '15, 118, 110';
      const strong = alpha > 0.55 ? ' heatmap__cell--strong' : '';
      return `<td class="heatmap__cell${strong}" style="background: rgba(${rgb}, ${alpha.toFixed(2)})" title="${esc(tip)}">${text}</td>`;
    }).join('');
    return `<tr><th class="heatmap__th heatmap__th--row" scope="row">${esc(dong)}</th>${tds}</tr>`;
  }).join('');
  $('heatmap').innerHTML = `<thead><tr><th></th>${head}</tr></thead><tbody>${rows}</tbody>`;
  $('c3-title').textContent = `업종 지역별 비중 (점포 많은 ${dongs.length}개 동)`;
};

/* ───────── 경쟁 쏠림 지수 목록 ───────── */

const renderRank = (data) => {
  const list = data.concentration.slice(0, RANK_N);
  const max = Math.max(1.2, ...list.map((item) => item.index)) * 1.08;
  $('c4-title').textContent = state.industry === '전체' ? '경쟁 쏠림 지수 상위' : `${state.industry} 경쟁 쏠림 지수 상위`;
  $('rank-list').innerHTML = list.map((item, index) => {
    const label = state.industry === '전체' ? `${item.dong} · ${item.industry}` : item.dong;
    return `<li class="rank__item${index === 0 ? ' rank__item--top' : ''}">
      <span>${esc(label)}</span>
      <span class="rank__track" role="img" aria-label="${esc(label)} 쏠림 지수 ${item.index.toFixed(2)}">
        <span class="rank__fill" style="display:block; width: ${(item.index / max * 100).toFixed(1)}%"></span>
        <span class="rank__mark" style="left: ${(1 / max * 100).toFixed(1)}%" aria-hidden="true"></span>
      </span>
      <span class="rank__value">${item.index.toFixed(2)}</span>
    </li>`;
  }).join('') || '<li class="rank__legend">조건에 맞는 지역이 없습니다.</li>';
  $('c4-caption').textContent = `세로 선은 ${data.segmentName} 안의 제주 평균(1.0)입니다. 1보다 크면 그 업종이 평균보다 몰려 있습니다. 점포 ${data.minStores.applied}개 미만인 곳은 뺐습니다.`;
};

/* ───────── 인사이트 ───────── */

// 인사이트는 버튼을 누르지 않아도 자동으로 만든다(처음 열 때, 조건이 바뀔 때). 버튼은 같은 조건으로 다시 만들 때 쓴다.
// AI 서버는 팀 토큰 하나를 팀 전체가 1분 10회로 나눠 쓰므로, 조건이 바뀐 뒤 차트 조회가 성공하고
// AUTO_INSIGHT_DELAY_MS 동안 조건이 더 바뀌지 않을 때만 부른다(조건을 연달아 바꾸면 마지막 조건으로 한 번만 호출).
const AUTO_INSIGHT_DELAY_MS = 1000;
const INSIGHT_BUTTON = { idle: 'AI 인사이트 만들기', done: '다시 만들기', loading: '만드는 중…' };
const INSIGHT_ERROR_CODE = { 0: '연결 실패', 404: '오류 · 404', 422: '오류 · 422', 502: '오류 · 502', 503: '오류 · 503' };

const setInsightButton = (mode) => {
  const button = $('insight-refresh');
  button.textContent = INSIGHT_BUTTON[mode];
  button.disabled = mode === 'loading';   // 만드는 중에 여러 번 눌러 호출이 쌓이지 않게 한다
};

// 차트 조회를 기다리는 동안 보이는 안내. 조회가 끝나면 자동으로 인사이트를 만든다
const showInsightWaiting = (changed) => {
  $('insight-error').hidden = true;
  $('insight-basis').hidden = true;
  insightArea.setAttribute('aria-busy', 'false');
  insightArea.innerHTML = `<p class="insight-card__status">${changed ? '조회 조건이 바뀌었습니다. ' : ''}`
    + '차트를 불러온 뒤 지금 조건(분석 구분 · 지역 · 업종)으로 AI 인사이트를 자동으로 만듭니다.</p>'
    + '<p class="insight-card__notice">응답까지 10초 안팎 걸립니다. 조건을 연달아 바꾸면 마지막 조건으로 한 번만 만듭니다.</p>';
  setInsightButton('idle');
};

let insightSeq = 0;
let insightShown = false;     // 지금 화면에 인사이트(또는 오류)가 있으면 true. 조건이 바뀌면 지운다
let insightKey = null;        // 인사이트 영역이 기준으로 삼는 조회 조건
let insightPending = false;   // 조건이 바뀌어 자동 생성을 기다리는 중이면 true
let autoInsightTimer = null;
// refresh=true 면 서버가 보관한 결과(30분) 대신 새로 만든다(「다시 만들기」·「다시 시도」, 2026-12-22 팀 결정 C4).
const loadInsight = async ({ refresh = false } = {}) => {
  clearTimeout(autoInsightTimer);   // 버튼으로 직접 만들면 예약된 자동 생성은 취소한다
  insightPending = false;
  const seq = ++insightSeq;
  const basis = `${segmentName()} · ${scopeLabel()} · ${industryLabel()}`;
  $('insight-error').hidden = true;
  $('insight-basis').hidden = true;
  setInsightButton('loading');
  renderInsight(insightArea, { state: 'loading' });
  try {
    if (new URLSearchParams(location.search).get('insight') === 'error') {
      throw Object.assign(new Error('미리보기: 오류 상태'), { status: 502 });
    }
    const params = refresh ? { ...conditionParams(), refresh: true } : conditionParams();
    const data = await api.getInsight('/api/sub3/insight', params);
    if (seq !== insightSeq) return;   // 그사이 조건이 바뀌었으면 옛 조건의 결과는 버린다
    renderInsight(insightArea, { state: 'done', data });
    $('insight-basis').textContent = `기준: ${basis}`;
    $('insight-basis').hidden = false;
    insightShown = true;
    setInsightButton('done');
  } catch (error) {
    if (seq !== insightSeq) return;
    insightArea.innerHTML = '';
    insightArea.setAttribute('aria-busy', 'false');
    $('insight-error-code').textContent = INSIGHT_ERROR_CODE[error.status] || `오류 · ${error.status ?? '알 수 없음'}`;
    $('insight-error').hidden = false;
    insightShown = true;
    setInsightButton('idle');
  }
};

// 조건이 바뀌면: 만들던 인사이트와 예약된 자동 생성은 버리고(insightSeq 증가), 보이던 인사이트는 지운 뒤
// 자동 생성을 예약 대기로 둔다. 같은 조건으로 「조회」만 다시 누른 경우에는 만들어 둔 인사이트를 그대로 둔다.
const resetInsightIfChanged = () => {
  const key = JSON.stringify(state);
  if (key === insightKey) return;
  insightKey = key;
  insightSeq += 1;
  clearTimeout(autoInsightTimer);
  showInsightWaiting(insightShown);
  insightShown = false;
  insightPending = true;
};

// 차트 조회가 성공한 뒤 부른다. 자동 생성을 기다리는 중이면 잠시 뒤 만든다(그사이 조건이 또 바뀌면 다시 예약).
// 차트 조회가 실패하면 부르지 않으므로, 대기 상태로 남고 버튼이나 다음 조회로 만들 수 있다.
// AI 서버 연결이 확인되기 전에는 부르지 않고(AI 영역도 숨겨져 있다), 연결되면 그때 한 번 예약한다.
let waitingAi = false;
const scheduleAutoInsight = () => {
  if (!insightPending) return;
  if (!isAiReady()) {
    if (!waitingAi) {
      waitingAi = true;
      aiReady.then(() => { waitingAi = false; scheduleAutoInsight(); });
    }
    return;
  }
  clearTimeout(autoInsightTimer);
  autoInsightTimer = setTimeout(loadInsight, AUTO_INSIGHT_DELAY_MS);
};

/* ───────── 질문하기 (공통 컴포넌트 js/common/chat.js) ───────── */

const chat = initChat($('chat-area'), {
  endpoint: '/api/sub3/chat',
  getContext: () => conditionParams(),
  getContextLabel: () => `${scopeLabel()} · ${industryLabel()}`,
  suggestions: ['점포가 가장 많은 동네는 어디야?', '경쟁이 심한 곳은 어디야?', '주의할 위험 요인은 뭐야?'],
  placeholder: '예: 노형동에 음식점이 몇 개야? (Enter 보내기, Shift+Enter 줄바꿈)',
});

/* ───────── 조건 UI ───────── */

const currentSegment = () => options.segments.find((item) => item.code === state.segment);

const fillSegment = () => {
  $('segment-group').innerHTML = options.segments.map((item) => {
    const on = item.code === state.segment;
    return `<button type="button" class="segmented__btn${on ? ' segmented__btn--active' : ''}" data-segment="${esc(item.code)}" aria-pressed="${on}">${esc(item.name)}</button>`;
  }).join('');
};

const fillIndustrySelect = () => {
  const names = currentSegment().industries;
  $('industry-select').innerHTML = ['전체', ...names]
    .map((name) => `<option value="${esc(name)}">${name === '전체' ? '전체 업종' : esc(name)}</option>`).join('');
  state.industry = names.includes(state.industry) ? state.industry : '전체';
  $('industry-select').value = state.industry;
};

const fillDongSelect = () => {
  const dongs = options.dongs.filter((dong) => state.region === '전체' || dong.sigungu === state.region);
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

let summarySeq = 0;
const render = async () => {
  const seq = ++summarySeq;
  resetInsightIfChanged();
  $('summary-error').hidden = true;
  try {
    const data = await api.get('/api/sub3/summary', conditionParams());
    if (seq !== summarySeq) return;   // 더 새로운 조회가 있으면 버린다
    current = data;
    renderKpis(data);
    renderCharts(data);
    renderHeatmap(data);
    renderRank(data);
    $('foot-source').textContent = `출처: 소상공인시장진흥공단 상가(상권)정보 · 기준 ${data.yearMonth.slice(0, 4)}년 ${Number(data.yearMonth.slice(4))}월 · ${data.segmentName} · ${scopeLabel()} · ${industryLabel()}`;
  } catch (error) {
    if (seq !== summarySeq) return;
    showSummaryError(error);
    return;
  }
  scheduleAutoInsight();
  chat.reset();   // 조건이 바뀌면 근거 데이터가 달라지므로 대화를 새로 시작한다
};

const bindEvents = () => {
  $('segment-group').addEventListener('click', (event) => {
    const button = event.target.closest('[data-segment]');
    if (!button || button.dataset.segment === state.segment) return;
    state.segment = button.dataset.segment;
    fillSegment();
    fillIndustrySelect();   // 구분이 바뀌면 업종 목록이 따라 바뀐다
    render();
  });
  $('region-group').addEventListener('click', (event) => {
    const button = event.target.closest('[data-region]');
    if (!button) return;
    state.region = button.dataset.region;
    $('region-group').querySelectorAll('[data-region]').forEach((el) => {
      const on = el === button;
      el.classList.toggle('segmented__btn--active', on);
      el.setAttribute('aria-pressed', String(on));
    });
    fillDongSelect();
    render();
  });
  $('industry-select').addEventListener('change', (event) => { state.industry = event.target.value; render(); });
  $('dong-select').addEventListener('change', (event) => { state.dong = event.target.value; render(); });
  $('filter-form').addEventListener('submit', (event) => { event.preventDefault(); render(); });
  // 만든 뒤의 「다시 만들기」와 「다시 시도」는 같은 조건으로 새로 만든다. 처음 「AI 인사이트 만들기」는 보관 결과가 있으면 그것을 쓴다.
  $('insight-refresh').addEventListener('click', () => loadInsight({ refresh: insightShown }));
  $('insight-retry').addEventListener('click', () => loadInsight({ refresh: true }));
  $('summary-retry').addEventListener('click', render);
};

const init = async () => {
  initLayout('sub3');
  try {
    options = await api.get('/api/sub3/options');
  } catch (error) {
    showSummaryError(error);
    return;
  }
  fillSegment();
  fillIndustrySelect();
  fillDongSelect();
  bindEvents();
  render();
};

init();
