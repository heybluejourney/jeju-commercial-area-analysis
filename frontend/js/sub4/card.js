/**
 * 메인 대시보드(index.html) sub4 카드에 붙일 요약 수치.
 *
 *   const { loadCard } = await import('./sub4/card.js');
 *   const card = await loadCard();
 *   // { period: '2017년 1월~2026년 9월 · 제주 전체 · 법인 카드 제외',
 *   //   metrics: [{ label: '가장 많이 쓰는 시간대', value: '저녁 28.2%', delta: '2위 오후 27.9%', tone: null }, ...] }
 *
 * - 새 API 없이 GET /api/sub4/summary(조건 없음 = 전체 기간, 모든 방문객)의 kpi 를 그대로 쓴다(화면에서 계산하지 않음).
 * - 증감률이 아니라 구성비라서 tone 은 null 이고, delta 는 보조 설명으로 쓴다.
 *   1·2위 시간대는 차이가 작을 수 있어 2위를 함께 보여 준다.
 * - 값이 없으면 '-' 로 둔다(0으로 채우지 않음).
 * - 실패하면 ApiError 를 그대로 던진다. 메인 화면은 실패해도 카드 제목·설명만 보여 주면 된다.
 */

import { api } from '../common/api.js';
import { formatYm } from '../common/utils.js';

/** 28.16 → '28.2%' (sub4 상세 화면처럼 항상 소수 한 자리) */
const ratioText = (ratio) => (ratio === null || ratio === undefined ? '-' : `${Number(ratio).toFixed(1)}%`);

/** ('저녁', 28.16) → '저녁 28.2%' */
const nameRatio = (name, ratio) => (name ? `${name} ${ratioText(ratio)}` : '-');

/** 응답의 첫 달~마지막 달. 데이터가 늘면 저절로 바뀐다 */
const periodText = (trend) => (trend.length
  ? `${formatYm(trend[0].yearMonth)}~${formatYm(trend[trend.length - 1].yearMonth)}`
  : '전체 기간');

export const loadCard = async () => {
  const { trend, kpi } = await api.get('/api/sub4/summary');
  const { topTime, secondTime, topAge, residentRatio } = kpi;
  return {
    period: `${periodText(trend)} · 제주 전체 · 법인 카드 제외`,
    metrics: [
      {
        label: '가장 많이 쓰는 시간대',
        value: nameRatio(topTime?.timeType, topTime?.ratio),
        delta: secondTime ? `2위 ${nameRatio(secondTime.timeType, secondTime.ratio)}` : null,
        tone: null,
      },
      {
        label: '가장 많이 쓰는 연령대',
        value: nameRatio(topAge?.ageRange, topAge?.ratio),
        delta: topAge ? '연령 알수없음 제외 순위' : null,
        tone: null,
      },
      { label: '도민 소비 비중', value: ratioText(residentRatio), delta: null, tone: null },
    ],
  };
};
