/**
 * 「AI에게 질문하기」 공통 컴포넌트. 모든 주제 페이지가 함께 쓴다.
 *
 * 사용법 (페이지에는 <section class="panel chat" id="chat-area"></section> 만 두고 main.js 에서 호출)
 *   import { initChat } from '../common/chat.js';
 *   const chat = initChat(document.getElementById('chat-area'), {
 *     endpoint: '/api/sub1/chat',                       // POST. 요청 {...조건, messages}, 응답 { answer }
 *     getContext: () => ({ ymFrom, ymTo, region }),     // 지금 화면 조건. 요청 본문에 합쳐 보낸다.
 *     getContextLabel: () => '2025년 10월~2026년 9월',   // 첫 안내 문구에 쓴다.
 *     suggestions: ['최근 흐름을 요약해줘', '주의할 위험 요인은?'],
 *     placeholder: '예: 가장 많이 늘어난 지역은?',
 *   });
 *   // 조건이 바뀌면 근거 데이터가 달라지므로 대화를 새로 시작한다.
 *   chat.reset();
 *
 * 백엔드 연결 전에는 sampleAnswer(question) 를 넘기면 API 대신 그 함수로 답하고 "예시 응답" 표시를 붙인다.
 * 규칙: 브라우저는 AI 서버를 직접 부르지 않는다(api.js 를 통해 팀 백엔드만 호출).
 *       AI 서버는 대화를 기억하지 못하므로 매 질문마다 대화를 보낸다.
 *       단, 요청 검증(messages 21개·메시지 500자, schemas/common.py)을 넘지 않게 이전 대화는 최근 10개만,
 *       메시지는 500자까지 잘라 보낸다(toRequestMessages, 2026-12-22 팀 결정 C1). 백엔드도 최근 10개만 프롬프트에 넣는다.
 */

import { api } from './api.js';

const CHAT_TIMEOUT_MS = 40000;   // AI 응답은 느릴 수 있다 (서버 AI_TIMEOUT_SECONDS 보다 길게).
const MAX_QUESTION_LENGTH = 300;
const MAX_HISTORY = 10;            // 함께 보낼 이전 대화 수 (백엔드 common/chat.py 의 MAX_HISTORY 와 같다)
const MAX_MESSAGE_LENGTH = 500;     // 메시지 하나의 최대 글자 수 (백엔드 ChatMessage 의 max_length 와 같다)
let chatSeq = 0;

const RETRY_TEXT = '잠시 후 다시 시도해 주세요.';

/**
 * 요청에 실을 대화를 만든다: 마지막 질문 + 그 앞의 최근 MAX_HISTORY 개, 각 메시지는 MAX_MESSAGE_LENGTH 자까지.
 * 화면의 대화 기록(messages)은 그대로 두고 보낼 사본만 줄인다. AI 답이 500자를 넘거나(실제 최대 942자)
 * 열 번 넘게 이어 물어도 422 로 거절되지 않게 한다.
 */
export const toRequestMessages = (messages) => messages
  .slice(-(MAX_HISTORY + 1))
  // 글자 수는 백엔드(파이썬 len)와 같게 코드 포인트로 센다. 이모지를 반으로 자르지 않는다.
  .map(({ role, content }) => ({ role, content: Array.from(content).slice(0, MAX_MESSAGE_LENGTH).join('') }));

/**
 * 질문하기 실패 안내 문구. api.js 의 502 문구는 인사이트용("AI 인사이트를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.")이라
 * 질문하기에 맞게 바꾸고, "잠시 후 다시 시도해 주세요." 는 한 번만 붙인다.
 */
const chatErrorText = (error) => {
  const message = error.status === 502 ? `AI 답변을 받지 못했습니다. ${RETRY_TEXT}` : String(error.message || '');
  return `${message.includes(RETRY_TEXT) ? message : `${message} ${RETRY_TEXT}`} 차트는 그대로 표시됩니다.`;
};

/**
 * AI 답변의 마크다운 굵게 표시(**굵게**)를 <strong> 으로 바꾼 노드 목록을 돌려준다.
 * 실제 AI 는 질문 답변에 **…** 를 섞어 보내는데(2026-12-17 sub1~sub5 확인), 그대로 두면 별표가 화면에 보인다.
 * innerHTML 을 쓰지 않고 텍스트 노드와 <strong> 만 만들므로 답변 안의 HTML 은 해석되지 않는다.
 * 짝이 맞지 않아 남은 ** 는 지운다.
 */
const boldNodes = (text) => String(text).split(/\*\*([^*\n]+?)\*\*/).map((part, i) => {
  if (i % 2 === 0) return document.createTextNode(part.replace(/\*\*/g, ''));
  const strong = document.createElement('strong');
  strong.textContent = part;
  return strong;
});

