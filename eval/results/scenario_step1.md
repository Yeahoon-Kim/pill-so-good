# 기준선 비교 — scenario_step1.json

채점 대상 이벤트 5개 (정답 행동이 있는 것만; user_decision 제외). 알림 = propose/notify, 조용 = silent/skip. 관문: 놓침 0, 중복 0.

| 시스템 | 놓침 | 헛알림 | 중복 알림 | notify 금지 위반(참고) | 관문 |
|---|---|---|---|---|---|
| B1 항상 알림 | 0 | 2 | 1 | 3 | 실패 |
| B2 엔진 그대로 전달 | 0 | 2 | 1 | 3 | 실패 |
| 에이전트 (live_haiku_x3, 3회) | 0 | 0 | 0 | 0 | 통과 |
| 에이전트 (20261210_013452, 1회) | 0 | 0 | 0 | 0 | 통과 |

(반복 실행은 평균, 나쁜 쪽 값은 최대. 중복 알림은 헛알림에도 포함된다. notify 금지 위반 = 정답이 notify 금지(S6·S7 침묵/중복, P1 warning_only 개인화)인데 notify를 보낸 건수.)

## 이벤트별 (실제 행동)

| 이벤트 | 정답 | B1 항상 알림 | B2 엔진 그대로 전달 | 에이전트 (live_haiku_x3, 3회) | 에이전트 (20261210_013452, 1회) |
|---|---|---|---|---|---|
| main/S1 | propose | notify | notify | propose | propose |
| main/S4 | propose | notify | notify | propose | propose |
| main/S6 | silent | notify ✗헛알림 | notify ✗헛알림 | silent | silent |
| main/S7 | skip | notify ✗헛알림+중복 | notify ✗헛알림+중복 | skip | skip |
| P1/P1 | propose | notify | notify | propose | propose |

## 해석

1. B1은 놓침 0이지만 헛알림 2·중복 1·notify 금지 위반 3. B2도 엔진 항목(`general` 메모 포함)을 그대로 전달해 헛알림 2·중복 1·notify 금지 위반 3이 남는다.
- 에이전트 (live_haiku_x3, 3회): 놓침 0, 헛알림 0, 중복 0 → 관문 통과.
- 에이전트 (20261210_013452, 1회): 놓침 0, 헛알림 0, 중복 0 → 관문 통과.
- 차이는 중복 처방 기억·약 직접 관련 충돌 필터(`general` 메모 무시)에서 나온다. 표본은 이벤트 수가 적어(시나리오 1개 persona) 통계가 아니라 재현 가능한 판정이다.
