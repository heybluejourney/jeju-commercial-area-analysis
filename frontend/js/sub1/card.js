/**
 * 메인 대시보드(index.html) sub1 카드에 붙일 요약 수치.
 *
 *   const { loadCard } = await import('./sub1/card.js');
 *   const card = await loadCard();
 *   // { period: '2026년 1~9월 · 제주 전체 · 증감은 전년 같은 기간 대비',
 *   //   metrics: [{ label: '카드 소비', value: '39,836억 원', delta: '+2.0%', tone: 'up' }, ...] }
 *
 * - 새 API 없이 GET /api/sub1/summary(조건 없음 = 가장 최근 연도, 제주 전체, 모든 업종)를 그대로 쓴다.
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

export const loadCard = async () => {
  const { scope, kpi } = await api.get('/api/sub1/summary');
  const foreign = kpi.byType.find((item) => item.visitorType === FOREIGN) || { amount: null, growth: null };
  return {
    period: `${scope.yearLabel} · ${scope.label} · 증감은 전년 같은 기간 대비`,
    metrics: [
      { label: '카드 소비', value: eokText(kpi.total), delta: deltaText(kpi.growth), tone: toneOf(kpi.growth) },
      { label: '관광객 비중', value: kpi.touristShare === null ? '-' : `${formatNumber(kpi.touristShare, 1)}%`, delta: '내국인+외국인', tone: null },
      { label: '외국인 소비', value: eokText(foreign.amount), delta: deltaText(foreign.growth), tone: toneOf(foreign.growth) },
    ],
  };
};
