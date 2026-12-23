# qa/ — 주제별 QA 결과 보관

`qa_kit/`(팀 공용 점검 도구, 수정 금지)을 주제마다 따로 돌리고, 테스트와 결과를 주제 폴더에 모아 둔다.
다섯 주제에 똑같은 입력 검증 테스트는 `qa/common/`에 한 벌만 두고 주제마다 불러 쓴다(2026-12-22 구현, sub3·sub5 12-22, sub2 12-23 적용, sub1·sub4는 담당자 적용 예정).

```
qa/
├── run.py              # 실행기 (주제 이름만 바꿔서 쓴다)
├── common/             # 공통 입력 검증 테스트 (명세 docs/SPEC_common.md C1~C9)
│   └── input_cases.py  # test_<항목>_common_* 함수 모음. 주제 폴더에서 import 해서 돌린다(혼자서는 실행하지 않음)
├── sub1/               # sub1도 sub5와 같은 구조 (명세 docs/SPEC_sub1.md, 규칙_테스트_대응.md)
├── sub2/, sub3/, sub4/ # 담당자가 같은 구조로 만든다(명세 docs/SPEC_subN.md)
└── sub5/
    ├── tests/          # 테스트(test_*.py), 가짜 DB(fakedb.py), 손계산 기대값(exp.py), 보드 정의(build_board.py)
    │   └── test_common.py  # qa/common 공통 테스트를 불러오는 파일 (sub2, sub3, sub5 적용)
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

## 공통 입력 검증 테스트 (`qa/common/`)

**왜**: 2026-12-22 QA에서 질문하기 길이·공백·role·개수, 본문 형식, 깨진 유니코드, 405 테스트가 다섯 주제 `test_ab.py`·`test_k.py`에 거의 같은 내용으로 따로 있었다. 규칙도 백엔드 공통 코드(`schemas/common.py`, `main.py`)가 처리한다. 한 곳에서 고치고 다섯 주제가 같은 기준으로 검사하도록 모은다.

**주제 폴더에서 쓰는 법**
1. `conftest.py`에 아래 고정값(fixture)을 더한다. 기존 `client`·`ai`·`ai_http`는 그대로 쓴다.

   | fixture | 뜻 | 예 |
   | --- | --- | --- |
   | `chat_url` | 질문하기 주소 | `'/api/sub3/chat'` |
   | `chat_body` | `messages` 말고 질문하기 본문에 늘 넣을 조건(없으면 `{}`) | sub4: 방문객 유형 기본값 |
   | `summary_url` | 조건 칸 검사에 쓸 조회 주소 | `'/api/sub3/summary'` |
   | `condition_names` | 특이한 글자를 넣어 볼 글자 조건 칸 이름 | `['region', 'industry', 'dong']` |

2. `tests/test_common.py` 한 파일을 만든다.
   ```python
   from qa.common.input_cases import *  # noqa: F401,F403  공통 입력 검증(docs/SPEC_common.md)
   ```
   `run.py`가 `PYTHONPATH`에 저장소 루트를 넣으므로 `qa.common`으로 불러온다. pytest는 불러온 `test_*` 함수도 그 주제의 테스트로 모아 돌리고, 결과는 그 주제의 `qa_result`에 남는다.
3. `test_ab.py`·`test_k.py`에서 공통 테스트와 같은 내용(아래 표)을 지운다. 주제마다 다른 규칙(빈 조건 값의 뜻, 기간 형식·범위, 확인 순서, 질문이 프롬프트에 그대로 들어가는지)은 남긴다. 조건 앞뒤 공백은 공통 규칙 C10(다섯 주제 모두 지움, 팀 결정 C3)이지만, 조건 이름이 주제마다 달라 공백 테스트는 주제의 `test_ab.py`에 둔다.
4. `mutate.py`의 앱 복사 부분에 `qa/common`도 복사하는 줄을 더한다(없으면 변이 테스트에서 `test_common.py`를 불러오지 못함).
   ```python
   shutil.copytree(SRC / 'qa' / 'common', W / 'qa' / 'common', ignore=IGN)
   ```
5. `python qa/run.py subN board`로 보드를 다시 만들고, `규칙_테스트_대응.md`에 「C1~C9 → test_common.py」를 적는다. 참고 구현은 sub3(`qa/sub3/tests/conftest.py` 끝, `test_common.py`, `규칙_테스트_대응.md`).

**공통 테스트 목록 (이름은 qa_kit 항목 번호를 앞에 붙여 보드 분류를 유지, 함수 10개·사례 65개)**

| 공통 테스트 | 규칙 | 지금 주제별로 있는 것(예: sub1) |
| --- | --- | --- |
| `test_B1_common_chat_content_length` | C2 | `test_B1_chat_content_length`, `test_B1_chat_long_boundary_in_history` |
| `test_K4_common_blank_question` | C3 | `test_B1_chat_whitespace_only`, `test_K4_question_whitespace_only` |
| `test_B5_common_chat_bad_body` | C5 | `test_B5_chat_bad_body` |
| `test_B5_common_chat_bad_raw_body` | C5 | `test_B5_chat_empty_body`, `test_A3_error_shapes`의 깨진 JSON |
| `test_B5_common_chat_role` | C4 | `test_B5_chat_role`, `test_B5_chat_last_must_be_user` |
| `test_B6_common_chat_message_count` | C1 | `test_B6_chat_message_count` |
| `test_B7_common_chat_weird_text` | C6 | `test_B7_chat_weird_text` |
| `test_B7_common_condition_weird_text` | C7 | `test_B7_condition_weird_text` |
| `test_B7_common_broken_unicode` | C8 | `test_B7_broken_unicode` (sub4는 `..._visitor_type_in_chat`·`..._year_in_chat`) |
| `test_A3_common_method_and_path` | C9 | `test_A3_get_on_post_only_api`, `test_A3_error_shapes`의 없는 주소 |

- 기대 코드는 `docs/SPEC_common.md`를 따른다. C7은 404·422 둘 다 통과로 보고(500만 실패), 주제별 정확한 코드는 주제 테스트가 본다.
- 빈 질문·공백만 있는 질문은 qa_kit 항목 K4(질문 입력값, 최소 8개)로 세므로 `test_K4_common_blank_question`이라고 이름 붙였다. 주제의 K4 테스트를 지워도 보드의 K4 수가 모자라지 않는다.
- 변이 테스트(`mutate.py`)는 주제별로 그대로 둔다. 깨진 유니코드 처리는 세 겹(`ConditionModel`, `not_found`, `main.py` 처리기)이라 한 겹만 끄는 변이는 나머지가 막아 QA로는 드러나지 않는다. 세 겹을 한꺼번에 끄는 변이(`ai_client.clean_text`)만 두고, 한 겹씩은 `backend/tests/common/test_errors.py`가 본다.
- `qa/common/`을 고치면 다섯 주제 모두 `python qa/run.py subN test`로 확인한다.
