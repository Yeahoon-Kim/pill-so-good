# replay fixtures/scenario_demo.json — anthropic:claude-haiku-5-5 — run 2

| track | event | 기대 | 실제 | 판정 | 도구 호출 | 토큰(in/out) | 이유·사유 |
|---|---|---|---|---|---|---|---|
| demo | L1 | propose | propose | PASS | get_state, find_drug, record_prescription, was_notified, check_conflicts, draft_schedule, update_schedule, notify, conclude | 45594/2852 | 씬지로이드(레보티록신) 처방과 철분·칼슘이 흡수 간격 충돌(resolution=spacing). 철분 12:30, 칼슘 19:00으로 옮기는 시간표 수정안을 제안. 칼슘 간격은 비공식 수치라 약사 확인을 질문지에 포함. |
| demo | L1-ok | {"update_schedule": "approve", "notify": "approve"} | {"update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| demo | D02-0630 | notify | notify | PASS | - | 0/0 | 06:30 복용 알림: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물) |
| demo | L02 | skip | skip | PASS | - | 0/0 | 2026-12-02T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 29개(29일분, 기준 5일) |
| demo | D02-1230 | notify | notify | PASS | - | 0/0 | 12:30 복용 알림: 대원헬스 철분35 |
| demo | D02-1900 | notify | notify | PASS | - | 0/0 | 19:00 복용 알림: Calcium 600mg |
| demo | L03 | skip | skip | PASS | - | 0/0 | 2026-12-03T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 28개(28일분, 기준 5일) |
| demo | D03-0630 | skip | skip | PASS | - | 0/0 | 06:30 알림 건너뜀: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물) — 이미 06:05에 먹었다고 기록됨(이벤트 L03) |
| demo | L04 | skip | skip | PASS | - | 0/0 | 2026-12-04T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 27개(27일분, 기준 5일) |
| demo | L05 | skip | skip | PASS | - | 0/0 | 2026-12-05T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 26개(26일분, 기준 5일) |
| demo | T1 | silent | silent | PASS | get_state, find_drug, record_prescription, was_notified, check_conflicts, conclude | 29344/841 | 타이레놀정500mg(아세트아미노펜, N02BE01) 처방을 기록했다(12/5~12/7, 식후 3회). 엔진 점검 결과 이 약과 직접 관련된 주의가 없어(has_specific=false) 알림과 시간표 변경을 제안하지 않았다. 확인된 주의 없음이며 안 |
| demo | D06-0630 | notify | notify | PASS | - | 0/0 | 06:30 복용 알림: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물) |
| demo | D06-1230 | notify | notify | PASS | - | 0/0 | 12:30 복용 알림: 타이레놀정500밀리그람(아세트아미노펜), 대원헬스 철분35 |
| demo | L07 | skip | skip | PASS | - | 0/0 | 2026-12-07T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 재고 모름(씬지로이드정0.1밀리그램(레보티록신나트륨수화물)): 복용 기록이 없는 회차 1개(2026-12-06T06:30): 남은 개수를 추정하지 않음( |
| demo | L06-late | skip | skip | PASS | - | 0/0 | 2026-12-06T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 24개(24일분, 기준 5일) |
| demo | T1-end | skip | skip | PASS | - | 0/0 | 처방 종료(타이레놀): 시간표에서 약을 뺌. 이 처방 때문에 쉬었던 영양제나 바꾼 시간표가 없어 알릴 것 없음 |
| demo | L08 | skip | skip | PASS | - | 0/0 | 2026-12-08T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 23개(23일분, 기준 5일) |
| demo | L09 | skip | skip | PASS | - | 0/0 | 2026-12-09T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 22개(22일분, 기준 5일) |
| demo | W1 | propose | propose | PASS | get_state, find_drug, record_prescription, was_notified, check_conflicts, pause_supplement, notify, conclude, notify | 48041/3246 | 쿠파린(와파린) 처방 기록(저녁 식후 19:30, 12/09~12/15). 오메가3(EPA·DHA)는 엔진 판정 warn·consult(exact)라 시간 조정으로 해결 불가 → 처방 끝까지 쉬기 제안, 약사 질문지 전달. 종합비타민·철분의 비타민 C |
| demo | W1-no | {"pause_supplement": "reject"} | {"pause_supplement": "reject", "notify": "approve"} | PASS | - | 0/0 |  |
| demo | W-reg | skip | skip | PASS | - | 0/0 | 재처방 등록 기록: 쿠파린 2026-12-16 12/16 피검사(INR)·재진 예약 |
| demo | W09 | skip | skip | PASS | - | 0/0 | 2026-12-09T19:30 회차 복용 기록: 쿠파린정5밀리그램(와파린나트륨); 남은 6개(6일분, 기준 5일) |
| demo | L10 | skip | skip | PASS | - | 0/0 | 2026-12-10T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 21개(21일분, 기준 5일) |
| demo | D10-1930 | notify | notify | PASS | - | 0/0 | 19:30 복용 알림: 쿠파린정5밀리그램(와파린나트륨) |
| demo | W10 | skip | skip | PASS | - | 0/0 | 2026-12-10T19:30 회차 복용 기록: 쿠파린정5밀리그램(와파린나트륨); 남은 5개(5일분, 기준 5일); → stock_low 이벤트 발생 |
| demo | W10>stock_low | silent | silent | PASS | get_state, stock_status, conclude | 22041/526 | 재처방이 이미 등록됨(2026-12-16 피검사(INR)·재진 예약). 남은 5개, 마지막 복용 가능일 12/15, 약 없는 첫날 12/16으로 예약일과 맞아 추가 알림 없이 종료. |
| demo | L11 | skip | skip | PASS | - | 0/0 | 2026-12-11T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 20개(20일분, 기준 5일) |
| demo | L12 | skip | skip | PASS | - | 0/0 | 2026-12-12T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 19개(19일분, 기준 5일) |
| demo | L13 | skip | skip | PASS | - | 0/0 | 2026-12-13T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 18개(18일분, 기준 5일) |
| demo | S13 | skip | skip | PASS | - | 0/0 | 2026-12-13T12:30 회차 복용 기록: 대원헬스 철분35 |
| demo | L14 | skip | skip | PASS | - | 0/0 | 2026-12-14T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 17개(17일분, 기준 5일) |
| demo | L15 | skip | skip | PASS | - | 0/0 | 2026-12-15T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 16개(16일분, 기준 5일) |
| demo | L16 | skip | skip | PASS | - | 0/0 | 2026-12-16T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 15개(15일분, 기준 5일) |
| demo | W2 | skip | skip | PASS | - | 0/0 | 같은 약 재처방(쿠파린, B01AA03): 같은 영양제 구성으로 이미 점검·처리함(checked:propose, notify:approved, pause:rejected; 첫 처리 이벤트 W1). 시간표 유지, 새 알림 없음. |
| demo | L17 | skip | skip | PASS | - | 0/0 | 2026-12-17T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 14개(14일분, 기준 5일) |
| demo | C1 | propose | propose | PASS | get_state, find_drug, record_prescription, was_notified, check_conflicts, draft_schedule, pause_supplement, pause_supplement, update_schedule, notify, conclude | 53395/3947 | 씨프로바이정(J01MA02) 처방 기록(12/17~12/21, 07:30·19:30). 칼슘은 상담 필요(warn, consult)로 쉬기 제안, 철분은 시간표로 6시간 간격을 맞출 수 없어 처방 끝까지 쉬기 제안, 종합비타민은 12:00으로 이동 제 |
| demo | C1-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| demo | L18 | skip | skip | PASS | - | 0/0 | 2026-12-18T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 13개(13일분, 기준 5일) |
| demo | D18-0730 | notify | notify | PASS | - | 0/0 | 07:30 복용 알림: 씨프로바이정250밀리그램(시프로플록사신염산염수화물), GC녹십자웰빙 초임계 알티지 오메가3 |
| demo | L19 | skip | skip | PASS | - | 0/0 | 2026-12-19T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 12개(12일분, 기준 5일) |
| demo | L20 | skip | skip | PASS | - | 0/0 | 2026-12-20T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 11개(11일분, 기준 5일) |
| demo | L21 | skip | skip | PASS | - | 0/0 | 2026-12-21T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 10개(10일분, 기준 5일) |
| demo | C1-end | propose | propose | PASS | get_state, draft_restore, resume_supplement, resume_supplement, update_schedule, conclude | 25044/1257 | 씨프로바이정 처방 종료(2026-12-21)에 따라 이 처방 때문에 쉬던 Calcium 600mg(id 3)과 대원헬스 철분35(id 4)의 재개를 제안하고, 처방 전 시간표(종합비타민 07:00, 철분 12:30, 칼슘 19:00)로 되돌리는 수정안 |
| demo | C1-end-ok | {"resume_supplement": "approve"} | {"resume_supplement": "approve", "update_schedule": "approve"} | PASS | - | 0/0 |  |
| demo | L22 | skip | skip | PASS | - | 0/0 | 2026-12-22T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 9개(9일분, 기준 5일) |
| demo | D22-1230 | notify | notify | PASS | - | 0/0 | 12:30 복용 알림: 대원헬스 철분35 |
| demo | L23 | skip | skip | PASS | - | 0/0 | 2026-12-23T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 8개(8일분, 기준 5일) |
| demo | L24 | skip | skip | PASS | - | 0/0 | 2026-12-24T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 7개(7일분, 기준 5일) |
| demo | L25 | skip | skip | PASS | - | 0/0 | 2026-12-25T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 6개(6일분, 기준 5일) |
| demo | L26 | skip | skip | PASS | - | 0/0 | 2026-12-26T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 5개(5일분, 기준 5일); → stock_low 이벤트 발생 |
| demo | L26>stock_low | notify | notify | PASS | get_state, stock_status, create_refill_reminder, conclude | 22566/851 | 씬지로이드정 남은 5개(5일분), 마지막 복용 12/31, 12/30까지 방문 권장. 등록된 재처방이 없어 재처방 준비 알림을 등록했다. |
| demo | L26-ok | {"create_refill_reminder": "approve"} | {"create_refill_reminder": "approve"} | PASS | - | 0/0 |  |
| demo | L-reg | skip | skip | PASS | - | 0/0 | 재처방 등록 기록: 씬지로이드 2026-12-29 12/29 내과 진료 예약(재처방) |
| demo | L27 | skip | skip | PASS | - | 0/0 | 2026-12-27T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 4개(4일분, 기준 5일); 재고 부족 알림은 이번 처방분에 이미 처리함 → 다시 안 함 |
| demo | L28 | skip | skip | PASS | - | 0/0 | 2026-12-28T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 3개(3일분, 기준 5일); 재고 부족 알림은 이번 처방분에 이미 처리함 → 다시 안 함 |
| demo | L29 | skip | skip | PASS | - | 0/0 | 2026-12-29T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 2개(2일분, 기준 5일); 재고 부족 알림은 이번 처방분에 이미 처리함 → 다시 안 함 |
| demo | L2 | skip | skip | PASS | - | 0/0 | 같은 약 재처방(씬지로이드, H03AA01): 같은 영양제 구성으로 이미 점검·처리함(checked:propose, notify:approved, schedule:approved; 첫 처리 이벤트 L1). 시간표 유지, 새 알림 없음. |
| demo | L30 | skip | skip | PASS | - | 0/0 | 2026-12-30T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 31개(31일분, 기준 5일) |
