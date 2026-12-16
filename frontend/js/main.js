/**
 * 메인 대시보드
 *
 * 1) 주제 카드 5개: 제목·설명만 보여 주고 각 주제 화면으로 이동한다(기존 형태 그대로).
 * 2) 주제별 인사이트 요약(강조 차트형): 카드 아래 3열 패널. 주제마다 "핵심 수치 → 차트 → 요약 → 자세히 보기" 순서이고,
 *    여섯째 칸에는 주제별 데이터 기준 기간을 모아 둔다.
 *    - 차트는 회색으로 그리고, 요약 문장이 말하는 항목(가장 많이 늘어난 권역, 최근 달, 최다 업종, 최다 시간대, 실질 증감)만
 *      주제색으로 칠해 값을 적는다.
 *    - 요약은 두 단: 주제색 굵은 글씨의 핵심 문장(1~2문장) + 회색 작은 글씨의 기준·용어 설명(NOTES).
 *    - 요약은 주제별 card.js(loadCard)의 요약 수치로 규칙에 따라 만든 문장이다. 메인 화면에서는 AI 를 부르지 않는다
 *      (팀 AI 호출 한도 1분 10회 보호. 화면을 열 때마다 5개 주제 인사이트를 만들면 한도를 바로 넘는다).
 *    - 차트 자료는 각 주제 summary API 를 그대로 쓴다(새 API 없음). sub1 은 card.js 가 이미 모은 권역별 증감을 쓴다.
 *    - 한 주제가 실패해도 다른 주제는 그대로 보인다. 차트만 실패하면 요약은 보여 준다.
 */

import { api } from './common/api.js';
import { TOPICS, initLayout, pageUrl } from './common/layout.js';
import { formatPercent, formatYm } from './common/utils.js';

// key → { status: 'loading' | 'ok' | 'error', card, summary, shortSummary, chart }
const state = Object.fromEntries(TOPICS.map(({ key }) => [key, { status: 'loading', card: null, summary: '', shortSummary: '', chart: null }]));
const charts = [];   // 다시 그리기 전에 없앨 Chart.js 인스턴스

// ---------------------------------------------------------------- 주제 카드 (기존 형태)

const renderTopics = () => {
  const list = document.getElementById('topic-list');
  list.innerHTML = TOPICS.map(({ key, title, description }) => `
    <li>
      <a class="topic-card topic-card--${key}" href="${pageUrl(key)}" aria-label="${title} 상세 대시보드로 이동">
        <article>
          <h2 class="topic-card__label">${title}</h2>
          <p class="topic-card__desc">${description}</p>
        </article>
      </a>
    </li>`).join('');
};

// ---------------------------------------------------------------- 요약 문장 (card.js 결과 → 1~2문장)

