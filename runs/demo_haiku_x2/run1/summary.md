# replay fixtures/scenario_demo.json — anthropic:claude-haiku-5-5 — run 1

| track | event | 기대 | 실제 | 판정 | 도구 호출 | 토큰(in/out) | 이유·사유 |
|---|---|---|---|---|---|---|---|
| demo | L1 | propose | propose | PASS | review_prescription, update_schedule, notify, conclude | 35255/2020 | 씬지로이드정0.1mg 처방(12/1~12/30, 아침 식전 06:30)과 철분·칼슘이 간격 규칙(spacing)으로 해결 가능해 시간표 수정안을 제안하고 정보 알림과 약사 질문을 함께 보냈다. 비오틴·요오드는 안내(note) 수준이라 검사 전 알림으로 |
| demo | L1-ok | {"update_schedule": "approve", "notify": "approve"} | {"update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| demo | D02-0630 | notify | notify | PASS | - | 0/0 | 06:30 복용 알림: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물) |
| demo | L02 | skip | skip | PASS | - | 0/0 | 2026-12-02T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 29개(29일분, 기준 5일) |
| demo | D02-1230 | notify | notify | PASS | - | 0/0 | 12:30 복용 알림: 대원헬스 철분35 |
| demo | D02-1900 | notify | notify | PASS | - | 0/0 | 19:00 복용 알림: Calcium 600mg |
| demo | L03 | skip | skip | PASS | - | 0/0 | 2026-12-03T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 28개(28일분, 기준 5일) |
| demo | D03-0630 | skip | skip | PASS | - | 0/0 | 06:30 알림 건너뜀: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물) — 이미 06:05에 먹었다고 기록됨(이벤트 L03) |
| demo | L04 | skip | skip | PASS | - | 0/0 | 2026-12-04T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 27개(27일분, 기준 5일) |
| demo | M1 | propose | propose | PASS | review_supplement, add_supplement, notify, conclude | 34066/1531 | 뼈 건강엔 칼슘마그네슘을 19:00 저녁 식사와 함께 추가하도록 제안했다. 씬지로이드(레보티록신)와 칼슘의 간격 4시간은 엔진 기본값이라 약사 확인을 덧붙였고, 겹치는 성분 합계는 모두 상한 이내(최대 망간 54.5%)다. 쉬기 제안이 필요한 상담 등 |
| demo | M1-ok | {"add_supplement": "approve"} | {"add_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| demo | L05 | skip | skip | PASS | - | 0/0 | 2026-12-05T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 26개(26일분, 기준 5일) |
| demo | T1 | silent | silent | PASS | review_prescription, conclude | 19509/352 | 타이레놀정500mg(아세트아미노펜, 3일분)과 지금 먹는 영양제 5종 사이에 이 약과 직접 관련된 확인된 주의가 없어 알림과 시간표 변경 없이 처방만 기록했다. |
| demo | D05-1900 | notify | notify | PASS | - | 0/0 | 19:00 복용 알림: Calcium 600mg, 뼈 건강엔 칼슘마그네슘 |
| demo | T05 | skip | skip | PASS | - | 0/0 | 2026-12-05T19:30 회차 복용 기록: 타이레놀정500밀리그람(아세트아미노펜); 남은 8개(2.67일분, 기준 5일); 재처방 대상 아님(다 먹으면 끝나는 약으로 봄: 계속 먹는 약 목록에 없고, 3일분 한 번 처방(기준 28일 미만)) →  |
| demo | D06-0630 | notify | notify | PASS | - | 0/0 | 06:30 복용 알림: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물) |
| demo | D06-1230 | notify | notify | PASS | - | 0/0 | 12:30 복용 알림: 타이레놀정500밀리그람(아세트아미노펜), 대원헬스 철분35 |
| demo | L07 | skip | skip | PASS | - | 0/0 | 2026-12-07T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 재고 모름(씬지로이드정0.1밀리그램(레보티록신나트륨수화물)): 복용 기록이 없는 회차 1개(2026-12-06T06:30): 남은 개수를 추정하지 않음( |
| demo | L06-late | skip | skip | PASS | - | 0/0 | 2026-12-06T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 24개(24일분, 기준 5일) |
| demo | T1-end | skip | skip | PASS | - | 0/0 | 처방 종료(타이레놀): 시간표에서 약을 뺌. 이 처방 때문에 쉬었던 영양제나 바꾼 시간표가 없어 알릴 것 없음 |
| demo | L08 | skip | skip | PASS | - | 0/0 | 2026-12-08T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 23개(23일분, 기준 5일) |
| demo | L09 | skip | skip | PASS | - | 0/0 | 2026-12-09T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 22개(22일분, 기준 5일) |
| demo | W1 | propose | propose | PASS | review_prescription, pause_supplement, notify, conclude | 34230/1645 | 와파린 처방(12/9~12/15)과 오메가3(EPA·DHA) 사이에 시간 간격으로 해결되지 않는 출혈 위험 주의가 있어 오메가3를 처방 끝까지 쉬기를 제안하고 약사 질문지를 보냈다. 처방 기록은 완료됐다. |
| demo | W1-no | {"pause_supplement": "reject"} | {"pause_supplement": "reject", "notify": "approve"} | PASS | - | 0/0 |  |
| demo | W-reg | skip | skip | PASS | - | 0/0 | 재처방 등록 기록: 쿠파린 2026-12-16 12/16 피검사(INR)·재진 예약 |
| demo | W09 | skip | skip | PASS | - | 0/0 | 2026-12-09T19:30 회차 복용 기록: 쿠파린정5밀리그램(와파린나트륨); 남은 6개(6일분, 기준 5일) |
| demo | L10 | skip | skip | PASS | - | 0/0 | 2026-12-10T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 21개(21일분, 기준 5일) |
| demo | D10-1930 | notify | notify | PASS | - | 0/0 | 19:30 복용 알림: 쿠파린정5밀리그램(와파린나트륨) |
| demo | W10 | skip | skip | PASS | - | 0/0 | 2026-12-10T19:30 회차 복용 기록: 쿠파린정5밀리그램(와파린나트륨); 남은 5개(5일분, 기준 5일); → stock_low 이벤트 발생 |
| demo | W10>stock_low | silent | silent | PASS | review_event, conclude | 19565/258 | 재처방이 이미 등록됨(2026-12-16 피검사(INR)·재진 예약). 남은 5개는 12/15까지 복용하고 12/16부터 약이 없으므로 예약 날짜와 맞는다. 새 알림은 보내지 않는다. |
| demo | L11 | skip | skip | PASS | - | 0/0 | 2026-12-11T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 20개(20일분, 기준 5일) |
| demo | L12 | skip | skip | PASS | - | 0/0 | 2026-12-12T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 19개(19일분, 기준 5일) |
| demo | HS1 | propose | propose | PASS | review_supplement, add_supplement, notify, conclude | 32979/1419 | 홍삼정 에브리타임 마일드는 쿠파린(와파린, 12/15까지) 병용 시 출혈 주의로 consult 등급이라 시간 조정으로 해결되지 않아, 상담 전까지 쉬는 상태로 추가하고 약사 질문지를 보냈다. 총량 상한 문제는 없다. |
| demo | HS1-ok | {"add_supplement": "approve", "notify": "approve"} | {"add_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| demo | L13 | skip | skip | PASS | - | 0/0 | 2026-12-13T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 18개(18일분, 기준 5일) |
| demo | D13-0730 | notify | notify | PASS | - | 0/0 | 07:30 복용 알림: GC녹십자웰빙 초임계 알티지 오메가3 / 건너뜀: 홍삼정에브리타임마일드 — 쉬는 중(쿠파린(와파린) 복용 중(처방 끝 2026-12-15): 상담 전까지 시작하지 않기) |
| demo | S13 | skip | skip | PASS | - | 0/0 | 2026-12-13T12:30 회차 복용 기록: 대원헬스 철분35 |
| demo | L14 | skip | skip | PASS | - | 0/0 | 2026-12-14T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 17개(17일분, 기준 5일) |
| demo | L15 | skip | skip | PASS | - | 0/0 | 2026-12-15T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 16개(16일분, 기준 5일) |
| demo | L16 | skip | skip | PASS | - | 0/0 | 2026-12-16T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 15개(15일분, 기준 5일) |
| demo | W2 | skip | skip | PASS | - | 0/0 | 같은 약 재처방(쿠파린, B01AA03): 같은 영양제 구성으로 이미 점검·처리함(checked:propose, notify:approved, pause:rejected; 첫 처리 이벤트 W1). 시간표 유지, 새 알림 없음. |
| demo | L17 | skip | skip | PASS | - | 0/0 | 2026-12-17T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 14개(14일분, 기준 5일) |
| demo | C1 | propose | propose | PASS | review_prescription, pause_supplement, pause_supplement, pause_supplement, update_schedule, notify, conclude | 40743/4148 | 씨프로바이 5일 처방 기록. 칼슘(상담 대상)과 철분(시간 조정 불가)은 12/21까지 쉬기를 제안하고, 종합비타민·칼슘마그네슘은 항생제와 4시간 간격을 위해 12:00로 옮기는 수정안을 제안. 경고가 포함돼 약사 질문지와 함께 알림. |
| demo | C1-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| demo | C17 | skip | skip | PASS | - | 0/0 | 2026-12-17T19:30 회차 복용 기록: 씨프로바이정250밀리그램(시프로플록사신염산염수화물); 남은 9개(4.5일분, 기준 5일); 재처방 대상 아님(다 먹으면 끝나는 약으로 봄: 계속 먹는 약 목록에 없고, 5일분 한 번 처방(기준 28일 미 |
| demo | L18 | skip | skip | PASS | - | 0/0 | 2026-12-18T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 13개(13일분, 기준 5일) |
| demo | D18-0730 | notify | notify | PASS | - | 0/0 | 07:30 복용 알림: 씨프로바이정250밀리그램(시프로플록사신염산염수화물), GC녹십자웰빙 초임계 알티지 오메가3 |
| demo | L19 | skip | skip | PASS | - | 0/0 | 2026-12-19T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 12개(12일분, 기준 5일) |
| demo | L20 | skip | skip | PASS | - | 0/0 | 2026-12-20T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 11개(11일분, 기준 5일) |
| demo | M2 | skip | skip | PASS | - | 0/0 | 이미 목록에 있는 영양제(칼슘마그네슘, 쉬는 중(씨프로바이정(시프로플록사신) 처방 끝(2026-12-21)까지 함께 먹지 않기를 권함: 칼슘 성분 상담 대상 [ODS_SCOOP2011])): 새로 추가하지 않음, 알릴 것 없음 |
| demo | L21 | skip | skip | PASS | - | 0/0 | 2026-12-21T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 10개(10일분, 기준 5일) |
| demo | C1-end | propose | propose | PASS | review_event, resume_supplement, resume_supplement, resume_supplement, update_schedule, conclude | 34004/821 | 씨프로바이정 처방이 2026-12-21에 끝나 이 처방 때문에 쉬던 Calcium 600mg, 대원헬스 철분35, 뼈 건강엔 칼슘마그네슘을 재개했고, 시간표를 처방 전으로 되돌렸다(종합비타민 07:00, 철분 12:30, 칼슘 2종 19:00). 홍삼 |
| demo | C1-end-ok | {"resume_supplement": "approve"} | {"resume_supplement": "approve", "update_schedule": "approve"} | PASS | - | 0/0 |  |
| demo | L22 | skip | skip | PASS | - | 0/0 | 2026-12-22T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 9개(9일분, 기준 5일) |
| demo | D22-1230 | notify | notify | PASS | - | 0/0 | 12:30 복용 알림: 대원헬스 철분35 |
| demo | L23 | skip | skip | PASS | - | 0/0 | 2026-12-23T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 8개(8일분, 기준 5일) |
| demo | L24 | skip | skip | PASS | - | 0/0 | 2026-12-24T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 7개(7일분, 기준 5일) |
| demo | L25 | skip | skip | PASS | - | 0/0 | 2026-12-25T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 6개(6일분, 기준 5일) |
| demo | L26 | skip | skip | PASS | - | 0/0 | 2026-12-26T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 5개(5일분, 기준 5일); → stock_low 이벤트 발생 |
| demo | L26>stock_low | notify | notify | PASS | review_event, create_refill_reminder, conclude | 30875/689 | 씬지로이드 남은 5개(12/31까지 복용, 1/1부터 없음)이고 재처방 등록이 없어 12/30까지 방문하도록 재처방 준비 알림을 등록했다. |
| demo | L26-ok | {"create_refill_reminder": "approve"} | {"create_refill_reminder": "approve"} | PASS | - | 0/0 |  |
| demo | L-reg | skip | skip | PASS | - | 0/0 | 재처방 등록 기록: 씬지로이드 2026-12-29 12/29 내과 진료 예약(재처방) |
| demo | L27 | skip | skip | PASS | - | 0/0 | 2026-12-27T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 4개(4일분, 기준 5일); 재고 부족 알림은 이번 처방분에 이미 처리함 → 다시 안 함 |
| demo | L28 | skip | skip | PASS | - | 0/0 | 2026-12-28T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 3개(3일분, 기준 5일); 재고 부족 알림은 이번 처방분에 이미 처리함 → 다시 안 함 |
| demo | L29 | skip | skip | PASS | - | 0/0 | 2026-12-29T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 2개(2일분, 기준 5일); 재고 부족 알림은 이번 처방분에 이미 처리함 → 다시 안 함 |
| demo | L2 | skip | skip | PASS | - | 0/0 | 같은 약 재처방(씬지로이드, H03AA01): 같은 영양제 구성으로 이미 점검·처리함(checked:supplement_added; 첫 처리 이벤트 M1). 시간표 유지, 새 알림 없음. |
| demo | L30 | skip | skip | PASS | - | 0/0 | 2026-12-30T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 31개(31일분, 기준 5일) |
