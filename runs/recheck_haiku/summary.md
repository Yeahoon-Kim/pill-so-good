# replay fixtures/scenario_recheck.json — anthropic:claude-haiku-5-5 — run 1

| track | event | 기대 | 실제 | 판정 | 도구 호출 | 토큰(in/out) | 이유·사유 |
|---|---|---|---|---|---|---|---|
| recheck | RC1 | skip | skip | PASS | - | 0/0 | 영양제 직접 고침: 칼슘+비타민 D 먹는 중 → 쉬는 중 / 재점검: 새로 생긴 간격·상한 문제 없음 |
| recheck | RC2 | skip | skip | PASS | - | 0/0 | 영양제 직접 고침: 철분 시간 19:30 → 07:30 / 재점검: 새로 생긴 간격·상한 문제 없음 |
| recheck | RC3 | skip | skip | PASS | - | 0/0 | 영양제 직접 고침: 칼슘+비타민 D 쉬는 중 → 먹는 중 |
| recheck | RC3>routine_check | propose | propose | PASS | review_event, update_schedule, notify, conclude | 37089/1539 | 재점검에서 철분과 칼슘+비타민 D의 간격 위반(0분, 필요 120분)이 새로 생겨 철분을 저녁 19:30으로 옮기는 시간표 수정안을 제안하고 안내했다 [MEDLINEPLUS_IRON]. |
| recheck | RC3-no | {"update_schedule": "reject", "notify": "reject"} | {"update_schedule": "reject", "notify": "reject"} | PASS | - | 0/0 |  |
| recheck | RC4 | skip | skip | PASS | - | 0/0 | 영양제 직접 고침: 오메가3 시간 07:30 → 08:00 / 재점검: 새로 생긴 간격·상한 문제 없음(이미 알렸거나 원래 있던 것: 철분 ↔ 칼슘+비타민 D(이벤트 RC3>routine_check에서 알림)) |
| recheck | RC5 | skip | skip | PASS | - | 0/0 | 되돌리기(RC2): 철분 시간 07:30 → 19:30 / 재점검: 새로 생긴 간격·상한 문제 없음 |
| recheck | RC6 | skip | skip | PASS | - | 0/0 | 영양제 직접 고침: 철분(뉴트리메이드) 쉬는 중 → 먹는 중 |
| recheck | RC6>routine_check | notify | notify | PASS | review_event, notify, conclude | 37299/1240 | 새로 생긴 것은 철 합계가 상한의 131.1%라는 참고 정보뿐이고 간격 위반은 없어 시간표 변경은 제안하지 않았다. include_info 설정에 따라 참고 정보만 알렸다. |
| recheck | RC6-ok | {"notify": "approve"} | {"notify": "approve"} | PASS | - | 0/0 |  |
| recheck | RC7 | skip | skip | PASS | - | 0/0 | 영양제 직접 고침: 철분(뉴트리메이드) 먹는 중 → 쉬는 중 / 재점검: 새로 생긴 간격·상한 문제 없음 |
| recheck | RC8 | skip | skip | PASS | - | 0/0 | 영양제 직접 고침: 철분(뉴트리메이드) 쉬는 중 → 먹는 중 / 재점검: 새로 생긴 간격·상한 문제 없음(이미 알렸거나 원래 있던 것: 철 합계 59 mg (상한 45 mg의 131.1%) [KDRI2025](이벤트 RC6>routine_check에서 |
| recheck_add | RA1 | propose | propose | PASS | review_supplement, add_supplement, notify, conclude | 37333/1527 | 광동 철분 추가 제안(19:30, 칼슘과 2시간 간격). 기존 철분제와 합치면 철이 상한 45mg을 넘어(47mg, 104%) 참고로 알림. 약과 직접 충돌은 없어 경고는 아님. |
| recheck_add | RA1-ok | {"add_supplement": "approve"} | {"add_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| recheck_wo | RW1 | skip | skip | PASS | - | 0/0 | 영양제 직접 고침: 철분(뉴트리메이드) 쉬는 중 → 먹는 중 |
| recheck_wo | RW1>routine_check | skip | skip | PASS | - | 0/0 | 재점검(이벤트 RW1로 먹는 영양제·시각이 바뀜): 참고 정보(철 합계 59 mg (상한 45 mg의 131.1%) [KDRI2025] — 오래 많이 먹으면 특히 간에 해로울 수 있어요. [EFSA_FE2024]). 알림 수준이 '경고만'이라 따로 보 |
| recheck_wo | RW2 | skip | skip | PASS | - | 0/0 | 영양제 직접 고침: 철분(뉴트리메이드) 먹는 중 → 쉬는 중 / 재점검: 새로 생긴 간격·상한 문제 없음 |
| recheck_wo | RW3 | skip | skip | PASS | - | 0/0 | 영양제 직접 고침: 철분(뉴트리메이드) 쉬는 중 → 먹는 중 / 재점검: 새로 생긴 간격·상한 문제 없음(이미 알렸거나 원래 있던 것: 철 합계 59 mg (상한 45 mg의 131.1%) [KDRI2025](이벤트 RW1>routine_check에서 |
