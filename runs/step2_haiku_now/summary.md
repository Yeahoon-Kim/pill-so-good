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
| refill | S8>stock_low | notify | notify | PASS | review_event, create_refill_reminder, conclude | 24839/675 | 씬지로이드정 남은 5개(5일분), 12/19까지 복용 가능, 12/20 약 떨어짐. 재처방 등록이 없어 12/18까지 방문하도록 재처방 준비 안내를 등록함. |
| refill | S8-ok | {"create_refill_reminder": "approve"} | {"create_refill_reminder": "approve"} | PASS | - | 0/0 |  |
| refill | D6-taken | skip | skip | PASS | - | 0/0 | 2026-12-15T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 4개(4일분, 기준 5일); 재고 부족 알림은 이번 처방분에 이미 처리함 → 다시 안 함 |
| S9 | S9-reg | skip | skip | PASS | - | 0/0 | 재처방 등록 기록: 씬지로이드 2026-12-14 내과 진료 예약(재처방) |
| S9 | S9 | skip | skip | PASS | - | 0/0 | 2026-12-10T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 5개(5일분, 기준 5일); → stock_low 이벤트 발생 |
| S9 | S9>stock_low | silent | silent | PASS | review_event, conclude | 15958/207 | 재처방이 이미 등록됨(내과 진료 예약 2026-12-14, 재처방). 남은 5개는 12-15까지 복용 가능하며 예약일 전 방문이 가능하므로 추가 알림 없이 끝낸다. |
| antibiotic | S10 | propose | propose | PASS | review_prescription, pause_supplement, pause_supplement, update_schedule, notify, conclude | 30678/2779 | 씨프로바이정250mg(J01MA02) 처방 기록 완료. 종합비타민은 4시간 간격으로 12:00 이동, 철분은 간격을 맞출 수 없어 12/24까지 쉬기 제안, 칼슘은 공식 간격이 없어 상담 전까지 쉬기 권함. 약사 질문지와 함께 알림. |
| antibiotic | S10-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| antibiotic | S10-due | notify | notify | PASS | - | 0/0 | 07:30 복용 알림: 씨프로바이정250밀리그램(시프로플록사신염산염수화물), GC녹십자웰빙 초임계 알티지 오메가3 / 건너뜀: 대원헬스 철분35 — 쉬는 중(씨프로바이정 복용 중 철분은 6시간 간격을 맞출 수 없음. 처방 끝(2026-12-24)까지  |
| antibiotic | S11 | propose | propose | PASS | review_event, resume_supplement, resume_supplement, update_schedule, notify, conclude | 26265/1018 | 씨프로바이정 처방 종료(2026-12-24)에 따라 이 처방 때문에 쉬던 Calcium 600mg(id 3)과 대원헬스 철분35(id 4)를 재개했고, 처방 전 시간표로 되돌렸다(Calcium 19:00→07:30, 종합비타민 12:00→07:30). |
| antibiotic | S11-ok | {"resume_supplement": "approve"} | {"resume_supplement": "approve", "update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| antibiotic | S11-due | notify | notify | PASS | - | 0/0 | 07:30 복용 알림: Calcium 600mg, GC녹십자웰빙 초임계 알티지 오메가3, 뉴라이프 뉴트리션 종합비타민16, 대원헬스 철분35 |
| end-quiet | E-end | skip | skip | PASS | - | 0/0 | 처방 종료(타이레놀): 시간표에서 약을 뺌. 이 처방 때문에 쉬었던 영양제나 바꾼 시간표가 없어 알릴 것 없음 |
| rejected | R-S4 | propose | propose | PASS | review_prescription, pause_supplement, notify, conclude | 28310/1335 | 쿠파린(와파린) 저녁 식후 19:30, 30일 처방을 기록했다. 오메가3(id 2)와 출혈 위험 병용 경고(상담 필요)가 있어 약사 질문지를 보냈다. 사용자가 오메가3 쉬기를 거절하고 약사에게 먼저 묻겠다고 했으므로 쉬기는 적용하지 않았다. 종합비타민 |
| rejected | R-S5 | {"pause_supplement": "reject"} | {"pause_supplement": "reject", "notify": "approve"} | PASS | - | 0/0 |  |
| rejected | R-due | notify | notify | PASS | - | 0/0 | 19:30 복용 알림: 쿠파린정5밀리그램(와파린나트륨) |
| rejected | R-refill | skip | skip | PASS | - | 0/0 | 같은 약 재처방(쿠파린, B01AA03): 같은 영양제 구성으로 이미 점검·처리함(checked:notify, notify:approved, pause:rejected; 첫 처리 이벤트 R-S4). 시간표 유지, 새 알림 없음. |
