/**
 * 화면 공통 유틸: 디바운스·쓰로틀, 숫자·날짜 포맷, 인사이트 카드 그리기.
 */

export const debounce = (fn, wait = 300) => {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
};

// wait 동안 한 번만 부르고, 그 사이에 들어온 마지막 호출은 wait 가 끝날 때 한 번 더 부른다(마지막 이벤트를 버리지 않음, 2026-12-23).
export const throttle = (fn, wait = 200) => {
  let last = 0;
  let timer = null;
  let pending = null;
  return (...args) => {
    const now = Date.now();
    const remain = wait - (now - last);
    if (remain <= 0) {
      clearTimeout(timer);
      timer = null;
      last = now;
      fn(...args);
      return;
    }
    pending = args;
    if (!timer) {
      timer = setTimeout(() => {
        last = Date.now();
        timer = null;
        fn(...pending);
      }, remain);
    }
  };
};

const numberFormat = new Intl.NumberFormat('ko-KR');

/** 1234567 → '1,234,567' */
export const formatNumber = (value, digits = 0) => {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '-';
  return Number(value).toLocaleString('ko-KR', { maximumFractionDigits: digits });
};

/** 원 단위 금액을 읽기 쉽게: 72400000000 → '724억 원', 35000 → '3.5만 원' */
export const formatWon = (value) => {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '-';
  const num = Number(value);
  const abs = Math.abs(num);
  if (abs >= 1e12) return `${formatNumber(num / 1e12, 1)}조 원`;
  if (abs >= 1e8) return `${formatNumber(num / 1e8, 1)}억 원`;
  if (abs >= 1e4) return `${formatNumber(num / 1e4, 1)}만 원`;
  return `${numberFormat.format(num)} 원`;
};

/** 3.214 → '+3.2%' */
export const formatPercent = (value, digits = 1) => {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '-';
  const num = Number(value);
  return `${num > 0 ? '+' : ''}${num.toFixed(digits)}%`;
};

/** '202609' 또는 '2026-09' → '2026년 9월' */
export const formatYm = (ym) => {
  const digits = String(ym || '').replace(/\D/g, '');
  if (digits.length < 6) return '-';
  return `${digits.slice(0, 4)}년 ${Number(digits.slice(4, 6))}월`;
};

const escapeHtml = (text) => String(text)
  .replace(/&/g, '&amp;')
  .replace(/</g, '&lt;')
  .replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;');

// AI 가 **굵게** 로 감싼 곳을 <strong> 으로 바꾼다. escapeHtml 을 거친 뒤에 부르므로 안전하고, 짝이 안 맞는 ** 는 지운다.
// 처음에는 sub2 화면에만 있던 처리를 2026-12-23 공통 renderInsight 로 올렸다(sub1~sub4 인사이트의 별표 노출 방지).
const boldMarkdown = (escaped) => escaped
  .replace(/\*\*([^*\n]+?)\*\*/g, '<strong>$1</strong>')
  .replace(/\*\*/g, '');

const renderList = (title, items, modifier) => {
  if (!items || items.length === 0) return '';
  const lis = items.map((item) => `<li>${boldMarkdown(escapeHtml(item))}</li>`).join('');
  return `
    <div class="insight-card__group insight-card__group--${modifier}">
      <h3 class="insight-card__subtitle">${title}</h3>
      <ul class="insight-card__list">${lis}</ul>
    </div>`;
};

// 인사이트를 만든 시각(generatedAt, ISO 8601 UTC)을 「2026-12-24 09:10 생성」처럼 이 PC 시각으로 바꾼다. 없으면 ''.
// 인사이트는 하루 1회 배치나 첫 요청 때 만들어 DB 에 저장한 결과를 다시 쓰므로(2026-12-23) 언제 만든 것인지 보여 준다.
export const formatGeneratedAt = (iso) => {
  const date = iso ? new Date(iso) : null;
  if (!date || Number.isNaN(date.getTime())) return '';
  const pad = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())} 생성`;
};

/**
 * 인사이트 영역 상태 표시. 차트와 따로 호출해서, 인사이트가 실패해도 차트는 그대로 보이게 한다.
 * 사용 예)
 *   renderInsight(el, { state: 'loading' });
 *   try { renderInsight(el, { state: 'done', data: await api.getInsight(...) }); }
 *   catch (e) { renderInsight(el, { state: 'error', message: e.message }); }
 */
export const renderInsight = (container, { state, data, message } = {}) => {
  container.setAttribute('aria-busy', state === 'loading' ? 'true' : 'false');
  if (state === 'loading') {
    container.innerHTML = '<p class="insight-card__status" role="status">AI 인사이트를 불러오고 있습니다… 저장된 결과가 없는 조건은 새로 만들어 10초 안팎 걸립니다.</p>';
    return;
  }
  if (state === 'error') {
    container.innerHTML = `<p class="insight-card__status insight-card__status--error" role="alert">${escapeHtml(message || 'AI 인사이트를 불러오지 못했습니다.')}</p>`;
    return;
  }
  const notice = data.parsed ? '' : '<p class="insight-card__notice">AI 응답 형식이 달라 원문을 그대로 표시합니다.</p>';
  const generated = formatGeneratedAt(data.generatedAt);
  container.innerHTML = `
    ${notice}
    <p class="insight-card__summary">${boldMarkdown(escapeHtml(data.summary))}</p>
    ${renderList('위험 요인', data.risks, 'risks')}
    ${renderList('실행 제안', data.actions, 'actions')}
    ${generated ? `<p class="insight-card__generated">${generated}</p>` : ''}`;
};
