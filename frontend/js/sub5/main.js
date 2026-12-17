/**
 * sub5 상세 대시보드 (제주 물가지수 동향).
 * - 요약(/api/sub5/summary), 소비자동향(/api/sub5/survey), 인사이트(/api/sub5/insight)는 따로 불러온다:
 *   인사이트가 실패(502)해도 차트는 보여야 한다.
 * - 증감률·실질 계산은 백엔드가 하고, 화면은 응답을 그리기만 한다.
 */

import { initLayout } from '../common/layout.js';
import { api } from '../common/api.js';
import { initChat } from '../common/chat.js';
import { renderInsight, formatWon, formatNumber } from '../common/utils.js';

const COLOR = {
  real: '#7c3aed',      // sub5 주제색: 실질 증감
  nominal: '#94a3b8',   // 명목 증감
  price: '#f97316',     // 물가 상승 (감귤색 강조)
  down: '#2563eb',      // 하락
  zero: '#9aa5b1',
  grid: '#eef0f3',
  text: '#1f2933',
  muted: '#616e7c',
};
const MIN_COUNT_RANK = 30;   // 백엔드(services/sub5.py)와 같은 값: 이용건수가 이보다 적은 읍면동은 순위에서 뺀다
const DONG_SHOWN = 5;   // 읍면동 차트: 실질 증감 상위·하위 각 5곳

const $ = (id) => document.getElementById(id);
const insightArea = $('insight-area');
const state = { fromYear: 2021, toYear: 2024, visitorType: '전체', industry: '전체', region: '전체', dong: '전체' };
const charts = {};
let options = null;   // /api/sub5/options 응답

const esc = (text) => String(text)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

/* ───────── 표시 형식 ───────── */

const isNum = (value) => value !== null && value !== undefined;
/** 5.7 → '▲ 5.7%', -5.6 → '▼ 5.6%'. 색만으로 구분하지 않도록 기호를 함께 쓴다. */
const arrow = (value) => {
  if (!isNum(value)) return '-';
  const mark = value > 0 ? '▲' : value < 0 ? '▼' : '■';
  return `${mark} ${Math.abs(value).toFixed(1)}%`;
};
const tone = (value) => (!isNum(value) || value === 0 ? '' : value > 0 ? 'tone--up' : 'tone--down');
const signed = (value) => (isNum(value) ? `${value > 0 ? '+' : ''}${value.toFixed(1)}%` : '물가 없음');

/* ───────── 화면 문구 ───────── */

const scopeLabel = () => {
  if (state.dong !== '전체') return state.dong;
  return state.region === '전체' ? '제주 전체' : state.region;
};
const visitorLabel = () => (state.visitorType === '전체' ? '모든 방문객' : state.visitorType);
const industryLabel = () => (state.industry === '전체' ? '모든 업종' : state.industry);
const periodLabel = () => (state.fromYear === state.toYear ? `${state.toYear}년` : `${state.fromYear}~${state.toYear}년`);
const conditionParams = () => ({ ...state });

/* ───────── 한 줄 결론 ───────── */

/** 끝 연도의 명목·실질 증감으로 "물가를 빼면 결론이 어떻게 달라지는지" 한 문장을 만든다. */
const verdictOf = (nominal, real) => {
  if (nominal > 0 && real < 0) return '명목으로는 늘었지만 물가를 빼면 실제 소비는 줄었습니다.';
  if (nominal < 0 && real < nominal) return '명목 감소보다 실제 소비 감소가 더 큽니다.';
  if (nominal < 0 && real >= nominal) return '물가 하락 효과로 실제 소비 감소폭은 더 작습니다.';
  if (nominal > 0 && real >= 0) return `물가 효과를 빼면 증가폭이 ${(nominal - real).toFixed(1)}%p 작아집니다.`;
  return '명목과 실질 증감이 거의 같습니다.';
};

