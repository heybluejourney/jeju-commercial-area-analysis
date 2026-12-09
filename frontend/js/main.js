/**
 * 메인 대시보드: 주제 카드 목록. 주제별 요약 수치는 각 주제 API 가 생기면 카드에 붙인다.
 */

import { TOPICS, initLayout, pageUrl } from './common/layout.js';

const renderTopics = () => {
  const list = document.getElementById('topic-list');
  list.innerHTML = TOPICS.map(({ key, title, description }) => `
    <li>
      <a class="topic-card block h-full p-5" href="${pageUrl(key)}" aria-label="${title} 상세 대시보드로 이동">
        <article>
          <p class="topic-card__label text-xs font-semibold uppercase">${key}</p>
          <h2 class="mt-1 text-lg font-bold">${title}</h2>
          <p class="mt-2 text-sm" style="color: var(--color-text-muted)">${description}</p>
        </article>
      </a>
    </li>`).join('');
};

initLayout();
renderTopics();
