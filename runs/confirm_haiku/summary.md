# replay fixtures/scenario_confirm.json — anthropic:claude-haiku-5-5 — run 1

| track | event | 기대 | 실제 | 판정 | 도구 호출 | 토큰(in/out) | 이유·사유 |
|---|---|---|---|---|---|---|---|
| CA | CA1 | propose | propose | PASS | review_supplement, confirm_item, review_supplement, add_supplement, notify, conclude | 62238/1458 | 홍삼정에브리타임마일드(사용자 확인)는 겹치는 성분·상한 문제와 약과의 확인된 주의가 없어, 아침 07:30에 넣자는 추가 제안과 안내만 보냈다. |
| CA | CA1-pick | {"confirm_item": "approve"} | {"confirm_item": "approve"} | PASS | - | 0/0 |  |
| CA | CA1-ok | {"add_supplement": "approve"} | {"add_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CN | CN1 | silent | silent | PASS | review_supplement, confirm_item, conclude | 34776/286 | 목록에서 확인하지 못한 제품이라 판단하지 않음 |
| CN | CN1-none | {"confirm_item": "reject"} | {"confirm_item": "reject"} | PASS | - | 0/0 |  |
| CN | CN2 | silent | silent | PASS | review_supplement, conclude | 22201/244 | 상자에 적힌 이름 'Zyntrax Velmora'를 식약처 신고 목록에서 찾지 못해 성분·함량을 확인할 수 없으므로 판단을 보류합니다. 상자 뒷면의 제품명·제조사·신고번호를 알려 주시면 다시 점검하겠습니다. |
| CD | CD1 | propose | propose | PASS | review_prescription, confirm_item, review_prescription, update_schedule, notify, conclude | 68033/2157 | 씬지로이드정0.1mg(레보티록신)은 철분·칼슘과 간격 규칙 위반이 있어 시간표 수정안을 제안했고, 칼슘 간격은 공식 수치가 없어 약사 확인을 함께 안내했다. 철분 07:30→12:30, 칼슘 07:30→19:00, 종합비타민 07:30→07:00으로  |
| CD | CD1-pick | {"confirm_item": "approve"} | {"confirm_item": "approve"} | PASS | - | 0/0 |  |
| CD | CD1-ok | {"update_schedule": "approve"} | {"update_schedule": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CD | CD2 | propose | propose | PASS | review_prescription, confirm_item, review_prescription, pause_supplement, notify, conclude | 65300/2311 | 쿠파린정(와파린) 저녁 식후 19:30 7일분을 기록했고, 오메가3는 항응고제와 출혈 위험으로 상담 전까지 쉬기를 권했어요. 비타민 C·E는 안내로만 알렸어요. 처방 함량(3mg)과 확인 제품(5mg)이 달라 약사 확인이 필요해요. |
| CD | CD2-pick | {"confirm_item": "approve"} | {"confirm_item": "approve"} | PASS | - | 0/0 |  |
| CD | CD2-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CP | CP1 | propose | propose | PASS | review_prescription, pause_supplement, notify, conclude | 39405/1307 | 쿠파린(와파린) 7일분을 저녁 식후 19:30으로 기록했다. 알티지 오메가3는 출혈 위험 때문에 상담 전까지 쉬기를 제안하고 약사 질문지를 보냈다. 비타민 C·E와 철분은 참고 안내만 했다. |
| CP | CP1-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CP | CP2 | propose | propose | PASS | review_supplement, add_supplement, notify, conclude | 38432/1173 | 홍삼정 에브리타임 마일드는 쿠파린(와파린)과 출혈 위험 관련 주의가 있어 시간 조정으로 해결되지 않으므로, 상담 전까지 쉬는 상태로 추가하고 약사 질문지를 보냈다. |
| CP | CP2-ok | {"add_supplement": "approve"} | {"add_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CP | CP3 | propose | propose | PASS | review_supplement, confirm_item, review_supplement, add_supplement, notify, conclude | 63159/1326 | 에브리타임로얄(홍삼, 진세노사이드 11.6 mg)은 쿠파린(와파린)과 출혈 위험 관련 주의가 있어 시간 조정으로 해결되지 않으므로, 상담 전까지 함께 먹지 않도록 쉬는 상태로 추가하고 약사 질문지를 보냈다. |
| CP | CP3-pick | {"confirm_item": "approve"} | {"confirm_item": "approve"} | PASS | - | 0/0 |  |
| CP | CP3-ok | {"add_supplement": "approve"} | {"add_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CW | CW1 | propose | propose | PASS | review_prescription, pause_supplement, notify, conclude | 39706/1694 | 와파린 처방(12/09~12/15, 저녁 식후 19:30)과 오메가3의 출혈 위험 주의가 있어 시간 조정으로 해결되지 않으므로, 처방 기간 동안 오메가3를 쉬도록 제안하고 약사 질문지를 보냈다 [MFDS_HID_DRUG][MFDS_I0030]. 종합비 |
| CW | CW1-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
| CW | CW2 | propose | propose | PASS | review_prescription, confirm_item, review_prescription, pause_supplement, notify, conclude | 65718/1842 | 잘못 잡힌 쿠파린정5mg 대신 쿠파린정2mg(하나제약)으로 12/9~12/15 저녁 식후 19:30 처방을 기록했다. 와파린과 함께 먹으면 출혈 위험이 있는 오메가3는 시간 조정으로 해결되지 않아 처방 끝까지 쉬도록 제안하고 약사 질문지를 보냈으며,  |
| CW | CW2-pick | {"confirm_item": "approve"} | {"confirm_item": "approve"} | PASS | - | 0/0 |  |
| CW | CW2-ok | {"pause_supplement": "approve"} | {"pause_supplement": "approve", "notify": "approve"} | PASS | - | 0/0 |  |
