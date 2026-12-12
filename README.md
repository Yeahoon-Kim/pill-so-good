# Pill so good — 새 처방이 생기면 알아서 점검하는 영양제 비서 (2026 LangChain Personal Agent Hackathon)

> 폴더 이름 `breach-claim`은 첫 주제(유출 피해 보상, 12/8 폐기)에서 왔다. 주제는 12/9 확정(아래 "아이디어").

- **링크**: https://aifactory.space/ko/competitions/9326 · Luma https://luma.com/qh5j0yhv
- **주최 / 플랫폼**: LangChain KR 주최, AIFactory 주관, 한빛앤·Braincrew 후원
- **기간**: 개회 2026-12-07 20:00 → 개발 12/8~20 → 팀 병합 마감 12/14 20:00 → **제출 마감 2026-12-21(월) 20:00** → 발표 12/24
- **팀**: 미정 (형 참여 여부)
- **등록**: AIFactory + Luma 완료 (12/8)

## 대회 규정 요약 (원문 확인 2026-12-08)

- 주제: "내가 매번 묻지 않아도 무엇을 해야 하는지 알아차리고, 실제로 도움이 되는 다음 단계까지 준비할 수 있는가?" 분야·화면 형태 자유.
- 주최 측 주제 예시: 업무 비서(결재 한도), 학습 코치(같은 개념 오답), 기회 탐색 비서(자격 안 맞으면 추천 안 함), 생활 일정 비서(이동 불가 시 대안).
- 최소 구현 범위:
  - 사용자: 대상·목표·선호 한 가지
  - 입력: 이벤트 1개 이상 (실시간 연동과 로컬 이벤트 재생을 똑같이 인정)
  - 판단: 핵심 작업에 **Deep Agents**, 읽기 도구 1개 이상으로 원문·이전 상태 확인
  - 결과: 바로 쓸 수 있는 결과 1개
  - 통제: 이유가 없으면 아무것도 하지 않음. 외부에 영향을 주는 행동은 승인 뒤에만
  - 기록: 입력·근거·도구 호출·최종 행동이나 보류 사유 추적 (LangSmith 등)
- 심사: 본선 발표 없이 제출본 평가 + **수상 후보 재현 검증**. 서브에이전트 수·연동 채널 수·화면의 화려함에는 가점이 없다.
- 제출물:
  - 10쪽 설명서 (작품명, 팀명, 문제, 사용 전후)
  - 3분 이내 영상 (사용자와 문제 → 정상 작동 → 중복·정정·거절 중 한 장면 → 결과)
  - 고정 커밋 또는 ZIP, README, 예제 데이터, 실행 방법
  - 핵심 실행 기록 5건 이상 (행동, 침묵·보류·승인 거절)
  - Deep Agents가 수행한 단계, 기존 자산과 새로 구현한 범위, 알려진 한계
- 규칙 탭: "아직 등록된 규칙 없음". 실격 조항뿐이다(제3자 지식재산권 무단 사용, 다른 대회 우선 선정작, 중복 참여 등). 외부 API·도구 제한은 없다.
- 상금: 대상·최우수·우수 각 1팀, 금액 미정.

## 심사 기준

| 기준 | 비중 | 내용 |
|---|---|---|
| 실제 유용성 | 30 | 누구의 어떤 수고를 줄이는지 분명하고, 바로 쓸 수 있는 결과물이 있음 |
| 판단 정확성 | 25 | 중요한 변화에 반응하고 중복·해결 건에는 개입하지 않음 |
| 작업 완수 | 20 | Deep Agents가 자료 조회부터 결과까지 연결하고, 핵심 장면을 재현할 수 있음 |
| 개인화 | 15 | 사용자 목표·선호·이력 중 하나를 바꾸면 행동이 적절히 달라짐 |
| 통제·추적 | 10 | 근거와 실제 실행을 추적할 수 있고, 거절·취소가 반영됨 |

## 주제 고를 때 확인할 것 (첫 주제에서 얻은 교훈)

