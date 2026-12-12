# eval — 판단 채점

- `score.py`: 정답(fixture의 `expect`)과 실제 행동을 비교해 놓침·헛알림·중복(낮을수록 좋음)을 센다.
- `baselines.py`: 기준선 B1(항상 알림), B2(엔진 결과 그대로 전달).
- `compare.py`: 기준선과 에이전트 실행 기록을 표로 비교 → `eval/results/`.
- `judgments.py`: 같은 채점을 LangSmith Evaluation 형태로(예시 = 채점 이벤트 1개, 평가자 = `score_rows` 그대로 호출).

## LangSmith Evaluation 다시 돌리기

`.env`에 `LANGSMITH_API_KEY`가 있어야 한다(업로드). 에이전트 실행은 `ANTHROPIC_API_KEY` 필요(유료, demo 1회 약 $0.05).

```
uv run python scripts/langsmith_eval.py --fixture demo                    # 에이전트(Haiku) + B1 + B2, 실험 3개
uv run python scripts/langsmith_eval.py --fixture recheck                 # 재점검 시나리오
uv run python scripts/langsmith_eval.py --fixture demo --systems B1,B2    # 기준선만(무료)
uv run python scripts/langsmith_eval.py --fixture demo --agent-run runs/demo_haiku_x2   # 저장된 실행 기록 채점
uv run python scripts/langsmith_eval.py --fixture demo --model stub --offline           # 업로드 없이 로컬 합계만
```

- 데이터셋: `pill-so-good-judgments-demo`(63개), `pill-so-good-judgments-recheck`(15개). 고정 id라 다시 돌려도 중복 생성되지 않는다.
- 실험 이름: `agent-claude-haiku-5-5-<fixture>-…`, `B1-always-notify-<fixture>-…`, `B2-engine-passthrough-<fixture>-…`. 데이터셋 화면의 Compare에서 나란히 본다.
- 평가자: 예시별 `miss`·`false_alarm`·`duplicate`(0/1), 요약 `total_*`·`gate_pass`·`n_scored`.
- 설계: 이벤트는 앞 이벤트가 남긴 상태(재고·시간표·거절한 제안)에 기대므로 하나씩 따로 돌릴 수 없다. 시스템마다 fixture 전체를 순서대로 **한 번** 실제 코드로 돌리고(`agent.run.run_once`, `run_baseline`), 실험의 target은 그 실행에서 해당 이벤트의 행을 돌려준다. 그래서 실험의 지연 시간·토큰 열은 의미가 없다(에이전트 실행 추적은 `LANGSMITH_PROJECT` 프로젝트에 따로 남는다).
- 업로드 전에 스크립트가 `eval.score.score_rows` 합계와 평가자 합계가 같은지 확인한다(다르면 멈춤).
