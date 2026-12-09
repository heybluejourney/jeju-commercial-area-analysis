/**
 * sub3 상세 대시보드 (점포·경쟁 강도).
 * - 차트와 인사이트는 따로 불러온다: 인사이트가 실패(502)해도 차트는 보여야 한다.
 * - 지금은 백엔드 API가 없어 sampleData.js(수집 원본 집계)로 그린다. API가 생기면 USE_SAMPLE 을 false 로 바꾼다.
 */

import { initLayout } from '../common/layout.js';
import { api } from '../common/api.js';
import { initChat } from '../common/chat.js';
import { renderInsight, formatNumber, debounce } from '../common/utils.js';
import { SAMPLE } from './sampleData.js';

const USE_SAMPLE = true;
// 점포가 너무 적은 동네·업종은 쏠림 지수에서 제외한다 (작은 표본이 과장되는 것을 막는다).
const minStores = () => (state.industry === '전체' ? 100 : 30);
const TOP_N = 10;

const COLOR = {
  primary: '#0f766e',
  accent: '#f97316',
  grid: '#eef0f3',
  text: '#1f2933',
  muted: '#616e7c',
};

const $ = (id) => document.getElementById(id);
const insightArea = $('insight-area');
const state = { region: '전체', industry: '전체', dong: '전체' };
const charts = {};

const esc = (text) => String(text)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const pct = (value, digits = 1) => `${(value * 100).toFixed(digits)}%`;
const sum = (list) => list.reduce((acc, value) => acc + value, 0);

/* ───────── 집계 (calc_summary 와 같은 역할을 화면 샘플용으로 단순하게) ───────── */

const jejuShare = (() => {
  const total = SAMPLE.total;
  return Object.fromEntries(SAMPLE.industries.map((industry) => [
    industry,
    sum(SAMPLE.dongs.map((dong) => dong.counts[industry])) / total,
  ]));
})();

const dongTotal = (dong, industry) => (industry === '전체' ? sum(Object.values(dong.counts)) : dong.counts[industry]);

const calc = () => {
  const inRegion = SAMPLE.dongs.filter((dong) => state.region === '전체' || dong.sigungu === state.region);
  const scope = state.dong === '전체' ? inRegion : inRegion.filter((dong) => dong.name === state.dong);

  const byIndustry = SAMPLE.industries
    .map((industry) => ({ name: industry, value: sum(scope.map((dong) => dong.counts[industry])) }))
    .sort((a, b) => b.value - a.value);

  // 업종을 고르면 세부(중분류) 구성, 아니면 대분류 구성
  let composition = byIndustry;
  if (state.industry !== '전체') {
    const merged = {};
    scope.forEach((dong) => {
      Object.entries((SAMPLE.middleByDong[dong.name] || {})[state.industry] || {}).forEach(([name, count]) => {
        merged[name] = (merged[name] || 0) + count;
      });
    });
    composition = Object.entries(merged).map(([name, value]) => ({ name, value })).sort((a, b) => b.value - a.value).slice(0, 8);
  }

  const dongRank = inRegion
    .map((dong) => ({ name: dong.name, value: dongTotal(dong, state.industry) }))
    .sort((a, b) => b.value - a.value);

  // 입지계수(LQ) = (동네 안 업종 비중) ÷ (제주 전체 업종 비중). 1보다 크면 제주 평균보다 그 업종이 몰려 있다.
  const lq = [];
  scope.forEach((dong) => {
    const all = dongTotal(dong, '전체');
    SAMPLE.industries.forEach((industry) => {
      if (state.industry !== '전체' && industry !== state.industry) return;
      const count = dong.counts[industry];
      if (count < minStores()) return;
      lq.push({ dong: dong.name, industry, count, value: count / all / jejuShare[industry] });
    });
  });
  lq.sort((a, b) => b.value - a.value);

  const total = sum(scope.map((dong) => dongTotal(dong, state.industry)));
  const heatRows = inRegion
    .slice()
    .sort((a, b) => dongTotal(b, '전체') - dongTotal(a, '전체'))
    .slice(0, TOP_N);

  return { inRegion, scope, byIndustry, composition, dongRank, lq, total, heatRows };
};

/* ───────── 화면 문구 ───────── */

const scopeLabel = () => {
  if (state.dong !== '전체') return state.dong;
  return state.region === '전체' ? '제주 전체' : state.region;
};
const industryLabel = () => (state.industry === '전체' ? '모든 업종' : state.industry);

/* ───────── KPI ───────── */

const setKpi = (n, value, sub, label) => {
  if (label) $(`kpi${n}-label`).textContent = label;
  $(`kpi${n}-value`).textContent = value;
  $(`kpi${n}-sub`).textContent = sub;
};

