"""테스트 기록 도구. 고치지 않고 그대로 쓴다.

실행:  python -m pytest tests -p qa_kit.record
결과:  qa_result/records.json  (보드의 숫자는 모두 이 파일에서 계산한다)

conftest.py에서 할 일
    from qa_kit import record
    record.snapshot = lambda: repr(저장된_데이터_전체)     # 앱 데이터를 볼 수 없으면 생략
    with TestClient(app, raise_server_exceptions=False) as c:                # requests.Session, httpx.Client도 된다
        yield record.Client(c)

테스트에서 할 일
    def test_B4_phone_format(client):                      # 이름에 항목 번호를 넣는다
        '''전화번호 형식이 틀리면 거절한다.'''
        r = client.post("/users", json={"phone": "123"})
        record.check(r, 422, kind="잘못된 입력", sample="자릿수 부족")
    @record.items("G2")                                    # 항목이 더 있으면 붙인다
"""
import json
import re
import threading
from datetime import date, timedelta
from pathlib import Path

import pytest

OUT = Path("qa_result")
snapshot = None
_now = {"requests": [], "checks": [], "rejected": 0, "changed": []}
_all = {}


def items(*ids):
    """테스트 이름에 적은 항목 말고 더 해당하는 항목 번호를 붙인다."""
    def wrap(f):
        f._qa_items = list(ids)
        return f
    return wrap


def _plain(x, n=4000):
    s = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, default=str)
    s = s.encode("utf8", "backslashreplace").decode("utf8")
    return s if len(s) <= n else s[:n] + " …"


def _body(resp):
    try:
        return resp.json()
    except Exception:
        return None


class Client:
    """요청과 응답을 기록하고, 거절된 요청이 데이터를 바꿨는지 비교한다(항목 I2)."""

    def __init__(self, inner, base=""):
        self.inner, self.base = inner, base

    def request(self, method, url, **kw):
        main = threading.current_thread() is threading.main_thread()
        before = snapshot() if snapshot and main else None
        resp = self.inner.request(method, self.base + url, **kw)
        body = kw.get("json", kw.get("content", kw.get("data")))
        if isinstance(body, bytes):
            body = body.decode("utf8", "backslashreplace")
        q = dict(method=method.upper(), url=str(url), params=kw.get("params"), body=None if body is None else _plain(body, 600),
                 status=resp.status_code, resp=_plain(resp.text, 600), changed=False)
        if snapshot and main and resp.status_code >= 400:
            _now["rejected"] += 1
            if snapshot() != before:
                q["changed"] = True
                _now["changed"].append(f"{q['method']} {q['url']}")
        _now["requests"].append(q)
        try:
            resp.qa_index = len(_now["requests"]) - 1
        except Exception:
            pass
        return resp

    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def post(self, url, **kw):
        return self.request("POST", url, **kw)

    def put(self, url, **kw):
        return self.request("PUT", url, **kw)

    def patch(self, url, **kw):
        return self.request("PATCH", url, **kw)

    def delete(self, url, **kw):
        return self.request("DELETE", url, **kw)


def check(resp, status, /, kind=None, sample="", **fields):
    """응답 코드와 본문의 칸을 기대값과 비교한다. kind는 예외 종류(예: 잘못된 입력), sample은 넣은 값의 짧은 설명이다."""
    body = _body(resp)
    want, got = {"응답 코드": status}, {"응답 코드": resp.status_code}
    for k, v in fields.items():
        want[k], got[k] = v, body.get(k) if isinstance(body, dict) else None
    ok = want == got
    _now["checks"].append(dict(req=getattr(resp, "qa_index", len(_now["requests"]) - 1), status=status, kind="정상 동작" if status < 400 else kind or f"거절({status})",
                               sample=sample, ok=ok, want=_plain(want, 400), got=_plain(got, 400)))
    assert ok, f"기대 {want} / 실제 {got}"
    return body


