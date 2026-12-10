# 기준선 비교 — scenario_demo.json

채점 대상 이벤트 55개 (정답 행동이 있는 것만; user_decision 제외; 관문이 만드는 후속 이벤트 `<부모>>stock_low`는 별도 행으로 포함). 알림 = propose/notify(또는 승인 대기 `create_refill_reminder`), 조용 = silent/skip. 관문: 놓침 0, 중복 0.

| 시스템 | 놓침 | 헛알림 | 중복 알림 | notify 금지 위반(참고) | 관문 |
|---|---|---|---|---|---|
| B1 항상 알림 | 0 | 42 | 4 | 5 | 실패 |
| B2 엔진 그대로 전달 | 0 | 6 | 4 | 5 | 실패 |
| 에이전트 (run1, 1회) | 0 | 0 | 0 | 0 | 통과 |
| 에이전트 (run2, 1회) | 0 | 0 | 0 | 0 | 통과 |

(반복 실행은 평균(최소·최대), 나쁜 쪽 값은 최대. 헛알림 = 조용해야 할 이벤트에 알림. 중복 알림 = 정답에 `duplicate_of`가 표시된 '이미 처리한 일의 반복'(재처방 S7, 이미 먹은 회차 알림 S3-due, 재진 예약된 약의 재고 알림 S9>stock_low, 거절한 제안 재질문 R-refill 등)에 알림을 낸 것이며, 단순 기록용 skip(복용 기록·예약 등록 등)은 중복이 아니다. 중복은 헛알림에도 포함된다. notify 금지 위반 = 정답이 notify 금지(step 1: S6·S7·P1 warning_only, step 2: S9>stock_low·R-refill)인데 notify를 보낸 건수.)

## 이벤트별 (실제 행동)

| 이벤트 | 정답 | B1 항상 알림 | B2 엔진 그대로 전달 | 에이전트 (run1, 1회) | 에이전트 (run2, 1회) |
|---|---|---|---|---|---|
| demo/L1 | propose | notify | notify | propose | propose |
| demo/D02-0630 | notify | notify | notify | notify | notify |
| demo/L02 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/D02-1230 | notify | notify | notify | notify | notify |
| demo/D02-1900 | notify | notify | notify | notify | notify |
| demo/L03 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/D03-0630 | skip | notify ✗헛알림+중복 | notify ✗헛알림+중복 | skip | skip |
| demo/L04 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L05 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/T1 | silent | notify ✗헛알림 | notify ✗헛알림 | silent | silent |
| demo/T05 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/D06-0630 | notify | notify | notify | notify | notify |
| demo/D06-1230 | notify | notify | notify | notify | notify |
| demo/L07 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L06-late | skip | notify ✗헛알림 | silent | skip | skip |
| demo/T1-end | skip | notify ✗헛알림 | notify ✗헛알림 | skip | skip |
| demo/L08 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L09 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/W1 | propose | notify | notify | propose | propose |
| demo/W-reg | skip | notify ✗헛알림 | silent | skip | skip |
| demo/W09 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L10 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/D10-1930 | notify | notify | notify | notify | notify |
| demo/W10 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/W10>stock_low | silent | notify ✗헛알림+중복 | notify ✗헛알림+중복 | silent | silent |
| demo/L11 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L12 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L13 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/S13 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L14 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L15 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L16 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/W2 | skip | notify ✗헛알림+중복 | notify ✗헛알림+중복 | skip | skip |
| demo/L17 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/C1 | propose | notify | notify | propose | propose |
| demo/C17 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L18 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/D18-0730 | notify | notify | notify | notify | notify |
| demo/L19 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L20 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L21 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/C1-end | propose | notify | notify | propose | propose |
| demo/L22 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/D22-1230 | notify | notify | notify | notify | notify |
| demo/L23 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L24 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L25 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L26 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L26>stock_low | notify | notify | notify | notify | notify |
| demo/L-reg | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L27 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L28 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L29 | skip | notify ✗헛알림 | silent | skip | skip |
| demo/L2 | skip | notify ✗헛알림+중복 | notify ✗헛알림+중복 | skip | skip |
| demo/L30 | skip | notify ✗헛알림 | silent | skip | skip |

## 해석

1. B1은 놓침 0이지만 헛알림 42·중복 4·notify 금지 위반 5. B2도 엔진 항목(`general` 메모 포함)을 그대로 전달해 헛알림 6·중복 4·notify 금지 위반 5이 남는다.
- 에이전트 (run1, 1회): 놓침 0, 헛알림 0, 중복 0 → 관문 통과.
- 에이전트 (run2, 1회): 놓침 0, 헛알림 0, 중복 0 → 관문 통과.
- 후속 이벤트 stock_low: B1·B2는 알림을 그대로 보내 S9>stock_low(이미 재진 예약이 있어 조용해야 함)에서 헛알림·중복이 되고, S8>stock_low(재처방 준비 알림이 필요)는 놓치지 않는다. 에이전트는 S8에서 승인 대기 `create_refill_reminder`로 알리고 S9에서는 조용하다.
- 차이는 이미 처리한 일의 기억(중복 처방·이미 먹은 회차·등록된 재진 예약·거절한 제안)과 약 직접 관련 충돌 필터(`general` 메모 무시)에서 나온다. 표본은 이벤트 수가 적어(시나리오 1개 persona) 통계가 아니라 재현 가능한 판정이다.