- 막히는 지점이 에이전트로 풀리는 문제인가, 제도·본인인증의 문제인가.
- 개인에게 돈이나 시간이 실제로 돌아오는가.
- 이미 있는 도구가 하는 일이 아닌가.

## 아이디어 (12/9 확정)

**새 처방이 생기면 알아서 점검하는 영양제 비서.** 개인 제품 「영양제 관리 파트너」(`../2026-10_supplements-info`, 본인 MIT)의 점검 엔진(이하 "기존 엔진")을 도구로 가져오고, 그 위의 에이전트를 Deep Agents로 새로 만든다.

- **설계 원본: `docs/design.md`** (12/10 범위 확정). 아래는 요약.
- 사용자: 본인(50대), 영양제 4개 복용. 개인화 축은 알림 수준 `경고만`/`안내까지`.
- 기능 순서: ① 처방 입력 → 영양제 충돌 판단 → 시간 조정·알림 일정(충돌 없으면 알림 없음) ② 복용 기록 → 그 회차 알림 건너뜀·남은 개수 차감 → 떨어지기 전 재처방 알림 ③ 처방 종료 → 쉬었던 영양제 재개 ④ 새 영양제 추가(12/11) → 제품 이름으로 성분·하루 함량 확인 → 지금 먹는 것과 합산(겹침·상한) → 먹는 약과 부딪히는지 점검 → 시간표 자리 제안(승인 뒤 추가), 약과 상담이 필요한 주의면 '상담 전까지 시작하지 않기'로 쉬는 상태로 추가 + 약사 질문 ⑤ 시작 점검·재점검(12/12): 처음 등록된 영양제를 한 번 점검(영양제끼리 간격·합계·상한, 예: 철분·칼슘 같은 시각 → 철분만 옮기는 안)하고, 먹는 영양제·시각이 바뀔 때마다 다시 점검해 새로 생긴 것만 알림(간격 위반 → 시간표 수정안, 상한 초과·기능성 기준 → 참고 정보, `경고만`이면 따로 안 보냄, 같은 것은 다시 안 알림) ⑥ 여유 시 고민별 추천·처방전 사진.
- 구조: 같은 답이 나오는 일은 규칙 관문, 해석·결과물이 필요한 일은 Deep Agents, 판정은 기존 엔진. 외부 영향 행동은 승인 뒤에만.
- 결과물 형태: 재현 명령 + 로컬 웹 화면 1장(완결 앱 아님). 가상 시계로 이벤트 재생, 알림은 기록만.
- 표현 원칙: "먹지 마라" 대신 시간 조정 또는 "공식 안내 + 상담 권유".
- 기존 자산 vs 새 구현: 기존 = 제품·의약품 DB, 약–영양제 판정, 복용 간격 규칙, 출처. 새 구현 = 이벤트·상태·중복 판단, Deep Agents 흐름, 승인, 추적, 재고 계산.
- 남은 위험: Deep Agents 역할이 얇아 보이는 것, 데이터 525MB(데모용 작은 DB 필요), 공공데이터 재배포 조건.

## 설치와 실행 (키 없이 됩니다)

