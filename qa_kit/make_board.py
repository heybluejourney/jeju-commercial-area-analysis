"""실행 기록과 board.json으로 3페이지 보드를 만든다. 고치지 않고 그대로 쓴다.

실행:  python qa_kit/make_board.py
입력:  qa_result/records.json, qa_result/steps.json, qa_result/board.json, (AI 질문·답변이 있으면) qa_result/ai_answers.json
결과:  qa_result/테스트_보드.html
숫자는 모두 기록에서 계산한다. 빠지거나 맞지 않는 것이 있으면 만들지 않고 무엇을 고칠지 알려 준다.
"""
import collections
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import ask_ai  # noqa: E402

sys.stdout.reconfigure(encoding="utf8")
KIT, OUT = Path(__file__).parent, Path("qa_result")
bad = []


def load(name):
    p = OUT / name
    if not p.exists():
        raise SystemExit(f"{p} 파일이 없습니다. 공통_프롬프트.md의 순서대로 먼저 만드세요.")
    return json.loads(p.read_text(encoding="utf8"))


REC, STEP, B = load("records.json"), {x["id"]: x for x in load("steps.json")}, load("board.json")
KITITEMS = json.loads((KIT / "items.json").read_text(encoding="utf8"))
for k in ("title", "apis", "scenarios", "issues", "decisions", "interpretations", "not_applicable", "steps", "bugs"):
    if k not in B:
        bad.append(f"board.json에 {k}가 없습니다.")
if bad:
    raise SystemExit("\n".join(bad))

# ---------- API
API = [f"{a['method']} {a['path']}" for a in B["apis"]]
RX = sorted(((i, a["method"], re.compile("^" + re.sub(r"\\\{[^/]+?\\\}", r"[^/]+", re.escape(a["path"])) + "/?$"), a["path"].count("{")) for i, a in enumerate(B["apis"])), key=lambda x: x[3])


def api_of(q):
    u = re.sub(r"^https?://[^/]+", "", q["url"]).split("?")[0]
    return next((i for i, m, rx, _ in RX if m == q["method"] and rx.match(u)), None)


def api_ix(name, where):
    if name in API:
        return API.index(name)
    bad.append(f"{where}: apis에 없는 API {name!r}")
    return 0


# ---------- 실패한 테스트를 문제 또는 결정에 연결
KEYS = [(x, "x") for x in B["issues"]] + [(x, "w") for x in B["decisions"]]
kind_of = {x["id"]: s for x, s in KEYS}
if len(kind_of) != len(KEYS):
    bad.append("issues와 decisions의 id가 겹칩니다.")


def key_of(r):
    hit = [x["id"] for x, _ in KEYS if any(t in r["test"] for t in x.get("tests", []))]
    if len(hit) != 1:
        bad.append(f"실패한 테스트를 issues나 decisions 중 {'하나에만' if hit else '하나에'} 적어야 합니다: {r['test']} {hit or ''}")
        return None
    return hit[0]


