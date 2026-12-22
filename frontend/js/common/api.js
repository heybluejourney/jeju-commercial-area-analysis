/**
 * 백엔드 API 호출 공통 모듈.
 * - 브라우저는 AI 서버를 직접 호출하지 않는다. 반드시 팀 백엔드(/api/...)만 호출한다.
 * - 실패하면 ApiError 를 던진다. 화면에서는 error.message 를 그대로 안내 문구로 쓸 수 있다.
 * - 화면 조회 3초 규칙(전 주제 공통): 화면 조회 요청(get)이 3초 안에 오지 않거나 백엔드에 연결되지 않으면
 *   오류를 던지지 않고 connection.js 의 안내 화면을 띄운 뒤, 「다시 시도」를 누르면 같은 요청을 다시 보낸다.
 *   AI 생성 요청(getInsight·post)과 health 는 이 규칙을 쓰지 않는다(screen: false).
 */

import { waitForRetry, retryFinished } from './connection.js';

// 백엔드 주소. 다른 주소로 띄울 때는 페이지에서 window.API_BASE 를 먼저 지정한다.
// 기본값은 페이지를 연 주소(location.origin)라서 localhost 와 127.0.0.1 어느 쪽으로 접속해도 CORS 없이 동작한다.
// file:// 로 열면 origin 이 'null' 이라 쓸 수 없으므로 그때만 localhost:8000 으로 되돌린다.
const API_BASE = window.API_BASE || (location.protocol.startsWith('http') ? location.origin : 'http://localhost:8000');
const DEFAULT_TIMEOUT_MS = 3000;   // 화면 조회 3초 규칙
const INSIGHT_TIMEOUT_MS = 40000; // AI 인사이트는 느릴 수 있다 (서버 AI_TIMEOUT_SECONDS 보다 길게).

const STATUS_MESSAGES = {
  404: '요청한 데이터를 찾을 수 없습니다.',
  422: '요청 조건이 올바르지 않습니다.',
  502: 'AI 인사이트를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.',
  503: '데이터베이스에 연결할 수 없습니다.',
};

export class ApiError extends Error {
  constructor(message, status = 0, detail = null, { timeout = false } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.timeout = timeout;   // 시간 제한 안에 응답이 없어 중단했으면 true
  }
}

const buildUrl = (path, params) => {
  const url = new URL(path, API_BASE);
  Object.entries(params || {}).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      url.searchParams.append(key, value);
    }
  });
  return url;
};

const send = async (path, { method = 'GET', params, body, timeoutMs = DEFAULT_TIMEOUT_MS } = {}) => {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(buildUrl(path, params), {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });
    const data = await res.json().catch(() => null);
    // 본문을 읽는 중에 시간 제한이 걸리면 json() 실패가 null 로 가려지므로 시간 초과로 처리한다
    if (controller.signal.aborted) {
      throw new ApiError('응답이 너무 늦어 요청을 중단했습니다.', 0, null, { timeout: true });
    }
    if (!res.ok) {
      const detail = data && data.detail;
      const message = STATUS_MESSAGES[res.status] || `요청에 실패했습니다. (${res.status})`;
      throw new ApiError(message, res.status, detail);
    }
    return data;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error.name === 'AbortError') {
      throw new ApiError('응답이 너무 늦어 요청을 중단했습니다.', 0, null, { timeout: true });
    }
    throw new ApiError('백엔드 서버에 연결할 수 없습니다. 서버가 켜져 있는지 확인하세요.', 0);
  } finally {
    clearTimeout(timer);
  }
};

/** 시간 초과·연결 실패처럼 응답 자체를 받지 못한 오류 (HTTP 오류 응답은 해당 없음) */
const isConnectionError = (error) => error instanceof ApiError && error.status === 0;

/**
 * screen: true(기본)면 화면 조회 3초 규칙을 따른다. 연결 오류는 던지지 않고 「다시 시도」를 기다려 같은 요청을 다시 보낸다.
 * 그 밖의 오류(404·422·503 등)는 지금처럼 던져 각 화면이 안내한다.
 */
const request = async (path, { screen = true, ...options } = {}) => {
  if (!screen) return send(path, options);
  let retried = false;
  for (;;) {
    try {
      const data = await send(path, options);
      if (retried) retryFinished();
      return data;
    } catch (error) {
      if (!isConnectionError(error)) {
        if (retried) retryFinished();
        throw error;
      }
      await waitForRetry(retried);
      retried = true;
    }
  }
};

export const api = {
  get: (path, params, options = {}) => request(path, { ...options, params }),
  post: (path, body, options = {}) => request(path, { screen: false, ...options, method: 'POST', body }),
  /** 인사이트 전용: 타임아웃을 길게 잡고 3초 규칙에서 뺀다. 예) api.getInsight('/api/sub1/insight', { ymFrom, ymTo }) */
  getInsight: (path, params) => request(path, { params, timeoutMs: INSIGHT_TIMEOUT_MS, screen: false }),
  /** 3초 안에 답이 없으면 화면 전체가 아니라 AI 영역만 숨긴다(layout.js) */
  health: () => request('/api/health', { timeoutMs: DEFAULT_TIMEOUT_MS, screen: false }),
};
