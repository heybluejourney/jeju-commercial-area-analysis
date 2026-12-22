/**
 * sub1 데이터 공급자: 화면(main.js)은 이 모듈만 보고, 데이터가 API 에서 오는지 샘플에서 오는지 모른다.
 *
 *   const source = await createSource();
 *   source.options                     // GET /api/sub1/options 와 같은 모양
 *   await source.getOverview(cond)     // GET /api/sub1/overview (year 를 비우면 분석 기간 전체, 주면 그 해)
 *   await source.getSummary(cond)      // GET /api/sub1/summary (고른 연도 상세)
 *   await source.getInsight(cond, { refresh })  // GET /api/sub1/insight (refresh=true 면 서버 보관 결과 대신 새로 생성. 샘플은 집계값으로 문장 조립)
 *   source.sampleAnswer                // 샘플일 때만 함수. initChat 의 sampleAnswer 로 넘긴다
 *
 * 어느 쪽을 쓸지
 * - 기본: API. /api/sub1/options 가 실패하면(백엔드 꺼짐 등) 샘플로 바꾸고 source.fallback 에 이유를 남긴다(화면 배지).
 * - ?data=sample: 처음부터 샘플. ?data=api: 샘플로 바꾸지 않고 오류를 그대로 보여 준다.
 * - 샘플 자료(sampleData.js, 약 770KB)는 샘플을 쓸 때만 불러온다.
 */

import { api } from '../common/api.js';
import { formatNumber, formatPercent, formatWon } from '../common/utils.js';
import { createSampleSource } from './sampleAdapter.js';

const BASE = '/api/sub1';

const toParams = (cond) => ({
  sigungu: cond.sigungu, area: cond.area, dong: cond.dong, year: cond.year, industry: cond.industry,
});

const toOverviewParams = (cond) => ({
  sigungu: cond.sigungu, area: cond.area, dong: cond.dong, industry: cond.industry, ...(cond.year ? { year: cond.year } : {}),
});
// 인사이트·질문하기의 근거는 늘 분석 기간 전체(연도 없음) overview + 고른 연도 summary 다(백엔드 _prompt_data 와 같음).
const allPeriod = (cond) => ({ ...cond, year: undefined });

const apiSource = (options) => ({
  kind: 'api',
  fallback: null,
  options,
  getOverview: (cond) => api.get(`${BASE}/overview`, toOverviewParams(cond)),
  getSummary: (cond) => api.get(`${BASE}/summary`, toParams(cond)),
  getInsight: (cond, { refresh = false } = {}) => api.getInsight(`${BASE}/insight`, { ...toParams(cond), ...(refresh ? { refresh: 'true' } : {}) }),
  sampleAnswer: null,
});

/* ───────── 샘플: 인사이트·질문 답변 (백엔드 연결 후에는 AI 응답으로 대체) ───────── */

const growthText = (g) => (g === null ? '비교 불가' : `${g > 0 ? '▲' : '▼'} ${formatPercent(g)}`);

// o: overview(분석 기간 전체), s: summary(고른 연도 상세). 실제 AI 프롬프트도 두 가지를 함께 보낸다.
const buildSampleInsight = (s, o) => {
  const where = `${s.scope.label}의 ${s.scope.yearLabel} ${s.scope.industryLabel}`;
  const top = s.table[0];
  const peak = o.full ? o.years.filter((row) => o.full.years.includes(row.year)).reduce((a, b) => ((b.total || 0) > (a.total || 0) ? b : a)) : null;
  const period = `${o.scope.periodLabel} ${s.scope.label} ${s.scope.industryLabel} 카드 소비는 모두 ${formatWon(o.total)}입니다.`
    + `${peak ? ` 한 해 소비는 ${peak.label}(${formatWon(peak.total)})이 가장 많았습니다.` : ''} `;
  const summary = `${period}${where} 카드 소비는 ${formatWon(s.kpi.total)}이며, 전년 같은 기간 대비 ${growthText(s.kpi.growth)}입니다. `
    + `방문객 유형별로는 ${s.kpi.byType.map((item) => `${item.visitorType} ${growthText(item.growth)}`).join(', ')}입니다.`
    + `${top && s.scope.dong === '전체' && top.cells[3].amount ? ` 소비가 가장 많은 읍면동은 ${top.dong}(${formatWon(top.cells[3].amount)})입니다.` : ''}`;
  const risks = s.kpi.byType
    .filter((item) => item.growth !== null && item.growth < -5)
    .map((item) => `${item.visitorType} 소비가 전년보다 ${formatPercent(item.growth)} 줄었습니다.`);
  if (s.outlierInScope) risks.push(`단발성 고액 결제 의심 셀 ${s.outlierInScope}개가 있어, 해당 월의 급증은 실제 추세가 아닐 수 있습니다.`);
  const foreign = s.kpi.byType[2].amount || 0;
  if (s.kpi.total && foreign / s.kpi.total < 0.03) risks.push('외국인 관광객 소비 비중이 3% 미만이라 작은 변화에도 증감률이 크게 흔들립니다.');
  const actions = [];
  const hot = s.index.domestic.items[0];
  if (hot) actions.push(`내국인 방문 대비 소비 지수가 가장 높은 ${hot.name}(${formatNumber(hot.value)})의 업종 구성을 살펴, 다른 지역에 적용할 수 있는 점을 찾습니다.`);
  const grow = s.kpi.byType.filter((item) => item.growth !== null).sort((a, b) => b.growth - a.growth)[0];
  if (grow && grow.growth > 0) actions.push(`늘고 있는 ${grow.visitorType} 소비에 맞춘 업종·상권 지원을 검토합니다.`);
  actions.push('점포 수(sub3)와 함께 보면 소비가 많은 곳의 경쟁 강도도 확인할 수 있습니다.');
  return { summary, risks, actions, parsed: true };
};