const renderKpis = (c) => {
  setKpi(1, `${formatNumber(c.total)}개`, `${scopeLabel()} · ${industryLabel()} · 제주 전체의 ${pct(c.total / SAMPLE.total)}`, '점포 수');

  const top = c.composition[0];
  if (top) {
    setKpi(2, top.name, `${formatNumber(top.value)}개 · ${scopeLabel()} 점포의 ${pct(top.value / (c.total || 1), 1)}`,
      state.industry === '전체' ? '최다 업종' : '최다 세부 업종');
  }

  if (state.dong !== '전체') {
    const all = SAMPLE.dongs.map((dong) => ({ name: dong.name, value: dongTotal(dong, state.industry) })).sort((a, b) => b.value - a.value);
    const rank = all.findIndex((item) => item.name === state.dong) + 1;
    setKpi(3, `${rank}위`, `제주 ${all.length}개 읍면동 중 · ${industryLabel()}`, `${state.dong} 점포 순위`);
  } else if (c.dongRank[0]) {
    setKpi(3, c.dongRank[0].name, `${formatNumber(c.dongRank[0].value)}개 · ${industryLabel()}`, '점포 최다 지역');
  }

  const hot = c.lq[0];
  if (hot) {
    const where = state.industry === '전체' ? `${hot.dong} · ${hot.industry}` : hot.dong;
    setKpi(4, where, `제주 평균의 ${hot.value.toFixed(2)}배 · ${formatNumber(hot.count)}개`, '쏠림이 가장 큰 곳');
  } else {
    setKpi(4, '-', `점포 ${minStores()}개 이상인 곳이 없습니다`, '쏠림이 가장 큰 곳');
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
      maxBarThickness: 22,
    }],
  },
  options: {
    indexAxis: 'y',
    maintainAspectRatio: false,
    animation: { duration: 250 },
    plugins: {
      legend: { display: false },
      tooltip: { callbacks: { label: (ctx) => `${formatNumber(ctx.parsed.x)}개` } },
    },
    scales: {
      x: { grid: { color: COLOR.grid }, border: { display: false }, ticks: { color: COLOR.muted, callback: (v) => formatNumber(v) } },
      y: { grid: { display: false }, ticks: { color: COLOR.text } },
    },
  },
});

const drawBar = (key, canvasId, items, highlightIndex) => {
  if (charts[key]) charts[key].destroy();
  charts[key] = new Chart($(canvasId), baseBar(items.map((i) => i.name), items.map((i) => i.value), highlightIndex));
};

const renderCharts = (c) => {
  $('c1-title').textContent = state.industry === '전체' ? '업종별 점포 수' : `${state.industry} 세부 업종별 점포 수`;
  drawBar('industry', 'chart-industry', c.composition, 0);
  $('c1-caption').textContent = c.composition[0]
    ? `${scopeLabel()} 기준 · 점포 수가 가장 많은 항목만 감귤색으로 강조`
    : '표시할 데이터가 없습니다.';

  const top = c.dongRank.slice(0, TOP_N);
  const hi = state.dong === '전체' ? 0 : top.findIndex((item) => item.name === state.dong);
  $('c2-title').textContent = `읍면동별 점포 수 상위 ${TOP_N}`;
  drawBar('dong', 'chart-dong', top, hi);
  $('c2-caption').textContent = `${state.region === '전체' ? '제주 전체' : state.region} · ${industryLabel()} 기준${state.dong !== '전체' ? ` · 선택한 ${state.dong} 강조` : ''}`;
};

/* ───────── 히트맵 ───────── */

const renderHeatmap = (c) => {
  const head = SAMPLE.industries
    .map((industry) => `<th class="heatmap__th" scope="col"${industry === state.industry ? ' style="color: var(--color-primary)"' : ''}>${esc(industry)}</th>`)
    .join('');
  const rows = c.heatRows.map((dong) => {
    const all = dongTotal(dong, '전체');
    const cells = SAMPLE.industries.map((industry) => {
      const share = dong.counts[industry] / all;
      const alpha = 0.06 + 0.89 * Math.min(share / 0.5, 1);
      const strong = alpha > 0.55 ? ' heatmap__cell--strong' : '';
      return `<td class="heatmap__cell${strong}" style="background: rgba(77, 124, 15, ${alpha.toFixed(2)})"
        title="${esc(dong.name)} ${esc(industry)} ${formatNumber(dong.counts[industry])}개">${(share * 100).toFixed(0)}</td>`;
    }).join('');
    return `<tr><th class="heatmap__th heatmap__th--row" scope="row">${esc(dong.name)}</th>${cells}</tr>`;
  }).join('');
  $('heatmap').innerHTML = `<thead><tr><th></th>${head}</tr></thead><tbody>${rows}</tbody>`;
  $('c3-title').textContent = `업종 지역별 비중 (점포 많은 ${c.heatRows.length}개 동)`;
};

