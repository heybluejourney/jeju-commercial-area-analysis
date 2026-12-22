/**
 * 화면 조회 3초 규칙(전 주제 공통): 연결 실패 안내 화면.
 * - api.js 가 화면 조회 요청(options·summary 등)이 3초 안에 오지 않거나 백엔드에 연결되지 않으면 waitForRetry() 를 부른다.
 * - 그동안 <main> 을 숨기고 「연결이 되지 않습니다. 다시 시도하여 주십시오.」와 「다시 시도」 버튼만 보여 준다.
 * - 「다시 시도」를 누르면 멈춰 있던 요청을 같은 조건으로 다시 보낸다. 모두 성공하면 안내를 지우고 화면을 다시 보여 준다.
 *   요청을 부른 화면 코드는 이 과정을 모른다(요청이 늦게 끝난 것처럼 보일 뿐이다).
 * - AI 생성 요청(/insight·/chat)과 /api/health 는 이 규칙을 쓰지 않는다(api.js 의 screen: false).
 */

export const CONNECTION_MESSAGE = '연결이 되지 않습니다. 다시 시도하여 주십시오.';

const RETRYING_TEXT = '다시 연결하는 중…';
const RETRY_TEXT = '다시 시도';

let waiters = [];      // 「다시 시도」를 기다리는 요청들의 resolve
let outstanding = 0;   // 「다시 시도」로 다시 보낸 뒤 아직 결과가 나오지 않은 요청 수
let box = null;

const ensureBox = () => {
  if (box) return box;
  box = document.createElement('section');
  box.className = 'page connection-error';
  box.setAttribute('aria-label', '연결 오류');
  box.innerHTML = `
    <div class="state state--error connection-error__box" role="alert">
      <p class="connection-error__message"></p>
      <button type="button" class="button button--outline connection-error__retry">${RETRY_TEXT}</button>
    </div>`;
  box.querySelector('.connection-error__message').textContent = CONNECTION_MESSAGE;
  box.querySelector('.connection-error__retry').addEventListener('click', retryAll);
  const main = document.querySelector('main');
  if (main) main.before(box);
  else document.body.append(box);
  return box;
};

const setButton = (busy) => {
  const button = ensureBox().querySelector('.connection-error__retry');
  button.disabled = busy;
  button.textContent = busy ? RETRYING_TEXT : RETRY_TEXT;
};

const show = () => {
  ensureBox();
  document.body.dataset.connection = 'off';
  if (outstanding === 0) setButton(false);
};

const hide = () => {
  delete document.body.dataset.connection;
  if (box) setButton(false);
};

/** 다시 보낸 요청이 끝날 때마다 부른다. 모두 끝났을 때 남은 실패가 없으면 화면을 다시 보여 준다 */
const settle = () => {
  outstanding = Math.max(0, outstanding - 1);
  if (outstanding > 0) return;
  if (waiters.length) show();
  else hide();
};

function retryAll() {
  if (!waiters.length) return;
  const released = waiters;
  waiters = [];
  outstanding += released.length;
  setButton(true);
  released.forEach((resolve) => resolve());
}

/**
 * 안내 화면을 띄우고 「다시 시도」를 누를 때까지 기다린다.
 * retried: 이 요청이 이미 한 번 다시 보낸 요청이면 true (다시 실패했다는 뜻).
 */
export const waitForRetry = (retried = false) => {
  const wait = new Promise((resolve) => { waiters.push(resolve); });
  show();
  if (retried) settle();   // 대기열에 먼저 넣고 settle 해야 안내가 깜빡이지 않는다
  return wait;
};

/** 다시 보낸 요청이 성공했거나 연결과 무관한 오류로 끝났을 때 부른다 */
export const retryFinished = () => settle();
