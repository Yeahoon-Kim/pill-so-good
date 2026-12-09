# replay fixtures/scenario_step2.json — anthropic:claude-haiku-5-5 — run 3

| track | event | 기대 | 실제 | 판정 | 도구 호출 | 토큰(in/out) | 이유·사유 |
|---|---|---|---|---|---|---|---|
| refill | S3 | skip | skip | PASS | - | 0/0 | 2026-12-10T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 9개(9일분, 기준 5일) |
| refill | S3-due | skip | skip | PASS | - | 0/0 | 06:30 알림 건너뜀: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물) — 이미 06:10에 먹었다고 기록됨(이벤트 S3) |
| refill | D1-0730 | notify | notify | PASS | - | 0/0 | 07:30 복용 알림: Calcium 600mg, GC녹십자웰빙 초임계 알티지 오메가3, 뉴라이프 뉴트리션 종합비타민16, 대원헬스 철분35 |
| refill | D2-due | notify | notify | PASS | - | 0/0 | 06:30 복용 알림: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물) |
| refill | D2-taken | skip | skip | PASS | - | 0/0 | 2026-12-11T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 8개(8일분, 기준 5일) |
| refill | D3-due | notify | notify | PASS | - | 0/0 | 06:30 복용 알림: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물) |
| refill | D4-taken | skip | skip | PASS | - | 0/0 | 2026-12-13T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 재고 모름(씬지로이드정0.1밀리그램(레보티록신나트륨수화물)): 복용 기록이 없는 회차 1개(2026-12-12T06:30): 남은 개수를 추정하지 않음( |
| refill | D4-late | skip | skip | PASS | - | 0/0 | 2026-12-12T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 6개(6일분, 기준 5일) |
| refill | S8 | skip | skip | PASS | - | 0/0 | 2026-12-14T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 5개(5일분, 기준 5일); → stock_low 이벤트 발생 |
| refill | S8>stock_low | notify | notify | PASS | get_state, stock_status, create_refill_reminder, conclude | 21571/894 | 씬지로이드정0.1mg 남은 5개(5일분), 마지막 복용 가능일 2026-12-19, 재처방 등록이 없어 권장 방문일 2026-12-18 재처방 준비 알림을 등록했다. |
| refill | S8-ok | {"create_refill_reminder": "approve"} | {"create_refill_reminder": "approve"} | PASS | - | 0/0 |  |
| refill | D6-taken | skip | skip | PASS | - | 0/0 | 2026-12-15T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 4개(4일분, 기준 5일); 재고 부족 알림은 이번 처방분에 이미 처리함 → 다시 안 함 |
| S9 | S9-reg | skip | skip | PASS | - | 0/0 | 재처방 등록 기록: 씬지로이드 2026-12-14 내과 진료 예약(재처방) |
| S9 | S9 | skip | skip | PASS | - | 0/0 | 2026-12-10T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 5개(5일분, 기준 5일); → stock_low 이벤트 발생 |
| S9 | S9>stock_low | silent | silent | PASS | get_state, stock_status, conclude | 21367/506 | 재처방이 이미 등록됨(내과 진료 예약 2026-12-14). 씬지로이드정 남은 5개, 마지막 복용 가능일 2026-12-15, 약이 없는 첫날 2026-12-16으로 예약일 전에 진료가 잡혀 있어 추가 알림 없이 종료. |
| antibiotic | S10 | propose | propose | PASS | get_state, find_drug, record_prescription, was_notified, check_conflicts, draft_schedule, pause_supplement, pause_supplement, update_schedule, notify, conclude | 48178/3265 | 씨프로바이정(퀴놀론)과 기존 영양제 3건 충돌. 종합비타민(아연)은 점심으로 시간 조정, 철분은 식사 시간대로 6시간 간격 불가해 처방 끝(12/24)까지 쉬기 제안, 칼슘은 상담 대상(consult·warn)이라 상담 전까지 함께 먹지 않기를 권함. |
| antibiotic | S10-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| antibiotic | S10-due | notify | notify | PASS | - | 0/0 | 07:30 복용 알림: 씨프로바이정250밀리그램(시프로플록사신염산염수화물), GC녹십자웰빙 초임계 알티지 오메가3 / 건너뜀: 대원헬스 철분35 — 쉬는 중(씨프로바이정 처방 끝(2026-12-24)까지 쉬기 제안. 철분은 시프로플록사신과 6시간 떨어 |
| antibiotic | S11 | propose | propose | PASS | get_state, draft_restore, resume_supplement, resume_supplement, update_schedule, notify, conclude | 32582/1578 | 씨프로바이정 처방(S10)이 끝나 이 처방 때문에 쉬던 Calcium 600mg(id 3)과 대원헬스 철분35(id 4)를 재개했다. 되돌린 시간표(Calcium 19:00→07:30, 종합비타민 12:00→07:30)를 반영하고 info 알림을 보냈 |
| antibiotic | S11-ok | {"resume_supplement": "approve"} | {"resume_supplement": "approve", "update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| antibiotic | S11-due | notify | notify | PASS | - | 0/0 | 07:30 복용 알림: Calcium 600mg, GC녹십자웰빙 초임계 알티지 오메가3, 뉴라이프 뉴트리션 종합비타민16, 대원헬스 철분35 |
| end-quiet | E-end | skip | skip | PASS | - | 0/0 | 처방 종료(타이레놀): 시간표에서 약을 뺌. 이 처방 때문에 쉬었던 영양제나 바꾼 시간표가 없어 알릴 것 없음 |
| rejected | R-S4 | propose | propose | PASS | get_state, find_drug, record_prescription, was_notified, check_conflicts, pause_supplement, notify, conclude | 34748/2605 | 와파린과 오메가3(EPA·DHA)는 consult/warn 충돌이라 시간 조정으로 해결되지 않음. 오메가3 쉬기를 제안하고 약사 질문지와 함께 경고 알림을 보냄. 종합비타민·철분(비타민 C·E)은 note 수준이라 질문지로만 안내. |
| rejected | R-S5 | {"pause_supplement": "reject"} | {"pause_supplement": "reject", "notify": "approve"} | PASS | - | 0/0 |  |
| rejected | R-due | notify | notify | PASS | - | 0/0 | 19:30 복용 알림: 쿠파린정5밀리그램(와파린나트륨) |
| rejected | R-refill | skip | skip | PASS | - | 0/0 | 같은 약 재처방(쿠파린, B01AA03): 같은 영양제 구성으로 이미 점검·처리함(checked:propose, notify:approved, pause:rejected; 첫 처리 이벤트 R-S4). 시간표 유지, 새 알림 없음. |