rows = [dict(g=collections.OrderedDict(), n=0, seen=set()) for _ in API]
smp = collections.defaultdict(set)
cnt, pairs, ids = collections.defaultdict(lambda: [0, 0, 0]), collections.defaultdict(list), {i["id"] for i in KITITEMS}
fails = collections.Counter()
for r in REC:
    if not r["items"]:
        bad.append(f"항목 번호가 없는 테스트: {r['test']} (이름을 test_B4_... 처럼 짓습니다)")
    for i in r["items"]:
        if i not in ids:
            bad.append(f"없는 항목 번호 {i}: {r['test']}")
    key = None if r["passed"] else key_of(r)
    fails[key] += not r["passed"]
    for i in r["items"]:
        cnt[i][0] += 1
        smp[i] |= {c["sample"] for c in r["checks"] if c["sample"]}
        if key:
            cnt[i][1 if kind_of[key] == "x" else 2] += 1
    for q in r["requests"]:
        i = api_of(q)
        if i is not None:
            rows[i]["n"] += 1
            rows[i]["seen"].add(json.dumps([q["url"], q["params"], q["body"]], default=str))
    hit = set()
    for c in r["checks"]:
        if not 0 <= c["req"] < len(r["requests"]):
            continue
        q = r["requests"][c["req"]]
        i = api_of(q)
        if i is None:
            continue
        if not c["ok"]:
            hit.add(i)
        if c["status"] is None:
            c = dict(c, status=q["status"], kind="정상 동작" if q["status"] < 400 else None)
            if c["kind"] is None:  # 거절된 요청의 값 비교는 그 요청의 예외 종류에 넣는다
                c["kind"] = next((x["kind"] for x in r["checks"] if x["req"] == c["req"] and x["kind"]), f"거절({q['status']})")
        g = rows[i]["g"].setdefault((c["kind"], c["status"] if c["kind"] != "정상 동작" else 0), dict(k="ok" if c["kind"] == "정상 동작" else c["kind"], t=c["kind"], s=c["status"], n=0, bad=0, ask=0, tests={}, ex=None, rk=-1))
        s = "o" if c["ok"] else kind_of.get(key, "x")
        g["n"] += 1
        g["bad"] += s == "x"
        g["ask"] += s == "w"
        label = c["sample"] or r["doc"] or r["test"].split("::")[-1]
        if "owx".index(s) >= "owx".index(g["tests"].get(label, "o")):
            g["tests"][label] = s
        if "owx".index(s) > g["rk"]:
            g["rk"] = "owx".index(s)
            g["ex"] = dict(m=q["method"], u=q["url"] + (" " + json.dumps(q["params"], ensure_ascii=False) if q["params"] else ""), b=q["body"], s=q["status"], r=q["resp"][:260], w=c["status"])
    if key:
        if not hit:
            hit = {i for i in [api_of(q) for q in r["requests"][-1:]] if i is not None}
        for i in hit:
            pairs[(key, i)].append(r)
apis = []
for a, w in zip(B["apis"], rows):
    if not w["g"]:
        bad.append(f"테스트하지 않은 API: {a['method']} {a['path']}")
    g = sorted(w["g"].values(), key=lambda x: (x["k"] != "ok", -x["bad"], -x["ask"], x["s"]))
    for x in g:
        x["tests"] = sorted(([k, v] for k, v in x["tests"].items()), key=lambda t: "xwo".index(t[1]))
    apis.append(dict(name=a["name"], who=a.get("who", ""), m=a["method"], path=a["path"], n=w["n"], v=len(w["seen"]), g=g))

# ---------- 항목
NO, rej, chg = dict(B["not_applicable"]), sum(r["rejected"] for r in REC), sum(len(r["changed"]) for r in REC)
if "K" in NO:  # 질문·답변 기능이 없으면 K 하나로 모두 뺀다
    why = NO.pop("K")
    NO.update({i: NO.get(i, why) for i in [f"K{n}" for n in range(1, 7)] + [f"M{n}" for n in range(14, 18)]})
groups, man = collections.OrderedDict(), []
for i in KITITEMS:
    no = NO.get(i["id"])
    if i["by"] == "사람":
        man.append(dict(id=i["id"], t=i["t"], cond=i["cond"], how=i["how"], crit=i["crit"], no=no, wait=B.get("remaining", {}).get(i["id"])))
        continue
    c = cnt.get(i["id"], [0, 0, 0])
    if i["id"] == "I2" and rej:
        c = [rej, chg, 0]
    if not c[0] and not no:
        bad.append(f"테스트가 없는 항목: {i['id']} {i['t']} (테스트를 쓰거나 not_applicable에 이유를 적습니다)")
    if c[0] and no:
        bad.append(f"테스트가 있는데 '해당 없음'으로 적은 항목: {i['id']}")
    groups.setdefault(i["g"], dict(id=i["id"][0], t=i["g"], items=[]))["items"].append(dict(id=i["id"], t=i["t"], cond=i["cond"], how=i["how"], crit=i["crit"], no=no, n=c[0], bad=c[1], ask=c[2]))

# ---------- 시나리오와 문제가 생기는 곳
sc, used = [], collections.Counter()
for s in B["scenarios"]:
    l = [api_ix(a, f"scenarios {s['name']}") for a in s.get("apis", [])]
    used.update(l)
    if l:
        sc.append(dict(who=s["who"], t=s["name"], d=s["about"], s=l))
