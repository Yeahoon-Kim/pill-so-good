# 기준선 비교 — scenario_digest.json

채점 대상 이벤트 14개 (정답 행동이 있는 것만; user_decision 제외; 관문이 만드는 후속 이벤트 `<부모>>stock_low`는 별도 행으로 포함). 알림 = propose/notify(또는 승인 대기 `create_refill_reminder`), 조용 = silent/skip. 관문: 놓침 0, 중복 0.

| 시스템 | 놓침 | 오경보 | 중복 알림 | notify 금지 위반(참고) | 관문 |
|---|---|---|---|---|---|
| B1 항상 알림 | 0 | 4 | 0 | 0 | 통과 |
| B2 엔진 그대로 전달 | 0 | 3 | 0 | 0 | 통과 |
| 에이전트 (digest_haiku, 1회) | 0 | 0 | 0 | 0 | 통과 |

(반복 실행은 평균(최소·최대), 나쁜 쪽 값은 최대. 오경보 = 조용해야 할 이벤트에 알림. 중복 알림 = 정답에 `duplicate_of`가 표시된 '이미 처리한 일의 반복'(재처방 S7, 이미 먹은 회차 알림 S3-due, 재진 예약된 약의 재고 알림 S9>stock_low, 거절한 제안 재질문 R-refill 등)에 알림을 낸 것이며, 단순 기록용 skip(복용 기록·예약 등록 등)은 중복이 아니다. 중복은 오경보에도 포함된다. notify 금지 위반 = 정답이 notify 금지(step 1: S6·S7·P1 warning_only, step 2: S9>stock_low·R-refill)인데 notify를 보낸 건수.)

## 이벤트별 (실제 행동)

| 이벤트 | 정답 | B1 항상 알림 | B2 엔진 그대로 전달 | 에이전트 (digest_haiku, 1회) |
|---|---|---|---|---|
| digest/DG1 | propose | notify | notify | propose |
| digest/DG2 | propose | notify | notify | propose |
| digest/DG3 | propose | notify | notify | propose |
| digest/DG4 | skip | notify ✗오경보 | notify ✗오경보 | skip |
| digest/DG5 | notify | notify | notify | notify |
| digest/DG6 | skip | notify ✗오경보 | silent | skip |
| digest/DG6>routine_check | propose | notify | notify | propose |
| digest_off/DN1 | propose | notify | notify | propose |
| digest_off/DN2 | propose | notify | notify | propose |
| digest_off/DN3 | propose | notify | notify | propose |
| digest_off/DN4 | skip | notify ✗오경보 | notify ✗오경보 | skip |
| digest_off/DN5 | notify | notify | notify | notify |
| digest_empty/DE1 | propose | notify | notify | propose |
| digest_empty/DE2 | skip | notify ✗오경보 | notify ✗오경보 | skip |

## 요약(digest) 채점 — 에이전트 실행

행동 수준 채점(위 표)은 요약이 어느 시각에 몇 줄로 갔는지 보지 않으므로, 트랙의 `digests`(정답 요약)와 상태 검사로 따로 채점한다. 정답에 없는 요약이 가면 실패한다. B1·B2는 요약 개념이 없어(모든 알림을 그 자리에서 보냄) 이 표에 없다.

| 실행 | 회차 | 트랙 | 요약 | 시각 | 줄 수 | 판정 |
|---|---|---|---|---|---|---|
| digest_haiku | 1 | digest | digest#1 | 2026-12-10T21:00 | 2 | 통과 |
| digest_haiku | 1 | digest | digest#2 | 2026-12-11T21:00 | 1 | 통과 |

## 해석

1. B1은 놓침 0이지만 오경보 4·중복 0·notify 금지 위반 0. B2도 엔진 항목(`general` 메모 포함)을 그대로 전달해 오경보 3·중복 0·notify 금지 위반 0이 남는다.
- 에이전트 (digest_haiku, 1회): 놓침 0, 오경보 0, 중복 0 → 관문 통과.
- 영양제 추가(supplement_added): B1·B2는 새 제품을 알리지만(엔진의 성분·합계 결과를 그대로 전달) 이미 목록에 있는 제품을 다시 입력한 경우에도 알려 오경보·중복이 된다. 에이전트는 새 제품만 점검해 시간표 자리·상담 권유를 승인 요청으로 내고, 같은 제품은 규칙 관문이 조용히 넘긴다.
- 시작 점검·재점검(routine_check): B1·B2는 점검할 때마다 엔진 결과(철–칼슘 간격 메모 등)를 다시 보내 이미 알린 문제를 되풀이한다(중복). 에이전트는 관문이 새로 생긴 것만 골라, 간격 위반이면 시간표 수정안을, 상한 초과는 참고 정보로만 낸다('경고만'이면 보내지 않음). 새것이 없으면 후속 이벤트를 만들지 않고 바뀐 이벤트의 이유에 적는다.
- 생활 리듬(life_changed): 행동 수준 채점(알림/조용)으로는 개인화가 드러나지 않는다 — B2도 이 이벤트에선 조용하고 후속 점검만 알림이라 에이전트와 같은 점수가 나올 수 있다. 개인화의 증거는 시각 자체다(P2의 상태 검사: 약 09:00·철분 14:00·칼슘 20:30, 기본 하루는 06:30·12:30·19:00). B1은 하루 시간을 고칠 때마다 알려 오경보가 된다.
- 요약 받기(digest): 행동 수준 채점에는 차이가 없다 — 요약을 켜도 끄고도 승인 요청(propose)은 같고, 달라지는 것은 승인한 안내가 '바로'인지 '정한 시각에 한 통'인지다. B1은 이벤트마다 알려 요약 개념이 없다. 그 차이는 위 요약 채점과 상태 검사(digest_from·no_digest_from·digest_sent·digest_last)로 본다: 같은 하루에서 digest 트랙은 안내 2건이 21:00 한 통, 경고는 바로, digest_off 트랙은 요약 0통.
- 차이는 이미 처리한 일의 기억(중복 처방·이미 먹은 회차·등록된 재진 예약·거절한 제안)과 약 직접 관련 충돌 필터(`general` 메모 무시)에서 나온다. 표본은 이벤트 수가 적어(시나리오 1개 persona) 통계가 아니라 재현 가능한 판정이다.