def same(expected, actual, sample="", resp=None):
    """목록 순서나 재고처럼 응답 코드가 아닌 값을 비교한다. 바로 앞 요청의 결과로 기록한다.
    확인하려고 다른 요청을 더 보냈으면 resp에 원래 응답을 넣는다."""
    ok = expected == actual
    _now["checks"].append(dict(req=getattr(resp, "qa_index", len(_now["requests"]) - 1), status=None, kind=None, sample=sample, ok=ok, want=_plain(expected, 400), got=_plain(actual, 400)))
    assert ok, f"{sample}: 기대 {expected!r} / 실제 {actual!r}"


def run_steps(client, reset, state=None, today=None, path="qa_result/board.json"):
    """보드 2페이지의 단계를 순서대로 실행하고 기대 동작과 비교해 qa_result/steps.json에 남긴다.

    reset(): 데이터를 비운다.  state(): [["한라봉", 5], ...]처럼 화면에 보여 줄 수량을 돌려준다(없으면 생략).
    today: 시계를 고정했다면 그 날짜. {D3}은 오늘부터 3일 뒤로 바뀐다.
    """
    today = today or date.today()
    steps = json.loads(Path(path).read_text(encoding="utf8"))["steps"]

    def real(x):
        return json.loads(re.sub(r"\{D(\d+)\}", lambda m: (today + timedelta(days=int(m[1]))).isoformat(), json.dumps(x, ensure_ascii=False)))

    def back(x):
        s = json.dumps(x, ensure_ascii=False)
        for i in range(61):
            s = s.replace((today + timedelta(days=i)).isoformat(), "{D%d}" % i)
        return json.loads(s)
    reset()
    out, wrong = [], []
    for n, h in enumerate(steps, 1):
        if h.get("restart"):
            reset()
        o = dict(id=h["id"], before=state() if state else [], status=None, resp=None)
        if h.get("method"):
            kw = {"headers": h.get("headers") or {}}
            if h.get("body") is not None:
                kw["json"] = real(h["body"])
            r = client.request(h["method"], real(h["url"]), **kw)
            o.update(status=r.status_code, resp=back(_body(r)))
            text = json.dumps(o["resp"], ensure_ascii=False)
            if r.status_code != h["status"]:
                wrong.append(f"{n}. {h['title']}: 응답 코드 기대 {h['status']} / 실제 {r.status_code} {text[:200]}")
            wrong += [f"{n}. {h['title']}: 응답에 {w!r}가 없음 {text[:200]}" for w in h.get("has", []) if str(w) not in text]
        o["after"] = state() if state else []
        if "after" in h and state and h["after"] != o["after"]:
            wrong.append(f"{n}. {h['title']}: 수량 기대 {h['after']} / 실제 {o['after']}")
        out.append(o)
    OUT.mkdir(exist_ok=True)
    (OUT / "steps.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf8")
    assert not wrong, "기대와 다른 단계:\n" + "\n".join(wrong)


# ---------- pytest 연결 ----------
@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    _now.update(requests=[], checks=[], rejected=0, changed=[])


def pytest_runtest_makereport(item, call):
    if call.when == "teardown" or (call.when == "setup" and call.excinfo is None):
        return
    if call.excinfo is not None and call.excinfo.typename == "Skipped":
        return
    f = getattr(item, "function", None)
    first = re.match(r"test_([A-L]\d+)(?:_|$)", item.name.split("[")[0])
    ids = ([first[1]] if first else []) + getattr(f, "_qa_items", [])
    _all[item.nodeid] = dict(test=item.nodeid, doc=((getattr(f, "__doc__", "") or "").strip().split("\n")[0]), items=list(dict.fromkeys(ids)), passed=call.excinfo is None,
                             error="" if call.excinfo is None else _plain(str(call.excinfo.value), 600), **{k: list(v) if isinstance(v, list) else v for k, v in _now.items()})


def pytest_sessionfinish(session):
    if getattr(session.config.option, "collectonly", False) or not _all:
        return
    OUT.mkdir(exist_ok=True)
    (OUT / "records.json").write_text(json.dumps(list(_all.values()), ensure_ascii=False, indent=1), encoding="utf8")
    print(f"\n기록: {OUT / 'records.json'} (테스트 {len(_all)}개)")
