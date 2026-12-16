/**
 * 메인 대시보드(index.html) sub2 카드에 붙일 요약 수치.
 *
 *   const { loadCard } = await import('./sub2/card.js');
 *   const card = await loadCard();
 *   // { period: '2026년 10월 · 제주 전체 · 증감은 전월 대비',
 *   //   metrics: [{ label: '관광객 도착', value: '123,456건', delta: '-3.1%', tone: 'down' }, ...] }
 *
 * - 새 API 없이 GET /api/sub2/summary(조건 없음 = 데이터 전체 기간, 제주 전체)를 그대로 쓴다.
 * - 도착·외식 소비는 조회 끝 월(ymTo) 값이고, 증감은 그 전월 대비다.
 * - 값이 없으면 '-' 로 둔다(0으로 채우지 않음). 증감률이 null 이면 delta 도 null.
 * - 실패하면 ApiError 를 그대로 던진다. 메인 화면은 실패해도 카드 제목·설명만 보여 주면 된다.
 */

import { api } from '../common/api.js';
import { formatNumber, formatPercent, formatYm } from '../common/utils.js';

/** 원 → '1,234억 원' (sub1 카드와 같은 억 원 단위) */
const eokText = (won) => (won === null || won === undefined ? '-' : `${formatNumber(won / 1e8)}억 원`);

const countText = (count) => (count === null || count === undefined ? '-' : `${formatNumber(count)}건`);

const toneOf = (rate) => {
  if (rate === null || rate === undefined) return null;
  if (rate > 0) return 'up';
  if (rate < 0) return 'down';
  return null;
};

/** API 증감률은 0~1 비율, formatPercent 는 퍼센트 값을 받는다 */
const deltaText = (rate) => (rate === null || rate === undefined ? null : formatPercent(rate * 100));

const monthMetric = (label, item, valueText) => ({
  label,
  value: valueText(item ? item.value : null),
  delta: deltaText(item ? item.changeRate : null),
  tone: toneOf(item ? item.changeRate : null),
});

const menuMetric = (menu) => {
  if (!menu) return { label: '제주가 가장 비싼 메뉴', value: '-', delta: null, tone: null };
  return {
    label: '제주가 가장 비싼 메뉴',
    value: menu.name,
    delta: `다른 시도의 ${formatNumber(menu.priceRatio, 2)}배`,
    tone: null,
  };
};

export const loadCard = async () => {
  const { ymTo, kpi } = await api.get('/api/sub2/summary');
  return {
    period: `${formatYm(ymTo)} · 제주 전체 · 증감은 전월 대비`,
    metrics: [
      monthMetric('관광객 도착', kpi.touristArrivals, countText),
      monthMetric('도민 외식 소비', kpi.diningSpend, eokText),
      menuMetric(kpi.priciestMenu),
    ],
  };
};