/* ───────── 경쟁 쏠림 지수 목록 ───────── */

const renderRank = (c) => {
  const list = c.lq.slice(0, 8);
  const max = Math.max(1.2, ...list.map((item) => item.value)) * 1.08;
  $('c4-title').textContent = state.industry === '전체' ? '경쟁 쏠림 지수 상위' : `${state.industry} 경쟁 쏠림 지수 상위`;
  $('rank-list').innerHTML = list.map((item, index) => {
    const label = state.industry === '전체' ? `${item.dong} · ${item.industry}` : item.dong;
    return `<li class="rank__item${index === 0 ? ' rank__item--top' : ''}">
      <span>${esc(label)}</span>
      <span class="rank__track" role="img" aria-label="${esc(label)} 쏠림 지수 ${item.value.toFixed(2)}">
        <span class="rank__fill" style="display:block; width: ${(item.value / max * 100).toFixed(1)}%"></span>
        <span class="rank__mark" style="left: ${(1 / max * 100).toFixed(1)}%" aria-hidden="true"></span>
      </span>
      <span class="rank__value">${item.value.toFixed(2)}</span>
    </li>`;
  }).join('') || '<li class="rank__legend">조건에 맞는 지역이 없습니다.</li>';
  $('c4-caption').textContent = `세로 선은 제주 평균(1.0)입니다. 1보다 크면 그 업종이 평균보다 몰려 있습니다. 점포 ${minStores()}개 미만인 곳은 뺐습니다.`;
};

/* ───────── 인사이트 ───────── */

// 샘플 인사이트: 집계값에서 문장을 조립한다. 백엔드 연결 후에는 AI 응답(summary/risks/actions)으로 대체된다.
const buildSampleInsight = (c) => {
  const top = c.composition[0];
  const hot = c.lq[0];
  const top3 = sum(c.dongRank.slice(0, 3).map((item) => item.value));
  const regionTotal = sum(c.dongRank.map((item) => item.value)) || 1;
  const summary = `${scopeLabel()} ${industryLabel()} 점포는 ${formatNumber(c.total)}개입니다. `
    + `${top ? `가장 많은 ${state.industry === '전체' ? '업종' : '세부 업종'}은 ${top.name}(${formatNumber(top.value)}개)입니다. ` : ''}`
    + `${c.dongRank[0] ? `지역별로는 ${c.dongRank[0].name}이 ${formatNumber(c.dongRank[0].value)}개로 가장 많습니다.` : ''}`;
  const risks = [];
  if (hot) risks.push(`${hot.dong}은 ${hot.industry} 쏠림 지수가 ${hot.value.toFixed(2)}로 제주 평균보다 높아 경쟁이 심할 수 있습니다.`);
  if (c.dongRank.length > 3) risks.push(`상위 3개 동에 점포의 ${pct(top3 / regionTotal, 0)}가 모여 있어 지역 편차가 큽니다.`);
  const actions = [];
  if (hot) actions.push(`${hot.dong}에 ${hot.industry}로 진입하기 전, 인근 동네와 점포 수를 먼저 비교합니다.`);
  actions.push('점포 수만으로는 경쟁 강도를 단정할 수 없으니 sub1 소비 금액과 함께 봅니다.');
  return { summary, risks, actions, parsed: true };
};

let insightSeq = 0;
const loadInsight = async (c) => {
  const seq = ++insightSeq;
  $('insight-error').hidden = true;
  renderInsight(insightArea, { state: 'loading' });
  try {
    if (new URLSearchParams(location.search).get('insight') === 'error') throw new Error('미리보기: 오류 상태');
    const data = USE_SAMPLE
      ? await new Promise((resolve) => setTimeout(() => resolve(buildSampleInsight(c)), 500))
      : await api.getInsight('/api/sub3/insight', { region: state.region, industry: state.industry, dong: state.dong });
    if (seq !== insightSeq) return;   // 더 새로운 요청이 있으면 버린다
    renderInsight(insightArea, { state: 'done', data });
  } catch (error) {
    if (seq !== insightSeq) return;
    insightArea.innerHTML = '';
    $('insight-error').hidden = false;
  }
};

/* ───────── 질문하기 (공통 컴포넌트 js/common/chat.js) ───────── */

