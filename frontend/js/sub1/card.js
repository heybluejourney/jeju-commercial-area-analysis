/**
 * 메인 대시보드(index.html) sub1 카드에 붙일 요약 수치.
 *
 *   const { loadCard } = await import('./sub1/card.js');
 *   const card = await loadCard();
 *   // { period: '2026년 1~9월 · 제주 전체 · 증감은 전년 같은 기간 대비',
 *   //   metrics: [{ label: '카드 소비', value: '39,836억 원', delta: '+2.0%', tone: 'up' }, ...],
 *   //   regions: { topDongs: [{ name: '노형동', value: '3,255억 원' }, ...],
 *   //              areas: [{ name: '서귀포시 동지역', growth: 4.25 }, ...] (증감률 큰 순), areaCount: 6 } }
 *
 * - 새 API 없이 GET /api/sub1/summary(조건 없음 = 가장 최근 연도, 제주 전체, 모든 업종)를 그대로 쓴다.
 * - regions: 소비 상위 읍면동은 같은 응답의 table(읍면동 표) 합계로 고르고(이상치 셀 제외, 상세 화면 순위와 같은 규칙),
 *   권역별 전년 같은 기간 대비 증감은 regionShare 의 권역 6곳을 area 조건으로 한 번씩 더 불러 kpi.growth 를 쓴다.
 *   권역 호출이 실패하면 regions.areas 는 빈 목록이다(카드 수치는 그대로 보여 준다).
 * - 값이 없으면 '-' 로 둔다(0으로 채우지 않음, Q7). 증감률이 null 이면 delta 도 null.
 * - 실패하면 ApiError 를 그대로 던진다. 메인 화면은 실패해도 카드 제목·설명만 보여 주면 된다.
 * - 샘플 자료(약 770KB)는 불러오지 않는다. 백엔드가 꺼져 있으면 수치 없이 둔다.
 */

import { api } from '../common/api.js';
import { formatNumber, formatPercent } from '../common/utils.js';

const FOREIGN = '외국인 관광객';

/** 원 → '39,836억 원' (카드는 조 단위로 줄이면 너무 거칠어 억 원으로 쓴다) */
const eokText = (won) => (won === null || won === undefined ? '-' : `${formatNumber(won / 1e8)}억 원`);

const toneOf = (growth) => {
  if (growth === null || growth === undefined) return null;
  if (growth > 0) return 'up';
  if (growth < 0) return 'down';
  return null;
};

const deltaText = (growth) => (growth === null || growth === undefined ? null : formatPercent(growth));

const TOP_DONGS = 3;
const TOTAL_CELL = 3;   // table 행의 cells: 도민, 내국인 관광객, 외국인 관광객, 합계

/** 읍면동 표에서 합계가 큰 순서로 (이상치·값 없는 셀은 순위에서 뺀다) */
const pickTopDongs = (table) => table
  .map((row) => ({ name: row.dong, cell: row.cells[TOTAL_CELL] }))
  .filter(({ cell }) => cell && cell.amount !== null && !cell.outlier)
  .sort((a, b) => b.cell.amount - a.cell.amount)
  .slice(0, TOP_DONGS)
  .map(({ name, cell }) => ({ name, value: eokText(cell.amount) }));

/** 권역마다 summary 를 불러 전년 같은 기간 대비 증감률을 모은다. 증감률이 큰 순서 */
const loadAreaGrowth = async (rows) => {
  try {
    const results = await Promise.all(rows.map((row) => api.get('/api/sub1/summary', row.path)));
    return results
      .map((result, i) => ({ name: rows[i].label, growth: result.kpi.growth }))
      .filter((item) => item.growth !== null && item.growth !== undefined)
      .sort((a, b) => b.growth - a.growth);
  } catch (error) {
    console.warn('[sub1 card] 권역별 증감을 불러오지 못했습니다.', error);
    return [];
  }
};

export const loadCard = async () => {
  const { scope, kpi, table, regionShare } = await api.get('/api/sub1/summary');
  const foreign = kpi.byType.find((item) => item.visitorType === FOREIGN) || { amount: null, growth: null };
  const areaRows = (regionShare?.rows || []).filter((row) => row.path);
  return {
    regions: {
      topDongs: pickTopDongs(table || []),
      areas: await loadAreaGrowth(areaRows),
      areaCount: areaRows.length,
    },
    period: `${scope.yearLabel} · ${scope.label} · 증감은 전년 같은 기간 대비`,
    metrics: [
      { label: '카드 소비', value: eokText(kpi.total), delta: deltaText(kpi.growth), tone: toneOf(kpi.growth) },
      { label: '관광객 비중', value: kpi.touristShare === null ? '-' : `${formatNumber(kpi.touristShare, 1)}%`, delta: '내국인+외국인', tone: null },
      { label: '외국인 소비', value: eokText(foreign.amount), delta: deltaText(foreign.growth), tone: toneOf(foreign.growth) },
    ],
  };
};
