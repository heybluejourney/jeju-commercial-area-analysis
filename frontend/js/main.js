/**
 * 메인 대시보드
 *
 * 1) 첫 화면(hero, 4열 벤토형): 헤드라인 「소비 데이터로 읽는 제주」 + 주제별 핵심 수치 타일 5개(누르면 주제 화면)
 *    + 사진과 다섯 주제 소개(질문 칩 5개). 주제 버튼 목록은 상단 헤더 메뉴와 겹쳐 두지 않는다.
 * 2) 주제별 인사이트 요약: 접혀 있다가 제목을 누르면 펼친다. 펼치면 3+2열 패널에 "강조 차트 → 요약 → 자세히 보기".
 *    - 핵심 수치·기준 시점은 첫 화면 타일이 보여 주므로 패널에서 되풀이하지 않는다.
 *    - 차트는 회색으로 그리고, 요약 문장이 말하는 항목만 주제색으로 칠해 값을 적는다.
 *    - 요약은 두 단: 주제색 굵은 핵심 문장(차트에서 읽히는 내용) + 회색 작은 글씨의 기준·용어 설명(NOTES).
 *    - 요약은 주제별 card.js(loadCard)의 수치와 차트 자료로 규칙에 따라 만든 문장이다. 메인 화면에서는 AI 를 부르지 않는다
 *      (팀 AI 호출 한도 1분 10회 보호. 화면을 열 때마다 5개 주제 인사이트를 만들면 한도를 바로 넘는다).
 *    - 차트 자료는 각 주제 summary API 를 그대로 쓴다(새 API 없음). sub1 은 card.js 가 이미 모은 권역별 증감을 쓴다.
 *    - 한 주제가 실패해도 다른 주제는 그대로 보인다. 차트만 실패하면 전체 요약 문장으로 되돌린다.
 * 3) 스타일: 첫 화면은 style.css 의 .hero 규칙, 요약 패널·접기 버튼의 유리 느낌은 css/glass.css(중간 제출 확정, 2026-12-17).
 *    메인 배경은 틴트 없이 그대로 두고(body data-topic="main"), 주제 화면만 주제 대표색 틴트를 깐다.
 */

import { api } from './common/api.js';
import { TOPICS, initLayout, pageUrl } from './common/layout.js';
import { formatPercent, formatYm } from './common/utils.js';

// key → { status: 'loading' | 'ok' | 'error', card, summary, shortSummary, chart }
const state = Object.fromEntries(TOPICS.map(({ key }) => [key, { status: 'loading', card: null, summary: '', shortSummary: '', chart: null }]));
const charts = [];   // 다시 그리기 전에 없앨 Chart.js 인스턴스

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

// 패널 요약: 첫 화면 타일이 이미 보여 주는 수치(합계·증감·최다 항목·비중)는 되풀이하지 않고 차트에서 읽히는 내용을 말한다.
// sub1 은 지역 문장(소비 상위 읍면동·권역별 증감), 나머지는 차트 자료로 만든다. 만들 수 없으면 전체 요약(SUMMARIES)으로 되돌린다.
const argMin = (values) => values.reduce((best, v, i) => (v < values[best] ? i : best), 0);
const sumOf = (values) => values.reduce((sum, v) => sum + (v || 0), 0);
const pctText = (part, total) => `${((part / total) * 100).toFixed(1)}%`;
const numText = (value) => Number(value).toLocaleString('ko-KR');

