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
const AI_RECHECK_MS = 30000;   // AI 서버가 연결되지 않았으면 이 간격으로 다시 확인한다(/health 는 토큰이 없어 호출 한도와 무관)

/*
 * AI 관련 화면(인사이트 패널 + 질문하기 + 인사이트 오류 안내)은 AI 서버 연결을 확인한 뒤에만 보인다.
 * - 확인되면 body[data-ai="ok"] 를 달고, css/style.css 가 그때만 AI 영역을 보여 준다(그 전에는 숨김이라 깜빡이지 않는다).
 * - 연결되지 않으면 AI 영역 자리에 한 줄 안내를 두고 30초마다 다시 확인한다. 한 번 연결되면 더 확인하지 않는다
 *   (그 뒤에 잠시 끊기면 인사이트·질문하기의 기존 502 안내로 처리한다).
 * - 주제 화면은 aiReady(Promise) 나 isAiReady() 로 AI 호출 전에 연결 여부를 확인할 수 있다.
 */
let resolveAiReady;
export const aiReady = new Promise((resolve) => { resolveAiReady = resolve; });
export const isAiReady = () => document.body.dataset.ai === 'ok';

/** 페이지에 AI 영역(#insight-area 를 담은 grid)이 있으면 그 앞에 한 줄 안내를 두고 돌려준다. 메인 화면처럼 없으면 null */
const aiNotice = () => {
  const existing = document.getElementById('ai-notice');
  if (existing) return existing;
  const section = document.getElementById('insight-area')?.closest('.grid');
  if (!section) return null;
  const notice = document.createElement('p');
  notice.id = 'ai-notice';
  notice.className = 'state state--info';
  notice.setAttribute('role', 'status');
  section.before(notice);
  return notice;
};

const setAiState = (ok, message) => {
  document.body.dataset.ai = ok ? 'ok' : 'off';
  const notice = aiNotice();
  if (ok) {
    notice?.remove();
    resolveAiReady();
    return;
  }
  if (notice) notice.textContent = message;
};

const renderServerStatus = async () => {
  const badge = document.getElementById('server-status');
  const dot = badge?.querySelector('.status-badge__dot');
  const text = badge?.querySelector('.status-badge__text');
  const setBadge = (ok, label, title = '') => {
    if (!badge) return;
    dot.classList.toggle('status-badge__dot--ok', ok);
    dot.classList.toggle('status-badge__dot--error', !ok);
    text.textContent = label;
    badge.title = title;
  };
  try {
    const health = await api.health();
    const allOk = health.database === 'ok' && health.aiServer === 'ok';
    setBadge(allOk, `DB ${STATUS_TEXT[health.database] || health.database} · AI ${STATUS_TEXT[health.aiServer] || health.aiServer}`);
    if (health.aiServer === 'ok') {
      setAiState(true);
      return;
    }
    setAiState(false, 'AI 서버에 연결되지 않아 AI 인사이트와 질문하기를 잠시 숨겼습니다. 연결되면 자동으로 다시 보입니다. 차트는 그대로 볼 수 있습니다.');
  } catch (error) {
    if (error.timeout) {
      // 화면 조회 3초 규칙: 상태 확인이 3초 안에 오지 않으면 AI 미연결로 보고 AI 영역만 숨긴다(화면 전체는 가리지 않음)
      setBadge(false, '서버 응답 지연', error.message);
      setAiState(false, 'AI 서버 연결을 확인하지 못해 AI 인사이트와 질문하기를 잠시 숨겼습니다. 연결되면 자동으로 다시 보입니다.');
    } else {
      setBadge(false, '백엔드 연결 안 됨', error.message);
      setAiState(false, '백엔드 서버에 연결되지 않아 AI 인사이트와 질문하기를 잠시 숨겼습니다. 연결되면 자동으로 다시 보입니다.');
    }
  }
  setTimeout(renderServerStatus, AI_RECHECK_MS);
};

/** 주제별 배경(css/glass.css)은 body 의 data-topic 으로 고른다. HTML 에 적혀 있으면 그대로 두고, 없으면 채운다 */
const applyTopic = (activeKey) => {
  if (!document.body.dataset.topic) document.body.dataset.topic = activeKey || 'main';
};

/** 페이지 시작 시 한 번 호출한다. activeKey: 현재 주제('sub1' 등), 메인이면 생략. */
export const initLayout = (activeKey) => {
  applyTopic(activeKey);
  aiNotice()?.replaceChildren('AI 서버 연결을 확인하고 있습니다.');
  const header = document.getElementById('site-header');
  if (header) renderHeader(header, activeKey);
  renderServerStatus();
};
