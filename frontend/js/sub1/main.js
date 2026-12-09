/**
 * sub1 상세 대시보드 (지역별 방문객 소비). 담당자가 채운다.
 * 차트와 인사이트는 따로 불러온다: 인사이트가 실패(502)해도 차트는 보여야 한다.
 */

import { initLayout } from '../common/layout.js';
import { api } from '../common/api.js';
import { renderInsight } from '../common/utils.js';

const insightArea = document.getElementById('insight-area');

const loadChart = async () => {
  // 예) const data = await api.get('/api/sub1/summary', { ymFrom, ymTo });
};

const loadInsight = async () => {
  // 예) renderInsight(insightArea, { state: 'loading' });
  //     try {
  //       const data = await api.getInsight('/api/sub1/insight', { ymFrom, ymTo });
  //       renderInsight(insightArea, { state: 'done', data });
  //     } catch (error) {
  //       renderInsight(insightArea, { state: 'error', message: error.message });
  //     }
  insightArea.innerHTML = '<p class="insight-card__status">준비 중입니다.</p>';
};

initLayout('sub1');
loadChart();
loadInsight();