const PANEL_SUMMARIES = {
  sub1: (card) => sub1RegionText(card.regions),
  sub2: (card, chart) => {
    const data = chart.datasets[0].data;
    const hi = argMax(data);
    const lo = argMin(data);
    const gap = data[lo] ? `${Math.round(((data[hi] - data[lo]) / data[lo]) * 100)}%` : '-';
    return `${chart.labels[0]}~${chart.labels[data.length - 1]} 도민 외식 소비는 한 달 ${numText(data[lo])}억~${numText(data[hi])}억 원 사이였습니다. `
      + `${withJosa(chart.labels[hi], '이', '가')} 가장 많고 ${withJosa(chart.labels[lo], '이', '가')} 가장 적어, 두 달의 차이는 ${gap}입니다.`;
  },
  sub3: (card, chart) => {
    const data = chart.datasets[0].data;
    const [first, second, third] = chart.labels;
    const share = pctText(data[0] + data[1] + data[2], sumOf(data));
    return `${first} 다음으로 ${second}(${numText(data[1])}개)·${third}(${numText(data[2])}개)${hasBatchim(third) ? '이' : '가'} 많고, `
      + `상위 3개 업종이 전체 점포의 ${withJosa(share, '을', '를')} 차지합니다. 점포 수만으로 경쟁 강도를 단정할 수 없어 업종 쏠림 지수와 함께 봐야 합니다.`;
  },
  sub4: (card, chart) => {
    const data = chart.datasets[0].data;
    const order = data.map((_, i) => i).sort((a, b) => data[b] - data[a]);
    const [a, b] = order;
    const lo = order[order.length - 1];
    const top2 = `${(data[a] + data[b]).toFixed(1)}%`;
    return `${chart.labels[a]}·${chart.labels[b]} 두 시간대가 하루 카드 소비의 ${withJosa(top2, '을', '를')} 차지하고, `
      + `${withJosa(chart.labels[lo], '은', '는')} ${data[lo]}%로 가장 적습니다.`;
  },
  sub5: (card, chart) => {
    const byRole = (role) => chart.datasets.find((ds) => ds.role === role).data;
    const [nominal, price, real] = [byRole('sub'), byRole('sub2'), byRole('main')];
    const years = chart.labels.map((label) => label.replace('년', ''));
    const pick = (test) => years.filter((_, i) => real[i] !== null && test(real[i]));
    const yearsText = (list) => `${list.join('·')}년`;
    const ups = pick((v) => v > 0);
    const downs = pick((v) => v < 0);
    const sentences = [];
    if (ups.length && downs.length) sentences.push(`물가를 감안한 실질 소비는 ${yearsText(ups)}에 늘고 ${yearsText(downs)}에 줄었습니다.`);
    else sentences.push(`물가를 감안한 실질 소비는 ${yearsText(years)} 모두 ${ups.length ? '늘었습니다' : '줄었습니다'}.`);
    const hi = argMax(price.map((v) => v ?? -Infinity));
    sentences.push(`물가가 가장 많이 오른 ${years[hi]}년(${signText(price[hi], '%', true)})에는 명목 ${signText(nominal[hi], '%', true)}가 실질 ${signText(real[hi], '%', true)}로 줄었습니다.`);
    const last = years.length - 1;
    if (nominal[last] > 0 && real[last] < 0) sentences.push(`${years[last]}년은 겉으로는 늘었지만 물가를 감안하면 줄었습니다.`);
    return sentences.join(' ');
  },
};

