/**
 * 백엔드 API 호출 공통 모듈.
 * - 브라우저는 AI 서버를 직접 호출하지 않는다. 반드시 팀 백엔드(/api/...)만 호출한다.
 * - 실패하면 ApiError 를 던진다. 화면에서는 error.message 를 그대로 안내 문구로 쓸 수 있다.
 */

// 백엔드 주소. 다른 주소로 띄울 때는 페이지에서 window.API_BASE 를 먼저 지정한다.
// 기본값은 페이지를 연 주소(location.origin)라서 localhost 와 127.0.0.1 어느 쪽으로 접속해도 CORS 없이 동작한다.
// file:// 로 열면 origin 이 'null' 이라 쓸 수 없으므로 그때만 localhost:8000 으로 되돌린다.
const API_BASE = window.API_BASE || (location.protocol.startsWith('http') ? location.origin : 'http://localhost:8000');
const DEFAULT_TIMEOUT_MS = 10000;
const INSIGHT_TIMEOUT_MS = 40000; // AI 인사이트는 느릴 수 있다 (서버 AI_TIMEOUT_SECONDS 보다 길게).

const STATUS_MESSAGES = {
  404: '요청한 데이터를 찾을 수 없습니다.',
  422: '요청 조건이 올바르지 않습니다.',
  502: 'AI 인사이트를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.',
  503: '데이터베이스에 연결할 수 없습니다.',
};

export class ApiError extends Error {
  constructor(message, status = 0, detail = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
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

const request = async (path, { method = 'GET', params, body, timeoutMs = DEFAULT_TIMEOUT_MS } = {}) => {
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
    if (!res.ok) {
      const detail = data && data.detail;
      const message = STATUS_MESSAGES[res.status] || `요청에 실패했습니다. (${res.status})`;
      throw new ApiError(message, res.status, detail);
    }
    return data;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error.name === 'AbortError') {
      throw new ApiError('응답이 너무 늦어 요청을 중단했습니다.', 0);
    }
    throw new ApiError('백엔드 서버에 연결할 수 없습니다. 서버가 켜져 있는지 확인하세요.', 0);
  } finally {
    clearTimeout(timer);
  }
};

export const api = {
  get: (path, params, options = {}) => request(path, { ...options, params }),
  post: (path, body, options = {}) => request(path, { ...options, method: 'POST', body }),
  /** 인사이트 전용: 타임아웃을 길게 잡는다. 예) api.getInsight('/api/sub1/insight', { ymFrom, ymTo }) */
  getInsight: (path, params) => request(path, { params, timeoutMs: INSIGHT_TIMEOUT_MS }),
  health: () => request('/api/health', { timeoutMs: 5000 }),
};
