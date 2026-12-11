# replay fixtures/scenario_step2.json — anthropic:claude-haiku-5-5 — run 1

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
| refill | S8>stock_low | notify | notify | PASS | review_event, create_refill_reminder, conclude | 33672/724 | 씬지로이드정 남은 5개(12월 19일까지 복용 가능, 20일부터 없음)라 12월 18일까지 재처방 방문 준비 안내를 등록했다. 재처방 등록이 없었다. |
| refill | S8-ok | {"create_refill_reminder": "approve"} | {"create_refill_reminder": "approve"} | PASS | - | 0/0 |  |
| refill | D6-taken | skip | skip | PASS | - | 0/0 | 2026-12-15T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 4개(4일분, 기준 5일); 재고 부족 알림은 이번 처방분에 이미 처리함 → 다시 안 함 |
| S9 | S9-reg | skip | skip | PASS | - | 0/0 | 재처방 등록 기록: 씬지로이드 2026-12-14 내과 진료 예약(재처방) |
| S9 | S9 | skip | skip | PASS | - | 0/0 | 2026-12-10T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 5개(5일분, 기준 5일); → stock_low 이벤트 발생 |
| S9 | S9>stock_low | silent | silent | PASS | review_event, conclude | 21830/222 | 재처방이 이미 등록됨(2026-12-14 내과 진료 예약, 재처방). 씬지로이드는 마지막 복용 가능일 2026-12-15까지 남은 5개로 충분하며 방문일도 예약되어 있어 추가 알림은 하지 않는다. |
| antibiotic | S10 | propose | propose | PASS | review_prescription, pause_supplement, pause_supplement, update_schedule, notify, conclude | 40047/3135 | 씨프로바이정250mg 처방을 기록하고 점검했다. 칼슘은 상담 필요 수준이라 쉬기를 권하고, 철분은 시간 조정이 안 되어 처방 끝까지 쉬기를 제안했다. 종합비타민은 12:00로 옮기는 시간표 수정안을 올렸고, 약사 질문지를 함께 보냈다. |
| antibiotic | S10-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| antibiotic | S10-due | notify | notify | PASS | - | 0/0 | 07:30 복용 알림: 씨프로바이정250밀리그램(시프로플록사신염산염수화물), GC녹십자웰빙 초임계 알티지 오메가3 / 건너뜀: 대원헬스 철분35 — 쉬는 중(씨프로바이정250mg 처방 끝(2026-12-24)까지 쉬기: 철분은 시프로플록사신 6시간 전 |
| antibiotic | S11 | propose | propose | PASS | review_event, resume_supplement, resume_supplement, update_schedule, notify, conclude | 35380/1108 | 씨프로바이정 처방 종료(12/24)에 따라 이 처방 때문에 쉬던 Calcium 600mg과 대원헬스 철분35를 다시 복용 상태로 되돌렸고, 처방 전 시간표(칼슘 19:00→07:30, 종합비타민 12:00→07:30)로 되돌렸으며 알림을 보냈다. |
| antibiotic | S11-ok | {"resume_supplement": "approve"} | {"resume_supplement": "approve", "update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| antibiotic | S11-due | notify | notify | PASS | - | 0/0 | 07:30 복용 알림: Calcium 600mg, GC녹십자웰빙 초임계 알티지 오메가3, 뉴라이프 뉴트리션 종합비타민16, 대원헬스 철분35 |
| end-quiet | E-end | skip | skip | PASS | - | 0/0 | 처방 종료(타이레놀): 시간표에서 약을 뺌. 이 처방 때문에 쉬었던 영양제나 바꾼 시간표가 없어 알릴 것 없음 |
| rejected | R-S4 | propose | propose | PASS | review_prescription, pause_supplement, notify, conclude | 37923/2179 | 와파린(쿠파린)과 오메가3의 출혈 위험 충돌로 시간 조정이 안 돼 오메가3를 처방 기간 동안 쉬기로 제안하고 약사 질문지를 보냈다. 종합비타민 비타민 C·E는 안내 수준이라 알림에 참고로만 적었다. |
| rejected | R-S5 | {"pause_supplement": "reject"} | {"pause_supplement": "reject", "notify": "approve"} | PASS | - | 0/0 |  |
| rejected | R-due | notify | notify | PASS | - | 0/0 | 19:30 복용 알림: 쿠파린정5밀리그램(와파린나트륨) |
| rejected | R-refill | skip | skip | PASS | - | 0/0 | 같은 약 재처방(쿠파린, B01AA03): 같은 영양제 구성으로 이미 점검·처리함(점검 제안함, 알림 승인됨, 쉬기 제안 거절됨; 첫 처리 이벤트 R-S4). 시간표 유지, 새 알림 없음. |
