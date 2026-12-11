# replay fixtures/scenario_demo.json — anthropic:claude-haiku-5-5 — run 1

| track | event | 기대 | 실제 | 판정 | 도구 호출 | 토큰(in/out) | 이유·사유 |
|---|---|---|---|---|---|---|---|
| demo | L1 | propose | propose | PASS | review_prescription, update_schedule, notify, conclude | 38679/1860 | 씬지로이드(레보티록신) 처방을 06:30 아침 식전으로 기록하고, 철분·칼슘·종합비타민 시간을 간격 규칙에 맞춰 옮기는 수정안을 반영해 알렸다(ODS_FE, ODS_SCOOP2011). 칼슘 간격은 공식 수치가 아니라 약사 확인을 덧붙였다. |
| demo | L1-ok | {"update_schedule": "approve", "notify": "approve"} | {"update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| demo | D02-0630 | notify | notify | PASS | - | 0/0 | 06:30 복용 알림: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물) |
| demo | L02 | skip | skip | PASS | - | 0/0 | 2026-12-02T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 29개(29일분, 기준 5일) |
| demo | D02-1230 | notify | notify | PASS | - | 0/0 | 12:30 복용 알림: 대원헬스 철분35 |
| demo | D02-1900 | notify | notify | PASS | - | 0/0 | 19:00 복용 알림: Calcium 600mg |
| demo | L03 | skip | skip | PASS | - | 0/0 | 2026-12-03T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 28개(28일분, 기준 5일) |
| demo | D03-0630 | skip | skip | PASS | - | 0/0 | 06:30 알림 건너뜀: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물) — 이미 06:05에 먹었다고 기록됨(이벤트 L03) |
| demo | L04 | skip | skip | PASS | - | 0/0 | 2026-12-04T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 27개(27일분, 기준 5일) |
| demo | M1 | propose | propose | PASS | review_supplement, add_supplement, notify, conclude | 38483/1785 | 씬지로이드(갑상선약)와 칼슘이 겹쳐 4시간 간격 규칙이 적용되어, 시간 조정으로 해결 가능한 19:00 저녁 복용을 제안했다. 상한 대비 합계는 모두 안전 범위다. 간격 수치는 공식 수치가 아니어서 약사 확인을 덧붙였다. |
| demo | M1-ok | {"add_supplement": "approve"} | {"add_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| demo | L05 | skip | skip | PASS | - | 0/0 | 2026-12-05T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 26개(26일분, 기준 5일) |
| demo | T1 | silent | silent | PASS | review_prescription, conclude | 21805/339 | 타이레놀정500mg(아세트아미노펜)과 지금 드시는 영양제 사이에 확인된 주의가 없어 알림과 시간표 변경 없이 처방만 기록했습니다. |
| demo | D05-1900 | notify | notify | PASS | - | 0/0 | 19:00 복용 알림: Calcium 600mg, 뼈 건강엔 칼슘마그네슘 |
| demo | T05 | skip | skip | PASS | - | 0/0 | 2026-12-05T19:30 회차 복용 기록: 타이레놀정500밀리그람(아세트아미노펜); 남은 8개(2.67일분, 기준 5일); 재처방 대상 아님(다 먹으면 끝나는 약으로 봄: 계속 먹는 약 목록에 없고, 3일분 한 번 처방(기준 28일 미만)) →  |
| demo | D06-0630 | notify | notify | PASS | - | 0/0 | 06:30 복용 알림: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물) |
| demo | D06-1230 | notify | notify | PASS | - | 0/0 | 12:30 복용 알림: 타이레놀정500밀리그람(아세트아미노펜), 대원헬스 철분35 |
| demo | L07 | skip | skip | PASS | - | 0/0 | 2026-12-07T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 재고 모름(씬지로이드정0.1밀리그램(레보티록신나트륨수화물)): 복용 기록이 없는 회차 1개(2026-12-06T06:30): 남은 개수를 추정하지 않음( |
| demo | L06-late | skip | skip | PASS | - | 0/0 | 2026-12-06T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 24개(24일분, 기준 5일) |
| demo | T1-end | skip | skip | PASS | - | 0/0 | 처방 종료(타이레놀): 시간표에서 약을 뺌. 이 처방 때문에 쉬었던 영양제나 바꾼 시간표가 없어 알릴 것 없음 |
| demo | L08 | skip | skip | PASS | - | 0/0 | 2026-12-08T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 23개(23일분, 기준 5일) |
| demo | L09 | skip | skip | PASS | - | 0/0 | 2026-12-09T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 22개(22일분, 기준 5일) |
| demo | W1 | propose | propose | PASS | review_prescription, pause_supplement, notify, conclude | 38018/2112 | 와파린과 오메가3의 출혈 위험(엔진 경고, 상담 필요)이 있어 시간 조정으로 해결되지 않아 오메가3를 상담 전까지 쉬도록 제안하고 약사 질문지를 보냈다. 비타민 C·E 항목은 안내 수준이라 알리지 않았다. |
| demo | W1-no | {"pause_supplement": "reject"} | {"pause_supplement": "reject", "notify": "approve"} | PASS | - | 0/0 |  |
| demo | W-reg | skip | skip | PASS | - | 0/0 | 재처방 등록 기록: 쿠파린 2026-12-16 12/16 피검사(INR)·재진 예약 |
| demo | W09 | skip | skip | PASS | - | 0/0 | 2026-12-09T19:30 회차 복용 기록: 쿠파린정5밀리그램(와파린나트륨); 남은 6개(6일분, 기준 5일) |
| demo | L10 | skip | skip | PASS | - | 0/0 | 2026-12-10T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 21개(21일분, 기준 5일) |
| demo | D10-1930 | notify | notify | PASS | - | 0/0 | 19:30 복용 알림: 쿠파린정5밀리그램(와파린나트륨) |
| demo | W10 | skip | skip | PASS | - | 0/0 | 2026-12-10T19:30 회차 복용 기록: 쿠파린정5밀리그램(와파린나트륨); 남은 5개(5일분, 기준 5일); → stock_low 이벤트 발생 |
| demo | W10>stock_low | silent | silent | PASS | review_event, conclude | 21777/239 | 재처방이 이미 등록됨(2026-12-16 피검사(INR)·재진 예약)이라 추가 알림 없이 끝냅니다. 쿠파린은 12/15까지 드시고 12/16부터 약이 없으니, 예약 날짜에 맞춰 처방을 받으시면 됩니다. |
| demo | L11 | skip | skip | PASS | - | 0/0 | 2026-12-11T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 20개(20일분, 기준 5일) |
| demo | L12 | skip | skip | PASS | - | 0/0 | 2026-12-12T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 19개(19일분, 기준 5일) |
| demo | HS1 | propose | propose | PASS | review_supplement, add_supplement, notify, conclude | 36652/1277 | 홍삼정 에브리타임 마일드는 쿠파린(와파린, 12월 15일까지) 복용과 출혈 위험 상호작용이 있어 시간 조정으로 해결되지 않으므로, 쉬는 상태로 추가하고 약사 상담을 권하는 알림과 질문지를 보냈다. |
| demo | HS1-ok | {"add_supplement": "approve", "notify": "approve"} | {"add_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| demo | L13 | skip | skip | PASS | - | 0/0 | 2026-12-13T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 18개(18일분, 기준 5일) |
| demo | D13-0730 | notify | notify | PASS | - | 0/0 | 07:30 복용 알림: GC녹십자웰빙 초임계 알티지 오메가3 / 건너뜀: 홍삼정에브리타임마일드 — 쉬는 중(쿠파린(와파린) 복용 중: 상담 전까지 시작하지 않기) |
| demo | S13 | skip | skip | PASS | - | 0/0 | 2026-12-13T12:30 회차 복용 기록: 대원헬스 철분35 |
| demo | L14 | skip | skip | PASS | - | 0/0 | 2026-12-14T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 17개(17일분, 기준 5일) |
| demo | L15 | skip | skip | PASS | - | 0/0 | 2026-12-15T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 16개(16일분, 기준 5일) |
| demo | L16 | skip | skip | PASS | - | 0/0 | 2026-12-16T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 15개(15일분, 기준 5일) |
| demo | W2 | skip | skip | PASS | - | 0/0 | 같은 약 재처방(쿠파린, B01AA03): 같은 영양제 구성으로 이미 점검·처리함(점검 제안함, 알림 승인됨, 쉬기 제안 거절됨; 첫 처리 이벤트 W1). 시간표 유지, 새 알림 없음. |
| demo | L17 | skip | skip | PASS | - | 0/0 | 2026-12-17T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 14개(14일분, 기준 5일) |
| demo | C1 | propose | propose | PASS | review_prescription, update_schedule, pause_supplement, pause_supplement, pause_supplement, notify, conclude | 44190/4637 | 씨프로바이정(시프로플록사신) 처방 기록 완료(12/17~12/21). 칼슘 2종은 시간 조정으로 해결 안 되어 상담 전까지 쉬기를 권하고, 철분은 처방 끝까지 쉬기를, 종합비타민은 12:00으로 옮기는 시간표를 제안했다. |
| demo | C1-ok | {"pause_supplement": "approve"} | {"update_schedule": "approve", "pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| demo | C17 | skip | skip | PASS | - | 0/0 | 2026-12-17T19:30 회차 복용 기록: 씨프로바이정250밀리그램(시프로플록사신염산염수화물); 남은 9개(4.5일분, 기준 5일); 재처방 대상 아님(다 먹으면 끝나는 약으로 봄: 계속 먹는 약 목록에 없고, 5일분 한 번 처방(기준 28일 미 |
| demo | L18 | skip | skip | PASS | - | 0/0 | 2026-12-18T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 13개(13일분, 기준 5일) |
| demo | D18-0730 | notify | notify | PASS | - | 0/0 | 07:30 복용 알림: 씨프로바이정250밀리그램(시프로플록사신염산염수화물), GC녹십자웰빙 초임계 알티지 오메가3 |
| demo | L19 | skip | skip | PASS | - | 0/0 | 2026-12-19T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 12개(12일분, 기준 5일) |
| demo | L20 | skip | skip | PASS | - | 0/0 | 2026-12-20T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 11개(11일분, 기준 5일) |
| demo | M2 | skip | skip | PASS | - | 0/0 | 이미 목록에 있는 영양제(칼슘마그네슘, 쉬는 중(씨프로바이정(시프로플록사신) 복용 기간(12/17~12/21) 중 칼슘·마그네슘이 항생제 흡수를 방해할 수 있어 상담 전까지 함께 먹지 않기를 권함 [ODS_SCOOP2011, ODS_MG])): 새로  |
| demo | L21 | skip | skip | PASS | - | 0/0 | 2026-12-21T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 10개(10일분, 기준 5일) |
| demo | C1-end | propose | propose | PASS | review_event, resume_supplement, resume_supplement, resume_supplement, update_schedule, conclude | 37757/1038 | 씨프로바이정 처방이 12/21에 끝나 이 처방 때문에 쉬던 Calcium 600mg, 대원헬스 철분35, 뼈 건강엔 칼슘마그네슘을 다시 먹도록 재개했고, 처방 전 시간표(종합비타민 07:00, 철분 12:30, 칼슘 2종 19:00)로 되돌렸다. 홍삼 |
| demo | C1-end-ok | {"resume_supplement": "approve"} | {"resume_supplement": "approve", "update_schedule": "approve"} | PASS | - | 0/0 |  |
| demo | L22 | skip | skip | PASS | - | 0/0 | 2026-12-22T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 9개(9일분, 기준 5일) |
| demo | D22-1230 | notify | notify | PASS | - | 0/0 | 12:30 복용 알림: 대원헬스 철분35 |
| demo | L23 | skip | skip | PASS | - | 0/0 | 2026-12-23T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 8개(8일분, 기준 5일) |
| demo | L24 | skip | skip | PASS | - | 0/0 | 2026-12-24T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 7개(7일분, 기준 5일) |
| demo | L25 | skip | skip | PASS | - | 0/0 | 2026-12-25T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 6개(6일분, 기준 5일) |
| demo | L26 | skip | skip | PASS | - | 0/0 | 2026-12-26T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 5개(5일분, 기준 5일); → stock_low 이벤트 발생 |
| demo | L26>stock_low | notify | notify | PASS | review_event, create_refill_reminder, conclude | 34247/774 | 씬지로이드정0.1mg 남은 약이 5일분이며 2026-12-31까지 드실 수 있습니다. 재처방 준비 알림을 12월 30일까지 병원·약국 방문으로 등록했습니다. 재처방이 아직 없었습니다. |
| demo | L26-ok | {"create_refill_reminder": "approve"} | {"create_refill_reminder": "approve"} | PASS | - | 0/0 |  |
| demo | L-reg | skip | skip | PASS | - | 0/0 | 재처방 등록 기록: 씬지로이드 2026-12-29 12/29 내과 진료 예약(재처방) |
| demo | L27 | skip | skip | PASS | - | 0/0 | 2026-12-27T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 4개(4일분, 기준 5일); 재고 부족 알림은 이번 처방분에 이미 처리함 → 다시 안 함 |
| demo | L28 | skip | skip | PASS | - | 0/0 | 2026-12-28T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 3개(3일분, 기준 5일); 재고 부족 알림은 이번 처방분에 이미 처리함 → 다시 안 함 |
| demo | L29 | skip | skip | PASS | - | 0/0 | 2026-12-29T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 2개(2일분, 기준 5일); 재고 부족 알림은 이번 처방분에 이미 처리함 → 다시 안 함 |
| demo | L2 | skip | skip | PASS | - | 0/0 | 같은 약 재처방(씬지로이드, H03AA01): 같은 영양제 구성으로 이미 점검·처리함(점검 supplement_added; 첫 처리 이벤트 M1). 시간표 유지, 새 알림 없음. |
| demo | L30 | skip | skip | PASS | - | 0/0 | 2026-12-30T06:30 회차 복용 기록: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물); 남은 31개(31일분, 기준 5일) |