const escapeHtml = (text) => String(text ?? '').replace(/[&<>"']/g, (ch) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[ch]));

/** 마지막 글자에 받침이 있는지 (조사 고르기용). 숫자는 읽는 소리, %는 '퍼센트'로 본다 */
const hasBatchim = (word) => {
  const last = String(word).trim().slice(-1);
  const code = last.charCodeAt(0);
  if (code >= 0xac00 && code <= 0xd7a3) return (code - 0xac00) % 28 !== 0;
  if (/[0-9]/.test(last)) return '013678'.includes(last);
  return false;
};
const withJosa = (word, batchim, plain) => `${word}${hasBatchim(word) ? batchim : plain}`;

const VERB = { up: '늘었습니다', down: '줄었습니다' };
const verbOf = (tone) => VERB[tone] || '비슷했습니다';
const timeOf = (card) => card.period.split(' · ')[0];

/** sub1: 소비가 가장 많은 읍면동과 권역별 전년 같은 기간 대비 증감을 먼저 말한다 */
const sub1RegionText = ({ topDongs = [], areas = [], areaCount = 0 } = {}) => {
  const sentences = [];
  const [first, ...rest] = topDongs;
  if (first) {
    const others = rest.map((item) => item.name).join('·');
    sentences.push(`읍면동 가운데 ${first.name}(${first.value})의 소비가 가장 많았고${others ? `, ${others}${hasBatchim(others) ? '이' : '가'} 뒤를 잇습니다` : '습니다'}.`);
  }
  if (areas.length) {
    const ups = areas.filter((item) => item.growth > 0);
    const [lead] = areas;
    const leadText = `${withJosa(lead.name, '이', '가')} ${formatPercent(lead.growth)}로 가장 많이 늘었습니다`;
    if (ups.length && ups.length === areaCount) sentences.push(`권역 ${areaCount}곳 모두 전년 같은 기간보다 늘었고, ${leadText}.`);
    else if (ups.length) sentences.push(`권역 ${areaCount}곳 중 ${ups.length}곳이 전년 같은 기간보다 늘었고, ${leadText}.`);
    else sentences.push(`권역 ${areaCount}곳 모두 전년 같은 기간보다 줄었습니다.`);
  }
  return sentences.join(' ');
};

const SUMMARIES = {
  sub1: (card) => {
    const [total, share, foreign] = card.metrics;
    const first = total.delta
      ? `${timeOf(card)} 제주 카드 소비는 ${total.value}, 전년 같은 기간보다 ${total.delta} ${verbOf(total.tone)}.`
      : `${timeOf(card)} 제주 카드 소비는 ${total.value}입니다.`;
    const second = foreign.delta
      ? `관광객 소비 비중이 ${share.value}이고, 외국인 관광객 소비는 ${foreign.delta} ${verbOf(foreign.tone)}.`
      : `관광객 소비 비중은 ${share.value}입니다.`;
    return `${sub1RegionText(card.regions)} ${first} ${second}`.trim();
  },
  sub2: (card) => {
    const [, dining, menu] = card.metrics;
    const first = dining.delta
      ? `${timeOf(card)} 도민 외식 소비는 ${dining.value}, 전월보다 ${dining.delta} ${verbOf(dining.tone)}.`
      : `${timeOf(card)} 도민 외식 소비는 ${dining.value}입니다.`;
    const second = menu.delta ? `외식 메뉴 가운데 ${withJosa(menu.value, '이', '가')} ${menu.delta} 가격으로 가장 비쌉니다.` : '';
    return `${first} ${second}`.trim();
  },
  sub3: (card) => {
    const [total, top] = card.metrics;
    const industry = top.label.replace('최다 업종', '').trim();
    const first = industry
      ? `제주 점포 ${total.value} 가운데 ${withJosa(industry, '이', '가')} ${top.value}(${top.delta})로 가장 많습니다.`
      : `제주 점포는 ${total.value}입니다.`;
    return `${first} 점포 수만으로 경쟁 강도를 단정할 수 없어 업종 쏠림 지수와 함께 봐야 합니다.`;
  },
  sub4: (card) => {
    const [time, age, resident] = card.metrics;
    const first = time.delta
      ? `카드 소비는 ${withJosa(time.value, '으로', '로')} 가장 많고 ${time.delta}가 뒤따릅니다.`
      : `카드 소비는 ${withJosa(time.value, '으로', '로')} 가장 많습니다.`;
    return `${first} 연령대는 ${withJosa(age.value, '으로', '로')} 가장 크고, 도민 소비 비중은 ${resident.value}입니다.`;
  },
  sub5: (card) => {
    const [real, price, nominal] = card.metrics;
    const first = `${timeOf(card)} 카드 소비는 명목 ${nominal.delta ?? '-'}, 물가 상승률 ${price.value}, 물가 영향을 걷어낸 실질 증감 ${real.value}입니다.`;
    if (nominal.tone === 'up' && real.tone === 'down') {
      return `${first} 겉으로는 늘었지만 물가를 감안하면 실제 소비는 줄어든 것으로 보입니다.`;
    }
    return `${first} 실질 기준으로 소비가 ${verbOf(real.tone)}.`;
  },
};

// 3열 패널은 폭이 좁아 sub1 은 지역 문장(소비 상위 읍면동·권역별 증감)만 쓴다. 도식이 권역별 증감이라 짝이 맞고,
// 빠진 전체 소비 수치는 패널 위쪽 핵심 수치(카드 소비 +2.0%)가 보여 준다. 지역 자료가 없으면 전체 요약으로 되돌린다.
const SHORT_SUMMARIES = {
  sub1: (card) => sub1RegionText(card.regions),
};

// 패널 위쪽 핵심 수치 1개 (card.js 의 metrics 에서 고른다)
const HEADLINES = {
  sub1: (card) => ({ ...card.metrics[0], label: `제주 카드 소비 · ${timeOf(card)}` }),
  sub2: (card) => ({ ...card.metrics[1], label: `도민 외식 소비 · ${timeOf(card)} (전월 대비)` }),
  sub3: (card) => ({ ...card.metrics[0], label: '제주 점포 수 · 최신 시점', delta: card.metrics[1].delta ? `${card.metrics[1].label.replace('최다 업종', '최다')} ${card.metrics[1].delta}` : null }),
  sub4: (card) => ({ ...card.metrics[0], label: '가장 많이 쓰는 시간대 · 전체 기간' }),
  // 배지(명목 증감)는 실질과 방향이 다를 수 있어 색·화살표 없이 보여 준다
  sub5: (card) => ({ ...card.metrics[0], label: `물가를 뺀 실질 소비 증감 · ${timeOf(card)}`, tone: null }),
};

// 요약 아래 회색 설명: 용어 정의 · 기준 시점 · 출처 · 해석 주의 (각 주제 화면과 설계 문서의 기준을 따른다)
const NOTES = {
  sub1: (card) => `권역 = 제주관광빅데이터플랫폼이 나눈 6개 권역. 증감률 = ${timeOf(card)} 카드 소비를 전년 같은 기간과 비교한 값. `
    + '읍면동 순위 = 단발성 고액 결제 의심 칸을 뺀 합계 기준. 카드 소비 = 제주에서 결제된 BC카드 개인 소비(현금·다른 카드사·법인 제외)로, '
    + '도민·내국인 관광객·외국인 관광객을 모두 더한 값입니다.',
  sub2: (card) => `도민 외식 소비 = BC카드 도민·개인의 음식점 결제(세부업종 19개, 제주 전체), ${timeOf(card)} 값을 전월과 비교. `
    + '외식물가 = 행정안전부 지방물가정보(조사 업소 평균) 메뉴 가격을 다른 시도 15곳 평균과 비교, 삼겹살은 200g 환산 가격. '
    + '차트 세로축은 0부터 시작합니다.',
  sub3: (card) => `점포 수 = 소상공인시장진흥공단 상가(상권)정보, ${timeOf(card)} 한 시점(월별 추이 없음), 중복 등록 제외. `
    + '업종 = 일반 상권형과 전문·사무서비스형을 합친 값. 등록 점포 기준이라 매출·유동인구는 반영되지 않습니다.',
  sub4: () => '시간대 비율 = 제주데이터허브 「시간대별 카드 이용금액 현황」 전체 기간 합계에서 각 시간대가 차지하는 비중. '
    + '법인 카드 제외, 지역·업종 구분 없는 제주 전체 값이며 요일 정보는 없습니다. 연령대 순위는 연령을 알 수 없는 금액을 뺀 기준.',
  sub5: () => '실질 = 명목 카드 소비 ÷ 소비자물가지수(2020년=100, 연 단위 제주 전체 값). 카드 소비는 sub1 BC카드 개인 소비에서 이상치를 뺀 값. '
    + '물가가 연 단위라 실질 증감은 2021~2024년만 계산합니다.',
};

// ---------------------------------------------------------------- 도식 자료 (주제 화면의 핵심 차트 1개)
// 반환: { title, type: 'bar' | 'line', horizontal, labels, datasets: [{ label, data, role }], unit, signed, highlight }
//   highlight: 강조할 항목 순번(요약 문장이 말하는 항목). sub5 는 role 이 'main' 인 데이터셋(실질)을 강조한다.

const round1 = (value) => (value === null || value === undefined ? null : Math.round(value * 10) / 10);
const monthLabel = (ym) => `${Number(String(ym).slice(4))}월`;
const argMax = (values) => values.reduce((best, v, i) => (v > values[best] ? i : best), 0);

const CHART_DATA = {
  sub1: async (card) => {
    const areas = card.regions?.areas || [];
    if (!areas.length) return null;
    return {
      title: '권역별 소비 증감률 (전년 같은 기간 대비)',
      type: 'bar', horizontal: true, unit: '%', signed: true, highlight: 0,
      labels: areas.map((item) => item.name),
      datasets: [{ label: '증감률', data: areas.map((item) => round1(item.growth)) }],
    };
  },
  sub2: async () => {
    const { dining, ymFrom, ymTo } = await api.get('/api/sub2/summary');
    const data = dining.monthly.map((item) => Math.round(item.amount / 1e8));
    return {
      title: `도민 외식 소비 월별 추이 (${formatYm(ymFrom)}~${formatYm(ymTo)}, 억 원)`,
      type: 'line', unit: '억', highlight: data.length - 1,
      labels: dining.monthly.map((item) => monthLabel(item.yearMonth)),
      datasets: [{ label: '도민 외식 소비', data }],
    };
  },
  // 요약(제주 점포 58,688개 중 음식 32.8%)과 같은 기준이 되도록 두 분석 구분을 합친다(업종이 겹치지 않아 더하면 전체).
  // 업종이 많아 상위 6개 + 기타로 묶는다
  sub3: async () => {
    const results = await Promise.all(['general', 'specialized'].map((segment) => api.get('/api/sub3/summary', { segment })));
    const items = results.flatMap((r) => r.industryChart).sort((a, b) => b.value - a.value);
    const top = items.slice(0, 6);
    const rest = items.slice(6).reduce((sum, item) => sum + item.value, 0);
    if (rest > 0) top.push({ name: '기타', value: rest });
    return {
      title: '업종별 점포 수 (제주 전체, 상위 6개 + 기타)',
      type: 'bar', horizontal: true, unit: '개', highlight: 0,
      labels: top.map((item) => item.name),
      datasets: [{ label: '점포 수', data: top.map((item) => item.value) }],
    };
  },
  sub4: async () => {
    const { hourly } = await api.get('/api/sub4/summary');
    const data = hourly.map((item) => round1(item.ratio));
    return {
      title: '하루 시간대별 카드 이용 비율 (전체 기간)',
      type: 'bar', unit: '%', highlight: argMax(data),
      labels: hourly.map((item) => item.timeType),
      datasets: [{ label: '이용 비율', data }],
    };
  },
  sub5: async () => {
    const { years } = await api.get('/api/sub5/summary');
    return {
      title: '연도별 명목·물가·실질 증감률 (전년 대비)',
      type: 'bar', unit: '%', signed: true, highlight: years.length - 1,
      labels: years.map((item) => `${item.year}년`),
      datasets: [
        { label: '명목', data: years.map((item) => item.nominalPct), role: 'sub' },
        { label: '물가', data: years.map((item) => item.pricePct), role: 'sub2' },
        { label: '실질', data: years.map((item) => item.realPct), role: 'main' },
      ],
    };
  },
};

// ---------------------------------------------------------------- 색

const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/** '#0f766e' → [15, 118, 110]. 캔버스는 CSS color-mix 를 못 읽을 수 있어 직접 섞는다 */
const hexToRgb = (hex) => {
  const value = hex.replace('#', '');
  const full = value.length === 3 ? value.split('').map((ch) => ch + ch).join('') : value;
  return [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16));
};
const rgba = (hex, alpha) => `rgba(${hexToRgb(hex).join(', ')}, ${alpha})`;

const GRAY = '#d5dbe1';
const GRAY_DARK = '#9aa5b1';

const topicColor = (key) => cssVar(`--color-topic-${key}`);

/** signed: 증감률이면 양수에 '+' 를 붙인다(구성비·금액에는 붙이지 않는다) */
const signText = (value, unit, signed = false) => {
  if (value === null || value === undefined) return '-';
  const sign = signed && value > 0 ? '+' : '';
  return `${sign}${Number(value).toLocaleString('ko-KR')}${unit}`;
};

// ---------------------------------------------------------------- 강조 차트 (Chart.js)

/** 강조 항목에만 값을 적는 작은 플러그인 (chartjs-plugin-datalabels 없이) */
const valueLabelPlugin = {
  id: 'valueLabels',
  afterDatasetsDraw(chart, _args, opts) {
    if (!opts || !opts.show) return;
    const { ctx } = chart;
    const horizontal = chart.options.indexAxis === 'y';
    ctx.save();
    ctx.font = '600 11px system-ui, sans-serif';
    ctx.fillStyle = opts.color;
    chart.data.datasets.forEach((dataset, di) => {
      chart.getDatasetMeta(di).data.forEach((el, i) => {
        if (!opts.show(di, i)) return;
        const value = dataset.data[i];
        const text = signText(value, opts.unit, opts.signed);
        if (horizontal) {
          ctx.textAlign = value < 0 ? 'right' : 'left';
          ctx.textBaseline = 'middle';
          ctx.fillText(text, el.x + (value < 0 ? -4 : 4), el.y);
        } else {
          ctx.textAlign = 'center';
          ctx.textBaseline = value < 0 ? 'top' : 'bottom';
          ctx.fillText(text, el.x, el.y + (value < 0 ? 4 : -6));
        }
      });
    });
    ctx.restore();
  },
};

const destroyCharts = () => {
  while (charts.length) charts.pop().destroy();
};

const drawChart = (canvas, key, spec) => {
  if (!window.Chart) return;
  const base = topicColor(key);
  const isMain = (ds) => !ds.role || ds.role === 'main';
  const datasets = spec.datasets.map((ds) => {
    const roleColor = { sub: GRAY, sub2: GRAY_DARK }[ds.role] || base;
    if (spec.type === 'line') {
      return {
        label: ds.label, data: ds.data, fill: true, tension: 0.35, borderWidth: 2,
        borderColor: base, backgroundColor: rgba(base, 0.1),
        pointRadius: ds.data.map((_, i) => (i === spec.highlight ? 5 : 0)),
        pointBackgroundColor: base, pointBorderColor: '#fff', pointBorderWidth: 2, pointHoverRadius: 4,
      };
    }
    const colors = isMain(ds) && spec.datasets.length === 1
      ? ds.data.map((_, i) => (i === spec.highlight ? base : GRAY))
      : roleColor;
    return { label: ds.label, data: ds.data, backgroundColor: colors, borderRadius: 4, barPercentage: 0.72, categoryPercentage: 0.8 };
  });
  const valueAxis = spec.horizontal ? 'x' : 'y';
  const mainIndex = spec.datasets.findIndex(isMain);
  charts.push(new window.Chart(canvas, {
    type: spec.type,
    data: { labels: spec.labels, datasets },
    plugins: [valueLabelPlugin],
    options: {
      indexAxis: spec.horizontal ? 'y' : 'x',
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      layout: { padding: { top: 16, right: spec.horizontal ? 44 : 6 } },
      plugins: {
        legend: { display: datasets.length > 1, position: 'bottom', labels: { boxWidth: 10, boxHeight: 10, font: { size: 11 } } },
        tooltip: { callbacks: { label: (ctx) => `${ctx.dataset.label} ${signText(ctx.raw, spec.unit, spec.signed)}` } },
        valueLabels: {
          unit: spec.unit, signed: spec.signed, color: cssVar('--color-text'),
          show: (di, i) => di === mainIndex && i === spec.highlight,
        },
      },
      scales: {
        // 세로축(값 축)은 0부터 시작한다(sub2 선 그래프 포함). 0 기준선만 진하게
        [valueAxis]: {
          beginAtZero: true,
          grid: { color: (c) => (c.tick.value === 0 ? GRAY_DARK : cssVar('--color-grid')) },
          border: { display: false },
          ticks: { font: { size: 10 }, color: GRAY_DARK, maxTicksLimit: 5 },
        },
        [spec.horizontal ? 'y' : 'x']: {
          grid: { display: false },
          border: { display: false },
          ticks: { font: { size: 11 }, color: cssVar('--color-text-muted'), autoSkip: !spec.horizontal, maxRotation: 0 },
        },
      },
    },
  }));
};

// ---------------------------------------------------------------- 패널 조각

const TOPIC_BY_KEY = Object.fromEntries(TOPICS.map((topic) => [topic.key, topic]));
const DELTA_MARK = { up: '▲', down: '▼' };

const headlineHtml = (key) => {
  const { status, card } = state[key];
  if (status !== 'ok') return '<div class="insight-panel__kpi insight-panel__kpi--empty"></div>';
  const { label, value, delta, tone } = HEADLINES[key](card);
  return `
    <div class="insight-panel__kpi">
      <span class="insight-panel__kpi-label">${escapeHtml(label)}</span>
      <span class="insight-panel__kpi-row">
        <strong class="insight-panel__kpi-value">${escapeHtml(value)}</strong>
        ${delta ? `<span class="insight-panel__kpi-delta${tone ? ` insight-panel__kpi-delta--${tone}` : ''}">${DELTA_MARK[tone] || ''}${escapeHtml(delta)}</span>` : ''}
      </span>
    </div>`;
};

const chartHtml = (key) => {
  const { status, chart } = state[key];
  if (status !== 'ok' || !chart) {
    const message = status === 'loading' ? '불러오는 중입니다…' : '차트를 표시할 수 없습니다.';
    return `<div class="insight-panel__visual insight-panel__visual--empty">${message}</div>`;
  }
  return `
    <figure class="insight-panel__figure">
      <figcaption class="insight-panel__caption">${escapeHtml(chart.title)}</figcaption>
      <div class="insight-panel__visual"><canvas data-chart="${key}" role="img" aria-label="${escapeHtml(chart.title)}"></canvas></div>
    </figure>`;
};

/** 요약: 주제색 굵은 핵심 문장 + 회색 기준·용어 설명 */
const summaryHtml = (key) => {
  const { status, card, summary, shortSummary } = state[key];
  if (status === 'loading') return '<div class="insight-summary insight-summary--muted">요약을 불러오는 중입니다…</div>';
  if (status === 'error') return '<div class="insight-summary insight-summary--muted">요약을 불러오지 못했습니다. 주제 화면에서 확인해 주세요.</div>';
  return `
    <div class="insight-summary" role="note" aria-label="요약">
      <p class="insight-summary__lead">${escapeHtml(shortSummary || summary)}</p>
      <p class="insight-summary__note">${escapeHtml(NOTES[key](card))}</p>
    </div>`;
};

const panelHtml = (key) => {
  const { title } = TOPIC_BY_KEY[key];
  return `
    <article class="insight-panel topic-card--${key}">
      <header class="insight-panel__head"><span class="insight-panel__dot" aria-hidden="true"></span><h3 class="insight-panel__title">${title}</h3></header>
      ${headlineHtml(key)}
      ${chartHtml(key)}
      ${summaryHtml(key)}
      <a class="insight-panel__more" href="${pageUrl(key)}" aria-label="${title} 상세 대시보드로 이동">자세히 보기<span aria-hidden="true">→</span></a>
    </article>`;
};

/** 여섯째 칸: 주제별 데이터 기준 기간 (3열 격자의 빈칸을 채우고, 요약이 어느 시점 값인지 한곳에서 보여 준다) */
const basisHtml = () => `
  <aside class="insight-basis" aria-label="주제별 데이터 기준">
    <h3 class="insight-basis__title">데이터 기준</h3>
    <ul class="insight-basis__list">
      ${TOPICS.map(({ key, title }) => {
        const { status, card } = state[key];
        const period = status === 'ok' ? card.period.split(' · ').slice(0, 2).join(' · ') : (status === 'loading' ? '불러오는 중' : '-');
        return `<li class="insight-basis__item topic-card--${key}"><span class="insight-basis__dot" aria-hidden="true"></span><b>${title}</b><span>${escapeHtml(period)}</span></li>`;
      }).join('')}
    </ul>
    <p class="insight-basis__note">요약은 각 주제의 집계값으로 만든 문장입니다. AI 인사이트는 주제 화면에서 버튼을 눌러 생성합니다.</p>
  </aside>`;

// ---------------------------------------------------------------- 다시 그리기

const renderInsights = () => {
  const section = document.getElementById('insight-section');
  destroyCharts();
  section.innerHTML = `
    <div class="insight-board__head">
      <h2 id="insight-title" class="insight-board__title">주제별 인사이트 요약</h2>
      <p class="insight-board__lead">핵심 수치 → 차트 → 요약 순서로 다섯 주제를 한 화면에서 봅니다. 차트의 진한 색은 요약이 말하는 항목입니다.</p>
    </div>
    <div class="insight-grid">
      ${TOPICS.map(({ key }) => panelHtml(key)).join('')}
      ${basisHtml()}
    </div>`;
  section.querySelectorAll('canvas[data-chart]').forEach((canvas) => {
    const key = canvas.dataset.chart;
    drawChart(canvas, key, state[key].chart);
  });
};

// ---------------------------------------------------------------- 데이터 불러오기

const loadTopic = async (key) => {
  try {
    const { loadCard } = await import(`./${key}/card.js`);
    const card = await loadCard();
    const chart = await CHART_DATA[key](card).catch((error) => {
      console.warn(`[main] ${key} 도식 자료를 불러오지 못했습니다.`, error);
      return null;
    });
    state[key] = {
      status: 'ok', card, chart,
      summary: SUMMARIES[key](card),
      shortSummary: SHORT_SUMMARIES[key] ? SHORT_SUMMARIES[key](card) : '',
    };
  } catch (error) {
    console.warn(`[main] ${key} 요약을 불러오지 못했습니다.`, error);
    state[key] = { status: 'error', card: null, summary: '', shortSummary: '', chart: null };
  }
  renderInsights();
};

initLayout();
renderTopics();
renderInsights();
TOPICS.forEach(({ key }) => loadTopic(key));