const renderHeadline = (data) => {
  const last = data.years[data.years.length - 1];
  const box = $('headline');
  if (!last || !isNum(last.nominalPct)) {
    box.hidden = true;
    return;
  }
  if (!isNum(last.realPct)) {
    $('headline-title').textContent = `${last.year}년 명목 ${signed(last.nominalPct)}`;
    $('headline-text').textContent = '물가지수가 없어 실질 증감은 계산하지 못했습니다.';
    box.hidden = false;
    return;
  }
  const flipped = data.years.filter((row) => isNum(row.realPct) && isNum(row.nominalPct) && row.nominalPct > 0 && row.realPct < 0 && row.year !== last.year).map((row) => row.year);
  $('headline-title').textContent = `${last.year}년 명목 ${signed(last.nominalPct)} → 물가를 빼면 실질 ${signed(last.realPct)}`;
  $('headline-text').textContent = `${verdictOf(last.nominalPct, last.realPct)} (물가 ${signed(last.pricePct)}).`
    + (flipped.length ? ` 같은 기간 명목은 늘었는데 실질은 줄어든 해: ${flipped.join(', ')}년.` : '');
  box.hidden = false;
};

/* ───────── KPI ───────── */

const setKpi = (n, value, sub, className = '') => {
  const el = $(`kpi${n}-value`);
  el.textContent = value;
  el.className = `kpi-card__value ${className}`.trim();
  $(`kpi${n}-sub`).textContent = sub;
};

const renderKpis = (data) => {
  const { kpi } = data;
  setKpi(1, arrow(kpi.nominalPct), `${kpi.year}년 카드 이용금액, 전년 대비`, tone(kpi.nominalPct));
  setKpi(2, arrow(kpi.pricePct), isNum(kpi.pricePct) ? `${kpi.year}년 소비자물가지수, 전년 대비` : `${kpi.year}년은 물가지수가 없습니다`, tone(kpi.pricePct));
  setKpi(3, arrow(kpi.realPct), isNum(kpi.realPct) ? '명목에서 물가 효과를 뺀 값' : '물가지수가 없어 계산하지 않았습니다', tone(kpi.realPct));
};

/* ───────── 차트 공통 ───────── */

const percentScale = () => ({
  grid: {
    color: (ctx) => (ctx.tick && ctx.tick.value === 0 ? COLOR.zero : COLOR.grid),
  },
  border: { display: false },
  ticks: { color: COLOR.muted, callback: (value) => `${value}%` },
});

const redraw = (key, canvasId, config) => {
  if (charts[key]) charts[key].destroy();
  charts[key] = new Chart($(canvasId), config);
};

/* ───────── 연도별 명목·물가·실질 ───────── */

const renderYearChart = (data) => {
  const labels = data.years.map((row) => `${row.year}년`);
  const series = (label, key, color) => ({
    label,
    data: data.years.map((row) => (isNum(row[key]) ? row[key] : null)),
    backgroundColor: color,
    borderRadius: 4,
    maxBarThickness: 36,
  });
  redraw('year', 'chart-year', {
    type: 'bar',
    data: {
      labels,
      datasets: [
        series('명목 증감', 'nominalPct', COLOR.nominal),
        series('물가 상승', 'pricePct', COLOR.price),
        series('실질 증감', 'realPct', COLOR.real),
      ],
    },
    options: {
      maintainAspectRatio: false,
      animation: { duration: 250 },
      plugins: {
        legend: { position: 'bottom', labels: { color: COLOR.text, usePointStyle: true } },
        tooltip: { callbacks: { label: (ctx) => `${ctx.dataset.label}: ${signed(ctx.parsed.y)}` } },
      },
      scales: {
        x: { grid: { display: false }, ticks: { color: COLOR.text } },
        y: percentScale(),
      },
    },
  });
  const noPrice = data.years.filter((row) => !isNum(row.priceIndex)).map((row) => row.year);
  $('c1-title').textContent = `연도별 명목·물가·실질 증감률 · ${scopeLabel()} · ${visitorLabel()} · ${industryLabel()}`;
  $('c1-caption').textContent = noPrice.length
    ? `명목 증감 ≈ 물가 상승 + 실질 증감입니다. ${noPrice.join(', ')}년은 물가지수가 없어 실질 증감을 비워 두었습니다.`
    : '명목 증감 ≈ 물가 상승 + 실질 증감입니다. 실질 = 명목 ÷ 소비자물가지수.';
};