/** 패널 요약 문장. 차트가 없거나 문장을 만들 수 없으면 빈 문자열(→ 전체 요약으로 되돌림) */
const panelSummary = (key, card, chart) => {
  if (key !== 'sub1' && !chart) return '';
  try {
    return PANEL_SUMMARIES[key](card, chart);
  } catch (error) {
    console.warn(`[main] ${key} 패널 요약을 만들지 못했습니다.`, error);
    return '';
  }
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
      ${chartHtml(key)}
      ${summaryHtml(key)}
      <a class="insight-panel__more" href="${pageUrl(key)}" aria-label="${title} 상세 대시보드로 이동">자세히 보기<span aria-hidden="true">→</span></a>
    </article>`;
};

// ---------------------------------------------------------------- 다시 그리기

let insightsOpen = false;   // 처음에는 접어 둔다. 펼칠 때 차트를 그린다(접힌 상태에서는 캔버스 크기가 0이라 그리지 않는다)

const renderInsights = () => {
  const section = document.getElementById('insight-section');
  destroyCharts();
  section.classList.toggle('insight-board--open', insightsOpen);
  section.innerHTML = `
    <div class="insight-board__head">
      <h2 id="insight-title" class="insight-board__title">
        <button type="button" class="insight-board__toggle" aria-expanded="${insightsOpen}" aria-controls="insight-body">
          <span class="insight-board__name">주제별 인사이트 요약</span>
          <span class="insight-board__lead">다섯 주제의 핵심 차트와 요약 · 진한 색은 요약이 말하는 항목</span>
          <span class="insight-board__state">${insightsOpen ? '접기' : '펼치기'}<i aria-hidden="true"></i></span>
        </button>
      </h2>
    </div>
    <div id="insight-body" class="insight-board__body"${insightsOpen ? '' : ' hidden'}>
      ${insightsOpen ? `
        <div class="insight-grid">${TOPICS.map(({ key }) => panelHtml(key)).join('')}</div>
        <p class="insight-board__note">요약은 각 주제의 집계값으로 만든 문장입니다.<span class="ai-only"> AI 인사이트와 질문하기는 각 주제 화면에서 볼 수 있습니다.</span></p>` : ''}
    </div>`;
  if (!insightsOpen) return;
  section.querySelectorAll('canvas[data-chart]').forEach((canvas) => {
    const key = canvas.dataset.chart;
    drawChart(canvas, key, state[key].chart);
  });
};

const bindInsightToggle = () => {
  document.getElementById('insight-section').addEventListener('click', (event) => {
    if (!event.target.closest('.insight-board__toggle')) return;
    insightsOpen = !insightsOpen;
    renderInsights();
    document.querySelector('.insight-board__toggle').focus();
  });
};

// ---------------------------------------------------------------- 첫 화면 (hero)

const HERO_PHOTO = 'images/main_hero_card_payment.jpg';
const HERO_PHOTO_ALT = '제주 바닷가 기념품 가게에서 관광객이 카드로 결제하는 모습';

// 다섯 주제가 답하는 질문 (사진 옆 소개 문구와 칩). TOPICS 순서대로 쓴다
const STORY = {
  sub1: '어디서·누가 쓰나',
  sub4: '언제 쓰나',
  sub3: '어디에 가게가 몰리나',
  sub2: '무엇을 먹나',
  sub5: '물가를 빼면 얼마나',
};

// 타일 위 두 줄(기준 시점 + 자료) 중 둘째 줄
const TILE_SOURCE = {
  sub1: 'BC카드 개인 소비 기준',
  sub4: '시간대별 카드 이용금액 기준',
  sub3: '상가(상권)정보 기준',
  sub2: 'BC카드 도민 외식 기준',
  sub5: '소비자물가지수 반영 기준',
};

/** 타일 내용: 제목 + 큰 수치 + 비교 줄(label, text, tone). card.js 의 metrics 를 그대로 옮긴다 */
const TILES = {
  sub1: (card) => {
    const [total, share, foreign] = card.metrics;
    return {
      title: '제주 카드 소비', value: total.value,
      rows: [
        { label: '전년 같은 기간 대비', text: total.delta, tone: total.tone },
        { label: '관광객 소비 비중', text: share.value },
        { label: '외국인 소비 증감', text: foreign.delta, tone: foreign.tone },
      ],
    };
  },
  sub4: (card) => {
    const [time, age, resident] = card.metrics;
    return {
      title: '가장 많이 쓰는 시간대', value: time.value,
      rows: [
        { label: '2위 시간대', text: time.delta ? time.delta.replace(/^2위\s*/, '') : null },
        { label: '최다 연령대', text: age.value },
        { label: '도민 소비 비중', text: resident.value },
      ],
    };
  },
  sub3: (card) => {
    const [total, top] = card.metrics;
    const industry = top.label.replace('최다 업종', '').trim();
    return {
      title: '제주 점포 수', value: total.value,
      rows: [
        { label: '최다 업종', text: industry ? `${industry} ${top.value}` : top.value },
        { label: '최다 업종 비중', text: top.delta ? top.delta.replace('전체의 ', '') : null },
      ],
    };
  },
  sub2: (card) => {
    const [arrival, dining, menu] = card.metrics;
    return {
      title: '도민 외식 소비', value: dining.value,
      rows: [
        { label: '전월 대비', text: dining.delta, tone: dining.tone },
        { label: '관광객 도착 증감', text: arrival.delta, tone: arrival.tone },
        { label: '제주가 비싼 메뉴', text: menu.delta ? `${menu.value} ${menu.delta.replace('다른 시도의 ', '')}` : menu.value },
      ],
    };
  },
  sub5: (card) => {
    const [real, price, nominal] = card.metrics;
    return {
      title: '실질 소비 증감', value: real.value,
      rows: [
        { label: '명목 증감', text: nominal.delta, tone: nominal.tone },
        { label: '물가 상승률', text: price.value },
        { label: '카드 소비(명목)', text: nominal.value },
      ],
    };
  },
};

const tileRowHtml = ({ label, text, tone }) => {
  if (!text) return '';
  const mark = DELTA_MARK[tone];
  return `
    <li class="hero-tile__row">
      <span>${escapeHtml(label)}</span>
      <b class="${tone ? `is-${tone}` : ''}">${escapeHtml(text)}${mark ? `<i class="hero-tile__mark" aria-hidden="true">${mark}</i>` : ''}</b>
    </li>`;
};

const tileHtml = (key, index) => {
  const { title: topicTitle } = TOPIC_BY_KEY[key];
  const { status, card } = state[key];
  const shade = `hero-tile--shade-${index % 2}`;
  const head = `<a class="hero-tile topic-card--${key} hero-tile--${key} ${shade}" data-tile="${key}" href="${pageUrl(key)}" aria-label="${topicTitle} 상세 대시보드로 이동">`;
  if (status !== 'ok') {
    return `${head}
        <span class="hero-tile__meta">${escapeHtml(topicTitle)}</span>
        <strong class="hero-tile__title">${status === 'loading' ? '불러오는 중…' : '불러오지 못했습니다'}</strong>
        <span class="hero-tile__value hero-tile__value--empty">—</span>
        <span class="hero-tile__arrow" aria-hidden="true">↗</span>
      </a>`;
  }
  const tile = TILES[key](card);
  const when = card.period.split(' · ')[0];
  return `${head}
      <span class="hero-tile__meta">${escapeHtml(when)}<br>${escapeHtml(TILE_SOURCE[key])}</span>
      <strong class="hero-tile__title">${escapeHtml(tile.title)}</strong>
      <span class="hero-tile__value">${escapeHtml(tile.value)}</span>
      <ul class="hero-tile__rows">${tile.rows.map(tileRowHtml).join('')}</ul>
      <span class="hero-tile__topic">${escapeHtml(topicTitle)}</span>
      <span class="hero-tile__arrow" aria-hidden="true">↗</span>
    </a>`;
};

const headHtml = () => `
  <div class="hero-head">
    <p class="hero-head__eyebrow">제주 소비 인사이트 대시보드</p>
    <h1 id="hero-title" class="hero-head__title">
      <span class="hero-head__light">소비 데이터로</span>
      <span class="hero-head__strong">읽는 <em>제주</em></span>
    </h1>
    <p class="hero-head__lead">공공데이터 다섯 주제로<br>제주의 소비를 한 화면에서 읽습니다.</p>
  </div>`;

/** 사진 + 다섯 주제 소개 (질문 다섯 개가 주제 다섯 개와 짝을 이룬다) */
const storyHtml = () => `
  <article class="hero-story" aria-labelledby="hero-story-title">
    <figure class="hero-story__photo">
      <img src="${HERO_PHOTO}" alt="${HERO_PHOTO_ALT}" width="1600" height="901">
    </figure>
    <div class="hero-story__body">
      <p class="hero-story__eyebrow">결제 한 번에 담긴 다섯 가지 이야기</p>
      <h2 id="hero-story-title" class="hero-story__title">누가·언제·어디서·무엇에·얼마나<br>제주의 소비를 다섯 갈래로 읽습니다</h2>
      <p class="hero-story__text">도민과 관광객이 어느 동네에서 얼마를 쓰는지, 하루 중 언제 쓰는지, 어떤 업종에 가게가 몰리는지,
        외식에 얼마를 쓰고 메뉴 값은 어떤지, 물가를 걷어내면 소비가 실제로 늘었는지까지 이어서 봅니다.</p>
      <ul class="hero-story__chips">
        ${TOPICS.map(({ key, title }) => `
          <li><a class="hero-chip topic-card--${key}" href="${pageUrl(key)}" title="${title}">${STORY[key]}</a></li>`).join('')}
      </ul>
    </div>
  </article>`;

/** 4열 벤토: 1줄은 헤드라인 + 타일 3개, 2줄은 타일 2개 + 사진·소개(2칸). 타일은 남색·파랑을 번갈아 쓴다 */
const renderHero = () => {
  document.getElementById('hero').innerHTML = `
    <div class="hero-stage">
      <div class="hero-grid">
        ${headHtml()}
        ${TOPICS.map(({ key }, i) => tileHtml(key, i)).join('')}
        ${storyHtml()}
      </div>
    </div>`;
};

/** 주제 하나를 다 불러오면 그 타일만 바꾼다(사진·헤드라인은 다시 그리지 않는다) */
const updateHeroTile = (key) => {
  const old = document.querySelector(`#hero [data-tile="${key}"]`);
  if (!old) return;
  const index = TOPICS.findIndex((topic) => topic.key === key);
  old.outerHTML = tileHtml(key, index);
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
      shortSummary: panelSummary(key, card, chart),
    };
  } catch (error) {
    console.warn(`[main] ${key} 요약을 불러오지 못했습니다.`, error);
    state[key] = { status: 'error', card: null, summary: '', shortSummary: '', chart: null };
  }
  updateHeroTile(key);
  if (insightsOpen) renderInsights();
};

initLayout();
renderHero();
renderInsights();
bindInsightToggle();
TOPICS.forEach(({ key }) => loadTopic(key));