for i, a in enumerate(API):
    if used[i] != 1:
        bad.append(f"scenarios의 apis에 한 번만 나와야 합니다(지금 {used[i]}번): {a}")
pr = []
for x, _ in KEYS:
    eff = x.get("effect", {})
    for a in eff:
        api_ix(a, f"{x['id']} effect")
    for (k, i), l in sorted(pairs.items(), key=lambda t: t[0][1]):
        if k != x["id"]:
            continue
        if API[i] not in eff:
            bad.append(f"{k}의 effect에 {API[i]!r}에서 사용자에게 생기는 일을 적어야 합니다.")
        it = list(dict.fromkeys([z for r in l for z in r["items"]] + (["I2"] if any(r["changed"] for r in l) else [])))
        pr.append(dict(k=k, a=i, n=len({r["test"] for r in l}), i=it, e=eff.get(API[i], "")))
    if x in B["issues"] and not any(p["k"] == x["id"] for p in pr):
        bad.append(f"실패한 테스트가 연결되지 않은 문제: {x['id']} {x['title']} (테스트로 확인한 문제만 적습니다)")

# ---------- 직접 테스트 단계
NAMES, human, mused = [s["name"] for s in B["scenarios"]], [], set()
for h in B["steps"]:
    o = STEP.get(h["id"])
    if o is None or (h.get("method") and o["status"] != h["status"]):
        bad.append(f"실행 결과가 없거나 기대와 다른 단계: {h['id']} {h['title']} (record.run_steps를 다시 실행합니다)")
        continue
    if h["scenario"] not in NAMES:
        bad.append(f"단계 {h['id']}: 없는 시나리오 {h['scenario']!r}")
        continue
    if not h.get("ask") or not h.get("items"):
        bad.append(f"단계 {h['id']}: 사람이 판단할 질문(ask)과 M 항목(items)이 필요합니다.")
    mused |= set(h.get("items", []))
    human.append(dict(id=h["id"], sc=NAMES.index(h["scenario"]), api=api_of(dict(method=h["method"], url=h["url"])) if h.get("method") else None, s=h["short"], t=h["title"], m=h.get("method"), url=h.get("url", ""),
                      headers=h.get("headers") or {}, body=h.get("body"), how=h.get("how"), restart=h.get("restart"), exp=h["expect"], ask=["기대한 대로 동작했다."] + h.get("ask", []), i=h.get("items", []), why=h.get("why", ""),
                      st=o["status"], resp=o["resp"], b=o["before"], a=o["after"]))
# ---------- AI 질문과 답변
AI, qa = B.get("ai"), None
need = [i for i in ("M14", "M15", "M16") if i not in NO]
if AI:
    bad += ask_ai.problems(AI)
    p = OUT / "ai_answers.json"
    got = json.loads(p.read_text(encoding="utf8")) if p.exists() else dict(date=None, answers={})
    qs = []
    for q in AI["questions"] if not bad else []:
        o, ty = got["answers"].get(q["id"]), ask_ai.TYPES[q["type"]]
        if got["date"] and (o is None or o["question"] != q["question"]):
            bad.append(f"ai 질문 {q['id']}의 답변이 없거나 예전 질문의 답변입니다. ask_ai.py를 다시 실행합니다.")
            continue
        mused.add(ty[3])
        qs.append(dict(id="ai-" + q["id"], ty=q["type"], q=q["question"], exp=q["expect"], ask=ty[4] + q.get("ask", []), i=[ty[3]], before=o["before"] if o else [],
                       data=list(o["data"].items()) if o else [], runs=[dict(a=r["answer"], e=r["error"], sec=r["sec"], **ask_ai.judge(q, r, o["data"], AI.get("known", []))) for r in o["runs"]] if o else []))
    qa = dict(date=got["date"], note=AI.get("note", ""), qs=qs, types=[dict(id=k, t=v[0], d=v[1], no=AI.get("not_applicable", {}).get(k)) for k, v in ask_ai.TYPES.items()])
    for i in need:  # 종류를 모두 뺀 항목은 그 이유로 대신한다
        if all(k in AI.get("not_applicable", {}) for k, v in ask_ai.TYPES.items() if v[3] == i):
            mused.add(i)
