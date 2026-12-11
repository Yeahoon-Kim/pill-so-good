# replay fixtures/scenario_confirm.json — anthropic:claude-haiku-5-5 — run 1

| track | event | 기대 | 실제 | 판정 | 도구 호출 | 토큰(in/out) | 이유·사유 |
|---|---|---|---|---|---|---|---|
| CA | CA1 | propose | propose | PASS | review_supplement, confirm_item, review_supplement, add_supplement, notify, conclude | 58073/1405 | 여러 후보 중 사용자가 홍삼정에브리타임마일드를 골랐고, 겹치는 성분·상한 문제와 진행 중 처방과의 직접 주의가 없어 07:30 아침 식사 후 추가를 제안했다. |
| CA | CA1-pick | {"confirm_item": "approve"} | {"confirm_item": "approve"} | PASS | - | 0/0 |  |
| CA | CA1-ok | {"add_supplement": "approve"} | {"add_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CN | CN1 | silent | silent | PASS | review_supplement, confirm_item, conclude | 32305/281 | 목록에서 확인하지 못한 제품이라 판단하지 않음 |
| CN | CN1-none | {"confirm_item": "reject"} | {"confirm_item": "reject"} | PASS | - | 0/0 |  |
| CN | CN2 | silent | silent | PASS | review_supplement, conclude | 20557/240 | 'Zyntrax Velmora'를 식약처 건강기능식품 신고 목록에서 찾지 못해 성분과 약과의 충돌을 판단할 수 없어 보류합니다. 상자 뒷면의 제품명·제조사·신고번호를 알려 주시면 다시 점검하겠습니다. |
| CD | CD1 | propose | propose | PASS | review_prescription, confirm_item, review_prescription, update_schedule, notify, conclude | 63504/1987 | 씬지로이드정0.1mg(레보티록신) 30일 처방이 등록됐고, 철분(4시간 간격 공식 기준)과 칼슘(공식 수치 없음, 기본 4시간 적용)을 06:30 복용과 떨어뜨리도록 시간표 수정안을 반영해 알렸다. 칼슘 간격은 약사 확인이 필요하다. |
| CD | CD1-pick | {"confirm_item": "approve"} | {"confirm_item": "approve"} | PASS | - | 0/0 |  |
| CD | CD1-ok | {"update_schedule": "approve"} | {"update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CD | CD2 | propose | propose | PASS | review_prescription, confirm_item, review_prescription, pause_supplement, notify, conclude | 61426/2178 | 쿠파린(와파린) 처방에 오메가3가 출혈 위험으로 겹쳐 상담 전까지 함께 먹지 않기를 권해 오메가3를 쉬게 했고, 처방 문자 함량(3mg)과 확인된 제품 함량(5mg)이 달라 약국 확인을 요청했다. |
| CD | CD2-pick | {"confirm_item": "approve"} | {"confirm_item": "approve"} | PASS | - | 0/0 |  |
| CD | CD2-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CP | CP1 | propose | propose | PASS | review_prescription, pause_supplement, notify, conclude | 37213/1943 | 와파린 처방(저녁 19:30, 12/9~12/15)과 오메가3의 출혈 위험 충돌이 시간 조정으로 해결되지 않아 오메가3를 상담 전까지 쉬기 제안하고 약사 질문지를 보냈다. 비타민 C·E와 철분은 안내 수준이라 알리기만 했다. |
| CP | CP1-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CP | CP2 | propose | propose | PASS | review_supplement, add_supplement, notify, conclude | 36132/1327 | 홍삼정 에브리타임 마일드는 쿠파린과 출혈 위험 주의가 있어 시간 조정으로 해결되지 않으므로, 상담 전까지 쉬는 상태로 추가하고 약사 질문지를 보냈다. |
| CP | CP2-ok | {"add_supplement": "approve"} | {"add_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CP | CP3 | propose | propose | PASS | review_supplement, confirm_item, review_supplement, add_supplement, notify, conclude | 59205/1534 | 에브리타임로얄(홍삼)은 쿠파린 복용 중 출혈 위험이 있어 시간 조정으로 해결되지 않으므로 상담 전까지 쉬는 상태로 추가했고, 약사 질문지와 경고를 보냈습니다. |
| CP | CP3-pick | {"confirm_item": "approve"} | {"confirm_item": "approve"} | PASS | - | 0/0 |  |
| CP | CP3-ok | {"add_supplement": "approve"} | {"add_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CW | CW1 | propose | propose | PASS | review_prescription, pause_supplement, notify, conclude | 36774/1293 | 쿠파린(와파린) 7일분 처방을 기록했고, 오메가3는 항응고제와 출혈 위험이 있어 시간 조정으로 해결되지 않아 상담 전까지 쉬도록 제안·알림을 보냈다. 비타민 C·E는 참고 안내로만 전달했다. |
| CW | CW1-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CW | CW2 | propose | propose | PASS | review_prescription, confirm_item, review_prescription, pause_supplement, notify, conclude | 61946/2172 | 사용자가 확인한 제품이 아니라고 해서 원래 처방 문자(쿠파린 5mg)로 다시 점검했고, 같은 이름의 쿠파린 2mg(하나제약)으로 기록했다. 오메가3는 와파린과 출혈 위험이 있어 시간 조정으로 해결되지 않아 처방 끝(12/15)까지 쉬기를 제안했고, 약 |
| CW | CW2-pick | {"confirm_item": "approve"} | {"confirm_item": "approve"} | PASS | - | 0/0 |  |
| CW | CW2-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
