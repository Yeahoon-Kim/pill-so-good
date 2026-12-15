# replay fixtures/scenario_digest.json — anthropic:claude-haiku-5-5 — run 1

| track | event | 기대 | 실제 | 판정 | 도구 호출 | 토큰(in/out) | 이유·사유 |
|---|---|---|---|---|---|---|---|
| digest | DG1 | propose | propose | PASS | review_prescription, update_schedule, notify, conclude | 41923/1816 | 씬지로이드(레보티록신) 06:30 복용과 철분·칼슘·종합비타민이 간격 규칙에 걸려 시간표 수정안을 적용하고 안내했다. 철분 12:30, 칼슘 19:00, 종합비타민 07:00로 옮겼고, 칼슘 간격은 약사 확인이 필요하다. 비오틴·요오드는 검사 전 알림 |
| digest | DG1-ok | {"update_schedule": "approve", "notify": "approve"} | {"update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| digest | DG2 | propose | propose | PASS | review_supplement, add_supplement, notify, conclude | 41824/2040 | 뼈 건강엔 칼슘마그네슘을 저녁 19:00 식사와 함께 넣었다. 씬지로이드와 4시간, 철분과 2시간 간격을 지키며, 겹치는 성분 합계는 모두 상한 안이다. 간격 수치는 공식 수치가 아니어서 약사 확인을 함께 안내했다. |
| digest | DG2-ok | {"add_supplement": "approve", "notify": "approve"} | {"add_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| digest | DG3 | propose | propose | PASS | review_prescription, pause_supplement, notify, conclude | 40794/1616 | 쿠파린정(와파린) 처방이 기록됐고, 오메가3(EPA·DHA)는 항응고제와 함께일 때 출혈 위험을 높일 수 있어 시간 조정으로 해결되지 않아 처방 끝(12/16)까지 쉬기를 제안하고 약사 질문지를 보냈다. 종합비타민·철분의 비타민 C·E는 안내 수준이라 |
| digest | DG3-ok | {"pause_supplement": "approve", "notify": "approve"} | {"pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| digest | DG4 | skip | skip | PASS | - | 0/0 | 21:30에 예정된 복용 없음 |
| digest | DG5 | notify | notify | PASS | - | 0/0 | 06:30 복용 알림: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물) |
| digest | DG6 | skip | skip | PASS | - | 0/0 | 생활 시간 바꿈: 기상 06:30 → 07:00, 아침 07:00 → 09:30, 점심 12:00 → 13:00 → 약 시각이 따라 옮겨짐(씬지로이드 복용 시각 06:30 → 09:00) |
| digest | DG6>routine_check | propose | propose | PASS | review_event, update_schedule, notify, conclude | 38351/1283 | 생활 시간 변경(DG6)으로 약 시각이 옮겨져 철분과 씬지로이드 간격이 210분으로 줄었다(필요 240분). 철분을 12:30에서 13:30으로 옮기는 수정안을 제안하고 바뀐 내용을 알렸다. |
| digest | DG6-ok | {"update_schedule": "approve", "notify": "approve"} | {"update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| digest | digest#1 | notify | notify | PASS | - | 0/0 | 21:00 요약 2건 |
| digest | digest#2 | notify | notify | PASS | - | 0/0 | 21:00 요약 1건 |
| digest_off | DN1 | propose | propose | PASS | review_prescription, update_schedule, notify, conclude | 41829/1741 | 씬지로이드(레보티록신)와 철분·칼슘이 흡수를 줄일 수 있어 시간표를 조정했고(철분 12:30, 칼슘 19:00, 종합비타민 07:00), 칼슘 간격은 약사 확인이 필요해 질문지와 함께 알렸다. |
| digest_off | DN1-ok | {"update_schedule": "approve", "notify": "approve"} | {"update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| digest_off | DN2 | propose | propose | PASS | review_supplement, add_supplement, notify, conclude | 41456/1648 | 뼈 건강엔 칼슘마그네슘을 저녁 19:00에 넣도록 추가했다. 씬지로이드(레보티록신)와 칼슘의 4시간 간격을 지키며, 간격 수치는 공식 수치가 아니라 기본값이므로 약사 확인을 질문지에 넣었다. 겹치는 성분 합계는 모두 상한 이내다. |
| digest_off | DN2-ok | {"add_supplement": "approve", "notify": "approve"} | {"add_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| digest_off | DN3 | propose | propose | PASS | review_prescription, pause_supplement, notify, conclude | 40962/1976 | 쿠파린(와파린) 처방을 19:30 저녁 식후로 기록했다. 오메가3는 출혈 위험 때문에 상담 전까지 쉬기를 제안하고 약사 질문지를 보냈다. 비타민 C·E는 참고 안내로만 전달했다. |
| digest_off | DN3-ok | {"pause_supplement": "approve", "notify": "approve"} | {"pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| digest_off | DN4 | skip | skip | PASS | - | 0/0 | 21:30에 예정된 복용 없음 |
| digest_off | DN5 | notify | notify | PASS | - | 0/0 | 06:30 복용 알림: 씬지로이드정0.1밀리그램(레보티록신나트륨수화물) |
| digest_empty | DE1 | propose | propose | PASS | review_prescription, pause_supplement, notify, conclude | 40433/1666 | 쿠파린(와파린) 처방 7일분이 저녁 식후 19:30으로 기록됐고, 알티지 오메가3가 출혈 위험을 높일 수 있어 상담 전까지 쉬기를 제안하고 약사 질문지를 함께 보냈다. 비타민 C·E는 참고 안내로만 전했다. |
| digest_empty | DE1-ok | {"pause_supplement": "approve", "notify": "approve"} | {"pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| digest_empty | DE2 | skip | skip | PASS | - | 0/0 | 22:00에 예정된 복용 없음 |