elif need:
    bad.append("AI 질문·답변 기능이 있으면 board.json에 ai를 적고, 없으면 not_applicable에 K의 이유를 적습니다.")
order = [h["sc"] for h in human]
if order != sorted(order):
    bad.append("steps는 scenarios에 적은 시나리오 순서대로 이어져야 합니다.")
for i, a in enumerate(API):
    if i not in {h["api"] for h in human} and a not in B.get("not_in_steps", {}):
        bad.append(f"직접 테스트 단계에 없는 API: {a} (단계를 넣거나 not_in_steps에 이유를 적습니다)")
for m in man:
    if not m["no"] and m["id"] not in mused:
        bad.append(f"단계가 없는 직접 확인 항목: {m['id']} {m['t']} (단계를 넣거나 not_applicable에 이유를 적습니다)")

if bad:
    raise SystemExit(f"보드를 만들지 않았습니다. 고칠 것 {len(bad)}개:\n- " + "\n- ".join(dict.fromkeys(bad)))

bugs = B["bugs"]
D = dict(title=B["title"], ver=(KIT / "VERSION").read_text(encoding="utf8").strip(), date=date.today().isoformat(), sc=sc, pr=pr, apis=apis, groups=list(groups.values()), man=man, human=human,
         scn=[dict(who=s["who"], t=s["name"], d=s["about"]) for s in B["scenarios"]], start=B.get("start", []), labels=B.get("labels", {}), unit=B.get("unit", "개"),
         cannot=[f"{a}: {t}" for a, t in B.get("not_in_steps", {}).items()] + B.get("cannot", []),
         qa=qa,
         iss=[dict(k=x["id"], t=x["title"], d=x["what"], f=x["fix"], w=x["where"], n=fails[x["id"]]) for x in B["issues"]],
         dec=[dict(id=x["id"], k=x["id"], t=x["question"], now=x["now"], why=x["why"], o=x["options"], r=x.get("recommend")) for x in B["decisions"]],
         conf=[[f"C{n}", t] for n, t in enumerate(B["interpretations"])],
         mut=[dict(t="일부러 넣은 버그", n=len(bugs), d=sum(bool(b["caught"]) for b in bugs), miss=[[b["id"], b["about"]] for b in bugs if not b["caught"]])] if bugs else [],
         tests=len(REC), passed=sum(r["passed"] for r in REC), sent=sum(len(r["requests"]) for r in REC), rej=rej, chg=chg)
html = (KIT / "board_template.html").read_text(encoding="utf8").replace("__DATA__", json.dumps(D, ensure_ascii=False).replace("</", "<\\/"))
(OUT / "테스트_보드.html").write_text(html, encoding="utf8")
print(f"만들었습니다: {OUT / '테스트_보드.html'}")
print(f"테스트 {D['tests']}개(통과 {D['passed']}), 고칠 문제 {len(D['iss'])}건, 결정할 것 {len(D['dec'])}건, 직접 테스트 {len(human)}단계, 넣은 버그 {len(bugs)}개")
have = lambda k: max(len(smp[k]), cnt[k][0])  # 서로 다른 샘플과 테스트 중 많은 쪽
few = [f"{i['id']} {i['t']}: 최소 {i['crit']}, 지금 {have(i['id'])}개" for i in KITITEMS if i["by"] == "AI" and i["id"] not in NO and i["id"] != "I2" and re.match(r"\d+개", i["crit"]) and have(i["id"]) < int(re.match(r"\d+", i["crit"])[0])]
if few:
    print("최소 샘플보다 적어 보이는 항목입니다. 더 쓰거나, 충분한 이유를 사람에게 알립니다:\n- " + "\n- ".join(few))
if qa:
    print(f"AI 질문 {len(qa['qs'])}개: " + (f"{qa['date']}에 받은 답변을 넣었습니다." if qa["date"] else "아직 실제 AI에게 묻지 않았습니다. 사람이 허락하면 ask_ai.py --run을 실행합니다."))
