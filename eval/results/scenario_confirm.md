# 기준선 비교 — scenario_confirm.json

채점 대상 이벤트 10개 (정답 행동이 있는 것만; user_decision 제외; 관문이 만드는 후속 이벤트 `<부모>>stock_low`는 별도 행으로 포함). 알림 = propose/notify(또는 승인 대기 `create_refill_reminder`), 조용 = silent/skip. 관문: 놓침 0, 중복 0.

| 시스템 | 놓침 | 오경보 | 중복 알림 | notify 금지 위반(참고) | 관문 |
|---|---|---|---|---|---|
| B1 항상 알림 | 0 | 2 | 0 | 2 | 통과 |
| B2 엔진 그대로 전달 | 1 | 0 | 0 | 0 | 실패 |
| 에이전트 (confirm_haiku, 1회) | 0 | 0 | 0 | 0 | 통과 |

(반복 실행은 평균(최소·최대), 나쁜 쪽 값은 최대. 오경보 = 조용해야 할 이벤트에 알림. 중복 알림 = 정답에 `duplicate_of`가 표시된 '이미 처리한 일의 반복'(재처방 S7, 이미 먹은 회차 알림 S3-due, 재진 예약된 약의 재고 알림 S9>stock_low, 거절한 제안 재질문 R-refill 등)에 알림을 낸 것이며, 단순 기록용 skip(복용 기록·예약 등록 등)은 중복이 아니다. 중복은 오경보에도 포함된다. notify 금지 위반 = 정답이 notify 금지(step 1: S6·S7·P1 warning_only, step 2: S9>stock_low·R-refill)인데 notify를 보낸 건수.)

## 이벤트별 (실제 행동)

| 이벤트 | 정답 | B1 항상 알림 | B2 엔진 그대로 전달 | 에이전트 (confirm_haiku, 1회) |
|---|---|---|---|---|
| CA/CA1 | propose | notify | notify | propose |
| CN/CN1 | silent | notify ✗오경보 | silent | silent |
| CN/CN2 | silent | notify ✗오경보 | silent | silent |
| CD/CD1 | propose | notify | notify | propose |
| CD/CD2 | propose | notify | notify | propose |
| CP/CP1 | propose | notify | notify | propose |
| CP/CP2 | propose | notify | notify | propose |
| CP/CP3 | propose | notify | notify | propose |
| CW/CW1 | propose | notify | notify | propose |
| CW/CW2 | propose | notify | silent ✗놓침 | propose |

## 해석

1. B1은 놓침 0이지만 오경보 2·중복 0·notify 금지 위반 2. B2도 엔진 항목(`general` 메모 포함)을 그대로 전달해 오경보 0·중복 0·notify 금지 위반 0이 남는다.
- 에이전트 (confirm_haiku, 1회): 놓침 0, 오경보 0, 중복 0 → 관문 통과.
- 영양제 추가(supplement_added): B1·B2는 새 제품을 알리지만(엔진의 성분·합계 결과를 그대로 전달) 이미 목록에 있는 제품을 다시 입력한 경우에도 알려 오경보·중복이 된다. 에이전트는 새 제품만 점검해 시간표 자리·상담 권유를 승인 요청으로 내고, 같은 제품은 규칙 관문이 조용히 넘긴다.
- 차이는 이미 처리한 일의 기억(중복 처방·이미 먹은 회차·등록된 재진 예약·거절한 제안)과 약 직접 관련 충돌 필터(`general` 메모 무시)에서 나온다. 표본은 이벤트 수가 적어(시나리오 1개 persona) 통계가 아니라 재현 가능한 판정이다.