필요한 것: [uv](https://docs.astral.sh/uv/getting-started/installation/) 하나. Python 3.12는 uv가 `.python-version`을 보고 알아서 받는다. 아래 명령은 PowerShell·bash·zsh 모두 같고, 저장소 폴더 안에서 실행한다.

```
git clone <저장소 주소> supplement-assistant
cd supplement-assistant
uv sync                                  # 의존성 설치 (처음 약 10~60초)
uv run pytest -q                         # 테스트 131개, 키 필요 없음 (약 30초)
uv run python -m agent.run --replay fixtures/scenario_step1.json --model stub   # 규칙 모델로 시나리오 재생, 이벤트별 PASS 표
uv run python -m eval.compare --fixture fixtures/scenario_step1.json --run runs/step1_haiku_now   # 기준선 2개와 비교 -> eval/results/scenario_step1.md
uv run python -m agent.web --model stub  # 화면: http://127.0.0.1:8765 (끄기: Ctrl+C, 포트: --port 8770)
```

- 시나리오 파일은 `fixtures/scenario_{step1,step2,demo,undo,confirm,recheck}.json` 여섯 개(`confirm`: 제품 확인·사진·다른 제품이에요, `recheck`: 시작 점검·재점검). `--model stub`이면 모델 호출이 없고 비용도 없다. 결과는 `runs/<시각>/`에 쌓인다(`aggregate.md`에 이벤트별 통과 표).
- 실제 모델(Claude Haiku 5.5)로 돌리려면 `.env.example`을 `.env`로 복사하고 `ANTHROPIC_API_KEY=` 뒤에 키를 적는다(PowerShell `Copy-Item .env.example .env`, bash `cp .env.example .env`). 그 뒤 `--model stub`을 빼면 된다. 키가 없는데 stub을 빼면 무엇을 해야 하는지 알려 주고 멈춘다. 유료 호출이며 main 트랙 한 바퀴 약 $0.015. LangSmith 추적은 `.env`의 `LANGSMITH_API_KEY`를 채울 때만 올라간다(비워 두면 로컬에만 남음).
- 화면: `uv run python -m agent.web`(키 필요) 또는 `--model stub`(키 없이). 기록 보기는 모델과 상관없이 키가 필요 없다.

- **기록 보기** (키 필요 없음): `runs/` 아래 실행 기록을 골라 이벤트를 하나씩 넘겨 본다(←/→ 키). 예: `runs/web_20261210_020949_main`(Haiku, 승인 1·거절 1, 단계별 상태 포함), `runs/step2_haiku_x3/run1`.
- **실시간**: 트랙(main, P1, refill, S9, antibiotic, end-quiet, rejected)을 고르고 [새로 시작] → [다음 이벤트]. 비서가 승인을 요청하면 카드의 승인/거절이 그대로 에이전트에 전달된다(시나리오 파일의 정답 결정은 쓰지 않음). 처방 문자 입력·[먹었어]·[영양제 추가](상자에 적힌 제품 이름, 식약처 신고 제품 46,105개에서 찾음)로 시나리오 밖 이벤트도 넣을 수 있고, 위쪽 알림 수준(`경고만`/`안내까지`)은 다음 이벤트부터 적용된다.
- **제품 확인**: 넣은 이름이 목록의 제품 하나와 정확히 맞지 않으면(예: "에브리타임", "신지로이드정0.1mg", "쿠파린정3mg") 비서가 고르지 않고 후보 카드(이름·제조사·신고번호/품목기준코드·성분)를 보여 준다. [이 제품이에요] 또는 [목록에 없음]. 정해진 제품은 "확인한 제품 …" 줄로 보이고, 아래 [다른 제품이에요]를 누르면 그때 승인한 것을 되돌리고 후보를 다시 보여 준다.
- **사진 입력** (키 필요, 1장 약 $0.0003): 실시간 모드에서 처방 입력이나 영양제 추가 옆 [사진] → 사진 고르기 → "사진에서 읽은 내용"을 보고 [고치기] 또는 [이대로 입력]. 시험용 모의 사진은 `fixtures/images/`에 있다(실제 처방전 사진에는 개인정보가 있으니 데모에는 모의 사진을 쓴다). 사진은 모델 호출에만 쓰이고 저장되지 않는다(기록에는 sha256과 파일 이름만).
- 실시간 실행은 CLI 재현과 같은 형식의 `trace.jsonl`을 `runs/web_<시각>_<트랙>/`에 남긴다(단계별 상태는 `web_states.jsonl`).
- 모델은 `.env`의 `AGENT_MODEL`(기본 Haiku, `stub`이면 키 없이).

## 라이선스와 출처

- 기존 엔진(`agent/engine/`)은 같은 저자의 개인 제품 「영양제 관리 파트너」에서 가져온 MIT 코드다. 라이선스 전문: `agent/engine/LICENSE.supplement-partner`.
- `data/demo.sqlite`(약 39 MB, 저장소에 들어 있어 clone만 하면 됨)는 공공데이터(식약처, NIH ODS, KDRI2025 등)를 잘라 만든 것이다. 영양제는 식약처 신고 제품 전체 46,105개. 표별 출처와 재배포 조건: `data/README.md`.
- `fixtures/`의 사용자·처방·복용 기록은 모두 모의 데이터이며 실제 개인정보가 없다.

## LangChain 구성

| 기능 | 하는 일 | 코드 |
|---|---|---|
| Deep Agents `create_deep_agent` | 새 처방·새 영양제·재고·처방 종료·시작 점검 해석 → 시간표 안·알림문 | [agent/graph.py](agent/graph.py) (`build_agent`) |
| `HarnessProfile` | 기본 파일 도구와 general-purpose 하위 에이전트를 끔 (`write_todos`는 남김) | [agent/graph.py](agent/graph.py) (`EXCLUDED`) |
| 읽기·쓰기 도구 (`StructuredTool`) | `review_*`가 식약처 DB·기존 엔진 판정·지금 상태를 한 번에 | [agent/tools.py](agent/tools.py) (`make_tools`) |
| `interrupt_on` → `Command(resume=…)` | 쓰기 도구 6개·제품 확인은 사용자 승인/거절 뒤에만 실행 | [agent/graph.py](agent/graph.py), [agent/run.py](agent/run.py) (`_resolve`) |
| `InMemorySaver` + `thread_id` | 이벤트마다 thread, 승인 대기 중 상태 보관 (장기 기억은 [agent/state.py](agent/state.py) SQLite) | [agent/run.py](agent/run.py) (`_run_agent`) |
| `init_chat_model` | Haiku 5.5, 키 없으면 `--model stub` 규칙 모델 | [agent/graph.py](agent/graph.py) (`load_model`), [agent/photo.py](agent/photo.py) |
| LangSmith `@traceable` | 규칙 관문 판단도 `rule-gate · <종류>`로, 태그 = 트랙·이벤트 id | [agent/run.py](agent/run.py) (`_gate`) |
| LangSmith 평가 | 판단 데이터셋 2개(demo 63, 재점검 15) + 비서·B1·B2 실험. demo 0/0/0 · 0/43/5 · 0/7/5 (놓침/헛알림/중복) | [scripts/langsmith_eval.py](scripts/langsmith_eval.py) |

자세한 이유와 일부러 쓰지 않은 것: [submission/설명서.md](submission/설명서.md) 4장 "LangChain을 이렇게 썼다".

## 폴더 구성

| 경로 | 내용 |
|---|---|
| `agent/` | Deep Agents 코드 |
| `fixtures/` | 모의 사용자·이벤트 데이터 (실제 개인정보 없음) |
| `eval/` | 기준선 비교 실험과 결과 |
| `runs/` | 제출용 핵심 실행 기록 |
| `submission/` | 10쪽 설명서, 영상 대본, 한계 문서 |
| `docs/` | 사용자용 설명 문서 |
| `log/` | 판단 기록 |

## 일정

| 날짜 | 마일스톤 |
|---|---|
| 12/14 20:00 | 팀 병합 마감 |
| 12/19 | 기능 동결 (KIC 본선 MVP 12/22 10:00과 붙어 있음) |
| 12/20 | 설명서·영상, 깨끗한 환경 설치 시험 |
| 12/21 20:00 | 제출 (사용자 확인 후) |

## 제출물 체크리스트

- [ ] 3분 이하 영상
- [ ] 10쪽 설명서
- [ ] 고정 커밋 저장소 + README + 예제 데이터 + 실행 방법
- [ ] 실행 기록 5건 이상 (행동, 침묵, 보류, 승인 거절)
- [ ] Deep Agents 수행 단계 / 기존 자산과 새 구현 / 알려진 한계
- [ ] 깨끗한 환경 설치 시험 통과
- [ ] 개인정보·API 키 포함 여부 점검

## 관련 문서

- `STATUS.md` — 지금 상태
- `log/` — 판단마다 파일 하나
- `glossary.md` — 이 project의 용어
- `retrospective.md` — 회고
