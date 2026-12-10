# replay fixtures/scenario_undo.json — rulebasedchatmodel:rule-stub — run 1

| track | event | 기대 | 실제 | 판정 | 도구 호출 | 토큰(in/out) | 이유·사유 |
|---|---|---|---|---|---|---|---|
| undo-taken | UT1 | skip | skip | PASS | - | 0/0 | 2026-12-10T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 9개(9일분, 기준 5일) |
| undo-taken | UT1-undo | skip | skip | PASS | - | 0/0 | 먹었어 취소('먹었어'(UT1)): 씬지로이드 12/10 06:30 복용 기록 지움; 씬지로이드 남은 약 9개 → 10개. 재고는 늘어나는 쪽이라 재고 부족 판단은 다시 하지 않음 |
| undo-taken | UT1-due | notify | notify | PASS | - | 0/0 | 06:30 복용 알림: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물) |
| undo-taken | UT2 | skip | skip | PASS | - | 0/0 | 2026-12-10T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 9개(9일분, 기준 5일) |
| undo-taken | UT-none | skip | skip | PASS | - | 0/0 | 먹었어 취소: 12/11 06:30 회차에 해당하는 복용 기록이 없어 바꾼 것 없음 |
| undo-stock | SK1 | skip | skip | PASS | - | 0/0 | 2026-12-12T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 재고 모름(씬지로이드정0.1밀리그램(레보티록신나트륨수화물)): 복용 기록이 없는 회차 11개(2026-12-01T06:30, 2026-12-02T06:3 |
| undo-stock | SK1-count | skip | skip | PASS | - | 0/0 | 남은 개수 직접 고침(씬지로이드): 모름 → 19개 (12/12 07:00 기준, 그 전 기록은 이 개수로 대신함); 남은 19개(19일분, 기준 5일) |
| undo-stock | SK2 | skip | skip | PASS | - | 0/0 | 2026-12-13T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 18개(18일분, 기준 5일) |
| undo-stock | SK2-count | skip | skip | PASS | - | 0/0 | 남은 개수 직접 고침(씬지로이드): 18개 → 4개 (12/13 20:00 기준, 그 전 기록은 이 개수로 대신함); 남은 4개(4일분, 기준 5일); → stock_low 이벤트 발생 |
| undo-stock | SK2-count>stock_low | notify | notify | PASS | review_event, create_refill_reminder, conclude | 0/0 | 씬지로이드정0.1밀리그램(레보티록신나트륨수화물): 재처방 준비 알림 2026-12-16 |
| undo-stock | SK2-ok | {"create_refill_reminder": "approve"} | {"create_refill_reminder": "approve"} | PASS | - | 0/0 |  |
| undo-stock | SK3-count | skip | skip | PASS | - | 0/0 | 남은 개수 직접 고침(씬지로이드): 4개 → 17개 (12/13 21:00 기준, 그 전 기록은 이 개수로 대신함); 남은 17개(17일분, 기준 5일) |
| undo-stock | SK3-revert | skip | skip | PASS | - | 0/0 | 되돌리기(SK2-count>stock_low): 재처방 준비 알림 12/16 있음 → 없음 |
| undo-stock | SK3-revert2 | skip | skip | PASS | - | 0/0 | 되돌리기(SK2-count>stock_low): 이미 되돌림(이벤트 SK3-revert) |
| undo-stock | SK4-count | skip | skip | PASS | - | 0/0 | 남은 개수 직접 고침(씬지로이드): 모름 → 6개 (12/20 07:00 기준, 그 전 기록은 이 개수로 대신함); 남은 6개(6일분, 기준 5일) |
| undo-stock | SK4 | skip | skip | PASS | - | 0/0 | 2026-12-21T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 5개(5일분, 기준 5일); → stock_low 이벤트 발생 |
| undo-stock | SK4>stock_low | notify | notify | PASS | review_event, create_refill_reminder, conclude | 0/0 | 씬지로이드정0.1밀리그램(레보티록신나트륨수화물): 재처방 준비 알림 2026-12-25 |
| undo-stock | SK4-ok | {"create_refill_reminder": "approve"} | {"create_refill_reminder": "approve"} | PASS | - | 0/0 |  |
| undo-pause | UP1 | propose | propose | PASS | review_prescription, update_schedule, pause_supplement, pause_supplement, notify, conclude | 0/0 | 씨프로바이정250밀리그램(시프로플록사신염산염수화물): update_schedule, pause_supplement, notify |
| undo-pause | UP1-ok | {"pause_supplement": "approve"} | {"update_schedule": "approve", "pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| undo-pause | UP1-revert | skip | skip | PASS | - | 0/0 | 되돌리기(UP1): 칼슘+비타민 D 쉬는 중 → 먹는 중; 철분 쉬는 중 → 먹는 중; 종합비타민 시간 12:00 → 07:30; 칼슘+비타민 D 시간 19:00 → 07:30; 이미 보낸 알림 1건은 되돌릴 수 없음(받은 알림은 그대로) |
| undo-pause | UP1-due | notify | notify | PASS | - | 0/0 | 07:30 복용 알림: 씨프로바이정250밀리그램(시프로플록사신염산염수화물), Calcium 600mg, GC녹십자웰빙 초임계 알티지 오메가3, 뉴라이프 뉴트리션 종합비타민16, 대원헬스 철분35 |
| undo-pause | UP1-revert2 | skip | skip | PASS | - | 0/0 | 되돌리기(UP1): 이미 되돌림(이벤트 UP1-revert); 이미 보낸 알림 1건은 되돌릴 수 없음(받은 알림은 그대로) |
| undo-pause | UP2 | skip | skip | PASS | - | 0/0 | 영양제 직접 고침: 칼슘+비타민 D 시간 07:30 → 12:30 |
| undo-pause | UP2-revert | skip | skip | PASS | - | 0/0 | 되돌리기(UP2): 칼슘+비타민 D 시간 12:30 → 07:30 |
| undo-pause | UP3 | skip | skip | PASS | - | 0/0 | 영양제 직접 고침: 철분 먹는 중 → 쉬는 중 |
| undo-rx | UR1 | propose | propose | PASS | review_prescription, update_schedule, notify, conclude | 0/0 | 씬지로이드정0.1밀리그램(레보티록신나트륨수화물): update_schedule, notify |
| undo-rx | UR1-ok | {"update_schedule": "approve"} | {"update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| undo-rx | UR1-taken | skip | skip | PASS | - | 0/0 | 2026-12-11T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 29개(29일분, 기준 5일) |
| undo-rx | UR1-cancel | skip | skip | PASS | - | 0/0 | 처방 취소(씬지로이드, 처방 이벤트 UR1): 처방·시간표에서 뺌, 복용 기록 1개 지움, 이 처방 때 승인한 변경 되돌림(철분 시간 12:30 → 07:30; 종합비타민 시간 07:00 → 07:30; 칼슘+비타민 D 시간 19:00 → 07:30) |
| undo-rx | UR2 | propose | propose | PASS | review_prescription, update_schedule, notify, conclude | 0/0 | 씬지로이드정0.1밀리그램(레보티록신나트륨수화물): update_schedule, notify |
| undo-rx | UR2-ok | {"update_schedule": "approve"} | {"update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| undo-rx | UR2-cancel-none | skip | skip | PASS | - | 0/0 | 처방 취소: 진행 중인 처방에서 'UR1'를 찾지 못해 바꾼 것 없음 |
