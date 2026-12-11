# 기준선 비교 — scenario_recheck.json

채점 대상 이벤트 15개 (정답 행동이 있는 것만; user_decision 제외; 관문이 만드는 후속 이벤트 `<부모>>stock_low`는 별도 행으로 포함). 알림 = propose/notify(또는 승인 대기 `create_refill_reminder`), 조용 = silent/skip. 관문: 놓침 0, 중복 0.

| 시스템 | 놓침 | 헛알림 | 중복 알림 | notify 금지 위반(참고) | 관문 |
|---|---|---|---|---|---|
| B1 항상 알림 | 0 | 12 | 3 | 1 | 실패 |
| B2 엔진 그대로 전달 | 0 | 1 | 0 | 1 | 통과 |
| 에이전트 (recheck_haiku, 1회) | 0 | 0 | 0 | 0 | 통과 |

(반복 실행은 평균(최소·최대), 나쁜 쪽 값은 최대. 헛알림 = 조용해야 할 이벤트에 알림. 중복 알림 = 정답에 `duplicate_of`가 표시된 '이미 처리한 일의 반복'(재처방 S7, 이미 먹은 회차 알림 S3-due, 재진 예약된 약의 재고 알림 S9>stock_low, 거절한 제안 재질문 R-refill 등)에 알림을 낸 것이며, 단순 기록용 skip(복용 기록·예약 등록 등)은 중복이 아니다. 중복은 헛알림에도 포함된다. notify 금지 위반 = 정답이 notify 금지(step 1: S6·S7·P1 warning_only, step 2: S9>stock_low·R-refill)인데 notify를 보낸 건수.)

## 이벤트별 (실제 행동)

| 이벤트 | 정답 | B1 항상 알림 | B2 엔진 그대로 전달 | 에이전트 (recheck_haiku, 1회) |
|---|---|---|---|---|
| recheck/RC1 | skip | notify ✗헛알림 | silent | skip |
| recheck/RC2 | skip | notify ✗헛알림 | silent | skip |
| recheck/RC3 | skip | notify ✗헛알림 | silent | skip |
| recheck/RC3>routine_check | propose | notify | notify | propose |
| recheck/RC4 | skip | notify ✗헛알림+중복 | silent | skip |
| recheck/RC5 | skip | notify ✗헛알림 | silent | skip |
| recheck/RC6 | skip | notify ✗헛알림 | silent | skip |
| recheck/RC6>routine_check | notify | notify | notify | notify |
| recheck/RC7 | skip | notify ✗헛알림 | silent | skip |
| recheck/RC8 | skip | notify ✗헛알림+중복 | silent | skip |
| recheck_add/RA1 | propose | notify | notify | propose |
| recheck_wo/RW1 | skip | notify ✗헛알림 | silent | skip |
| recheck_wo/RW1>routine_check | skip | notify ✗헛알림 | notify ✗헛알림 | skip |
| recheck_wo/RW2 | skip | notify ✗헛알림 | silent | skip |
| recheck_wo/RW3 | skip | notify ✗헛알림+중복 | silent | skip |

## 해석

1. B1은 놓침 0이지만 헛알림 12·중복 3·notify 금지 위반 1. B2도 엔진 항목(`general` 메모 포함)을 그대로 전달해 헛알림 1·중복 0·notify 금지 위반 1이 남는다.
- 에이전트 (recheck_haiku, 1회): 놓침 0, 헛알림 0, 중복 0 → 관문 통과.
- 영양제 추가(supplement_added): B1·B2는 새 제품을 알리지만(엔진의 성분·합계 결과를 그대로 전달) 이미 목록에 있는 제품을 다시 입력한 경우에도 알려 헛알림·중복이 된다. 에이전트는 새 제품만 점검해 시간표 자리·상담 권유를 승인 요청으로 내고, 같은 제품은 규칙 관문이 조용히 넘긴다.
- 시작 점검·재점검(routine_check): B1·B2는 점검할 때마다 엔진 결과(철–칼슘 간격 메모 등)를 다시 보내 이미 알린 문제를 되풀이한다(중복). 에이전트는 관문이 새로 생긴 것만 골라, 간격 위반이면 시간표 수정안을, 상한 초과는 참고 정보로만 낸다('경고만'이면 보내지 않음). 새것이 없으면 후속 이벤트를 만들지 않고 바뀐 이벤트의 이유에 적는다.
- 차이는 이미 처리한 일의 기억(중복 처방·이미 먹은 회차·등록된 재진 예약·거절한 제안)과 약 직접 관련 충돌 필터(`general` 메모 무시)에서 나온다. 표본은 이벤트 수가 적어(시나리오 1개 persona) 통계가 아니라 재현 가능한 판정이다.