const sampleSource = (adapter, fallback) => {
  let lastCond = null;
  const summaryOf = (cond) => adapter.getSummaryNow(cond);

  // 현재 조건의 집계값과 질문 속 읍면동 이름으로 답한다. 맞는 질문이 없으면 연결 전이라고 알린다.
  const sampleAnswer = (question) => {
    const s = summaryOf(lastCond);
    const { scope } = s;
    const dong = adapter.findDong(question);
    if (dong) {
      const brief = adapter.dongBrief(dong, lastCond);
      const parts = brief.parts.map((value, t) => `${adapter.options.visitorTypes[t]} ${formatWon(value)}`).join(', ');
      return `${brief.name}(${brief.area})의 ${scope.yearLabel} ${scope.industryLabel} 소비는 ${formatWon(brief.total)}입니다. 유형별로는 ${parts}입니다.`;
    }
    if (/외국인/.test(question)) {
      const item = s.kpi.byType[2];
      return `${scope.label} 외국인 관광객 소비는 ${scope.yearLabel} ${formatWon(item.amount)}, 전년 같은 기간 대비 ${growthText(item.growth)}입니다. 외국 발행 카드 결제 기준이라 국내 체류 외국인이 포함될 수 있습니다.`;
    }
    if (/많|최다|순위|어디/.test(question)) {
      const list = s.table.filter((row) => row.cells[3].amount !== null && row.cells[3].useCount >= adapter.options.minCount)
        .slice(0, 3).map((row) => `${row.dong} ${formatWon(row.cells[3].amount)}`).join(', ');
      return list
        ? `${scope.label} ${scope.yearLabel} ${scope.industryLabel} 기준 소비가 많은 읍면동은 ${list}입니다. 이용건수 ${adapter.options.minCount}건 미만은 뺐습니다.`
        : '조건에 맞는 읍면동이 없습니다.';
    }
    const o = adapter.getOverviewNow(allPeriod(lastCond));
    if (/위험|주의|리스크/.test(question)) return buildSampleInsight(s, o).risks.join('\n') || '특별히 눈에 띄는 위험 요인이 없습니다.';
    if (/추이|흐름|요약|늘|줄/.test(question)) return buildSampleInsight(s, o).summary;
    return '이 질문은 AI 서버가 연결된 뒤에 답할 수 있습니다. 지금은 소비 흐름, 소비가 많은 곳, 외국인 소비, 위험 요인, 특정 읍면동 이름을 물어보세요.';
  };

  return {
    kind: 'sample',
    fallback,
    options: adapter.options,
    getSummary: async (cond) => {
      const result = summaryOf(cond);
      lastCond = { ...lastCond, ...cond };
      return result;
    },
    getOverview: async (cond) => {
      // 상세(연도)를 펼치지 않아도 질문 답변이 지금 조건을 쓰게 한다. 기간이 분석 기간 전체면 상세 연도는 가장 최근 해다.
      const result = adapter.getOverviewNow(cond);   // 없는 조건이면 여기서 오류가 나고 lastCond 는 그대로 둔다
      lastCond = { ...lastCond, ...cond, year: cond.year || adapter.options.years[adapter.options.years.length - 1] };
      return result;
    },
    getInsight: (cond) => new Promise((resolve) => {
      setTimeout(() => resolve(buildSampleInsight(summaryOf(cond), adapter.getOverviewNow(allPeriod(cond)))), 500);   // 로딩 표시가 보이도록 약간 늦춘다
    }),
    sampleAnswer,
  };
};

const loadSample = async (fallback) => {
  const { SAMPLE } = await import('./sampleData.js');
  return sampleSource(createSampleSource(SAMPLE), fallback);
};

export const createSource = async () => {
  const mode = new URLSearchParams(location.search).get('data');
  if (mode === 'sample') return loadSample(null);
  try {
    return apiSource(await api.get(`${BASE}/options`));
  } catch (error) {
    if (mode === 'api') throw error;
    return loadSample(error.message);
  }
};
