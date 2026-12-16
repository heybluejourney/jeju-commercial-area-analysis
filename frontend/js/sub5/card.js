/**
 * 메인 대시보드(index.html) sub5 카드에 붙일 요약 수치.
 *
 *   const { loadCard } = await import('./sub5/card.js');
 *   const card = await loadCard();
 *   // { period: '2024년 · 제주 전체 · 증감은 전년 대비 · 이상치 제외',
 *   //   metrics: [{ label: '실질 소비 증감', value: '-1.5%', delta: '명목 +0.7%', tone: 'down' }, ...] }
 *
 * - 새 API 없이 GET /api/sub5/summary(조건 없음 = 2021~2024년, 제주 전체, 모든 업종)를 그대로 쓴다.
 * - 값이 없으면 '-' 로 둔다(0으로 채우지 않음). 물가가 없는 연도면 실질 증감이 null 이라 '-' 로 나온다.
 * - 실패하면 ApiError 를 그대로 던진다. 메인 화면은 실패해도 카드 제목·설명만 보여 주면 된다.
 * - AI 인사이트는 부르지 않는다(팀 AI 호출 한도 보호). 요약 수치만 쓴다.
 */

import { api } from '../common/api.js';
import { formatNumber, formatPercent } from '../common/utils.js';

/** 원 → '39,836억 원' (sub1 카드와 같은 표기) */
const eokText = (won) => (won === null || won === undefined ? '-' : `${formatNumber(won / 1e8)}억 원`);

const toneOf = (pct) => {
  if (pct === null || pct === undefined) return null;
  if (pct > 0) return 'up';
  if (pct < 0) return 'down';
  return null;
};

const deltaText = (pct) => (pct === null || pct === undefined ? null : formatPercent(pct));

export const loadCard = async () => {
  const { kpi, years } = await api.get('/api/sub5/summary');
  const last = years.find((row) => row.year === kpi.year) || { nominalAmount: null };
  return {
    period: `${kpi.year}년 · 제주 전체 · 증감은 전년 대비 · 이상치 제외`,
    metrics: [
      { label: '실질 소비 증감', value: deltaText(kpi.realPct) ?? '-', delta: `명목 ${deltaText(kpi.nominalPct) ?? '-'}`, tone: toneOf(kpi.realPct) },
      { label: '물가 상승률', value: deltaText(kpi.pricePct) ?? '-', delta: '소비자물가', tone: null },
      { label: '카드 소비(명목)', value: eokText(last.nominalAmount), delta: deltaText(kpi.nominalPct), tone: toneOf(kpi.nominalPct) },
    ],
  };
};
