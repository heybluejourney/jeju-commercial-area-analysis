/**
 * 메인 대시보드: 주제 카드 목록. 주제별 요약 수치는 각 주제 API 가 생기면 카드에 붙인다.
 */

import { TOPICS, initLayout, pageUrl } from './common/layout.js';

const renderTopics = () => {
  const list = document.getElementById('topic-list');
  list.innerHTML = TOPICS.map(({ key, title, description }) => `
    <li>
      <a class="topic-card topic-card--${key}" href="${pageUrl(key)}" aria-label="${title} 상세 대시보드로 이동">
        <article>
          <p class="topic-card__label">${key}</p>
          <h2 class="topic-card__title">${title}</h2>
          <p class="topic-card__desc">${description}</p>
        </article>
      </a>
    </li>`).join('');
};

initLayout();
renderTopics();