export const initChat = (container, options) => {
  const {
    endpoint,
    getContext = () => ({}),
    getContextLabel = () => '',
    suggestions = [],
    placeholder = '궁금한 점을 물어보세요. (Enter 보내기, Shift+Enter 줄바꿈)',
    sampleAnswer = null,
  } = options;

  const titleId = `chat-title-${++chatSeq}`;
  let messages = [];
  let busy = false;

  container.classList.add('chat');
  container.setAttribute('aria-labelledby', titleId);
  container.innerHTML = `
    <div class="insight-head">
      <h2 class="insight-head__title" id="${titleId}">AI에게 질문하기</h2>
      <button type="button" class="button button--outline" data-chat="clear">대화 지우기</button>
    </div>
    <div class="chat__log" role="log" aria-live="polite" aria-label="대화 내용" data-chat="log"></div>
    <div class="chat__chips" role="group" aria-label="추천 질문" data-chat="chips"></div>
    <form class="chat__form" data-chat="form">
      <label class="visually-hidden" for="${titleId}-input">질문 입력</label>
      <textarea class="chat__input" id="${titleId}-input" rows="2" maxlength="${MAX_QUESTION_LENGTH}"
        data-chat="input"></textarea>
      <button type="submit" class="button" data-chat="send">보내기</button>
    </form>`;

  const part = (name) => container.querySelector(`[data-chat="${name}"]`);
  const log = part('log');
  const input = part('input');
  input.placeholder = placeholder;

  // 추천 질문은 textContent 로만 넣는다.
  part('chips').append(...suggestions.map((question) => {
    const chip = document.createElement('button');
    chip.type = 'button';
    chip.className = 'chip';
    chip.dataset.question = question;
    chip.textContent = question;
    return chip;
  }));

  const addBubble = (role, text, { tag, error } = {}) => {
    const bubble = document.createElement('div');
    bubble.className = `chat__bubble chat__bubble--${role}${error ? ' chat__bubble--error' : ''}`;
    if (tag) {
      const label = document.createElement('span');
      label.className = 'chat__tag';
      label.textContent = tag;
      bubble.append(label);
    }
    // AI 답변만 마크다운 굵게(**…**)를 <strong> 으로 바꾼다. 사용자 질문은 글자 그대로 둔다.
    bubble.append(...(role === 'assistant' ? boldNodes(text) : [document.createTextNode(text)]));
    log.append(bubble);
    log.scrollTop = log.scrollHeight;
    return bubble;
  };

  const setBusy = (value) => {
    busy = value;
    container.querySelectorAll('[data-chat="send"], .chip').forEach((el) => { el.disabled = value; });
    input.disabled = value;
  };

  const reset = () => {
    messages = [];
    log.innerHTML = '';
    const label = getContextLabel();
    addBubble('assistant', `${label ? `현재 조건(${label})의 ` : '현재 조건의 '}집계값을 바탕으로 답합니다. 추천 질문을 누르거나 직접 물어보세요.`);
  };

  const send = async (raw) => {
    const question = raw.trim().slice(0, MAX_QUESTION_LENGTH);
    if (!question || busy) return;
    addBubble('user', question);
    messages.push({ role: 'user', content: question });
    input.value = '';
    setBusy(true);
    const waiting = addBubble('assistant', '답변을 생성하고 있습니다…');
    waiting.classList.add('chat__bubble--waiting');
    try {
      const answer = sampleAnswer
        ? await new Promise((resolve) => setTimeout(() => resolve(sampleAnswer(question)), 500))
        : (await api.post(endpoint, { ...getContext(), messages: toRequestMessages(messages) }, { timeoutMs: CHAT_TIMEOUT_MS })).answer;
      waiting.remove();
      addBubble('assistant', answer, { tag: sampleAnswer ? '예시 응답' : '' });
      messages.push({ role: 'assistant', content: answer });
    } catch (error) {
      waiting.remove();
      messages.pop();   // 실패한 질문은 기록에서 빼서 다시 보낼 수 있게 한다
      addBubble('assistant', chatErrorText(error), { error: true });
    } finally {
      setBusy(false);
      input.focus();
    }
  };

  // 이벤트 위임: 컨테이너 하나에만 건다.
  container.addEventListener('submit', (event) => {
    event.preventDefault();
    send(input.value);
  });
  container.addEventListener('click', (event) => {
    const chip = event.target.closest('.chip');
    if (chip) send(chip.dataset.question);
    if (event.target.closest('[data-chat="clear"]')) reset();
  });
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {   // 한글 조합 중 Enter 는 보내지 않는다
      event.preventDefault();
      send(input.value);
    }
  });

  reset();
  return { reset };
};
