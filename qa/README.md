# qa/ — 주제별 QA 결과 보관

`qa_kit/`(팀 공용 점검 도구, 수정 금지)을 주제마다 따로 돌리고, 테스트와 결과를 주제 폴더에 모아 둔다.

```
qa/
├── run.py              # 실행기 (주제 이름만 바꿔서 쓴다)
├── sub1/               # sub1도 sub5와 같은 구조 (명세 docs/SPEC_sub1.md, 규칙_테스트_대응.md)
├── sub2/, sub3/, sub4/ # 담당자가 같은 구조로 만든다(명세 docs/SPEC_subN.md)
└── sub5/
    ├── tests/          # 테스트(test_*.py), 가짜 DB(fakedb.py), 손계산 기대값(exp.py), 보드 정의(build_board.py)
    ├── qa_result/      # records.json, steps.json, board.json, 테스트_보드.html (자동 생성)
    └── mutate.py       # 변이 테스트(앱 복사본은 프로젝트 밖 임시 폴더)
```

## 실행 (저장소 루트에서)
| 명령 | 하는 일 |
| --- | --- |
| `python qa/run.py sub5 test` | 테스트만 실행, `qa/sub5/qa_result/records.json` 갱신 |
| `python qa/run.py sub5 board` | `board.json` 생성 → 테스트 → `테스트_보드.html` 생성 |
| `python qa/run.py sub5 mutate` | 앱에 버그를 하나씩 넣어(sub5는 22개) 테스트가 잡는지 확인(앱 원본은 건드리지 않음) |

- `qa_kit`이 `qa_result`를 현재 폴더 기준으로 읽고 쓰므로, 실행기가 `qa/<주제>/`를 현재 폴더로 잡는다. 주제끼리 결과가 섞이지 않는다.
- 새 주제는 `qa/subN/tests/` 처럼 같은 구조로 만들고 `python qa/run.py subN board`로 돌린다(`conftest.py`의 경로는 `parents[3]`으로 저장소 루트를 찾는다).
- AI는 모두 가짜이며 공용 DB 대신 메모리 SQLite를 쓴다. 실제 AI 검수는 `ask_ai.py --run`을 사람이 허락한 뒤에만 실행한다.
- 앱 코드(`backend/`, `frontend/`)와 `qa_kit/`은 수정하지 않는다.
