/**
 * 메인 대시보드(index.html) sub3 카드에 붙일 요약 수치.
 *
 *   const { loadCard } = await import('./sub3/card.js');
 *   const card = await loadCard();
 *   // { period: '2026년 9월 기준 · 제주 전체 · 일반 상권형 + 전문·사무서비스형 · 점포 수는 최신 시점 하나',
 *   //   metrics: [{ label: '점포 수', value: '58,688개', delta: null, tone: null }, ...] }
 *
 * - 새 API 없이 GET /api/sub3/summary 를 분석 구분(general, specialized)마다 한 번씩 불러 합친다.
 *   두 구분은 업종이 겹치지 않아 점포 수를 더하면 제주 전체 합계가 된다(중복 제외 58,688).
 * - 최다 읍면동은 구분별 1위만으로 합계 기준 1위를 알 수 없어 카드에 넣지 않는다.
 * - 데이터가 최신 시점 하나뿐이라 증감률이 없다. delta 는 보조 설명(비중·구성)으로 쓰고 tone 은 null 이다.
 * - 값이 없으면 '-' 로 둔다(0으로 채우지 않음).
 * - 실패하면 ApiError 를 그대로 던진다. 메인 화면은 실패해도 카드 제목·설명만 보여 주면 된다.
 */

import { api } from '../common/api.js';
import { formatNumber, formatYm } from '../common/utils.js';

const SEGMENTS = ['general', 'specialized'];

const countText = (value) => (value === null || value === undefined ? '-' : `${formatNumber(value)}개`);

export const loadCard = async () => {
  const results = await Promise.all(SEGMENTS.map((segment) => api.get('/api/sub3/summary', { segment })));
  const total = results.reduce((sum, r) => sum + r.kpi.totalCount, 0);
  const tops = results.map((r) => r.kpi.topItem).filter(Boolean);
  const topItem = tops.length ? tops.reduce((a, b) => (b.value > a.value ? b : a)) : null;
  const [first] = results;
  return {
    period: `${formatYm(first.yearMonth)} 기준 · 제주 전체 · ${results.map((r) => r.segmentName).join(' + ')} · 점포 수는 최신 시점 하나`,
    metrics: [
      { label: '점포 수', value: countText(total), delta: null, tone: null },
      {
        label: topItem ? `최다 업종 ${topItem.name}` : '최다 업종',
        value: countText(topItem?.value),
        delta: topItem && total ? `전체의 ${formatNumber((topItem.value / total) * 100, 1)}%` : null,
        tone: null,
      },
      {
        label: '구분별 점포 수',
        value: results.map((r) => formatNumber(r.kpi.totalCount)).join(' / '),
        delta: results.map((r) => r.segmentName).join(' / '),
        tone: null,
      },
    ],
  };
};