/* ───────── 그룹별 비교 (방문객 유형·업종·읍면동) ───────── */

/** 물가지수가 없는 해는 실질 증감이 모두 비어 있다. 그때는 명목 증감으로 대신 그린다. */
const valueOf = (item, nominalOnly) => (nominalOnly ? item.nominalPct : item.realPct);

/** 이용건수가 적은 그룹 설명(툴팁·안내용). 30건 미만이면 "건수 적음", 10건 미만이면 증감률을 내지 않는다 */
const countNote = (item) => (!item.lowCount ? '' : isNum(item.nominalPct) ? ' · 이용건수 적음' : ' · 이용건수가 적어 증감률 없음');

const drawGroup = (key, canvasId, items, selected, nominalOnly) => {
  const metric = nominalOnly ? '명목 증감' : '실질 증감';
  const colors = items.map((item) => {
    if (selected && item.name === selected) return COLOR.price;
    const value = valueOf(item, nominalOnly);
    return isNum(value) && value < 0 ? COLOR.down : COLOR.real;
  });
  redraw(key, canvasId, {
    type: 'bar',
    data: {
      labels: items.map((item) => item.name),
      datasets: [{
        data: items.map((item) => (isNum(valueOf(item, nominalOnly)) ? valueOf(item, nominalOnly) : null)),
        backgroundColor: colors,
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
        tooltip: {
          callbacks: {
            title: (ctx) => {
              const item = items[ctx[0].dataIndex];
              return item.sigungu ? `${item.sigungu} ${item.name}` : item.name;
            },
            label: (ctx) => `${metric}: ${signed(ctx.parsed.x)}`,
            afterLabel: (ctx) => {
              const item = items[ctx.dataIndex];
              const nominal = nominalOnly ? '' : `명목 증감: ${signed(item.nominalPct)} · `;
              return `${nominal}이용금액 ${formatWon(item.nominalAmount)} · ${formatNumber(item.useCount)}건${countNote(item)}`;
            },
          },
        },
      },
      scales: {
        x: percentScale(),
        y: { grid: { display: false }, ticks: { color: COLOR.text } },
      },
    },
  });
};

const renderGroups = (data) => {
  const year = data.byVisitorType.year;
  const nominalOnly = data.byVisitorType.items.every((item) => !isNum(item.realPct));
  const metric = nominalOnly ? '명목 증감' : '실질 증감';
  const noPriceNote = nominalOnly ? ` ${year}년은 물가지수가 없어 실질 대신 명목 증감을 보여 줍니다.` : '';

  drawGroup('visitor', 'chart-visitor', data.byVisitorType.items, state.visitorType, nominalOnly);
  $('c2-title').textContent = `방문객 유형별 ${metric} (${year}년)`;
  $('c2-caption').textContent = `선택한 방문객 유형과 상관없이 세 유형을 모두 보여 줍니다. 외국인 관광객은 코로나로 줄었던 작은 규모에서 회복한 효과가 큽니다.${noPriceNote}`;

  drawGroup('industry', 'chart-industry', data.byIndustry.items, state.industry, nominalOnly);
  $('c3-title').textContent = `업종별 ${metric} (${year}년)`;
  $('c3-caption').textContent = `${scopeLabel()} · ${visitorLabel()} 기준. 선택한 업종과 상관없이 모든 업종을 보여 줍니다.${noPriceNote}`;

  const all = data.byDong.items.filter((item) => !item.lowCount);   // 이용건수가 적은 읍면동은 순위에서 뺀다
  const skipped = data.byDong.items.length - all.length;
  const shown = all.length > DONG_SHOWN * 2 ? [...all.slice(0, DONG_SHOWN), ...all.slice(-DONG_SHOWN)] : all;
  const skipNote = skipped ? ` 이용건수가 ${MIN_COUNT_RANK}건 미만인 ${skipped}곳은 증감률이 불안정해 순위에서 뺐습니다.` : '';
  drawGroup('dong', 'chart-dong', shown, state.dong, nominalOnly);
  $('c4-title').textContent = `읍면동별 ${metric} 상위·하위 ${DONG_SHOWN} (${year}년)`;
  $('c4-caption').textContent = nominalOnly
    ? `${visitorLabel()} · ${industryLabel()} 기준, 전체 ${data.byDong.items.length}개 읍면동 중 명목 증감이 큰 순입니다.${noPriceNote}${skipNote}`
    : `${visitorLabel()} · ${industryLabel()} 기준, 전체 ${data.byDong.items.length}개 읍면동 중 실질 증감이 큰 순입니다. 물가는 제주 전체 값을 똑같이 적용해서 순위 차이는 명목 금액 차이와 같습니다.${skipNote}`;
};

/* ───────── 소비자동향과 도민 소비 ───────── */

const strength = (r) => {
  if (!isNum(r)) return '표본이 적어 계산하지 않음';
  const size = Math.abs(r);
  const direction = r < 0 ? '반대 방향으로 ' : '';
  if (size < 0.2) return '거의 없음';
  if (size < 0.4) return `${direction}약함`;
  if (size < 0.7) return `${direction}보통`;
  return `${direction}강함`;
};

// 소비자심리지수 값이 없는 달을 연도별로 묶어 문장으로 만든다. (예: 2023년 3~8월·10~12월)
const gapNotice = (points) => {
  const missing = {};
  points.filter((p) => !isNum(p.consumerSentiment)).forEach((p) => {
    const year = p.yearMonth.slice(0, 4);
    (missing[year] = missing[year] || []).push(Number(p.yearMonth.slice(4)));
  });
  const ranges = (months) => {
    const out = [];
    months.forEach((month) => {
      const last = out[out.length - 1];
      if (last && last[1] === month - 1) last[1] = month;
      else out.push([month, month]);
    });
    return out.map(([from, to]) => (from === to ? `${from}월` : `${from}~${to}월`)).join('·');
  };
  const years = Object.keys(missing).sort();
  if (!years.length) return '';
  const shown = points.filter((p) => isNum(p.consumerSentiment)).length;
  return `소비자동향 자료가 없는 달은 차트에 표시하지 않았습니다(값이 있는 달 ${shown}개월). 없는 달: ${years.map((year) => (missing[year].length === 12 ? `${year}년 전체` : `${year}년 ${ranges(missing[year])}`)).join(', ')}.`;
};

const renderSurvey = (data) => {
  $('survey-error').hidden = true;
  const labels = data.points.map((point) => `${point.yearMonth.slice(2, 4)}.${point.yearMonth.slice(4)}`);
  const line = (label, values, color, axis, dash) => ({
    label,
    data: values,
    borderColor: color,
    backgroundColor: color,
    borderWidth: 2,
    borderDash: dash || [],
    pointRadius: 3,
    tension: 0.2,
    spanGaps: false,
    yAxisID: axis,
  });
  // 왼쪽 축의 0%와 오른쪽 축의 100(심리지수 기준선)이 같은 가로줄에 오도록 두 축을 위아래 대칭으로 맞춘다.
  // 눈금도 양쪽 모두 위·아래로 2칸씩(총 4칸)만 두어 눈금 줄이 서로 어긋나지 않게 한다.
  const reach = (values, base) => Math.max(0, ...values.filter(isNum).map((value) => Math.abs(value - base)));
  const niceAxis = (value) => {
    const step = [1, 2, 5, 10, 20, 25, 50].find((candidate) => candidate * 2 >= value + 1) || 50; // +1: 끝점이 테두리에 잘리지 않게 여유
    return { step, half: step * 2 };
  };
  const card = niceAxis(reach(data.points.map((p) => p.residentCardYoyPct), 0));
  const index = niceAxis(
    Math.max(reach(data.points.map((p) => p.consumerSentiment), 100), reach(data.points.map((p) => p.spendingOutlook), 100)),
  );
  redraw('survey', 'chart-survey', {
    type: 'line',
    data: {
      labels,
      datasets: [
        line('도민 카드 소비 (전년 동월 대비 %)', data.points.map((p) => p.residentCardYoyPct), COLOR.real, 'y'),
        line('소비자심리지수', data.points.map((p) => p.consumerSentiment), COLOR.price, 'y1'),
        line('소비지출전망CSI', data.points.map((p) => p.spendingOutlook), COLOR.muted, 'y1', [5, 4]),
      ],
    },
    options: {
      maintainAspectRatio: false,
      animation: { duration: 250 },
      interaction: { mode: 'index', intersect: false },
      plugins: { legend: { position: 'bottom', labels: { color: COLOR.text, usePointStyle: true } } },
      scales: {
        x: { grid: { display: false }, ticks: { color: COLOR.muted, maxTicksLimit: 14 } },
        y: { ...percentScale(), ticks: { ...percentScale().ticks, stepSize: card.step }, position: 'left', min: -card.half, max: card.half, title: { display: true, text: '도민 카드 소비 (전년 동월 대비 %)', color: COLOR.muted } },
        y1: {
          position: 'right',
          min: 100 - index.half,
          max: 100 + index.half,
          grid: { drawOnChartArea: false },
          border: { display: false },
          ticks: { color: COLOR.muted, stepSize: index.step },
          title: { display: true, text: '소비자동향 지수 (100 = 기준)', color: COLOR.muted },
        },
      },
    },
  });

  $('survey-gap').textContent = gapNotice(data.points);

  const rs = data.correlations.filter((item) => isNum(item.r)).map((item) => Math.abs(item.r));
  $('survey-lead').textContent = !rs.length
    ? '짝이 맞는 달이 적어 상관을 계산하지 못했습니다.'
    : Math.max(...rs) < 0.4
      ? '도민 소비와 소비자심리 사이에 뚜렷한 관계는 보이지 않았습니다. 아래 상관은 참고값이며 원인이 아닙니다.'
      : '도민 소비와 소비자심리가 어느 정도 함께 움직이지만, 표본이 작고 코로나 영향이 섞여 있어 참고용입니다. 원인으로 해석하지 않습니다.';
  $('corr-body').innerHTML = data.correlations.map((item) => `<tr>
    <td class="corr__td">${esc(item.indicator)}</td>
    <td class="corr__td">${esc(item.scope)}</td>
    <td class="corr__td corr__td--num">${item.n}</td>
    <td class="corr__td corr__td--num corr__td--strong">${isNum(item.r) ? item.r.toFixed(2) : '-'}</td>
    <td class="corr__td">${esc(strength(item.r))}</td>
  </tr>`).join('');
  $('survey-notes').innerHTML = data.notes.map((note) => `<li>${esc(note)}</li>`).join('');
};

const loadSurvey = async () => {
  try {
    renderSurvey(await api.get('/api/sub5/survey'));
  } catch (error) {
    $('survey-error-text').textContent = error.message;
    $('survey-error').hidden = false;
  }
};

/* ───────── 인사이트 ───────── */

// AI 서버는 팀 토큰 하나를 팀 전체가 1분 10회로 나눠 쓴다. 조건을 바꿀 때마다 부르면 다른 팀원 호출까지 막히므로,
// 인사이트는 「AI 인사이트 만들기」 버튼을 누를 때만 만든다(sub1·sub4 와 같은 방식). 조건이 바뀌면 옛 인사이트를 지우고 안내한다.
const INSIGHT_BUTTON = { idle: 'AI 인사이트 만들기', done: '다시 만들기', loading: '만드는 중…' };
const INSIGHT_ERROR_CODE = { 0: '연결 실패', 404: '오류 · 404', 422: '오류 · 422', 502: '오류 · 502', 503: '오류 · 503' };

const setInsightButton = (mode) => {
  const button = $('insight-refresh');
  button.textContent = INSIGHT_BUTTON[mode];
  button.disabled = mode === 'loading';   // 만드는 중에 여러 번 눌러 호출이 쌓이지 않게 한다
};

const showInsightIdle = (changed) => {
  $('insight-error').hidden = true;
  $('insight-basis').hidden = true;
  insightArea.setAttribute('aria-busy', 'false');
  insightArea.innerHTML = `<p class="insight-card__status">${changed ? '조회 조건이 바뀌었습니다. ' : ''}`
    + '「AI 인사이트 만들기」를 누르면 지금 조건(기간 · 방문객 유형 · 업종 · 지역)으로 AI가 분석합니다.</p>'
    + '<p class="insight-card__notice">AI 서버는 팀 전체가 1분에 10회까지 쓸 수 있어, 누를 때만 만듭니다. 응답까지 10초 안팎 걸립니다.</p>';
  setInsightButton('idle');
};

// AI 가 **굵게** 로 감싼 곳을 <strong> 으로 바꾼다. renderInsight 가 이미 HTML 을 이스케이프한 뒤라 안전하고, 짝이 안 맞는 ** 는 지운다.
const boldInsight = (container) => {
  container.querySelectorAll('.insight-card__summary, .insight-card__list li').forEach((el) => {
    el.innerHTML = el.innerHTML.replace(/\*\*([^*\n]+?)\*\*/g, '<strong>$1</strong>').replace(/\*\*/g, '');
  });
};

let insightSeq = 0;
let insightShown = false;   // 지금 화면에 인사이트(또는 오류)가 있으면 true. 조건이 바뀌면 지운다
const loadInsight = async () => {
  const seq = ++insightSeq;
  const basis = `${periodLabel()} · ${scopeLabel()} · ${visitorLabel()} · ${industryLabel()}`;
  $('insight-error').hidden = true;
  $('insight-basis').hidden = true;
  setInsightButton('loading');
  renderInsight(insightArea, { state: 'loading' });
  try {
    const data = await api.getInsight('/api/sub5/insight', conditionParams());
    if (seq !== insightSeq) return;   // 그사이 조건이 바뀌었으면 옛 조건의 결과는 버린다
    renderInsight(insightArea, { state: 'done', data });
    boldInsight(insightArea);
    if (data.fallback) {   // AI 서버를 쓸 수 없어 백엔드가 집계값으로 만든 규칙 요약: AI 분석이 아님을 분명히 알린다
      insightArea.insertAdjacentHTML('afterbegin', '<p class="insight-card__notice">AI 서버에 연결하지 못해 집계값으로 규칙에 따라 만든 요약입니다(AI 분석이 아닙니다). 연결되면 「다시 만들기」를 눌러 주세요.</p>');
    }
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

// 조건이 바뀌면: 만들던 인사이트는 버리고(insightSeq 증가), 보이던 인사이트는 지운 뒤 다시 누르라고 안내한다.
const resetInsight = () => {
  insightSeq += 1;
  showInsightIdle(insightShown);
  insightShown = false;
};

/* ───────── 질문하기 (공통 컴포넌트 js/common/chat.js) ───────── */

const chat = initChat($('chat-area'), {
  endpoint: '/api/sub5/chat',
  getContext: () => conditionParams(),
  getContextLabel: () => `${periodLabel()} · ${scopeLabel()} · ${visitorLabel()} · ${industryLabel()}`,
  suggestions: ['물가를 빼면 소비가 늘었어, 줄었어?', '어느 방문객 유형이 가장 많이 늘었어?', '소비자심리와 도민 소비는 관련이 있어?'],
  placeholder: '예: 2023년에 실질 소비가 줄어든 이유는? (Enter 보내기, Shift+Enter 줄바꿈)',
});

/* ───────── 조건 UI ───────── */

const yearOption = (year) => `<option value="${year}">${year}년${options.priceYears.includes(year) ? '' : ' (물가 없음)'}</option>`;

/** 시작 연도는 끝 연도 이하, 끝 연도는 시작 연도 이상만 고를 수 있게 해서 거꾸로 고르는 일을 막는다. */
const fillYearSelects = () => {
  $('from-select').innerHTML = options.years.filter((year) => year <= state.toYear).map(yearOption).join('');
  $('to-select').innerHTML = options.years.filter((year) => year >= state.fromYear).map(yearOption).join('');
  $('from-select').value = String(state.fromYear);
  $('to-select').value = String(state.toYear);
};

const fillSelect = (id, values, allLabel) => {
  $(id).innerHTML = ['전체', ...values]
    .map((name) => `<option value="${esc(name)}">${name === '전체' ? allLabel : esc(name)}</option>`).join('');
};

const fillDongSelect = () => {
  const dongs = options.dongs.filter((dong) => state.region === '전체' || dong.sigungu === state.region);
  fillSelect('dong-select', dongs.map((dong) => dong.name), '읍면동 전체');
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
  $('summary-error').hidden = true;
  resetInsight();   // AI 는 부르지 않고 「AI 인사이트 만들기」 안내로 돌린다(옛 조건의 인사이트가 남지 않게)
  try {
    const data = await api.get('/api/sub5/summary', conditionParams());
    if (seq !== summarySeq) return;   // 더 새로운 조회가 있으면 버린다
    renderHeadline(data);
    renderKpis(data);
    renderYearChart(data);
    renderGroups(data);
    $('foot-source').textContent = `출처: ${data.source}, 제주지역 물가지수 동향(제주연구원), 소비자동향조사(한국은행) · ${periodLabel()} · ${scopeLabel()}`;
    $('foot-notes').innerHTML = data.notes.map((note) => `<li>${esc(note)}</li>`).join('');
  } catch (error) {
    if (seq !== summarySeq) return;
    showSummaryError(error);
    return;
  }
  chat.reset();   // 조건이 바뀌면 근거 데이터가 달라지므로 대화를 새로 시작한다
};

const bindEvents = () => {
  $('from-select').addEventListener('change', (event) => { state.fromYear = Number(event.target.value); fillYearSelects(); render(); });
  $('to-select').addEventListener('change', (event) => { state.toYear = Number(event.target.value); fillYearSelects(); render(); });
  $('visitor-select').addEventListener('change', (event) => { state.visitorType = event.target.value; render(); });
  $('industry-select').addEventListener('change', (event) => { state.industry = event.target.value; render(); });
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
  $('dong-select').addEventListener('change', (event) => { state.dong = event.target.value; render(); });
  $('filter-form').addEventListener('submit', (event) => { event.preventDefault(); render(); });
  $('insight-refresh').addEventListener('click', loadInsight);
  $('insight-retry').addEventListener('click', loadInsight);
  $('summary-retry').addEventListener('click', render);
  $('survey-retry').addEventListener('click', loadSurvey);
};

const init = async () => {
  initLayout('sub5');
  try {
    options = await api.get('/api/sub5/options');
  } catch (error) {
    showSummaryError(error);
    return;
  }
  state.fromYear = options.defaultFromYear;
  state.toYear = options.defaultToYear;
  fillYearSelects();
  fillSelect('visitor-select', options.visitorTypes, '모든 방문객');
  fillSelect('industry-select', options.industries, '전체 업종');
  fillDongSelect();
  bindEvents();
  render();
  loadSurvey();
};

init();