// 샘플 응답: 현재 조건의 집계값과 질문 속 지역·업종 이름으로 답한다. 맞는 질문이 없으면 연결 전이라고 알린다.
const answerSample = (question) => {
  const dong = SAMPLE.dongs.find((item) => question.includes(item.name));
  const industry = SAMPLE.industries.find((name) => question.includes(name.split('·')[0]));
  if (dong && industry) {
    const all = dongTotal(dong, '전체');
    const count = dong.counts[industry];
    return `${dong.name}의 ${industry} 점포는 ${formatNumber(count)}개로, 이 동네 점포의 ${pct(count / all)}입니다. 제주 평균 비중(${pct(jejuShare[industry])})의 ${(count / all / jejuShare[industry]).toFixed(2)}배입니다.`;
  }
  if (dong) {
    const top = Object.entries(dong.counts).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([name, n]) => `${name} ${formatNumber(n)}개`).join(', ');
    return `${dong.name}의 점포는 모두 ${formatNumber(dongTotal(dong, '전체'))}개입니다. 많은 업종은 ${top}입니다.`;
  }
  if (/경쟁|쏠림|과밀/.test(question)) {
    const list = current.lq.slice(0, 3).map((item) => `${item.dong} ${item.industry}(${item.value.toFixed(2)})`).join(', ');
    return list ? `${scopeLabel()}에서 제주 평균보다 한 업종에 많이 몰린 곳은 ${list}입니다. 점포 수만 비교한 값이라 매출과 인구는 반영하지 않았습니다.` : '조건에 맞는 지역이 없습니다.';
  }
  if (/많|최다|순위/.test(question)) {
    const list = current.dongRank.slice(0, 3).map((item) => `${item.name} ${formatNumber(item.value)}개`).join(', ');
    return `${scopeLabel()} ${industryLabel()} 기준 점포가 많은 곳은 ${list}입니다.`;
  }
  if (/위험|주의|리스크/.test(question)) {
    return buildSampleInsight(current).risks.join('\n') || '특별히 눈에 띄는 위험 요인이 없습니다.';
  }
  return '이 질문은 AI 서버가 연결된 뒤에 답할 수 있습니다. 지금은 점포 수, 경쟁이 심한 곳, 위험 요인, 특정 동네 이름을 물어보세요.';
};

const chat = initChat($('chat-area'), {
  endpoint: '/api/sub3/chat',
  getContext: () => ({ region: state.region, industry: state.industry, dong: state.dong }),
  getContextLabel: () => `${scopeLabel()} · ${industryLabel()}`,
  suggestions: ['점포가 가장 많은 동네는 어디야?', '경쟁이 심한 곳은 어디야?', '주의할 위험 요인은 뭐야?'],
  placeholder: '예: 노형동에 음식점이 몇 개야? (Enter 보내기, Shift+Enter 줄바꿈)',
  sampleAnswer: USE_SAMPLE ? answerSample : null,   // API 연동 후에는 USE_SAMPLE 을 false 로
});

/* ───────── 조건 UI ───────── */

const fillSelects = () => {
  $('industry-select').innerHTML = ['전체', ...SAMPLE.industries]
    .map((name) => `<option value="${esc(name)}">${name === '전체' ? '전체 업종' : esc(name)}</option>`).join('');
  fillDongSelect();
};

const fillDongSelect = () => {
  const dongs = SAMPLE.dongs.filter((dong) => state.region === '전체' || dong.sigungu === state.region);
  $('dong-select').innerHTML = ['전체', ...dongs.map((dong) => dong.name)]
    .map((name) => `<option value="${esc(name)}">${name === '전체' ? '읍면동 전체' : esc(name)}</option>`).join('');
  $('dong-select').value = dongs.some((dong) => dong.name === state.dong) ? state.dong : '전체';
  state.dong = $('dong-select').value;
};

let current = null;
const refreshInsight = debounce(() => loadInsight(current), 250);

const render = () => {
  current = calc();
  renderKpis(current);
  renderCharts(current);
  renderHeatmap(current);
  renderRank(current);
  $('foot-source').textContent = `출처: 소상공인시장진흥공단 상가(상권)정보 · 기준 ${SAMPLE.stdrYm.slice(0, 4)}년 ${Number(SAMPLE.stdrYm.slice(4))}월 · ${scopeLabel()} · ${industryLabel()}`;
  refreshInsight();
  chat.reset();   // 조건이 바뀌면 근거 데이터가 달라지므로 대화를 새로 시작한다
};

const bindEvents = () => {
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
  $('insight-refresh').addEventListener('click', () => loadInsight(current));
  $('insight-retry').addEventListener('click', () => loadInsight(current));
};

$('data-badge').hidden = !USE_SAMPLE;
initLayout('sub3');
fillSelects();
bindEvents();
render();
