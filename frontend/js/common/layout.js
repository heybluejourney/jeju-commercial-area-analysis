/**
 * 모든 페이지가 함께 쓰는 헤더(주제 메뉴 + 서버 상태)를 그린다.
 * 페이지에는 <header id="site-header"></header> 만 두고 이 모듈을 불러온다.
 * 주제 이름·순서는 TOPICS 한 곳에서만 고친다.
 */

import { api } from './api.js';

export const TOPICS = [
  { key: 'sub1', title: '지역별 방문객 소비', description: '읍/면/동별 도민·내국인·외국인 관광객 소비 동향' },
  { key: 'sub4', title: '시간대·연령대 소비', description: '월별 시간대·연령대별 이용금액과 공휴일 영향' },
  { key: 'sub3', title: '점포·경쟁 강도', description: '지역·업종별 점포 수와 경쟁 강도' },
  { key: 'sub2', title: '도민 외식·유입 소비', description: '외식 업종별 소비와 외식물가, 읍면동별 유입 대비 소비' },
  { key: 'sub5', title: '물가지수 동향', description: '제주 물가지수와 매출 증감의 관계' },
];

// 이 파일 위치(js/common/) 기준으로 frontend 루트를 계산한다. pages/ 안에서도 링크가 맞게 된다.
const ROOT = new URL('../../', import.meta.url);

export const pageUrl = (key) => new URL(key ? `pages/${key}.html` : 'index.html', ROOT).href;

const renderHeader = (container, activeKey) => {
  const links = TOPICS.map(({ key, title }) => {
    const active = key === activeKey;
    return `<li><a class="site-header__link${active ? ' site-header__link--active' : ''}"
      href="${pageUrl(key)}" ${active ? 'aria-current="page"' : ''}>${title}</a></li>`;
  }).join('');

  container.className = 'site-header';
  container.innerHTML = `
    <div class="site-header__inner">
      <div class="site-header__brand-row">
        <a href="${pageUrl()}" class="site-header__brand">제주 소비 인사이트</a>
        <span class="status-badge" id="server-status" role="status" aria-live="polite">
          <span class="status-badge__dot" aria-hidden="true"></span><span class="status-badge__text">서버 확인 중</span>
        </span>
      </div>
      <nav aria-label="주제 메뉴">
        <ul class="site-header__list">${links}</ul>
      </nav>
    </div>`;
};

const STATUS_TEXT = { ok: '정상', not_configured: '미설정', error: '오류' };

const renderServerStatus = async () => {
  const badge = document.getElementById('server-status');
  if (!badge) return;
  const dot = badge.querySelector('.status-badge__dot');
  const text = badge.querySelector('.status-badge__text');
  try {
    const health = await api.health();
    const allOk = health.database === 'ok' && health.aiServer === 'ok';
    dot.classList.add(allOk ? 'status-badge__dot--ok' : 'status-badge__dot--error');
    text.textContent = `DB ${STATUS_TEXT[health.database] || health.database} · AI ${STATUS_TEXT[health.aiServer] || health.aiServer}`;
  } catch (error) {
    dot.classList.add('status-badge__dot--error');
    text.textContent = '백엔드 연결 안 됨';
    badge.title = error.message;
  }
};

/**
 * 검토용 시안: 주제별 배경 틴트 + 약한 리퀴드 글래스(css/glass.css).
 * body 에 data-topic(sub1~sub5 · main)과 data-glass 를 달고 스타일시트를 붙인다. ?glass=off 면 붙이지 않는다(비교용).
 */
const applyTheme = (activeKey) => {
  document.body.dataset.topic = activeKey || 'main';
  if (new URLSearchParams(window.location.search).get('glass') === 'off') return;
  document.body.dataset.glass = '';
  if (document.querySelector('link[data-glass]')) return;
  const link = document.createElement('link');
  link.rel = 'stylesheet';
  link.href = new URL('css/glass.css', ROOT).href;
  link.dataset.glass = '';
  document.head.appendChild(link);
};

/** 페이지 시작 시 한 번 호출한다. activeKey: 현재 주제('sub1' 등), 메인이면 생략. */
export const initLayout = (activeKey) => {
  applyTheme(activeKey);
  const header = document.getElementById('site-header');
  if (header) renderHeader(header, activeKey);
  renderServerStatus();
};
